"""Regression cases for automatic telemetry. No access to physical drives."""
import json
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from app import system_analysis as sa


def test_recovery():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        stop = threading.Event()
        with patch.multiple(sa, SYS=root, PROC=root, CACHE=root, PROFILE=root/'profile',
                            DB=root/'db', HARDWARE={}, PREV=None, STOP=stop, FAILURE=None, STARTED=None):
            api = FastAPI()
            sa.install(api, lambda r: None)
            history = next(r.endpoint for r in api.routes if r.path == "/api/system-analysis")
            def once():
                stop.clear()
                with patch.object(stop, "wait", side_effect=lambda n: stop.set()), patch.object(sa,"get_hardware",return_value={"modules":[]}):
                    sa.worker()
            with patch.object(sa.LOGGER,'exception'):
                once()
            assert history(None)["problem"] == "sampleError"
            (root/"stat").write_text("cpu  10 0 0 100 0 0 0 0")
            (root/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 600 kB")
            (root/"42").mkdir()
            (root/"42/comm").write_bytes(b"bad-name-\\x00" + bytes([255]))
            (root/"pressure").mkdir()
            (root/"pressure/io").write_text("full avg60=nan")
            (root/"diskstats").write_text("8 0 sda 1 0 bad 0 2 0 99 0 0 0 0\n8 1 sdb 1 0 22 0 2 0 99 0 0 0 0")
            hw = root/"class/hwmon/hwmon0"
            hw.mkdir(parents=True)
            (hw/"name").write_text("board")
            (hw/"temp1_input").write_bytes(bytes([255]))
            (hw/"temp2_input").write_text("42000")
            (hw/"power1_input").write_text("N/A")
            (hw/"power1_average").write_text("2500000")
            once()
            result = history(None)
            assert result["count"] == 1 and result["problem"] is None
            row = result["latest"]
            assert row["io_pressure"] is None and row["ram_pct"] == 40
            assert sorted(row["sensors"].values()) == [2.5,42]
            assert list(sa.disk_data()) == ["sdb"]
            json.dumps(result,allow_nan=False)
            with patch.object(sa.time,"monotonic",return_value=sa.STARTED+240), patch.object(sa.time,"time",return_value=time.time()+240):
                assert history(None)["problem"] == "staleError"
            with patch.object(sa,"DB",root/"missing/db"),patch.object(sa.LOGGER,"exception"):
                once()
                assert sa.FAILURE == "cacheError"
                try:
                    history(None)
                except HTTPException as error:
                    assert error.status_code == 503 and error.detail == "cacheError"
                else:
                    raise AssertionError()
            once()
            assert history(None)["problem"] is None


if __name__ == "__main__":
    test_recovery()
    print("Recovery OK")
