"""Read-only, on-demand inventory. No block device opens or SMART probes."""
import re
import subprocess
from pathlib import Path


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def command(*args):
    try:
        return subprocess.run(args, capture_output=True, timeout=3, check=True,
                              text=True, errors="replace", env={"LC_ALL":"C","PATH":"/usr/sbin:/usr/bin:/sbin:/bin"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def maximum_speed(text):
    modes = text.partition("Supported link modes:")[2]
    modes = re.split(r"\n\s*[^\n:]+:", modes, maxsplit=1)[0]
    return max((int(n) for n in re.findall(r"(\d+)base", modes)), default=0)


def pci_names(ids, wanted):
    names = {}
    vendor = ""
    try:
        with ids.open(errors="replace") as db:
            for line in db:
                if line.startswith(("#","\n","\t\t")):
                    continue
                if not line.startswith("\t"):
                    vendor = line[:4]
                else:
                    key = vendor + ":" + line[1:5]
                    if key in wanted:
                        names[key] = line[5:].strip()
    except OSError:
        pass
    return names


def inventory(sys, ids=Path("/usr/share/hwdata/pci.ids")):
    groups = {k: [] for k in ("board","slots","storage","usb","lan","ram")}

    def add(group, key, *parts, status=""):
        value = " · ".join(str(x) for x in parts if x)
        if value or status:
            groups[group].append([key, value, status])

    dmi = sys / "class/dmi/id"
    for key in ("board_vendor","board_name","board_version","bios_vendor","bios_version","bios_date"):
        add("board", key, read(dmi/key))

    counts = dict(pci=0, m2=0, sata=0, usb=0)
    raw = command("dmidecode","-t","8,9,16,17")
    for block in re.split(r"(?m)^Handle ", raw):
        fields = {}
        for line in block.splitlines():
            k, sep, v = line.strip().partition(": ")
            if sep:
                fields[k] = v
        get = fields.get
        if "\nSystem Slot Information" in block:
            title = get("Designation") or "Slot"
            kind = get("Type","")
            m2 = bool(re.search(r"M[. _-]?2\b", title+" "+kind, re.I))
            if m2:
                counts["m2"] += 1
            if re.search(r"PCI",kind,re.I):
                counts["pci"] += 1
            state = {"In Use":"used","Available":"free"}.get(get("Current Usage"),"unknown")
            add("storage" if m2 else "slots",title,kind,get("Bus Address"),status=state)
        elif "\nPort Connector Information" in block:
            label = " ".join(get(k,"") for k in ("Internal Reference Designator","External Reference Designator","Port Type","Internal Connector Type","External Connector Type"))
            if "USB" in label.upper():
                counts["usb"] += 1
            elif "SATA" in label.upper():
                counts["sata"] += 1
        elif "\nPhysical Memory Array" in block and get("Use")=="System Memory":
            add("ram","banks",get("Number Of Devices"))
            add("ram","capacity",get("Maximum Capacity"))
            add("ram","ECC",get("Error Correction Type"))
        elif "\nMemory Device\n" in block:
            size = get("Size","")
            state = "free" if size=="No Module Installed" else "used" if re.match(r"\d+ ",size) else "unknown"
            add("ram",get("Locator") or "DIMM",size if state=="used" else "",status=state)
    for k,g in (("pci","slots"),("m2","storage"),("sata","storage"),("usb","usb")):
        add(g,k+"Count",str(counts[k]) if counts[k] else "—")

    devices = {}
    for dev in sorted((sys/"bus/pci/devices").glob("*")):
        cls = read(dev/"class")[2:6]
        if cls in ("0600","0601","0c05","0c03","0106","0108"):
            code = ":".join(read(dev/f)[2:] for f in ("vendor","device"))
            devices[dev.name]=(cls,code)
        if read(dev/"power/runtime_status")=="suspended":
            continue
        def link(prefix):
            speed = read(dev/(prefix+"_link_speed"))
            width = read(dev/(prefix+"_link_width"))
            if not speed or "unknown" in speed.lower() or not width.isdigit() or int(width)<1:
                return ""
            gen = {"2.5":1,"5":2,"8":3,"16":4,"32":5,"64":6}.get(speed.split()[0].removesuffix(".0"))
            return (f"Gen{gen} " if gen else "") + speed + " ×" + width
        peak = link("max")
        if peak:
            add("slots",dev.name,link("current") or "—","Max. "+peak)
    names = pci_names(ids,{code for _,code in devices.values()})
    for address,(cls,code) in devices.items():
        group = {"0c03":"usb","0106":"storage","0108":"storage"}.get(cls,"board")
        label = {"0c03":"USB","0106":"SATA","0108":"NVMe"}.get(cls,"PCI")
        add(group,label+" "+address,names.get(code),code)

    for link in sorted((sys/"class/ata_link").glob("link*")):
        speed = read(link/"sata_spd")
        add("storage","SATA "+link.name,speed,status="up" if "Gbps" in speed else "unknown")

    for dev in sorted((sys/"bus/usb/devices").glob("*")):
        if not re.fullmatch(r"usb\d+|\d+-[\d.]+",dev.name):
            continue
        speed = read(dev/"speed")
        ports = read(dev/"maxchild")
        root = dev.name.startswith("usb")
        add("usb",dev.name,read(dev/"product"),speed+" Mbit/s" if speed else "",
            "Ports × "+ports if ports and ports!="0" else "",status="" if root else "up")

    nics = []
    for dev in sorted((sys/"class/net").glob("*")):
        if not (dev/"device").exists() or read(dev/"type")!="1" or (dev/"wireless").exists() or (dev/"phy80211").exists():
            continue
        nics.append(dev)
    add("lan","adapters",str(len(nics)) if nics else "—")
    for dev in nics:
        up = read(dev/"carrier")
        state = {"1":"up","0":"down"}.get(up,"unknown")
        speed = read(dev/"speed") if up=="1" else ""
        now = int(speed) if speed.isdigit() and int(speed)>0 else 0
        peak = maximum_speed(command("ethtool",dev.name)) if not dev.name.startswith("-") else 0
        if 0 < now < peak:
            state = "slow"
        add("lan",dev.name,f"{now} Mbit/s" if now else "",read(dev/"duplex") if now else "",
            f"Max. {peak} Mbit/s" if peak else "",status=state)
    return groups
