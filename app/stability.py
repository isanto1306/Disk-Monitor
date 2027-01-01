"""Passive overload diagnostics. No drive operations or process control."""
from collections import Counter, deque
if __package__:
    from .io_diagnosis import tool
else:
    from io_diagnosis import tool
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
import threading
import time

_lock=threading.RLock()
_cache={}
_calls=0
_backoff=0
latest=None
MEDIA=("ffmpeg","ffprobe","mediainfo","Plex Transcoder","Plex Media Scanner")


_metrics_lock = threading.Lock()
WRITE_KEYS = ("smart", "activity", "storage", "history", "energy", "audit")
API_KEYS = ("status", "timer", "routes", "put")
_totals = Counter()
_errors = Counter()
_cache_lock = threading.Lock()
_saved = {}


@contextmanager
def account(key):
    before = written("thread-self")
    try:
        yield
    finally:
        amount = delta(before, written("thread-self"))
        with _metrics_lock:
            if amount is None:
                _errors[key] += 1
            else:
                _totals[key] += amount


def save_cache(path, data, key, force=False):
    import json
    from hashlib import sha256
    with _cache_lock:
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        digest = sha256(raw).digest()
        # Never skip a forced checkpoint or a missing/replaced file.
        if not force and path in _saved:
            try:
                st = path.stat()
                if _saved[path] == (digest, st.st_mtime_ns, st.st_ino):
                    return
            except OSError:
                pass
        with account(key):
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(path)
            st = path.stat()
            _saved[path] = (digest, st.st_mtime_ns, st.st_ino)


def api_call(kind="routes"):
    global _calls
    with _metrics_lock:
        _calls+=1
        _totals[kind]+=1


def cached(key,load):
    # Only dashboard reads. Serialize discovery and identical concurrent calls.
    with _lock:
        now=time.monotonic()
        normal,slow=(120,300) if key=="timer" else (15,45)
        when,value=_cache.get(key,(-1e9,None))
        if now-when<(slow if now<_backoff else normal):
            return dict(value)
        value=load()
        _cache[key]=(time.monotonic(),dict(value))
        return value


def invalidate(key):
    with _lock:
        _cache.pop(key,None)


def change_timer(fn):
    @wraps(fn)
    def change(*args,**kwargs):
        with _lock:
            try:
                return fn(*args,**kwargs)
            finally:
                invalidate("timer")
    return change


def text(p):
    try:
        return p.read_text(errors="replace").strip()
    except OSError:
        return ""


_writer = threading.local()


def written(scope):
    for line in text(Path("/proc") / scope / "io").splitlines():
        key, _, value = line.partition(":")
        if key == "write_bytes" and value.strip().isdigit():
            return int(value)
    return None


def delta(before, after):
    if before is not None and after is not None and after >= before:
        return after - before
    return None


@contextmanager
def transaction(kind):
    before = written("thread-self")
    try:
        yield
    finally:
        amount = delta(before, written("thread-self"))
        previous = getattr(_writer, kind, 0)
        setattr(_writer, kind, None if amount is None or previous is None else previous + amount)


VERSION = text(Path(__file__).with_name("BETA_VERSION")) or text(Path(__file__).resolve().parents[1]/"BETA_VERSION")


def reasons(row,previous=None):
    a=row.get("activity") or {}
    groups=(a.get("diagnosis") or {}).get("groups",[])
    counts=Counter()
    for owner,kind,num,*_ in groups:
        if kind in MEDIA:
            counts[owner]+=num
    flags=[]
    if max([row.get("ffmpeg") or 0,*counts.values()])>=32:
        flags.append("media")
    if previous is not None and any(n-previous.get(k,0)>=16 for k,n in counts.items()):
        flags.append("growth")
    if (a.get("blocked") or 0)>=16:
        flags.append("blocked")
    if (row.get("memory_pressure") or 0)>=10 or (row.get("ram_pct") or 0)>=90:
        flags.append("memory")
    if max(row.get("iowait") or 0,row.get("io_pressure") or 0)>=50:
        flags.append("io")
    if (row.get("cpu") or 0)>=95:
        flags.append("cpu")
    return flags,counts


def record(row,current,prev,proc,sys):
    global latest,_backoff
    now=time.monotonic()
    prior=(prev or {}).get("mediaCounts") if row["dt"] else None
    flags,current["mediaCounts"]=reasons(row,prior)
    if flags:
        _backoff=now+120
    ticks=time.process_time()
    with _metrics_lock:
        current["monitor"]=(ticks,_calls)
        totals, errors = _totals.copy(), _errors.copy()
    current["meters"] = totals, errors
    cpu=calls=None
    if row["dt"] and prev and "monitor" in prev:
        before,n=prev["monitor"]
        cpu=round(100*(ticks-before)/row["dt"],2)
        calls=current["monitor"][1]-n
    rss=next((int(s.split()[1])/1024 for s in text(Path("/proc/self/status")).splitlines() if s.startswith("VmRSS:")),None)
    # Keep only a local boot marker, never expose it in the shared report.
    import hashlib
    token=text(proc/"sys/kernel/random/boot_id")
    boot=hashlib.sha256(token.encode()).hexdigest()[:16] if token else None
    limits={}
    for name in row.get("services",{}):
        path=sys/"fs/cgroup/system.slice"/(name+".service")
        limits[name]=[text(path/file) or None for file in ("pids.current","pids.max","memory.max","cpu.max")]
    a=row.get("activity") or {}
    row["stability"]=dict(flags=flags,boot=boot,self=[cpu,rss,calls],limits=limits)
    current["written"] = written("self")
    if row["dt"] and prev and "written" in prev:
        row["stability"]["writes"] = [
            delta(prev["written"], current["written"]),
            getattr(_writer, "samples", None), getattr(_writer, "bursts", 0)]
    if row["dt"] and prev and "meters" in prev:
        old, missed = prev["meters"]
        row["stability"]["meters"] = [
            totals[k]-old[k] if missed[k]==errors[k] else None
            for k in WRITE_KEYS + API_KEYS]
    _writer.samples = _writer.bursts = 0
    latest=(now,flags,row.get("ffmpeg"),a.get("blocked"),row.get("ram_pct"),current["mediaCounts"].most_common(3))


def brief(proc):
    # Sample only kernel RAM, pressure and process states during elevated load.
    mem={s.split(":")[0]:int(s.split()[1]) for s in text(proc/"meminfo").splitlines()
         if s.startswith(("MemTotal:","MemAvailable:"))}
    def psi(name):
        return next((float(s.split()[1].split("=")[1]) for s in text(proc/"pressure"/name).splitlines()
                     if s.startswith("full avg10=")),None)
    counts=Counter()
    blocked=0
    for p in proc.iterdir():
        if not p.name.isdecimal():
            continue
        left,_,tail=text(p/"stat").rpartition(") ")
        if tail.startswith("D "):
            blocked+=1
        name=tool(left.partition("(")[2])
        if name in MEDIA:
            counts[name]+=1
    ram=round(100*(1-mem["MemAvailable"]/mem["MemTotal"]),2) if mem.get("MemTotal") and "MemAvailable" in mem else None
    return [time.time(),ram,psi("memory"),psi("io"),blocked,counts["ffmpeg"],counts["mediainfo"],counts["ffprobe"]]


class Summary:
    def __init__(self):
        self.last=None
        self.window=deque(maxlen=40)
        self.incidents=deque(maxlen=10)
        self.alerts=deque(maxlen=60)
        self.maxima={}
        self.owners={}
        self.usage={}
        self.surges = deque(maxlen=30)
        self.active = None
        self.rates = [[0,0] for _ in range(3+len(WRITE_KEYS)+len(API_KEYS))]
        self.monitor=[None,None,0,0]
        self.writes=[[0,0] for _ in range(3)]
        self.count=0
        self.prior=None

    def track_surge(self, row, flags, activity, groups):
        ts = row["ts"]
        triggered = "growth" in flags or "media" in flags
        if triggered and self.active is None:
            self.active = dict(start=ts, last=ts, recovered=None, workers={}, drives=Counter(),
                               busy=Counter(), blocked=0, pressure=0)
            self.surges.append(self.active)
        event = self.active
        if event is None:
            return
        blocked = activity.get("blocked")
        pressure = row.get("io_pressure")
        wait = row.get("iowait")
        if (not triggered and blocked is not None and blocked < 16
                and pressure is not None and pressure < 20 and wait is not None
                and wait < 20 and row.get("ffmpeg") is not None
                and "diagnosis" in activity):
            event["recovered"] = ts
            self.active = None
            return
        event["last"] = ts
        event["blocked"] = max(event["blocked"], blocked or 0)
        event["pressure"] = max(event["pressure"], pressure or 0)
        for owner, name, count, *_ in groups:
            if name in MEDIA:
                key = (owner, name)
                event["workers"][key] = max(count, event["workers"].get(key, 0))
        for drive, owner, read, write in activity.get("changes", []):
            event["drives"][drive, owner] += read + write
        for drive, info in row.get("disks", {}).items():
            if (info.get("busy_pct") or 0) >= 90:
                event["busy"][drive] += 1

    def surge_rows(self):
        for event in reversed(self.surges):
            workers = sorted(event["workers"].items(), key=lambda pair: -pair[1])[:5]
            yield [event["start"], event["last"], event["recovered"],
                   [[*k, n] for k,n in workers],
                   [[*k, n] for k,n in event["drives"].most_common(4)],
                   event["busy"].most_common(4), event["blocked"], event["pressure"]]

    def add(self,r):
        ts=r["ts"]
        st=r.get("stability") or {}
        boot=st.get("boot")
        if self.last:
            end,old=self.last
            reboot=bool(boot and old and boot!=old)
            if reboot or ts-end>150:
                self.active = None
                self.incidents.append([end,ts,reboot,list(self.window)])
                self.window.clear()
                self.prior=None
        self.last=(ts,boot)
        flags,self.prior=reasons(r,self.prior if r.get("dt") else None)
        a=r.get("activity") or {}
        groups=a.get("diagnosis",{}).get("groups",[])
        self.track_surge(r, flags, a, groups)
        media=[]
        for k,name,n,b,*_ in groups:
            if name not in MEDIA:
                continue
            if n>=3 or b:
                media.append([k,name,n,b])
            item=self.maxima.setdefault((k,name),[0,None,0,None])
            if n>item[0]:
                item[:2]=[n,ts]
            if b>item[2]:
                item[2:]=[b,ts]
        top=[]
        for k,n,b,rss,cpu in a.get("diagnosis",{}).get("owners",[]):
            rec=self.owners.setdefault(k,[0,0,0,None])
            for i,v in enumerate((n,b,rss,cpu)):
                if v is not None:
                    rec[i]=max(rec[i] or 0,v)
            top.append([k,n,b,rss,cpu])
        top=sorted(top,key=lambda v:(v[2],v[4] or 0,v[3]),reverse=True)[:3]
        for k,c in r.get("services",{}).items():
            rec=self.usage.setdefault(k,[None,None,None])
            for i,key in enumerate(("cpu","ram")):
                if c.get(key) is not None:
                    rec[i]=max(rec[i] or 0,c[key])
            if k in st.get("limits",{}):
                rec[2]=st["limits"][k]
        for i,v in enumerate(st.get("self",[])[:2]):
            if v is not None:
                self.monitor[i]=max(self.monitor[i] or 0,v)
        if st.get("self") and st["self"][2] is not None:
            self.monitor[2]+=st["self"][2]
            self.monitor[3]+=1
        for pair, amount in zip(self.writes, st.get("writes", [])):
            if amount is not None:
                pair[0] += amount
                pair[1] += 1
        duration = r.get("dt") or 0
        if 0 < duration <= 180 and st.get("meters"):
            values = st.get("writes", []) + st["meters"]
            for pair, amount in zip(self.rates, values):
                if amount is not None:
                    pair[0] += amount
                    pair[1] += duration
        line=[ts,flags,r.get("cpu"),r.get("ram_pct"),r.get("swap_gib"),r.get("memory_pressure"),
              r.get("iowait"),r.get("io_pressure"),a.get("blocked"),r.get("ffmpeg"),media,top]
        while self.window and ts-self.window[0][0]>1800:
            self.window.popleft()
        self.window.append(line)
        if flags:
            self.count+=1
            self.alerts.append(line)

    def result(self):
        return dict(surges=list(self.surge_rows()),incidents=list(reversed(self.incidents)),alerts=list(reversed(self.alerts)),count=self.count,
                    maxima=sorted(([*k,*v] for k,v in self.maxima.items()),key=lambda x:-x[2])[:60],
                    owners=[[k,*v] for k,v in self.owners.items()],services=[[k,*v] for k,v in self.usage.items()],monitor=self.monitor,writes=self.writes,version=VERSION,rates=self.rates)
