"""Log issued operations, never infer a physical transition. No disk polling."""
import logging
import sqlite3
import time
from pathlib import Path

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
            return {"count":count,"wakes":wakes,"events":rows}
        finally:
            db.close()
    except (OSError,sqlite3.Error):
        return {"error":True,"events":[]}
