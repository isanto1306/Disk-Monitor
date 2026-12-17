"""Track issued operations and passive first-I/O observations separately."""
import logging
import sqlite3
import time
from pathlib import Path

import json
import threading
if __package__:
    from . import io_activity as io
else:
    import io_activity as io

DB = Path("/app/cache/wake-audit.sqlite3")
LOG = logging.getLogger(__name__)


def record(device, reason, operation):
    ts = time.time()
    LOG.info("Disk Monitor %s %s %s", device, reason, operation)
    try:
        db = sqlite3.connect(DB, timeout=2)
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS attempts(ts REAL, device TEXT, reason TEXT, operation TEXT)")
                db.execute("INSERT INTO attempts VALUES(?,?,?,?)",(ts,device,reason,operation))
                db.execute("DELETE FROM attempts WHERE ts < ?", (ts-90*86400,))
        finally:
            db.close()
    except (OSError, sqlite3.Error):
        LOG.exception("Wake audit write failed")


def history(cutoff):
    try:
        if not DB.exists():
            return {"count":0,"wakes":0,"events":[]}
        db = sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True, timeout=2)
        try:
            count,wakes = db.execute("SELECT COUNT(*),COUNT(CASE WHEN operation='dd' THEN 1 END) FROM attempts WHERE ts>=?",(cutoff,)).fetchone()
            rows = db.execute("SELECT ts,device,reason,operation FROM attempts WHERE ts>=? ORDER BY ts DESC LIMIT 100",(cutoff,)).fetchall()
            first=[]
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='first_io'").fetchone():
                first=[json.loads(r[0]) for r in db.execute("SELECT payload FROM first_io WHERE ts>=? ORDER BY ts DESC LIMIT 100",(cutoff,))]
            return {"count":count,"wakes":wakes,"events":rows,"first":first}
        finally:
            db.close()
    except (OSError,sqlite3.Error,ValueError):
        return {"error":True,"events":[]}


# First observed block transfer, not a sensor for actual spindle rotation.
_states = {}
_lock = threading.Lock()
QUIET = 300


def standby(device, status):
    if status not in ("STANDBY","STANDBY_ESTIMATED","ACTIVE"):
        return
    with _lock:
        item = _states.get(device)
        if item and status=="ACTIVE" and item["status"]=="STANDBY_ESTIMATED":
            item["status"]=None
        elif item and status!="ACTIVE" and item["status"]!="STANDBY":
            item["status"] = status


def observe(device, stats, now):
    with _lock:
        previous = _states.get(device)
        if not stats or not stats.get("seq"):
            _states.pop(device,None)
            return
        values = tuple(stats[k] for k in ("reads","writes","sectors_read","sectors_written"))
        item = dict(seq=stats["seq"],values=values,stamp=now,last=now,status=None)
        _states[device] = item
        if not previous or previous["seq"]!=item["seq"] or not 0<now-previous["stamp"]<=5:
            return
        change = [a-b for a,b in zip(values,previous["values"])]
        if min(change)<0:
            return
        if not any(change):
            item.update(last=previous["last"],status=previous["status"])
            return
        idle=now-previous["last"]
        if not previous["status"] and idle<QUIET:
            return
        return dict(ts=stats["timestamp"],device=device,idle=int(idle),
                    status=previous["status"] or "idle",read=change[2]*512,write=change[3]*512)


def discover(event,proc,sys,physical,display):
    device=event["device"]
    names,apps=io.last_labels
    groups={}
    # Compare existing pre-event samples with cgroup counters at the first
    # transfer. Only include the matching disk and unchanged cgroup inodes.
    for stamp,devices,baseline in io.baselines:
        age=event["ts"]-stamp
        if not 2<=age<=min(150,event["idle"]+1):
            continue
        numbers=[n for n,d in devices.items() if d==device]
        for (path,inode),old in baseline.items() if numbers else ():
            folder=sys/"fs/cgroup"/path
            try:
                if folder.stat().st_ino!=inode:
                    continue
            except OSError:
                continue
            curr=io.parse_stats(io.read(folder/"io.stat") or "")
            for number in numbers:
                if number not in curr:
                    continue
                delta=io.delta(curr[number],old.get(number,(0,0)))
                if delta and any(delta):
                    groups[io.label(path)]=sum(delta)
        break
    candidates=[]
    seen=set()
    for bucket in (physical,display):
        for row in list(bucket.get(device,{}).values()):
            if abs(row["last_seen_epoch"]-event["ts"])>2:
                continue
            pid=str(row["pid"])
            if pid in seen:
                continue
            seen.add(pid)
            group=io.label(io.owner(io.read(proc/pid/"cgroup")))
            comm=row["process"][:64]
            if group!="—" or comm!="unknown":
                candidates.append([group,comm,"both" if group in groups else "fd"])
    candidates.sort(key=lambda x:x[2]!="both")
    matched={x[0] for x in candidates if x[2]=="both"}
    candidates=[x for x in candidates if x[2]=="both"]+[
        [k,"","group"] for k in sorted(groups,key=groups.get,reverse=True) if k not in matched
    ]+[x for x in candidates if x[2]=="fd"]
    event["sources"]=[[k,c,kind,names.get(k),apps.get(k)] for k,c,kind in candidates[:5]]
    return event


def persist(event):
    db=sqlite3.connect(DB,timeout=1)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS first_io(ts REAL, payload TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS first_io_ts ON first_io(ts)")
            db.execute("CREATE TABLE IF NOT EXISTS attempts(ts REAL, device TEXT, reason TEXT, operation TEXT)")
            row=db.execute("SELECT reason,operation FROM attempts WHERE device=? AND ts BETWEEN ? AND ? AND operation IN ('dd','test','smart') ORDER BY (operation='dd') DESC,ts DESC LIMIT 1",
                           (event["device"],event["ts"]-min(30,event["idle"]),event["ts"])).fetchone()
            event["local"]=row
            db.execute("INSERT INTO first_io VALUES (?,?)",(event["ts"],json.dumps(event)))
            db.execute("DELETE FROM first_io WHERE ts<?",(event["ts"]-90*86400,))
    finally:
        db.close()


def monitor(devices,stats,proc,sys,physical,display):
    try:
        now=time.monotonic()
        with _lock:
            for d in set(_states)-devices:
                _states.pop(d,None)
        for d in devices:
            sample=stats.get(d)
            if sample and not 0<=time.time()-sample["timestamp"]<=4:
                sample=None
            event=observe(d,sample,now)
            if not event:
                continue
            if io.read(sys/"block"/d/"queue/rotational")=="0" and not event["status"].startswith("STANDBY"):
                continue
            persist(discover(event,proc,sys,physical,display))
    except Exception:
        LOG.exception("First I/O observation failed")
