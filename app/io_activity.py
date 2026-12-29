"""Minute deltas from host kernel counters. Never open files on monitored drives."""
import re
import time
if __package__:
    from . import io_diagnosis
else:
    import io_diagnosis

import http.client
import json
import socket
from pathlib import Path

NAME_FILE = Path("/app/cache/docker-names.txt")
SOCKET = Path("/var/run/docker.sock")


class DockerList(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(1)
        self.sock.connect(str(SOCKET))


def container_names(status=None):
    pairs = []
    raw = read(NAME_FILE)
    if raw:
        pairs.extend(line.split() for line in raw.splitlines())
    if status is None:
        status = {}
    status["docker"] = "missing"
    try:
        available = SOCKET.is_socket()
    except OSError:
        available = False
        status["docker"] = "error"
    if available:
        status["docker"] = "error"
        client = DockerList("localhost")
        try:
            client.request("GET", "/containers/json?all=1")
            response = client.getresponse()
            if response.status == 200:
                items = json.loads(response.read(8388608))
                if not isinstance(items, list):
                    raise ValueError("Invalid container list")
                status["docker"] = "ok"
                for item in items:
                    if isinstance(item, dict):
                        for name in item.get("Names") or []:
                            if isinstance(name, str) and name.startswith("/") and name.count("/") == 1:
                                pairs.append([item.get("Id"), name[1:]])
                                break
        except (OSError, http.client.HTTPException, ValueError, TypeError):
            pass
        finally:
            client.close()
    result = {}
    for pair in pairs:
        if len(pair) == 2 and isinstance(pair[0], str) and re.fullmatch(r"[a-f0-9]{12}(?:[a-f0-9]{52})?", pair[0]) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", pair[1]):
            result["Docker "+pair[0][:12]] = pair[1]
    return result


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


def appdata_hint(pid):
    # Inspect mount metadata only. Never open the bind sources or persist paths.
    try:
        with (pid/"mountinfo").open("rb") as f:
            raw = f.read(524289)
    except OSError:
        return None
    if len(raw) > 524288:
        return None
    candidates = set()
    for line in raw.splitlines():
        fields = line.split()
        if len(fields) < 7 or fields[4] in (b"/", b"/etc/hosts", b"/etc/hostname", b"/etc/resolv.conf"):
            continue
        match = re.search(rb"/AppData/([a-z0-9][a-z0-9_.-]{0,95})(?:/|$)", fields[3], re.I)
        if match:
            candidates.add(match[1].decode("ascii"))
    return next(iter(candidates)) if len(candidates) == 1 else None


def tasks(proc, previous, paths, representatives=None, capture=None):
    counters, leaders, active, stalled = {}, {}, [], []
    candidates = {}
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
            if DOCKER.fullmatch(path.split("/")[-1]) and comm:
                if representatives is not None:
                    representatives.setdefault(label(path), pid)
                lower = comm.lower()
                if lower not in ("init","tini","docker-init","s6-svscan","s6-supervise",
                                 "s6-linux-init-s","sh","bash","sleep","dumb-init","cat"):
                    known = lower.startswith(("plex media serv","embyserver","tdarr",
                                              "jellyfin","transmission","qbittorrent"))
                    rank = (not known, int(fields[19]) if fields[19].isdigit() else 0, int(pid.name))
                    group = label(path)
                    if group not in candidates or rank < candidates[group]:
                        candidates[group] = rank
                        leaders[group] = comm
        key = (pid.name,fields[19],path)
        if capture and hasattr(capture,"worker"):
            capture.worker(pid,key,comm,label(path),fields)
        if fields[0]=="D":
            stalled.append([comm,pid.name,label(path)])
        io = read(pid/"io")
        if not io and capture:
            capture.observe(pid,key,comm,label(path),fields[0],None,None)
        if not io:
            continue
        vals = dict(re.findall(r"^(read_bytes|write_bytes):\s*(\d+)$",io,re.M))
        if len(vals)!=2:
            if capture:
                capture.observe(pid,key,comm,label(path),fields[0],io,None)
            continue
        counters[key] = (int(vals["read_bytes"]),int(vals["write_bytes"]))
        diff = delta(counters[key], previous.get(key))
        if capture:
            capture.observe(pid,key,comm,label(path),fields[0],io,diff)
        if diff and any(diff):
            active.append([comm,pid.name,label(path),*diff])
    active.sort(key=lambda t:t[3]+t[4],reverse=True)
    return counters,leaders,active[:16],stalled[:24],len(stalled)


baselines = ()
last_labels = ({}, {})
latest_stalls = None


def collect(proc, sys, current, previous, row):
    global baselines,last_labels,latest_stalls
    cg = sys/"fs/cgroup"
    paths = set()
    for pattern in ("system.slice/*.service","system.slice/docker-*.scope","docker/*"):
        for path in cg.glob(pattern):
            paths.add(str(path.relative_to(cg)))
    prev = (previous or {}) if row["dt"] else {}
    representatives = {}
    capture = io_diagnosis.Capture(current,prev)
    capture.configure(proc,row["dt"])
    pids, hints, top, blocked, count = tasks(proc,prev.get("io_pids",{}),paths,representatives,capture)
    current["driveCandidates"] = capture.candidates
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
    data["diagnosis"] = capture.finish(changes)
    if event and count>len(blocked):
        data["diagnosis"]["limited"]=True
    used = {x[1] for x in changes}
    used.update(x[0] for x in data["diagnosis"]["groups"]+data["diagnosis"]["clients"])
    if event:
        used.update(x[2] for x in top+blocked)
    data["hints"] = {k:hints[k] for k in used if k in hints}
    current["container_hints"] = hints
    names = container_names()
    current.update(network_pids=representatives,network_names=names)
    apps = {}
    for key, pid in representatives.items():
        if key in names:
            continue
        hint = appdata_hint(pid)
        if hint and label(owner(read(pid/"cgroup"))) == key:
            apps[key] = hint
    current["appdata"] = apps
    last_labels = names,apps
    latest_stalls = (time.monotonic(),tuple(
        (k,kind,pid,cpu,duration,start,names.get(k) or apps.get(k) or k)
        for k,kind,pid,cpu,duration,start in data["diagnosis"]["stalls"]))
    baselines = ((row["ts"],devices,counters),)+baselines[:1] if "ts" in row else ()
    used.update(v[0] for v in data["diagnosis"].get("owners",[]))
    data["apps"] = {k:apps[k] for k in used if k in apps}
    data["names"] = {k:names[k] for k in used if k in names}
    return data


class Summary:
    def __init__(self):
        self.by_device = {}
        self.events = []
        self.older = []
        self.names = {}
        self.apps = {}
        self.hints = {}
        self.seconds = 0
        self.event_count = 0

    def add(self,row):
        io = row.get("activity")
        if not io or not io.get("ready"):
            return
        if io["groups"]:
            self.seconds += row["dt"]
        self.apps.update(io.get("apps",{}))
        self.names.update(io.get("names",{}))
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
                self.older.append(self.events.pop(0)[:3])

    def result(self):
        used = {key for group in self.by_device.values() for key in group}
        used.update(self.names)
        used.update(self.apps)
        used.update(x[2] for e in self.events for x in e[4]+e[5])
        status = {}
        self.names.update({k:v for k,v in container_names(status).items() if k in used})
        return {**status,"apps":{k:v for k,v in self.apps.items() if k in used},"names":self.names,"devices":self.by_device,"older":self.older[::-1],"events":self.events[::-1],"hints":self.hints,
                "count":self.event_count,"seconds":self.seconds,"threshold":PRESSURE}
