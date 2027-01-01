if __package__:
    from . import wake_audit, stability
else:
    import wake_audit, stability

"""Read-only host telemetry, independent of SMART/standby polling."""
if __package__:
    from . import io_activity, network_activity, report_summary, network_drives
else:
    import io_activity, network_activity, report_summary, network_drives

import ipaddress
import json
import logging
import math
import re
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

PROC = Path("/host/proc")
SYS = Path("/host/sys")
CACHE = Path("/app/cache")
DB = CACHE / "system_analysis.sqlite3"
PROFILE = CACHE / "system_analysis_ram.json"
SERVICES = ("icewhale-files", "zimaos-local-storage", "zimaos", "zimaos-message-bus", "zimaos-app-management",
            "zimaos-movies", "zimaos-photos", "systemd-journald")
RANGES = {"1h": 3600, "24h": 86400, "7d": 604800, "30d": 2592000, "90d": 7776000}
LOCK = threading.Lock()
STOP = threading.Event()
THREAD = None
HARDWARE = {"modules": [], "cpu": None}
PREV = None
STARTED = None
FAILURE = None
LOGGER = logging.getLogger(__name__)


def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def number(path):
    try:
        return int(read(path))
    except (ValueError, TypeError):
        return None


def kv(path):
    values = {}
    for line in (read(path) or "").splitlines():
        fields = line.replace(":", " ").split()
        if len(fields) >= 2:
            try:
                values[fields[0]] = int(fields[1])
            except ValueError:
                pass
    return values


def cpu_info():
    import platform
    groups = {}
    for block in (read(PROC / "cpuinfo") or "").split("\n\n"):
        fields = {k.strip(): v.strip() for line in block.splitlines() if ":" in line
                  for k, v in [line.split(":", 1)]}
        if not fields.get("processor", "").isdigit():
            continue
        groups.setdefault(fields.get("physical id", ""), []).append(fields)
    cpus = []
    for socket, rows in groups.items():
        first = rows[0]
        base = SYS / "devices/system/cpu" / ("cpu" + first["processor"])
        cores = {r.get("core id") for r in rows}
        cpu = {"socket": socket, "part": first.get("model name") or first.get("Processor"),
               "manufacturer": first.get("vendor_id") or first.get("CPU implementer"),
               "architecture": platform.machine(), "threads": len(rows),
               "cores": len(cores) if None not in cores else first.get("cpu cores"),
               "family": first.get("cpu family"), "modelId": first.get("model"),
               "stepping": first.get("stepping"), "microcode": first.get("microcode"),
               "driver": read(base / "cpufreq/scaling_driver"),
               "governor": read(base / "cpufreq/scaling_governor")}
        flags = set(first.get("flags", "").split())
        cpu["extensions"] = ", ".join(x.upper() for x in
            ("aes", "avx", "avx2", "avx512f", "fma", "sha_ni", "svm", "vmx") if x in flags)
        for key, file in (("minClock","cpuinfo_min_freq"), ("baseClock","base_frequency"),
                          ("maxClock","cpuinfo_max_freq")):
            value = number(base / "cpufreq" / file)
            if value:
                cpu[key] = f"{value / 1000:g} MHz"
        for cache in sorted((base / "cache").glob("index*")):
            level, kind, size = (read(cache / f) for f in ("level", "type", "size"))
            if level and kind and size:
                cpu["L" + level + {"Data":"d","Instruction":"i"}.get(kind,"")] = size
        cpus.append(cpu)
    return cpus


def gpu_info(ids=Path("/usr/share/hwdata/pci.ids")):
    devices = {}
    for dev in sorted((SYS / "bus/pci/devices").glob("*")):
        if (read(dev / "class") or "").startswith("0x03"):
            devices[dev.name] = (dev, None)
    for card in sorted((SYS / "class/drm").glob("card*")):
        if not re.fullmatch(r"card\d+", card.name):
            continue
        dev = card / "device"
        try:
            address = dev.resolve(strict=True).name
        except (OSError, RuntimeError):
            continue
        devices[address] = (dev, card.name)
    gpus = []
    for address, (dev, card) in devices.items():
        vendor, device = [(read(dev / name) or "").removeprefix("0x") for name in ("vendor","device")]
        props = dict(line.split("=", 1) for line in (read(dev / "uevent") or "").splitlines() if "=" in line)
        gpu = {"address": address, "drm": card, "driver": props.get("DRIVER"),
               "pci": vendor + ":" + device if vendor and device else None,
               "manufacturer": {"1002":"AMD","8086":"Intel","10de":"NVIDIA"}.get(vendor),
               "revision": read(dev / "revision"), "part": read(dev / "product_name"),
               "vbios": read(dev / "vbios_version"), "subsystem": props.get("PCI_SUBSYS_ID")}
        if read(dev / "power/runtime_status") != "suspended":
            size = number(dev / "mem_info_vram_total")
            if size:
                gpu["vram"] = f"{size / 1048576:g} MiB"
            for key, file in (("link","max_link_speed"), ("lanes","max_link_width")):
                value = read(dev / file)
                if value and "unknown" not in value.lower() and value != "0":
                    gpu[key] = value
        gpus.append(gpu)
    # Resolve PCI names offline, once on startup, without scanning device registers.
    if gpus:
        wanted = {g["pci"]: g for g in gpus if g["pci"]}
        try:
            with ids.open(errors="replace") as db:
                vendor = ""
                for line in db:
                    if line.startswith(("#","\n","\t\t")):
                        continue
                    if not line.startswith("\t"):
                        vendor, _, manufacturer = line.strip().partition("  ")
                    elif vendor:
                        code, _, model = line.strip().partition("  ")
                        key = vendor + ":" + code
                        if key in wanted:
                            for g in gpus:
                                if g["pci"] == key:
                                    g["manufacturer"] = g["manufacturer"] or manufacturer.strip()
                                    g["part"] = g["part"] or model.strip()
                            wanted.pop(key)
                            if not wanted:
                                break
        except OSError:
            pass
    return gpus


def get_hardware():
    cpu = next((x.split(":", 1)[1].strip() for x in
                (read(PROC / "cpuinfo") or "").splitlines()
                if x.startswith("model name") and ":" in x), None)
    modules = []
    try:
        result = subprocess.run(["dmidecode", "-t", "17"], capture_output=True,
                                text=True, errors="replace", timeout=8, check=True)
        for block in result.stdout.split("\nMemory Device\n")[1:]:
            info = {}
            for line in block.splitlines():
                m = re.match(r"\s+(Size|Type|Type Detail|Locator|Form Factor|Total Width|Data Width|Speed|Manufacturer|Part Number|Rank|Configured Voltage|Configured Memory Speed):\s*(.+)", line)
                if m:
                    info[m[1]] = m[2].strip()
            if re.match(r"^\d+\s+(MB|GB|MiB|GiB|TB|TiB)$", info.get("Size", "")):
                modules.append(info)
    except (OSError, subprocess.SubprocessError):
        pass
    board = [read(SYS / "class/dmi/id" / k) for k in ("board_vendor", "board_name")]
    info = {"cpu": cpu, "modules": modules, "board": " ".join(filter(None, board))}
    for key, discover in (("cpus",cpu_info), ("gpus",gpu_info)):
        try:
            info[key] = discover()
        except (OSError, RuntimeError, ValueError):
            LOGGER.warning("Hardware information unavailable: %s", key)
    return info


def profile():
    with LOCK:
        try:
            v = json.loads(PROFILE.read_text())
            w = v["watts"]
            if w is None:
                return {"watts": None, "source": "disabled"}
            if type(w) in (int, float) and 0 <= w <= 200:
                return {"watts": w, "source": "manual"}
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return {"watts": None, "source": "auto"}


def estimate(modules):
    if len(modules) == 2 and all(m.get("Part Number") == "CT16G4SFRA32A.8FF1" for m in modules):
        return 2.4, "model"
    # Coarse planning assumptions per 8 GiB DIMM, not manufacturer data.
    # Limit extrapolation and do not infer server module power from capacity.
    base = {"DDR3": 3.0, "DDR4": 2.5, "DDR5": 3.5}
    total = 0
    for m in modules:
        size = re.fullmatch(r"(\d+) (Mi?B|Gi?B)", m.get("Size", ""))
        if not size or m.get("Type") not in base:
            return None, "unavailable"
        gib = int(size[1]) / (1024 if size[2].startswith("M") else 1)
        if not 2 <= gib <= 64 or re.search(r"\bRegistered|LRDIMM|Load.Reduce", m.get("Type Detail", ""), re.I):
            return None, "unavailable"
        total += base[m["Type"]] * (1 + 0.2 * math.log2(gib / 8))
    return (round(total, 1), "generic") if total else (None, "unavailable")


def pressure(kind):
    result = {}
    for line in (read(PROC / "pressure" / kind) or "").splitlines():
        parts = line.split()
        if parts and parts[0] in ("some", "full"):
            try:
                value = float(next(x.split("=")[1] for x in parts[1:] if x.startswith("avg60=")))
                if 0 <= value <= 100:
                    result[parts[0]] = value
            except (StopIteration, ValueError):
                pass
    return result


def rapl():
    # Canonical zones only; never sum package and its children.
    found = {}
    for p in (SYS / "class/powercap").glob("*"):
        name = read(p / "name") or ""
        if not re.fullmatch(r"package-\d+", name):
            continue
        e, max_e = number(p / "energy_uj"), number(p / "max_energy_range_uj")
        if e is not None and max_e and 0 <= e <= max_e:
            found[name] = (e, max_e)
        for child in p.glob("*"):
            domain = (read(child / "name") or "").lower()
            if domain in ("core", "dram"):
                e, max_e = number(child / "energy_uj"), number(child / "max_energy_range_uj")
                if e is not None and max_e and 0 <= e <= max_e:
                    found.setdefault(name + ":" + domain, (e, max_e))
    return found


def delta_energy(current, previous, duration, domain="package"):
    suffix = "" if domain == "package" else domain
    keys = {k for k in current if k.partition(":")[2] == suffix}
    if not keys or not 0 < duration <= 180:
        return None
    if keys != {k for k in previous if k.partition(":")[2] == suffix}:
        return None
    deltas = []
    for k in keys:
        v, maximum = current[k]
        old, oldmax = previous[k]
        if maximum != oldmax or not (0 <= v <= maximum and 0 <= old <= maximum):
            return None
        delta = (v - old) % maximum
        # Reject implausible discontinuities rather than recording a spike.
        if delta / 1e6 / duration > 1000:
            return None
        deltas.append(delta)
    return sum(deltas) / 3.6e9


def hwmon():
    sensors, ram, dimms = {}, [], {}
    for d in sorted((SYS / "class/hwmon").glob("hwmon*")):
        name = read(d / "name")
        # Never poll disk temperatures or storage controllers from this worker.
        if not name or name.startswith(("drivetemp", "nvme", "hddtemp", "smart", "megaraid")):
            continue
        try:
            path = d.resolve(strict=True)
            if any(re.fullmatch(r"block|ata\d+|nvme\d*|host\d+|target.*|usb-storage", part)
                   for part in path.parts):
                continue
            files = {f.name for f in d.iterdir()}
        except (OSError, RuntimeError):
            continue
        prefix = ("RAM " if name.startswith(("jc42", "spd5118", "dimmtemp")) else "") + name + " " + d.name
        for f in sorted(files):
            match = re.fullmatch(r"((power|fan|temp)\d+)_(input|average)", f)
            if not match:
                continue
            channel, kind, mode = match.groups()
            if mode == "average" and (kind != "power" or channel + "_input" in files):
                continue
            if channel + "_fault" in files and number(d / (channel + "_fault")) != 0:
                continue
            if channel + "_enable" in files and number(d / (channel + "_enable")) != 1:
                continue
            value = number(d / f)
            if kind == "power" and mode == "input" and (value is None or not 0 <= value < 100000000000) and channel + "_average" in files:
                value = number(d / (channel + "_average"))
            if value is None:
                continue
            label = (read(d / (channel + "_label")) or "") if channel + "_label" in files else ""
            key = " ".join(filter(None, (prefix, channel, label)))
            if kind == "temp" and -60000 <= value <= 180000:
                sensors[key + " °C"] = value / 1000
            elif kind == "fan" and 0 <= value <= 200000:
                sensors[key + " RPM"] = value
            elif kind == "power" and 0 <= value < 100000000000:
                watts = value / 1e6
                sensors[key] = watts
                # Exclude GPU memory, individual rails and ambiguous labels.
                if name.startswith(("amdgpu", "i915", "xe", "nouveau", "nvidia", "radeon")):
                    continue
                tag = re.sub(r"[-_ ]+", " ", label.lower()).strip()
                if re.fullmatch(r"(total )?(dram|ram|system memory|memory|dimms)( power| total)?", tag):
                    ram.append(watts)
                elif re.fullmatch(r"dimm ?[a-z]*[0-9]+( power)?", tag):
                    dimms.setdefault(tag.removesuffix(" power").replace(" ", ""), []).append(watts)
    if len(ram) == 1:
        return sensors, ram[0]
    if not ram and dimms and len(dimms) == len(HARDWARE["modules"]) and all(len(v) == 1 for v in dimms.values()):
        return sensors, sum(v[0] for v in dimms.values())
    return sensors, None


def ram_power(config, energies, prev, dt, sensor):
    if config["source"] != "auto":
        return config["watts"], config["source"]
    packages = {k for k in energies if ":" not in k}
    domains = {k.split(":")[0] for k in energies if k.endswith(":dram")}
    if domains and packages <= domains:
        if prev:
            wh = delta_energy(energies, prev["energy"], dt, "dram")
            if wh is not None:
                return wh * 3600 / dt, "rapl"
        if sensor is None:
            return None, "pending"
    if sensor is not None:
        return sensor, "hwmon"
    return estimate(HARDWARE["modules"])


def service_data():
    data = {}
    for name in SERVICES:
        d = SYS / "fs/cgroup/system.slice" / (name + ".service")
        try:
            inode = d.stat().st_ino
        except OSError:
            continue
        cpu = kv(d / "cpu.stat").get("usage_usec")
        ram = number(d / "memory.current")
        stats = kv(d / "memory.stat")
        if cpu is not None or ram is not None:
            data[name] = {"inode": inode, "usage": cpu, "ram": ram,
                          "peak": number(d / "memory.peak"), "anon": stats.get("anon"),
                          "file": stats.get("file"), "swap": number(d / "memory.swap.current")}
    return data


def ffmpeg_data():
    count = threads = rss = 0
    groups = {}
    for d in PROC.iterdir():
        if not d.name.isdecimal() or io_activity.io_diagnosis.tool(read(d / "comm") or "") != "ffmpeg":
            continue
        count += 1
        status = kv(d / "status")
        threads += status.get("Threads", 0)
        rss += status.get("VmRSS", 0)
        cgroup = read(d / "cgroup") or ""
        match = re.search(r"/([A-Za-z0-9_.@-]+\.service)(?:/|$)", cgroup)
        if match:
            name = match[1]
        elif re.search(r"docker|containerd|libpod|kubepods", cgroup):
            name = "Container"
        else:
            name = "Other / unknown"
        groups[name] = groups.get(name, 0) + 1
    return count, threads, rss / 1024, groups


def disk_data():
    result = {}
    for line in (read(PROC / "diskstats") or "").splitlines():
        f = line.split()
        if len(f) < 14 or not re.fullmatch(r"sd[a-z]+|nvme\d+n\d+|md\d+|vd[a-z]+|mmcblk\d+", f[2]):
            continue
        values = (f[3], f[5], f[6], f[7], f[9], f[10], f[12], f[13])
        if all(v.isascii() and v.isdecimal() and len(v) <= 20 for v in values):
            result[f[2]] = tuple(map(int, values))
    return result


def optional(reader, fallback):
    try:
        return reader()
    except (OSError, ValueError, OverflowError, RuntimeError):
        LOGGER.warning("Skipping unavailable telemetry: %s", reader.__name__, exc_info=True)
        return fallback


def sample():
    global PREV
    now = time.time()
    mono = time.monotonic()
    fields = (read(PROC / "stat") or "").splitlines()
    if not fields or not fields[0].startswith("cpu "):
        raise RuntimeError("Host CPU statistics unavailable")
    ticks = list(map(int, fields[0].split()[1:9]))
    if len(ticks) < 5:
        raise RuntimeError("Incomplete host CPU statistics")
    mem = kv(PROC / "meminfo")
    total = mem.get("MemTotal", 0)
    available = mem.get("MemAvailable")
    if total <= 0 or available is None or not 0 <= available <= total:
        raise RuntimeError("Host memory statistics unavailable")
    services = optional(service_data, {})
    energies = optional(rapl, {})
    disks = optional(disk_data, {})
    count, threads, rss, groups = optional(ffmpeg_data, (None, None, None, {}))
    current = {"mono": mono, "ticks": ticks, "services": services, "energy": energies, "disks": disks}
    prev = PREV
    PREV = current
    dt = mono - prev["mono"] if prev else 0
    used = total - available
    swaptotal = mem.get("SwapTotal", 0)
    swap = swaptotal - mem.get("SwapFree", 0)
    row = {"ts": now, "dt": dt if 0 < dt <= 180 else 0, "cpu": None, "iowait": None,
           "ram_pct": 100 * used / total, "ram_gib": used / 1048576,
           "ram_total": total / 1048576, "ram_available": available / 1048576,
           "swap_gib": swap / 1048576, "swap_total": swaptotal / 1048576,
           "io_pressure": pressure("io").get("full"), "memory_pressure": pressure("memory").get("full"),
           "cpu_pressure": pressure("cpu").get("some"), "package_w": None, "package_wh": None,
           "core_w": None, "ram_w": None, "ram_wh": None, "ffmpeg": count,
           "ffmpeg_threads": threads, "ffmpeg_rss_mib": rss, "ffmpeg_groups": groups,
           "sensors": {}, "services": {}, "disks": {}}
    row["sensors"], sensor = optional(hwmon, ({}, None))
    row["ram_w"], row["ram_source"] = ram_power(profile(), energies, prev, dt, sensor)
    current["ram_w"], current["ram_source"] = row["ram_w"], row["ram_source"]
    if prev and 0 < dt <= 180:
        changes = [a-b for a,b in zip(ticks, prev["ticks"])]
        sum_ticks = sum(changes)
        if sum_ticks > 0 and all(x >= 0 for x in changes):
            row["cpu"] = 100 * (sum_ticks - changes[3] - changes[4]) / sum_ticks
            row["iowait"] = 100 * changes[4] / sum_ticks
        for key in ("package", "core"):
            wh = delta_energy(energies, prev["energy"], dt, key)
            if wh is not None:
                row[key + "_wh"] = wh
                row[key + "_w"] = wh * 3600 / dt
        if row["ram_source"] == "rapl":
            row["ram_wh"] = row["ram_w"] * dt / 3600
        elif row["ram_w"] is not None and prev.get("ram_source") == row["ram_source"] and (
                row["ram_source"] == "hwmon" or prev["ram_w"] == row["ram_w"]):
            row["ram_wh"] = (row["ram_w"] + prev["ram_w"]) * dt / 7200
        for dev, values in disks.items():
            old = prev["disks"].get(dev)
            if old is None:
                continue
            d = [a-b for a,b in zip(values,old)]
            if min(d) < 0:
                continue
            row["disks"][dev] = {"read_mib_s": d[1]/2048/dt, "write_mib_s": d[4]/2048/dt,
                                 "busy_pct": 100*d[6]/(dt*1000), "queue": d[7]/(dt*1000),
                                 "await_ms": (d[2]+d[5])/(d[0]+d[3]) if d[0]+d[3] else None}
    for name, info in services.items():
        cpu = None
        old = prev["services"].get(name) if prev else None
        if old and row["dt"] and info["inode"] == old["inode"] and info["usage"] is not None and old["usage"] is not None:
            diff = info["usage"] - old["usage"]
            if diff >= 0:
                cpu = 100*diff/1e6/dt/max(1, len([x for x in fields if re.match(r"^cpu\d+ ",x)]))
        row["services"][name] = {**{k:info[k] for k in ("ram","peak","anon","file","swap")}, "cpu": cpu}
    try:
        row["activity"] = io_activity.collect(PROC, SYS, current, prev, row)
    except (OSError, ValueError, RuntimeError, OverflowError):
        LOGGER.warning("I/O attribution unavailable", exc_info=True)
    try:
        row["network"] = network_activity.collect(PROC, SYS, current, prev, row)
    except (OSError,ValueError,TypeError,RuntimeError,OverflowError):
        LOGGER.warning("Network sample unavailable", exc_info=True)
    try:
        row["netDrives"]=network_drives.collect(PROC,SYS,current,prev,row)
        for drive in row["netDrives"]["drives"]:
            for key in drive["access"]:
                name=current.get("network_names",{}).get(key) or current.get("appdata",{}).get(key)
                if name:
                    row["activity"].setdefault("names",{})[key]=name
    except (OSError,ValueError,TypeError,RuntimeError,OverflowError,KeyError):
        LOGGER.warning("Network drive counters unavailable")
    finally:
        current.pop("driveCandidates",None)
    stability.record(row,current,prev,PROC,SYS)
    return row


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS samples(ts REAL PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS bursts(ts REAL PRIMARY KEY, payload TEXT NOT NULL)")
    return db


def worker():
    global HARDWARE, FAILURE, STARTED, PREV
    STARTED, FAILURE, PREV = time.monotonic(), None, None
    try:
        HARDWARE = get_hardware()
    except Exception:
        LOGGER.exception("System analysis hardware discovery failed")
    last_cleanup = 0
    while not STOP.is_set():
        begin = time.monotonic()
        rapid=False
        phase = "sampleError"
        try:
            row = sample()
            rapid=bool(row["stability"]["flags"])
            phase = "cacheError"
            with stability.transaction("samples"), connect() as db:
                db.execute("INSERT OR REPLACE INTO samples VALUES (?,?)",
                           (row["ts"], json.dumps(row, allow_nan=False, separators=(",",":"))))
                if row["ts"] - last_cleanup > 86400:
                    db.execute("DELETE FROM samples WHERE ts < ?", (row["ts"]-RANGES["90d"],))
                    db.execute("DELETE FROM bursts WHERE ts < ?", (row["ts"]-RANGES["90d"],))
                    last_cleanup = row["ts"]
            FAILURE = None
        except Exception:
            FAILURE = phase
            LOGGER.exception("System analysis sample failed")
        if rapid:
            for offset in range(10,60,10):
                delay=begin+offset-time.monotonic()
                if delay<=0:
                    continue
                if STOP.wait(delay):
                    return
                try:
                    detail=stability.brief(PROC)
                    with stability.transaction("bursts"), connect() as db:
                        db.execute("INSERT OR REPLACE INTO bursts VALUES (?,?)",(detail[0],json.dumps(detail,allow_nan=False,separators=(",",":"))))
                except Exception:
                    LOGGER.warning("Extra stability sample unavailable")
                    break
        STOP.wait(max(1, 60-(time.monotonic()-begin)))


METRICS = ("cpu", "ram_pct", "ram_gib", "ram_available", "swap_gib", "iowait",
           "io_pressure", "memory_pressure", "cpu_pressure", "package_w", "core_w", "ram_w", "ffmpeg")


def summary(rows, keys):
    out = {}
    for key in keys:
        vals = [r[key] for r in rows if isinstance(r.get(key), (int,float))]
        if vals:
            out[key] = {"avg": sum(vals)/len(vals), "min": min(vals), "max": max(vals), "count":len(vals)}
    return out


class NetworkLabel(BaseModel):
    address: str = Field(max_length=45)
    name: str = Field(max_length=64)


def network_labels():
    try:
        labels = json.loads((CACHE/"network-labels.json").read_text())
        return labels if isinstance(labels,dict) else {}
    except (ValueError,OSError):
        return {}


class RamProfile(BaseModel):
    automatic: bool = False
    watts: float | None = Field(default=None, ge=0, le=200, allow_inf_nan=False)


def install(app, require_auth):
    if __package__:
        from . import benchmark
    else:
        import benchmark
    benchmark.install(app, require_auth)

    @app.put("/api/system-analysis/network-label")
    def save_label(payload: NetworkLabel, request: Request):
        require_auth(request)
        try:
            address = str(ipaddress.ip_address(payload.address))
        except ValueError:
            raise HTTPException(400,"Invalid IP")
        with LOCK:
            labels = network_labels()
            name = payload.name.strip()
            if name:
                labels[address] = name
            else:
                labels.pop(address,None)
            tmp = CACHE/"network-labels.tmp"
            tmp.write_text(json.dumps(labels))
            tmp.replace(CACHE/"network-labels.json")
        return {"name": name}

    @app.get("/api/system-analysis/board")
    def board_details(request: Request):
        require_auth(request)
        if __package__:
            from .board_info import inventory
        else:
            from board_info import inventory
        return inventory(SYS)

    @app.on_event("startup")
    def start_analysis():
        global THREAD
        if THREAD is None or not THREAD.is_alive():
            STOP.clear()
            THREAD = threading.Thread(target=worker, name="system-analysis", daemon=True)
            THREAD.start()

    @app.on_event("shutdown")
    def stop_analysis():
        STOP.set()
        if THREAD:
            THREAD.join(timeout=3)

    @app.get("/api/system-analysis/peak")
    def peak(request: Request, ts: float):
        require_auth(request)
        # Read one existing sample from the monitor cache only.
        if not math.isfinite(ts) or ts < time.time()-RANGES["90d"]:
            raise HTTPException(404,"Expired")
        with connect() as db:
            item=db.execute("SELECT payload FROM samples WHERE ts = ?",(ts,)).fetchone()
        if item:
            activity=io_activity.Summary()
            activity.add(json.loads(item[0]))
            if activity.events:
                return activity.events[0]
        raise HTTPException(404,"No sample")

    @app.get("/api/system-analysis")
    def history(request: Request, period: str = "24h", network_hour: int = 0, report_zone: str = "", local_zone: str = ""):
        require_auth(request)
        if period not in RANGES:
            raise HTTPException(400, "Invalid period")
        end = time.time()
        cutoff = end - RANGES[period]
        try:
            diagnosis = io_activity.io_diagnosis.Summary(report_zone or local_zone or "UTC")
            report = report_summary.Report(cutoff,end,report_zone) if report_zone else None
        except (ValueError,KeyError,OSError):
            raise HTTPException(400,"Invalid report time zone")
        # Stream records to keep RAM bounded even for a 90-day history.
        points, batch = [], []
        activity = io_activity.Summary()
        stability_log=stability.Summary()
        drives = network_drives.Summary()
        network = network_activity.Summary()
        ram_sources = {}
        totals = {"package_wh": None, "ram_wh": None}
        stats, svc = {}, {name: {} for name in SERVICES}
        latest = start = None
        coverage = 0.0
        count = 0

        def accumulate(target, row, keys):
            for key in keys:
                v = row.get(key)
                if not isinstance(v, (int,float)):
                    continue
                a = target.setdefault(key, {"sum":0.0,"min":v,"max":v,"count":0})
                a["sum"] += v
                a["min"] = min(a["min"],v)
                a["max"] = max(a["max"],v)
                a["count"] += 1

        def finish(target):
            return {k: {"avg":v["sum"]/v["count"],"min":v["min"],
                        "max":v["max"],"count":v["count"]} for k,v in target.items()}

        def flush():
            if batch:
                agg = summary(batch, METRICS)
                points.append({"ts":batch[-1]["ts"], **{k:v["avg"] for k,v in agg.items()}})
                batch.clear()

        try:
            connection = connect()
        except sqlite3.Error:
            raise HTTPException(503, "cacheError")
        with connection as db:
            total_rows = db.execute("SELECT COUNT(*) FROM samples WHERE ts >= ?", (cutoff,)).fetchone()[0]
            step = max(1, math.ceil(total_rows/180))
            for (payload,) in db.execute("SELECT payload FROM samples WHERE ts >= ? ORDER BY ts",(cutoff,)):
                row = json.loads(payload)
                # Pre-source RAM readings cannot be attributed reliably.
                if row.get("ram_source") in (None, "legacy"):
                    row["ram_w"] = row["ram_wh"] = None
                if report:
                    report.add(row)
                activity.add(row)
                stability_log.add(row)
                drives.add(row)
                diagnosis.add(row)
                network.add(row,network_hour)
                latest = row
                if start is None:
                    start = row["ts"]
                count += 1
                coverage += row.get("dt",0)
                accumulate(stats,row,METRICS)
                if row.get("ram_wh") is not None:
                    source = row["ram_source"]
                    ram_sources[source] = ram_sources.get(source, 0) + row["ram_wh"]
                for k in totals:
                    if row.get(k) is not None:
                        totals[k] = (totals[k] or 0) + row[k]
                for name, value in row.get("services",{}).items():
                    if name in svc:
                        accumulate(svc[name],value,("cpu","ram","anon","file","swap"))
                # Only small numeric chart records need buffering.
                batch.append({"ts":row["ts"], **{k:row.get(k) for k in METRICS}})
                if len(batch) >= step:
                    flush()
            flush()
            rapid=[json.loads(p) for (p,) in db.execute("SELECT payload FROM bursts WHERE ts>=? ORDER BY ts DESC LIMIT 180",(cutoff,))]
        try:
            tariff = json.loads((CACHE/"energy_tariff.json").read_text())
        except (OSError,ValueError):
            tariff = {}
        problem = FAILURE
        if not problem and STARTED is not None and time.monotonic() - STARTED > 180:
            if latest is None or time.time()-latest["ts"] > 180:
                problem = "staleError"
        if PREV:
            activity.apps.update(PREV.get("appdata", {}))
            activity.hints.update(PREV.get("container_hints", {}))
        return {"stability":dict(stability_log.result(),rapid=rapid),"netDrives":drives.result(),"wakeAudit":wake_audit.history(cutoff),"report":report.result() if report else None,"diagnosis":diagnosis.result(),"network":{**network.result(),"labels":network_labels()},"activity":activity.result(),"problem":problem,"hardware":HARDWARE,"profile":profile(),"latest":latest,
                "count":count,"start":start,"summary":finish(stats),
                "history":points,"ram_sources":ram_sources,"totals":totals,"services":{k:finish(v) for k,v in svc.items()},
                "tariff":tariff,"coverage_seconds":coverage}

    @app.put("/api/system-analysis/ram-profile")
    def save_profile(payload: RamProfile, request: Request):
        require_auth(request)
        with LOCK:
            if payload.automatic:
                PROFILE.unlink(missing_ok=True)
                return {"watts": None, "source": "auto"}
            tmp = PROFILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"watts":payload.watts}, allow_nan=False))
            tmp.replace(PROFILE)
        return profile()
