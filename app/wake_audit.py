"""Track issued operations and passive first-I/O observations separately."""
from collections import Counter, deque
import logging
import sqlite3
import time
from pathlib import Path

import json
import threading
if __package__:
    from . import io_activity as io, stability
else:
    import io_activity as io, stability

DB = Path("/app/cache/wake-audit.sqlite3")
LOG = logging.getLogger(__name__)


@stability.account("audit")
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
            return {"count":0,"wakes":0,"events":[],"summary":summary([],cutoff)}
        db = sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True, timeout=2)
        try:
            count,wakes = db.execute("SELECT COUNT(*),COUNT(CASE WHEN operation='dd' THEN 1 END) FROM attempts WHERE ts>=?",(cutoff,)).fetchone()
            rows = db.execute("SELECT ts,device,reason,operation FROM attempts WHERE ts>=? ORDER BY ts DESC LIMIT 100",(cutoff,)).fetchall()
            details=deque(maxlen=100)
            events=()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='first_io'").fetchone():
                cursor=db.execute("SELECT payload FROM first_io WHERE ts>=? ORDER BY ts,rowid",(cutoff,))
                events=(json.loads(row[0]) for row in cursor)
            totals=summary(events,cutoff,details)
            return {"count":count,"wakes":wakes,"events":rows,"first":list(reversed(details)),"summary":totals}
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
        if not item:
            return
        if status=="ACTIVE":
            item.update(reported=status,status=None)
        elif item["reported"] in (None,"ACTIVE"):
            item.update(status=status,reported=status,transition=item["reported"]=="ACTIVE")
        elif status=="STANDBY" and item["status"]=="STANDBY_ESTIMATED":
            item.update(status=status,reported=status)


def cadence(times):
    # Three consecutive similar gaps between distinct bursts, not polling ticks.
    gaps=[round(b-a) for a,b in zip(times,times[1:])]
    hits=Counter()
    for a,b,c in zip(gaps,gaps[1:],gaps[2:]):
        mid=sorted((a,b,c))[1]
        if mid>=15 and max(abs(mid-a),abs(mid-c))<=max(2,mid*.05):
            hits[mid]+=1
    return hits.most_common(1)[0][0] if hits else None


# Conservative reporting rule, not a physical spin-down timer.
SHORT_GAP = 60


def summary(first,cutoff,details=None):
    """Stream chronological rows, retaining only bounded detail and cadence samples."""
    with _lock:
        recent={d:[t for t in s["bursts"] if t>=cutoff] for d,s in _states.items()}
        hints={d:dict(s.get("burst_hints",{})) for d,s in _states.items()}
    totals,counts,times,last_report={},{},{},{}
    for e in first:
        d=e["device"]
        if d not in totals:
            totals[d]=dict(device=d,events=0,transitions=0,estimated=0,quiet=0,
                           legacy=0,reported=0,conflict=0,repeated=0)
            counts[d]=Counter()
            times[d]=deque(maxlen=128)
        row=totals[d]
        row["events"]+=1
        times[d].append(e["ts"])
        if "v" not in e:
            category="legacy"
        elif e["status"]=="idle":
            category="quiet"
        elif e["status"]=="STANDBY_ESTIMATED":
            category="estimated"
        else:
            previous=last_report.get(d)
            last_report[d]=e["ts"]
            if previous is not None and 0<=e["ts"]-previous<SHORT_GAP:
                category="repeated"
            elif e.get("idle",0)<SHORT_GAP:
                category="conflict"
            else:
                category="transitions" if e.get("transition") else "reported"
        row[category]+=1
        if details is not None:
            details.append(dict(e,category=category))
        labels=set()
        for group,comm,kind,name,app in e.get("sources",[]):
            if kind=="client":
                continue
            label=name or app or (group if group!="—" else comm)
            if label:
                labels.add(label)
        counts[d].update(sorted(labels))
    result=[]
    for d in sorted(set(recent)|set(totals)):
        live=recent.get(d,[])
        live_period=cadence(live)
        period=live_period or cadence(list(times.get(d,())))
        related=Counter()
        matched=0
        if live_period:
            for a,b in zip(live,live[1:]):
                if abs(b-a-period)<=max(2,period*.05):
                    matched+=1
                    related.update(hints[d].get(b,()))
        if d not in totals and not period:
            continue
        row=totals.get(d,dict(device=d,events=0,transitions=0,estimated=0,quiet=0,
                              legacy=0,reported=0,conflict=0,repeated=0))
        result.append(dict(row,period=period,matched=matched,related=related.most_common(3),top=counts.get(d,Counter()).most_common(3)))
    return result


def observe(device, stats, now, hint_provider=None):
    with _lock:
        previous = _states.get(device)
        if not stats or not stats.get("seq"):
            _states.pop(device,None)
            return
        values = tuple(stats[k] for k in ("reads","writes","sectors_read","sectors_written"))
        item = dict(seq=stats["seq"],values=values,stamp=now,last=now,status=None,reported=None,bursts=deque(maxlen=128),burst_hints={},transition=False)
        _states[device] = item
        if not previous or previous["seq"]!=item["seq"] or not 0<now-previous["stamp"]<=5:
            return
        change = [a-b for a,b in zip(values,previous["values"])]
        if min(change)<0:
            return
        item.update(reported=previous["reported"],bursts=previous["bursts"],burst_hints=previous["burst_hints"],transition=previous["transition"])
        if not any(change):
            item.update(last=previous["last"],status=previous["status"])
            return
        idle=now-previous["last"]
        if idle>=15:
            if len(item["bursts"])==item["bursts"].maxlen:
                item["burst_hints"].pop(item["bursts"][0],None)
            item["bursts"].append(stats["timestamp"])
            if hint_provider:
                item["burst_hints"][stats["timestamp"]]=hint_provider()
        if not previous["status"] and idle<QUIET:
            return
        return dict(v=17,transition=previous["status"]=="STANDBY" and previous["transition"],ts=stats["timestamp"],device=device,idle=int(idle),
                    status=previous["status"] or "idle",read=change[2]*512,write=change[3]*512)


def merger_clients(proc,traffic,seen):
    # Only procfs descriptors. Never open a mount point or resolve a file.
    budget=[768]
    ranked=sorted(((row["logical"],str(pid)) for pid,row in traffic.items()
                   if row.get("logical") and str(pid) not in seen),reverse=True)
    for _,pid in ranked[:16]:
        if budget[0]<=0:
            break
        folder=proc/pid
        if not io.io_diagnosis.opened(folder,io.io_diagnosis.mounts(folder),budget):
            continue
        group=io.label(io.owner(io.read(folder/"cgroup")))
        comm=(io.read(folder/"comm") or "").strip()[:64]
        if comm and not comm.startswith("mergerfs") and group!="mergerfs.service":
            yield [group,comm,"client"]


def discover(event,proc,sys,physical,display,traffic=None):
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
    candidates=candidates[:5]
    if traffic and any(k=="mergerfs.service" or c.startswith("mergerfs") for k,c,_ in candidates):
        candidates.extend(list(merger_clients(proc,traffic,seen))[:3])
    event["sources"]=[[k,c,kind,names.get(k),apps.get(k)] for k,c,kind in candidates]
    return event


@stability.account("audit")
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


def burst_sources(device,stamp,physical,display):
    # Use only already observed open files and logical/physical I/O.
    names=set()
    for cache in (physical,display):
        for row in list(cache.get(device,{}).values()):
            if abs(row["last_seen_epoch"]-stamp)<=2 and row.get("process"):
                names.add(row["process"][:64])
                if len(names)>=5:
                    break
    return tuple(sorted(names))


def monitor(devices,stats,proc,sys,physical,display,traffic=None):
    try:
        now=time.monotonic()
        with _lock:
            for d in set(_states)-devices:
                _states.pop(d,None)
        for d in devices:
            sample=stats.get(d)
            if sample and not 0<=time.time()-sample["timestamp"]<=4:
                sample=None
            event=observe(d,sample,now,lambda:burst_sources(d,sample["timestamp"],physical,display))
            if not event:
                continue
            if io.read(sys/"block"/d/"queue/rotational")=="0" and not event["status"].startswith("STANDBY"):
                continue
            persist(discover(event,proc,sys,physical,display,traffic))
    except Exception:
        LOG.exception("First I/O observation failed")
