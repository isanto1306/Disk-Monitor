"""Export-only aggregation. All times are Unix seconds until browser redaction."""
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MIN_TRANSFER = 16 * 1024**2


def copy_hint(activity,network):
    # Restrict attribution to the file service, never pair RAID and member totals.
    rows=[(d,r,w) for d,k,r,w in activity.get("changes",[])
          if k=="icewhale-files.service" and not d.startswith(("md","dm-"))]
    if not rows:
        return None
    target,_,written=max(rows,key=lambda x:x[2])
    if written<MIN_TRANSFER:
        return None
    source,read,_=max((x for x in rows if x[0]!=target),key=lambda x:x[1],default=(None,0,0))
    if read>=MIN_TRANSFER and .25<=read/written<=4:
        return source,target,written
    smb=sum(x[4] or 0 for x in network.get("peers") or [] if x[3]=="SMB")
    if smb>=MIN_TRANSFER and .25<=smb/written<=4:
        return "SMB",target,written
    return None


class Report:
    def __init__(self,start,end,zone):
        self.zone=ZoneInfo(zone)
        self.start=self.prev=start
        self.end=end
        self.cover=Counter()
        self.nights=[]
        day=datetime.fromtimestamp(start,self.zone).date()
        while day<=datetime.fromtimestamp(end,self.zone).date():
            lo,hi=(datetime(day.year,day.month,day.day,h,tzinfo=self.zone).timestamp() for h in (0,6))
            lo,hi=max(lo,start),min(hi,end)
            if hi>lo:
                self.nights.append((lo,hi))
            day+=timedelta(days=1)
        self.index=0
        self.io=Counter()
        self.copies=[]
        self.tally=Counter()
        self.maxima={}
        self.last=None
        self.tx=Counter()

    def add(self,r):
        ts=r["ts"]
        if ts>self.end:
            return
        dt=r.get("dt") or 0
        left=max(self.prev,ts-dt)
        self.prev=ts
        if dt<=0 or dt>180 or left>=ts:
            self.last=None
            return
        a=r.get("activity") or {}
        n=r.get("network") or {}
        while self.index<len(self.nights) and self.nights[self.index][1]<=left:
            self.index+=1
        lo,hi=self.nights[self.index] if self.index<len(self.nights) else (0,0)
        night=max(0,min(ts,hi)-max(lo,left))
        for key,valid in (("system",True),("cpu",r.get("cpu") is not None),
                          ("ram",r.get("ram_pct") is not None),("power",r.get("package_w") is not None),
                          ("io",r.get("io_pressure") is not None and r.get("iowait") is not None),
                          ("drives",bool(r.get("disks"))),("services",a.get("ready") and a.get("groups")),
                          ("media","diagnosis" in a),("tcp",n.get("peers") is not None and not n.get("cut")),
                          ("links",any(v[1] is not None for v in n.get("devices",{}).values()))):
            if valid:
                self.cover[key]+=ts-left
                self.cover["night_"+key]+=night
        if a.get("event"):
            self.tally["peaks"]+=1
        if lo<ts<=hi:
            self.tally["samples"]+=1
            self.tally["nightPeaks"]+=int(a.get("event",False))
            for k in ("io_pressure","iowait"):
                if r.get(k) is not None:
                    self.maxima[k]=max(self.maxima.get(k,0),r[k])
            for dev,k,x,y in a.get("changes",[]):
                self.io[dev,k,"r"]+=x
                self.io[dev,k,"w"]+=y
            for addr,_,_,_,_,sent in n.get("peers") or []:
                if sent:
                    self.tx[addr]+=sent
        hint=copy_hint(a,n)
        if not hint:
            self.last=None
            return
        source,target,written=hint
        if not self.last or self.last[:2]!=[source,target] or ts-self.last[3]>100:
            self.last=[source,target,left,ts,0,0,0]
            self.copies.append(self.last)
        self.last[3]=ts
        self.last[4]+=written
        self.last[5]+=1
        self.last[6]+=int(a.get("event",False))
        self.tally["copyPeaks"]+=int(a.get("event",False))

    def result(self):
        return dict(span=self.end-self.start,night=sum(b-a for a,b in self.nights),
                    cover=dict(self.cover),counts=dict(self.tally),maxima=self.maxima,
                    nightIO=[[*k,v] for k,v in self.io.most_common(10) if v],
                    nightTX=self.tx.most_common(5),copyCount=len(self.copies),
                    copies=sorted(self.copies,key=lambda x:-x[4])[:10])
