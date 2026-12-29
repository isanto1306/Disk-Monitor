"""Minute observations. No payloads, file names, or command lines are recorded."""
from datetime import datetime
from zoneinfo import ZoneInfo
if __package__:
    from .report_summary import copy_hint
else:
    from report_summary import copy_hint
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


def plex_mode(pid):
    # Only retain a fixed category. Do not log paths, tokens or arguments.
    try:
        with (pid/"cmdline").open("rb") as f:
            args=f.read(16384).split(b"\0")
    except OSError:
        return "unknown"
    formats={value for flag,value in zip(args,args[1:]) if flag==b"-f"}
    analysis=bool(formats & {b"null",b"chromaprint"})
    stream=bool(formats & {b"hls",b"dash",b"ssegment",b"segment"}) and any(
        flag in args for flag in (b"-segment_list",b"-hls_time",b"-segment_time",b"-dash_segment_type"))
    if analysis==stream:
        return "unknown"
    return "analysis" if analysis else "stream"


STALL_SECONDS=1800
STALL_CPU=80


def progress_signature(pid,key,raw):
    """Compare procfs metadata only. Never resolve a target or store file names."""
    if not raw:
        return None
    counters=dict(re.findall(r"^(rchar|read_bytes|write_bytes):\s*(\d+)$",raw,re.M))
    if len(counters)!=3:
        return None
    try:
        # Pipes used for progress output can increase wchar indefinitely.
        # Require a nonzero file position so pipe-only jobs remain unclassified.
        positions=[]
        with os.scandir(pid/"fdinfo") as entries:
            for entry in entries:
                if not entry.name.isdecimal() or int(entry.name)<3:
                    continue
                if len(positions)>=64:
                    return None
                with open(entry.path,"rb") as f:
                    attrs=dict(re.findall(rb"^(pos|mnt_id|ino):\s*(\d+)$",f.read(512),re.M))
                if len(attrs)!=3:
                    return None
                positions.append((entry.name,attrs[b"mnt_id"],attrs[b"ino"],int(attrs[b"pos"])))
        fields=(pid/"stat").read_text(errors="replace").rpartition(") ")[2].split()
        if len(fields)<20 or fields[19]!=key[1] or not any(x[3] for x in positions):
            return None
        return sorted(counters.items()),sorted(positions)
    except (OSError,ValueError):
        return None


class Capture:
    def __init__(self,current,prev):
        self.prev=prev.get("logical",{})
        self.logical=current["logical"]={}
        self.groups={}
        self.candidates=[]
        self.prior=prev.get("worker_ticks",{})
        self.ticks=current["worker_ticks"]={}
        self.workers=[]
        self.owners={}
        self.old_cpu=prev.get("owner_cpu",{})
        self.owner_cpu=current["owner_cpu"]={}
        self.hz=os.sysconf("SC_CLK_TCK")
        self.page=os.sysconf("SC_PAGE_SIZE")/MIB
        self.prior_progress=prev.get("ff_progress",{})
        self.progress=current["ff_progress"]={}
        self.watch={}
        self.stalls=[]
        self.dt=0
        self.uptime=None
        self.missing=0
        self.truncated=False

    def configure(self,proc,dt):
        self.dt=dt
        try:
            self.uptime=float((proc/"uptime").read_text().split()[0])
        except (OSError,ValueError,IndexError):
            pass

    def worker(self,pid,key,comm,owner,fields):
        # Reuse the existing proc stat scan, including workers beyond the detail cap.
        if len(fields)>21 and owner!="—":
            try:
                ticks=int(fields[11])+int(fields[12])
                rss=max(0,int(fields[21]))*self.page
                old=self.old_cpu.get(key)
                self.owner_cpu[key]=ticks
                v=self.owners.setdefault(owner,[0,0,0,None])
                v[0]+=1
                v[1]+=int(fields[0]=="D")
                v[2]+=rss
                if self.dt and old is not None and ticks>=old:
                    v[3]=(v[3] or 0)+100*(ticks-old)/self.hz/self.dt
            except (ValueError,OverflowError):
                pass
        kind=tool(comm)
        if kind not in ("ffmpeg","Plex Transcoder","Plex Media Scanner"):
            return
        if len(self.workers)>=64:
            self.truncated=True
            return
        try:
            hz=os.sysconf("SC_CLK_TCK")
            ticks=int(fields[11])+int(fields[12])
            rss=max(0,int(fields[21]))*os.sysconf("SC_PAGE_SIZE")/MIB
            age=None if self.uptime is None else max(0,int(self.uptime-int(fields[19])/hz))
            old=self.prior.get(key)
            cpu=round(100*(ticks-old)/hz/self.dt,2) if old is not None and ticks>=old and self.dt>0 else None
            self.ticks[key]=ticks
            if kind in ("ffmpeg","Plex Transcoder") and age is not None:
                self.watch[key]=(cpu,age,kind)
            mode=plex_mode(pid) if kind=="Plex Transcoder" else "scanner" if kind=="Plex Media Scanner" else "unknown"
            self.workers.append([owner,kind,pid.name,cpu,round(rss,2),age,mode])
        except (ValueError,IndexError,OSError,OverflowError):
            self.truncated=True

    def observe(self,pid,key,comm,owner,state,raw,delta):
        kind=tool(comm)
        if key in self.watch:
            cpu,age,worker=self.watch[key]
            signature=progress_signature(pid,key,raw)
            if signature is not None:
                old=self.prior_progress.get(key)
                duration=0
                if (old and old[0]==signature and cpu is not None and cpu>=STALL_CPU
                        and 0<self.dt<=90 and delta==(0,0)):
                    duration=old[1]+self.dt
                self.progress[key]=(signature,duration)
                if duration>=STALL_SECONDS and age>=STALL_SECONDS:
                    self.stalls.append([owner,worker,key[0],cpu,int(duration),key[1]])
        if raw is None:
            self.missing+=1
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
            self.candidates.append((volume,pid,comm,owner,key[1],bool(kind or state=="D" or owner in SERVICES)))

    def finish(self,changes):
        result={"groups":[[k,t,*v] for (k,t),v in self.groups.items()],"clients":[],"workers":self.workers,"stalls":self.stalls,"missing":self.missing,"limited":self.truncated}
        result["owners"]=[[k,n,b,round(rss,1),round(cpu,2) if cpu is not None else None]
                          for k,(n,b,rss,cpu) in self.owners.items()]
        if not any(k=="mergerfs.service" and (r or w) for _,k,r,w in changes):
            return result
        budget=[3072]
        candidates=sorted(self.candidates,key=lambda x:(x[5],x[0]),reverse=True)
        for _,pid,comm,owner,start,_ in candidates[:64]:
            if budget[0]<=0:
                break
            if opened(pid,mounts(pid),budget):
                try:
                    fields=(pid/"stat").read_text(errors="replace").rpartition(") ")[2].split()
                    if len(fields)>19 and fields[19]==start:
                        result["clients"].append([owner,comm])
                except OSError:
                    pass
        result["limited"] |= len(candidates)>64 or budget[0]<=0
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
        self.modes=Counter()
        self.worker_peaks={}
        self.missing=0
        self.remote=Counter()
        self.context=Counter()
        self.process_io=Counter()

    def add(self,r,a,d,scanning):
        self.end=r["ts"]
        self.samples+=1
        if self.kind=="io":
            for share in r.get("netDrives",{}).get("drives",[]):
                if share["volume"] and any(share["volume"][:2]):
                    self.remote[share["src"]]+=1
        self.seconds+=r["dt"]
        self.scans+=int(scanning)
        self.coverage+=int("diagnosis" in a)
        self.limited |= d.get("limited",False)
        self.missing+=int(bool(d.get("missing")))
        seen=set()
        for k,kind,pid,cpu,rss,age,mode in d.get("workers",[]):
            key=(k,kind,mode)
            seen.add(key)
            peak=self.worker_peaks.setdefault(key,[None,0])
            if cpu is not None:
                peak[0]=max(peak[0] or 0,cpu)
            peak[1]=max(peak[1],rss)
        self.modes.update(sorted(seen))
        for c,_,k,x,y in a.get("top",[]):
            self.process_io[k,c]+=x+y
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
        return dict(remote=self.remote.most_common(),context=dict(self.context),kind=self.kind,start=self.start,end=self.end,seconds=self.seconds,
                    samples=self.samples,scans=self.scans,coverage=self.coverage,limited=self.limited,
                    modes=[[*key,n,*self.worker_peaks[key]] for key,n in self.modes.most_common(10)],missing=self.missing,process_io=top(self.process_io),
                    psi=self.psi,wait=self.wait,candidates=top(self.candidates),io=top(self.io),blocked=top(self.blocked),
                    clients=top(self.clients),peers=self.peers.most_common(3),busy=self.disks.most_common(3))


class Summary:
    def __init__(self,zone="UTC"):
        self.zone=ZoneInfo(zone)
        self.days={}
        self.peaks=[]
        self.active={}
        self.done=deque(maxlen=200)
        self.tools={}
        self.photos={}
        self.stall_history={}
        self.services={}
        self.count=0

    def close(self,k):
        # Routine service activity must never evict a pressure episode.
        (self.peaks if k=="io" else self.done).append(self.active.pop(k).result())
        self.count+=1

    def add(self,r):
        a=r.get("activity") or {}
        for k,kind,pid,cpu,duration,start in a.get("diagnosis",{}).get("stalls",[]):
            key=(k,kind,pid,start)
            prev=self.stall_history.get(key)
            if not prev or duration>=prev[1]:
                self.stall_history[key]=[r["ts"],duration,cpu]
        # Attribute an interval ending at midnight to the preceding day.
        local=datetime.fromtimestamp(r["ts"]-0.000001,self.zone)
        night=local.hour<6
        day=self.days.setdefault(local.date().isoformat(),[Counter(),Counter()])[int(night)]
        day["samples"]+=1
        if not a.get("ready"):
            for k in list(self.active):
                self.close(k)
            return
        d=a.get("diagnosis",{})
        day["observed"]+=1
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
            if k=="zimaos-photos.service" and y>0:
                v=self.photos.setdefault(dev,dict(total=0,n=0,peak=0,ts=None,warnings=0,last=None,gaps=Counter()))
                v["total"]+=y
                v["n"]+=1
                v["warnings"]+=int(a["event"])
                if y>v["peak"]:
                    v["peak"],v["ts"]=y,r["ts"]
                if v["last"] is not None:
                    v["gaps"][round((r["ts"]-v["last"])/60)]+=1
                v["last"]=r["ts"]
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
        if "io" in kinds:
            hints=set()
            if copy_hint(a,r.get("network") or {}):
                hints.add("copy")
            if "plex" in kinds:
                hints.add("scan")
            for _,kind,_,_,_,_,mode in d.get("workers",[]):
                if kind=="Plex Transcoder":
                    hints.add("transcode")
                    if mode=="analysis":
                        hints.add("analysis")
                        if night:
                            hints.add("maintenance")
                    elif mode=="stream":
                        hints.add("stream")
                elif kind=="Plex Media Scanner":
                    hints.add("scan")
            if any(name in MEDIA for _,name,*_ in d.get("groups",[])):
                hints.add("media")
            net=r.get("netDrives",{})
            if any(drive["volume"] and any(drive["volume"][:2]) for drive in net.get("drives",[])):
                hints.add("smb")
            if any(net.get("stats",{}).get(k) for k in ("readSlow","writeSlow")):
                hints.add("slow")
            if any(c=="cifsd" for c,*_ in a.get("top",[])+a.get("waiting",[])):
                hints.add("cifs")
            if not hints-{"transcode","cifs"}:
                hints.add("unknown")
            day["peaks"]+=1
            day.update(sorted(hints))
        for k in sorted(kinds):
            if k not in self.active:
                self.active[k]=Episode(k,r["ts"])
            if k=="io":
                self.active[k].context.update(sorted(hints))
            self.active[k].add(r,a,d,"plex" in kinds)

    def result(self):
        running=set(self.active)
        rows=[dict(v.result(),ongoing=True) for v in self.active.values()]
        rows.extend(reversed(self.peaks))
        rows.extend(reversed(self.done))
        rows.sort(key=lambda e:e["end"],reverse=True)
        photos=[]
        for dev,v in self.photos.items():
            gap,hits=(v["gaps"].most_common(1) or [(None,0)])[0]
            photos.append([dev,v["total"],v["n"],v["peak"],v["ts"],v["warnings"],gap if hits>=3 and hits*2>=v["n"]-1 else None])
        stalls=sorted(([*key[:3],*v] for key,v in self.stall_history.items()),key=lambda row:row[3],reverse=True)
        return dict(days=self.days,stalls=stalls[:50],photos=photos,episodes=rows,count=self.count+len(running),
                    tools=[[k,t,*v] for (k,t),v in self.tools.items()],
                    services=[[k,dev,*v] for (k,dev),v in self.services.items()])
