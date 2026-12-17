if __package__:
    from . import wake_audit
else:
    import wake_audit

"""Explicit, authenticated sequential drive test. No periodic scheduling."""
import mmap
import os
import re
import stat
import threading
import time
from pathlib import Path
from fastapi import HTTPException, Request
from pydantic import BaseModel, StrictBool

SYS = Path("/host/sys")
HOST = Path("/host/proc/1")
LOCK = threading.Lock()
BLOCK = 1024**2
COUNT = 128


class TestRequest(BaseModel):
    device: str
    sequence: str
    confirmed: StrictBool
    write: StrictBool = False


def identity(name, sequence):
    if not re.fullmatch(r"sd[a-z]+|hd[a-z]+|nvme\d+n\d+|vd[a-z]+|xvd[a-z]+|mmcblk\d+", name):
        raise HTTPException(400, "device")
    base = SYS / "block" / name
    if not sequence.isdecimal() or (base/"diskseq").read_text().strip() != sequence:
        raise HTTPException(409, "changed")
    return base


def transfer(fd, writing):
    with mmap.mmap(-1, BLOCK) as buf:
        if writing:
            buf[:] = os.urandom(BLOCK)
        start = time.monotonic()
        for _ in range(COUNT):
            if time.monotonic() - start > 45:
                raise TimeoutError()
            size = os.write(fd, buf) if writing else os.readv(fd, [buf])
            if size != BLOCK:
                raise OSError("short transfer")
        if writing:
            os.fsync(fd)
        return round(COUNT * BLOCK / 1048576 / (time.monotonic() - start), 2)


def data_mount(base):
    # Only direct mounts. Reject RAID, device mapper, system and nested shares.
    parts = {p.parent.name for p in base.glob("*/partition")} | {base.name}
    for line in (HOST/"mountinfo").read_text().splitlines():
        left, sep, right = line.partition(" - ")
        fields, fs = left.split(), right.split()
        if not sep or len(fields)<6 or len(fs)<2 or fs[0] not in ("ext4","xfs","btrfs"):
            continue
        path = fields[4]
        if not re.fullmatch(r"/DATA|/(media|mnt)/[^/]+", path) or "rw" not in fields[5].split(","):
            continue
        device = fs[1].removeprefix("/dev/")
        if device not in parts or fs[1] != "/dev/"+device:
            continue
        member = SYS/"class/block"/device
        if any((member/"holders").iterdir()):
            continue
        if fs[0]=="btrfs":
            if not any([d.name for d in devices.iterdir()]==[device]
                       for devices in (SYS/"fs/btrfs").glob("*/devices")):
                continue
        elif fields[2] != (member/"dev").read_text().strip():
            continue
        yield path,fields[0]


def write_test(base, sequence):
    for path, mount_id in data_mount(base):
        directory = os.open(HOST/"root"/path.lstrip("/"), os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
        try:
            # Verify the pinned directory still refers to the selected host mount.
            meta = Path(f"/proc/self/fdinfo/{directory}").read_text()
            if not re.search(r"^mnt_id:\s*"+re.escape(mount_id)+r"$",meta,re.M):
                continue
            space = os.fstatvfs(directory)
            if space.f_bavail * space.f_frsize < COUNT*BLOCK + 1024**3:
                continue
            identity(base.name, sequence)
            # Unnamed inode. Even an interrupted process leaves no file behind.
            fd = os.open(".",os.O_TMPFILE|os.O_RDWR|os.O_DIRECT,0o600,dir_fd=directory)
            try:
                return transfer(fd, True)
            finally:
                os.close(fd)
        finally:
            os.close(directory)
    return None


def run_test(payload):
    base = identity(payload.device,payload.sequence)
    if int((base/"size").read_text())*512 < COUNT*BLOCK:
        raise HTTPException(400,"small")
    wake_audit.record(base.name,"benchmark","test")
    fd = os.open("/dev/"+base.name,os.O_RDONLY|os.O_DIRECT|os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISBLK(info.st_mode) or f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}" != (base/"dev").read_text().strip():
            raise HTTPException(409,"changed")
        identity(base.name,payload.sequence)
        speed = transfer(fd,False)
    finally:
        os.close(fd)
    result = {"read":speed,"write":None}
    if payload.write:
        try:
            result["write"] = write_test(base,payload.sequence)
        except OSError:
            result["writeError"] = True
    return result


def install(app,require_auth):
    @app.post("/api/drive-speed-test")
    def start(request: Request, payload: TestRequest):
        require_auth(request)
        if not payload.confirmed or request.headers.get("x-disk-monitor-test")!="confirmed":
            raise HTTPException(403,"confirmation")
        if not LOCK.acquire(blocking=False):
            raise HTTPException(409,"busy")
        try:
            return run_test(payload)
        except (OSError,ValueError):
            raise HTTPException(422,"io")
        finally:
            LOCK.release()
