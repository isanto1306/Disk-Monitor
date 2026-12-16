"""Minute deltas from host kernel counters. Never open files on monitored drives."""
import re

DOCKER = re.compile(r"(?:docker-|libpod-)?([0-9a-f]{64})(?:\.scope)?$")
PRESSURE = 20


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def owner(raw):
    for line in (raw or "").splitlines():
        if not line.startswith("0::/"):
            continue
        parts = line[4:].split("/")
        while parts and parts[0] in ("..",".",""):
            parts.pop(0)
        if any(p in (".","..") for p in parts):
            continue
        for i in reversed(range(len(parts))):
            if DOCKER.fullmatch(parts[i]) or parts[i].endswith(".service"):
                return "/".join(parts[:i+1])
    return ""


def label(path):
    name = path.split("/")[-1]
    match = DOCKER.fullmatch(name)
    if match:
        return ("Podman " if name.startswith("libpod-") else "Docker ") + match[1][:12]
    return name or "—"


def parse_stats(raw):
    values = {}
    for line in raw.splitlines():
        fields = line.split()
        if not fields or not re.fullmatch(r"\d+:\d+", fields[0]):
            continue
        nums = dict(f.split("=",1) for f in fields[1:] if "=" in f)
        if all(nums.get(k,"").isdecimal() for k in ("rbytes","wbytes")):
            values[fields[0]] = (int(nums["rbytes"]), int(nums["wbytes"]))
    return values


def delta(pair, old):
    if old is None or any(a<b for a,b in zip(pair,old)):
        return None
    return pair[0]-old[0],pair[1]-old[1]


def tasks(proc, previous, paths):
    counters, leaders, active, stalled = {}, {}, [], []
    for pid in proc.iterdir():
        if not pid.name.isdecimal():
            continue
        stat = read(pid/"stat") or ""
        left, _, tail = stat.rpartition(") ")
        fields = tail.split()
        if len(fields)<20:
            continue
        comm = left.partition("(")[2][:64]
        path = owner(read(pid/"cgroup"))
        if path:
            paths.add(path)
            if DOCKER.fullmatch(path.split("/")[-1]) and comm.lower().startswith(
                    ("plex media serv","embyserver","tdarr","jellyfin","transmission","qbittorrent")):
                leaders.setdefault(label(path),comm)
        key = (pid.name,fields[19],path)
        if fields[0]=="D":
            stalled.append([comm,pid.name,label(path)])
        io = read(pid/"io")
        if not io:
            continue
        vals = dict(re.findall(r"^(read_bytes|write_bytes):\s*(\d+)$",io,re.M))
        if len(vals)!=2:
            continue
        counters[key] = (int(vals["read_bytes"]),int(vals["write_bytes"]))
        diff = delta(counters[key], previous.get(key))
        if diff and any(diff):
            active.append([comm,pid.name,label(path),*diff])
    active.sort(key=lambda t:t[3]+t[4],reverse=True)
    return counters,leaders,active[:8],stalled[:8],len(stalled)


def collect(proc, sys, current, previous, row):
    cg = sys/"fs/cgroup"
    paths = set()
    for pattern in ("system.slice/*.service","system.slice/docker-*.scope","docker/*"):
        for path in cg.glob(pattern):
            paths.add(str(path.relative_to(cg)))
    prev = (previous or {}) if row["dt"] else {}
    pids, hints, top, blocked, count = tasks(proc,prev.get("io_pids",{}),paths)
    current["io_pids"] = pids
    devices = {}
    for line in (read(proc/"diskstats") or "").splitlines():
        f = line.split()
        if len(f)>=3 and re.fullmatch(r"(?:sd|vd|xvd)[a-z]+\d*|nvme\d+n\d+(?:p\d+)?|(?:md|mmcblk)\d+(?:p\d+)?|dm-\d+",f[2]):
            devices[f[0]+":"+f[1]] = f[2]
    counters, changes = {}, []
    for path in sorted(paths):
        folder = cg/path
        try:
            inode = folder.stat().st_ino
        except OSError:
            continue
        raw = read(folder/"io.stat")
        if raw is None:
            continue
        key = (path,inode)
        counters[key] = parse_stats(raw)
        old = prev.get("io_groups",{}).get(key)
        if old is None:
            continue
        for number, pair in counters[key].items():
            dev = devices.get(number)
            if not dev or prev.get("io_devices",{}).get(number)!=dev:
                continue
            diff = delta(pair,old.get(number,(0,0)))
            if diff and any(diff):
                changes.append([dev,label(path),*diff])
    current.update(io_groups=counters,io_devices=devices)
    event = max(row.get("io_pressure") or 0,row.get("iowait") or 0)>=PRESSURE
    data = {"groups":len(counters),"pids":len(pids),"changes":changes,
            "event":event,"ready":"io_groups" in prev,"blocked":count}
    if event:
        data.update(top=top,waiting=blocked)
    data["hints"] = {name:hints[name] for name in {x[1] for x in changes} if name in hints}
    return data


class Summary:
    def __init__(self):
        self.by_device = {}
        self.events = []
        self.hints = {}
        self.seconds = 0
        self.event_count = 0

    def add(self,row):
        io = row.get("activity")
        if not io or not io.get("ready"):
            return
        if io["groups"]:
            self.seconds += row["dt"]
        self.hints.update(io["hints"])
        for dev,name,r,w in io["changes"]:
            total = self.by_device.setdefault(dev,{}).setdefault(name,[0,0])
            total[0]+=r
            total[1]+=w
        if io["event"]:
            self.event_count+=1
            self.events.append([row["ts"],row.get("io_pressure"),row.get("iowait"),
                io["blocked"],io["top"],io["waiting"],sorted(io["changes"],key=lambda x:x[2]+x[3],reverse=True)[:5]])
            if len(self.events)>250:
                self.events.pop(0)

    def result(self):
        return {"devices":self.by_device,"events":self.events[::-1],"hints":self.hints,
                "count":self.event_count,"seconds":self.seconds,"threshold":PRESSURE}
