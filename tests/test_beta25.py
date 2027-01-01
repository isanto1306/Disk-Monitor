import os
import sys
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
with patch.dict(os.environ,DISK_MONITOR_USERNAME="tester",DISK_MONITOR_PASSWORD="local-only-testing",
                DISK_MONITOR_SESSION_SECRET="local-only-token-for-synthetic-testing-1234567"):
    import main as m
    import stability as s
    import system_analysis as analysis


class Beta25(unittest.TestCase):
    def test_batch(self):
        with TemporaryDirectory() as tmp, patch.object(m,"SMART_HISTORY_DB_FILE",Path(tmp)/"db"), patch.object(m,"power_energy_last_sample",{}):
            m.init_smart_history_db()
            disks=[dict(stable_id=str(i),device="d"+str(i),power_estimate=dict(watts=6,available=True)) for i in range(10)]
            with patch.object(m,"smart_history_connect",wraps=m.smart_history_connect) as connect:
                m.record_energy_batch(disks,600)
                for d in disks:
                    d["power_estimate"]["watts"]=12
                m.record_energy_batch(disks,660)
                self.assertEqual(connect.call_count,2)
            with m.smart_history_connect() as db:
                rows=db.execute("SELECT energy_wh,sample_seconds FROM power_energy_history").fetchall()
                self.assertEqual([tuple(r) for r in rows],[(0.15,60)]*10)
                db.execute("CREATE TRIGGER fail BEFORE INSERT ON power_energy_history WHEN NEW.stable_id='9' BEGIN SELECT RAISE(ABORT,'test'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                m.record_energy_batch(disks,720)
            self.assertEqual(m.power_energy_last_sample["0"]["epoch"],660)
            self.assertEqual(db.execute("SELECT sum(sample_seconds) FROM power_energy_history").fetchone()[0],600)
            db.close()

    def test_discovery(self):
        with patch.object(m,"zimaos_local_storage_base_url",None), patch.object(m,"zimaos_route_last_refresh",0), patch.object(m,"http_get_json",return_value=[dict(path="/v2/local_storage",target="http://localhost")]) as get, patch.object(m.time,"monotonic") as clock:
            for i in range(600):
                clock.return_value=i
                m.discover_zimaos_local_storage()
            self.assertEqual(get.call_count,1)
            for _ in range(10):
                m.discover_zimaos_local_storage(force=True)
            self.assertEqual(get.call_count,2)

    def test_process_names(self):
        with TemporaryDirectory() as tmp,patch.object(analysis,"PROC",Path(tmp)):
            for i,name in enumerate(["ffmpeg","FFmpeg-7","ffmpeg-worker","mediainfo"]):
                p=Path(tmp)/str(i+1)
                p.mkdir()
                (p/"comm").write_text(name)
                (p/"stat").write_text(f"1 ({name}) S 1")
            self.assertEqual(s.brief(Path(tmp))[5:7],[3,1])
            self.assertEqual(analysis.ffmpeg_data()[0],3)

    def test_surge(self):
        def row(ts,n,pressure):
            return dict(ts=ts,dt=60,ffmpeg=n,io_pressure=pressure,iowait=0,
                activity=dict(blocked=0,diagnosis=dict(groups=[["svc","ffmpeg",n,0]]),
                              changes=[["sda","svc",100,200]]),disks={"sda":{"busy_pct":95}})
        log=s.Summary()
        for r in [row(100,1,0),row(160,20,45),row(220,119,90),row(280,1,50),row(340,1,2)]:
            log.add(r)
        event=log.result()["surges"][0]
        self.assertEqual(event[:3],[160,280,340])
        self.assertEqual(event[4],[["sda","svc",900]])
        log.add(row(400,55,80))
        log.add(row(1000,1,0))
        self.assertIsNone(log.result()["surges"][0][2])
