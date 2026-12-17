"""Passive snapshots. Interface totals and sampled TCP counters are separate."""
import ipaddress as ip
import json
import re
import subprocess
from collections import defaultdict

PORTS = {22:"SSH", 80:"HTTP", 443:"HTTPS", 139:"SMB", 445:"SMB", 2049:"NFS",
         32400:"Plex", 8096:"Jellyfin / Emby", 8920:"Jellyfin / Emby", 8999:"Disk Monitor"}
VPN = ("tailscale","wg","tun","tap","zt")
VIRTUAL = ("docker","br-","veth","virbr","cni","podman","flannel")


def run(*cmd):
    try:
        return subprocess.check_output(cmd, timeout=3, text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def number(path):
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None


def diff(now, old):
    if old is None or any(x<y for x,y in zip(now,old)):
        return None
    return [x-y for x,y in zip(now,old)]


def counters(path):
    result = {}
    try:
        for line in path.read_text().splitlines():
            name, _, raw = line.strip().partition(":")
            fields = raw.split()
            if name!="lo" and len(fields)>=16 and fields[0].isdigit() and fields[8].isdigit():
                result[name] = (int(fields[0]),int(fields[8]))
    except OSError:
        pass
    return result


def topology():
    nets, own = [], {}
    try:
        for link in json.loads(run("ip","-j","address","show") or "[]"):
            name = link["ifname"]
            for addr in link.get("addr_info",[]):
                host = ip.ip_address(addr["local"])
                own[host] = name
                nets.append((ip.ip_network((host,addr["prefixlen"]),strict=False),name))
    except (ValueError,TypeError,KeyError):
        return [], {}
    return sorted(nets,key=lambda x:-x[0].prefixlen),own


def category(local, remote, nets, own):
    if remote.is_loopback or remote in own or remote.is_unspecified or remote.is_multicast:
        return None
    if own.get(local,"").startswith(VPN):
        return "vpn"
    for subnet, name in nets:
        if remote in subnet:
            if name.startswith(VIRTUAL):
                return "bridge"
            return "vpn" if name.startswith(VPN) else "lan"
    return "public" if remote.is_global else "unknown"


def endpoint(value):
    addr,port = value.rsplit(":",1)
    host = ip.ip_address(addr.strip("[]").split("%")[0])
    return getattr(host,"ipv4_mapped",None) or host,int(port)


def connections(current, prev):
    nets, own = topology()
    listening = run("ss","-Hltn")
    ports = set()
    for line in (listening or "").splitlines():
        try:
            ports.add(int(line.split()[-2].rsplit(":",1)[1]))
        except (IndexError,ValueError):
            continue
    raw = run("ss","-HtineO","state","established")
    live, rows = {}, {}
    current["sockets"] = live
    if raw is None:
        return None,False
    truncated = False
    for line in raw.splitlines():
        fields = line.split()
        if fields and fields[0]=="ESTAB":
            fields = fields[1:]
        try:
            local,lp = endpoint(fields[2])
            peer,rp = endpoint(fields[3])
        except (IndexError,ValueError):
            continue
        kind = category(local,peer,nets,own)
        if not kind:
            continue
        if lp in ports:
            port,direction = lp,"in"
        elif listening is not None and (rp in PORTS or rp<1024):
            port,direction = rp,"out"
        else:
            port,direction = (rp if rp in PORTS else 0),"?"
        key = (str(peer),kind,direction,PORTS.get(port,str(port or "—")))
        if key not in rows and len(rows)>=256:
            truncated = True
            continue
        entry = rows.setdefault(key,[*key,None,None])
        match = re.search(r'\bsk:([0-9a-fA-F]+)',line)
        nums = dict(re.findall(r'\b(bytes_received|bytes_sent):(\d+)',line))
        if not match or not nums:
            continue
        ident = (local,lp,peer,rp,match[1])
        live[ident] = tuple(int(nums.get(x,0)) for x in ("bytes_received","bytes_sent"))
        delta = diff(live[ident],prev.get("sockets",{}).get(ident))
        if delta is not None:
            for i,v in enumerate(delta):
                entry[4+i] = (entry[4+i] or 0)+v
    return list(rows.values()),truncated


def containers(proc, current, prev):
    # Only attribute isolated network namespaces with a unique representative.
    groups = defaultdict(list)
    try:
        host = (proc/"1/ns/net").stat().st_ino
    except OSError:
        return []
    for key,pid in current.get("network_pids",{}).items():
        try:
            ns = (pid/"ns/net").stat().st_ino
        except OSError:
            continue
        if ns!=host:
            groups[ns].append((key,pid))
    result = []
    live = current["container_net"] = {}
    for ns,items in groups.items():
        if len(items)!=1:
            continue
        key,pid = items[0]
        for dev,pair in counters(pid/"net/dev").items():
            ident = (ns,key,dev)
            live[ident] = pair
            delta = diff(pair,prev.get("container_net",{}).get(ident))
            if delta and any(delta):
                result.append([key,*delta])
    return result


def collect(proc, sys, current, previous, row):
    prev = previous if previous and row["dt"] else {}
    devices = {}
    live = current["links"] = {}
    for name,pair in counters(proc/"net/dev").items():
        folder = sys/"class/net"/name
        if name.startswith(VIRTUAL) or not ((folder/"device").exists() or name.startswith(("eth","en","wl","bond","br0","lan")+VPN)):
            continue
        ident = (name,number(folder/"ifindex"))
        live[ident] = pair
        change = diff(pair,prev.get("links",{}).get(ident))
        speed = number(folder/"speed")
        devices[name] = [speed if speed and 0<speed<4294967295 else None,*(change or [None,None])]
    peers,cut = connections(current,prev)
    dock = containers(proc,current,prev)
    names = current.get("network_names",{})
    return dict(devices=devices,peers=peers,cut=cut,dock=dock,
                names={k:names[k] for k,_,_ in dock if k in names})


class Summary:
    def __init__(self):
        self.links,self.peers,self.dock,self.names = {},{},{},{}
        self.cut = False
        self.hours = {}
        self.last = {}

    def add(self,r,selected=0):
        n = r.get("network")
        if not n:
            return
        ts,dt = r["ts"],r["dt"]
        self.last = n
        self.cut |= n["cut"]
        self.names.update(n["names"])
        for dev,(speed,x,y) in n["devices"].items():
            a = self.links.setdefault(dev,[None,0,0,0,0,0])
            a[0] = speed
            if x is None or not dt:
                continue
            a[1]+=x
            a[2]+=y
            a[3]=max(a[3],x/dt)
            a[4]=max(a[4],y/dt)
            a[5]+=dt
            h = int(ts//3600)*3600
            hour = self.hours.setdefault((dev,h),[dev,h,0,0,None,None])
            hour[2]+=x
            hour[3]+=y
            for i,key in enumerate(("io_pressure","iowait")):
                if r.get(key) is not None:
                    hour[4+i]=max(hour[4+i] or 0,r[key])
        if selected and int(ts//3600)*3600!=selected:
            return
        for peer,kind,direction,service,x,y in n["peers"] or []:
            key = (peer,kind,direction,service)
            if len(self.peers)>=4096 and key not in self.peers:
                self.cut=True
                continue
            a = self.peers.setdefault(key,[*key,ts,ts,None,None,0,0])
            a[5]=ts
            if x is not None:
                a[6]=(a[6] or 0)+x
                a[7]=(a[7] or 0)+y
            a[8]+=1
            a[9]+=int(r.get("activity",{}).get("event",False))
        for key,x,y in n["dock"]:
            a=self.dock.setdefault(key,[0,0])
            a[0]+=x
            a[1]+=y

    def result(self):
        return dict(links=self.links,peers=list(self.peers.values()),dock=self.dock,names=self.names,
                    hours=list(self.hours.values()),cut=self.cut,ok=self.last.get("peers") is not None)
