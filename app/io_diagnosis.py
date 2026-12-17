"""Minute observations. No payloads, file names, or command lines are recorded."""
import os
import re
from collections import Counter, deque
from itertools import islice

MEDIA = ("ffmpeg","ffprobe","mediainfo")
SERVICES = ("zimaos-movies.service","zimaos-photos.service","icewhale-files.service")
MIB = 1024**2


def tool(comm):
    name = comm.lower()
    if name.startswith("plex media scan"):
        return "Plex Media Scanner"
    if name.startswith("plex transcoder"):
        return "Plex Transcoder"
    for word in MEDIA:
        if word in name:
            return word
    return None


def mounts(pid):
    try:
        with (pid/"mountinfo").open("rb") as f:
            return {line.split(None,1)[0] for line in islice(f,4096)
                    if b" - fuse.mergerfs " in line or b" - fuse mergerfs " in line}
    except OSError:
        return set()


def opened(pid,ids,budget):
    if not ids:
        return False
    try:
        with os.scandir(pid/"fdinfo") as entries:
            for entry in islice(entries,min(192,budget[0])):
                budget[0]-=1
                try:
                    with open(entry.path,"rb") as f:
                        match = re.search(rb"^mnt_id:\s*(\d+)",f.read(512),re.M)
                    if match and match[1] in ids:
                        return True
                except OSError:
                    continue
    except OSError:
        pass
    return False


class Capture:
    def __init__(self,current,prev):
        self.prev=prev.get("logical",{})
        self.logical=current["logical"]={}
        self.groups={}
        self.candidates=[]

    def observe(self,pid,key,comm,owner,state,raw,delta):
        kind=tool(comm)
        if kind or owner in SERVICES:
            entry=self.groups.setdefault((owner,kind or "service"),[0,0,0,0,0])
            entry[0]+=1
            entry[1]+=int(state=="D")
            if delta is not None:
                entry[2]+=delta[0]
                entry[3]+=delta[1]
                entry[4]+=1
        if not raw or comm.lower().startswith("mergerfs") or owner=="mergerfs.service":
            return
        vals=dict(re.findall(r"^(rchar|wchar):\s*(\d+)",raw,re.M))
        if len(vals)!=2:
            return
        now=self.logical[key]=(int(vals["rchar"]),int(vals["wchar"]))
        old=self.prev.get(key,now)
        volume=sum(max(0,a-b) for a,b in zip(now,old))
        if volume>=MIB or kind or state=="D" or owner in SERVICES:
            self.candidates.append((volume,pid,comm,owner,key[1]))

    def finish(self,changes):
        result={"groups":[[k,t,*v] for (k,t),v in self.groups.items()],"clients":[]}
        if not any(k=="mergerfs.service" and (r or w) for _,k,r,w in changes):
            return result
        budget=[1536]
        candidates=sorted(self.candidates,key=lambda x:x[0],reverse=True)
        for _,pid,comm,owner,start in candidates[:32]:
            if budget[0]<=0:
                break
            if opened(pid,mounts(pid),budget):
                try:
                    fields=(pid/"stat").read_text(errors="replace").rpartition(") ")[2].split()
                    if len(fields)>19 and fields[19]==start:
                        result["clients"].append([owner,comm])
                except OSError:
                    pass
        result["limited"]=len(candidates)>32 or budget[0]<=0
        return result


class Episode:
    def __init__(self,kind,ts):
        self.kind=kind
        self.start=self.end=ts
        self.seconds=self.samples=self.scans=self.coverage=0
        self.psi=self.wait=0
        self.io=Counter()
        self.blocked=Counter()
        self.clients=Counter()
        self.peers=Counter()
        self.disks=Counter()
        self.candidates=Counter()
        self.limited=False

    def add(self,r,a,d,scanning):
        self.end=r["ts"]
        self.samples+=1
        self.seconds+=r["dt"]
        self.scans+=int(scanning)
        self.coverage+=int("diagnosis" in a)
        self.limited |= d.get("limited",False)
        self.psi=max(self.psi,r.get("io_pressure") or 0)
        self.wait=max(self.wait,r.get("iowait") or 0)
        for dev,k,x,y in a["changes"]:
            self.io[dev,k,"r"]+=x
            self.io[dev,k,"w"]+=y
        for dev,info in r.get("disks",{}).items():
            if (info.get("busy_pct") or 0)>=90:
                self.disks[dev]+=1
                largest=max(((x+y,k) for drive,k,x,y in a["changes"] if drive==dev),default=None)
                if largest:
                    self.candidates[dev,largest[1]]+=1
        self.blocked.update({(k,c) for c,_,k in a.get("waiting",[])})
        self.clients.update(set(map(tuple,d.get("clients",[]))))
        for addr,_,_,_,_,tx in (r.get("network") or {}).get("peers") or []:
            if tx:
                self.peers[addr]+=tx

    def result(self):
        def top(counter):
            return [[*key,v] for key,v in counter.most_common(5) if v]
        return dict(kind=self.kind,start=self.start,end=self.end,seconds=self.seconds,
                    samples=self.samples,scans=self.scans,coverage=self.coverage,limited=self.limited,
                    psi=self.psi,wait=self.wait,candidates=top(self.candidates),io=top(self.io),blocked=top(self.blocked),
                    clients=top(self.clients),peers=self.peers.most_common(3),busy=self.disks.most_common(3))


class Summary:
    def __init__(self):
        self.active={}
        self.done=deque(maxlen=200)
        self.tools={}
        self.services={}
        self.count=0

    def close(self,k):
        self.done.append(self.active.pop(k).result())
        self.count+=1

    def add(self,r):
        a=r.get("activity") or {}
        if not a.get("ready"):
            for k in list(self.active):
                self.close(k)
            return
        d=a.get("diagnosis",{})
        kinds=set()
        if a["event"]:
            kinds.add("io")
        if any(c.lower().startswith("plex media scan") for c,*_ in a.get("waiting",[])+a.get("top",[])):
            kinds.add("plex")
        for key,name,n,blocked,x,y,valid in d.get("groups",[]):
            s=self.tools.setdefault((key,name),[0,0,0,0,0,0])
            s[0]=max(s[0],n)
            s[1]=max(s[1],blocked)
            s[2]+=x
            s[3]+=y
            s[4]+=1
            s[5]+=valid
            if name=="Plex Media Scanner":
                kinds.add("plex")
            if name in MEDIA and key in SERVICES:
                kinds.add(key)
        for dev,k,x,y in a["changes"]:
            if k in SERVICES or k=="mergerfs.service":
                v=self.services.setdefault((k,dev),[0,0,0])
                v[0]+=x
                v[1]+=y
                v[2]+=int(a["event"])
                if x+y>=MIB:
                    kinds.add(k)
        for k in list(self.active):
            if k not in kinds or r["ts"]-self.active[k].end>100:
                self.close(k)
        for k in sorted(kinds):
            if k not in self.active:
                self.active[k]=Episode(k,r["ts"])
            self.active[k].add(r,a,d,"plex" in kinds)

    def result(self):
        running=set(self.active)
        rows=[dict(v.result(),ongoing=True) for v in self.active.values()]
        rows.extend(reversed(self.done))
        return dict(episodes=rows,count=self.count+len(running),
                    tools=[[k,t,*v] for (k,t),v in self.tools.items()],
                    services=[[k,dev,*v] for (k,dev),v in self.services.items()])
