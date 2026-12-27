"""Passive Linux network filesystem samples. Never resolve a mount target."""
import os
import re
from collections import Counter, defaultdict
from itertools import islice


def read(path):
    try:
        with path.open("r", errors="replace") as f:
            value = f.read(2097153)
            return value if len(value) <= 2097152 else ""
    except OSError:
        return ""


def inventory(pid):
    for line in read(pid/"mountinfo").splitlines():
        left, _, right = line.partition(" - ")
        fields, fs = left.split(), right.split()
        if len(fields)<5 or len(fs)<2 or fs[0] not in ("cifs","smb3","nfs","nfs4"):
            continue
        src = re.sub(r"\\(040|011|012|134)",lambda m:chr(int(m[1],8)),fs[1])
        proto = "SMB" if fs[0] in ("cifs","smb3") else "NFS"
        if proto=="SMB":
            parts=src.replace("\\","/").strip("/").split("/")
            if len(parts)<2:
                continue
            src="//"+parts[0].split("@")[-1]+"/"+parts[1]
        yield fields[0],fields[2],proto,src


def parse(raw):
    shares={}
    for m in re.finditer(r"(?m)^\d+\)\s+([^\n]+)\nSMBs: \d+([^\n]*)\nBytes read:\s*(\d+)\s+Bytes written:\s*(\d+)([^\n]*(?:\n(?!\d+\))[^\n]*)*)",raw):
        name=m[1].split("\t")[0].strip().replace("\\","/").casefold()
        failures=sum(map(int,re.findall(r"(?m)^(?:Reads|Writes): \d+ total (\d+) failed",m[5])))
        # Ambiguous duplicate connections cannot safely be attributed.
        shares[name]=(m[2],int(m[3]),int(m[4]),failures) if name not in shares else None
    stats={}
    reconnect=re.search(r"(\d+) session (\d+) share reconnects",raw)
    if reconnect:
        stats.update(session=int(reconnect[1]),tree=int(reconnect[2]))
    hz=re.search(r"jiffies \((\d+) per second\)",raw)
    if hz and int(hz[1]):
        stats["hz"]=int(hz[1])
        for cmd,key in (("8","read"),("9","write")):
            rows=re.findall(r"(?m)^[ \t]*"+cmd+r"[ \t]+(\d+)\s+(\d+)\s+\d+\s+(\d+)[ \t]*$",raw)
            if rows:
                stats[key]=sum(int(r[0]) for r in rows)
                stats[key+"Time"]=sum(int(r[1]) for r in rows)
                stats[key+"Max"]=max(int(r[2]) for r in rows)
                stats[key+"Slow"]=sum(map(int,re.findall(r"(?m)^\s*(\d+) slow responses from .*? for command "+cmd+r"\s*$",raw)))
    return shares,stats


def diff(new,old):
    return new-old if old is not None and new>=old else None


def collect(proc,sys,current,prev,row):
    mounts=defaultdict(set)
    for _,dev,proto,src in inventory(proc/"1"):
        mounts[proto,src].add(dev)
    raw=read(proc/"fs/cifs/Stats") if any(p=="SMB" for p,_ in mounts) else ""
    shares,stats=parse(raw)
    threshold=read(sys/"module/cifs/parameters/slow_rsp_threshold").strip() if raw else ""
    old,prior=prev.get("driveBase",({},{})) if row["dt"] else ({},{})
    current["driveBase"]=(shares,stats)
    delta={}
    for key in ("session","tree"):
        if key in stats:
            delta[key]=diff(stats[key],prior.get(key))
    for key in ("read","write"):
        if key not in stats:
            continue
        delta[key+"Max"]=round(stats[key+"Max"]*1000/stats["hz"],2)
        if stats["hz"]==prior.get("hz"):
            pairs={k:diff(stats[k],prior.get(k)) for k in (key,key+"Time",key+"Slow")}
            if None not in pairs.values():
                pairs[key+"Time"]=pairs[key+"Time"]*1000/stats["hz"]
                delta.update(pairs)
    if threshold=="0":
        for key in ("readSlow","writeSlow"):
            delta.pop(key,None)
    if threshold.isdecimal():
        delta["threshold"]=int(threshold)
    drives=[]
    for (proto,src),devs in mounts.items():
        key=src.casefold()
        now,before=shares.get(key),old.get(key)
        volume=None
        if proto=="SMB" and now and before and now[0]==before[0]:
            values=[diff(x,y) for x,y in zip(now[1:],before[1:])]
            if None not in values:
                volume=values
        drives.append(dict(proto=proto,src=src,volume=volume,access=[],opened=[]))
    if drives:
        associate(drives,mounts,current)
    return dict(drives=drives,stats=delta)


def associate(drives,mounts,current):
    index={(dev,p):i for i,d in enumerate(drives) for p in [d["proto"]] for dev in mounts[p,d["src"]]}
    bindings={}
    for owner,pid in islice(current.get("network_pids",{}).items(),128):
        mapping={mid:index[dev,p] for mid,dev,p,_ in inventory(pid) if (dev,p) in index}
        if mapping:
            bindings[owner]=mapping
            for i in set(mapping.values()):
                drives[i]["access"].append(owner)
    budget=2048
    candidates=sorted(current.pop("driveCandidates",[]),key=lambda x:(x[5],x[0]),reverse=True)
    for _,pid,_,owner,start,_ in islice((c for c in candidates if c[3] in bindings),64):
        if not budget:
            break
        ids={mid:index[dev,p] for mid,dev,p,_ in inventory(pid) if (dev,p) in index}
        found=set()
        try:
            with os.scandir(pid/"fdinfo") as entries:
                for entry in islice(entries,min(192,budget)):
                    budget-=1
                    try:
                        with open(entry.path,"rb") as f:
                            m=re.search(rb"^mnt_id:\s*(\d+)",f.read(512),re.M)
                        if m and m[1].decode() in ids:
                            found.add(ids[m[1].decode()])
                    except OSError:
                        continue
            fields=read(pid/"stat").rpartition(") ")[2].split()
            if len(fields)>19 and fields[19]==start:
                for i in found:
                    if owner not in drives[i]["opened"]:
                        drives[i]["opened"].append(owner)
        except OSError:
            continue


class Summary:
    def __init__(self):
        self.drives={}
        self.stats={}
        self.samples=0

    def add(self,r):
        net=r.get("netDrives")
        if not net:
            return
        self.samples+=1
        for key in ("readMax","writeMax","threshold"):
            self.stats.pop(key,None)
        for key,value in net["stats"].items():
            if value is not None:
                self.stats[key]=value if key.endswith("Max") or key=="threshold" else self.stats.get(key,0)+value
        a=r.get("activity") or {}
        plex={w[0] for w in a.get("diagnosis",{}).get("workers",[]) if w[1].startswith("Plex ")}
        for d in net["drives"]:
            rec=self.drives.setdefault((d["proto"],d["src"]),dict(proto=d["proto"],src=d["src"],read=0,write=0,errors=0,n=0,access={},opened=Counter(),peaks=0,plex=0))
            for k in d["access"]:
                rec["access"][k]=a.get("names",{}).get(k) or rec["access"].get(k,k)
            rec["opened"].update(d["opened"])
            if d["volume"] is not None:
                rec["n"]+=1
                for field,v in zip(("read","write","errors"),d["volume"]):
                    rec[field]+=v
                if any(d["volume"][:2]) and a.get("event"):
                    rec["peaks"]+=1
                    rec["plex"]+=int(bool(plex.intersection(d["access"])))

    def result(self):
        return dict(drives=list(self.drives.values()),stats=self.stats,samples=self.samples)
