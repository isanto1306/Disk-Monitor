"""Read-only host telemetry, independent of SMART/standby polling."""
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
SERVICES = ("zimaos", "zimaos-message-bus", "zimaos-app-management",
            "zimaos-movies", "zimaos-photos", "systemd-journald")
RANGES = {"1h": 3600, "24h": 86400, "7d": 604800, "30d": 2592000, "90d": 7776000}
LOCK = threading.Lock()
STOP = threading.Event()
THREAD = None
HARDWARE = {"modules": [], "cpu": None}
PREV = None
LOGGER = logging.getLogger(__name__)


def read(path):
    try:
        return path.read_text().strip()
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


def get_hardware():
    cpu = next((x.split(":", 1)[1].strip() for x in
                (read(PROC / "cpuinfo") or "").splitlines()
                if x.startswith("model name") and ":" in x), None)
    modules = []
    try:
        result = subprocess.run(["dmidecode", "-t", "17"], capture_output=True,
                                text=True, timeout=8, check=True)
        for block in result.stdout.split("\nMemory Device\n")[1:]:
            info = {}
            for line in block.splitlines():
                m = re.match(r"\s+(Size|Type|Manufacturer|Part Number|Rank|Configured Voltage|Configured Memory Speed):\s*(.+)", line)
                if m:
                    info[m[1]] = m[2].strip()
            if re.match(r"^\d+\s+(MB|GB|MiB|GiB|TB|TiB)$", info.get("Size", "")):
                modules.append(info)
    except (OSError, subprocess.SubprocessError):
        pass
    return {"cpu": cpu, "modules": modules}


def profile():
    with LOCK:
        try:
            v = json.loads(PROFILE.read_text())
            w = v.get("watts")
            if w is None or (isinstance(w, (int, float)) and math.isfinite(w) and 0 <= w <= 200):
                return {"watts": w, "source": "manual"}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    modules = HARDWARE["modules"]
    if len(modules) == 2 and all(m.get("Part Number") == "CT16G4SFRA32A.8FF1" for m in modules):
        return {"watts": 2.4, "source": "model"}
    return {"watts": None, "source": "unconfigured"}


def pressure(kind):
    result = {}
    for line in (read(PROC / "pressure" / kind) or "").splitlines():
        parts = line.split()
        if parts and parts[0] in ("some", "full"):
            try:
                result[parts[0]] = float(next(x.split("=")[1] for x in parts[1:] if x.startswith("avg60=")))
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
        if e is not None and max_e and max_e > 0:
            found[name] = (e, max_e)
        for child in p.glob("*"):
            if read(child / "name") == "core":
                e, max_e = number(child / "energy_uj"), number(child / "max_energy_range_uj")
                if e is not None and max_e and max_e > 0:
                    found[name + ":core"] = (e, max_e)
    return found


def delta_energy(current, previous, duration, core=False):
    keys = [k for k in current if k.endswith(":core") == core]
    if not keys or not 0 < duration <= 180 or set(keys) != {k for k in previous if k.endswith(":core") == core}:
        return None
    deltas = []
    for k in keys:
        v, maximum = current[k]
        old, oldmax = previous[k]
        if maximum != oldmax:
            return None
        delta = (v - old) % maximum
        # Reject implausible discontinuities rather than recording a spike.
        if delta / 1e6 / duration > 1000:
            return None
        deltas.append(delta)
    return sum(deltas) / 3.6e9


def hwmon():
    result = {}
    for d in (SYS / "class/hwmon").glob("hwmon*"):
        name = read(d / "name")
        if name not in ("zenpower", "amdgpu", "k10temp", "coretemp"):
            continue
        for p in d.glob("power*_input"):
            v = number(p)
            if v is not None:
                label = read(d / (p.name.replace("_input", "_label"))) or p.stem
                result[name + " " + label] = v / 1e6
        for p in d.glob("temp*_input"):
            v = number(p)
            if v is not None:
                label = read(d / (p.name.replace("_input", "_label"))) or p.stem
                if -30 <= v / 1000 <= 150:
                    result[name + " " + label + " °C"] = v / 1000
    return result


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
        if not d.name.isdecimal() or not (read(d / "comm") or "").startswith("ffmpeg"):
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
        result[f[2]] = tuple(map(int, (f[3], f[5], f[6], f[7], f[9], f[10], f[12], f[13])))
    return result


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
    if not total or available is None:
        raise RuntimeError("Host memory statistics unavailable")
    services = service_data()
    energies = rapl()
    disks = disk_data()
    count, threads, rss, groups = ffmpeg_data()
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
           "sensors": hwmon(), "services": {}, "disks": {}}
    ram_profile = profile()
    row["ram_w"] = ram_profile["watts"]
    if prev and 0 < dt <= 180:
        changes = [a-b for a,b in zip(ticks, prev["ticks"])]
        sum_ticks = sum(changes)
        if sum_ticks > 0 and all(x >= 0 for x in changes):
            row["cpu"] = 100 * (sum_ticks - changes[3] - changes[4]) / sum_ticks
            row["iowait"] = 100 * changes[4] / sum_ticks
        for core, key in ((False, "package"), (True, "core")):
            wh = delta_energy(energies, prev["energy"], dt, core)
            if wh is not None:
                row[key + "_wh"] = wh
                row[key + "_w"] = wh * 3600 / dt
        if row["ram_w"] is not None:
            row["ram_wh"] = row["ram_w"] * dt / 3600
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
    return row


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS samples(ts REAL PRIMARY KEY, payload TEXT NOT NULL)")
    return db


def worker():
    global HARDWARE
    try:
        HARDWARE = get_hardware()
    except Exception:
        LOGGER.exception("System analysis hardware discovery failed")
    last_cleanup = 0
    while not STOP.is_set():
        begin = time.monotonic()
        try:
            row = sample()
            with connect() as db:
                db.execute("INSERT OR REPLACE INTO samples VALUES (?,?)",
                           (row["ts"], json.dumps(row, allow_nan=False, separators=(",",":"))))
                if row["ts"] - last_cleanup > 86400:
                    db.execute("DELETE FROM samples WHERE ts < ?", (row["ts"]-RANGES["90d"],))
                    last_cleanup = row["ts"]
        except Exception:
            LOGGER.exception("System analysis sample failed")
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


class RamProfile(BaseModel):
    watts: float | None = Field(default=None, ge=0, le=200, allow_inf_nan=False)


def install(app, require_auth):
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

    @app.get("/api/system-analysis")
    def history(request: Request, period: str = "24h"):
        require_auth(request)
        if period not in RANGES:
            raise HTTPException(400, "Invalid period")
        cutoff = time.time() - RANGES[period]
        # Stream records to keep RAM bounded even for a 90-day history.
        points, batch = [], []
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

        with connect() as db:
            total_rows = db.execute("SELECT COUNT(*) FROM samples WHERE ts >= ?", (cutoff,)).fetchone()[0]
            step = max(1, math.ceil(total_rows/180))
            for (payload,) in db.execute("SELECT payload FROM samples WHERE ts >= ? ORDER BY ts",(cutoff,)):
                row = json.loads(payload)
                latest = row
                if start is None:
                    start = row["ts"]
                count += 1
                coverage += row.get("dt",0)
                accumulate(stats,row,METRICS)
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
        try:
            tariff = json.loads((CACHE/"energy_tariff.json").read_text())
        except (OSError,ValueError):
            tariff = {}
        return {"hardware":HARDWARE,"profile":profile(),"latest":latest,
                "count":count,"start":start,"summary":finish(stats),
                "history":points,"totals":totals,"services":{k:finish(v) for k,v in svc.items()},
                "tariff":tariff,"coverage_seconds":coverage}

    @app.put("/api/system-analysis/ram-profile")
    def save_profile(payload: RamProfile, request: Request):
        require_auth(request)
        with LOCK:
            tmp = PROFILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"watts":payload.watts}, allow_nan=False))
            tmp.replace(PROFILE)
        return profile()
