import json
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import io_activity, io_diagnosis, system_analysis

def sample(ts,mode="analysis"):
    return dict(ts=ts,dt=60,io_pressure=35,iowait=10,activity=dict(
        changes=[],ready=True,event=True,groups=1,hints={},top=[],waiting=[],blocked=0,
        diagnosis=dict(workers=[["docker","Plex Transcoder","123",30,10,10,mode]])))

class Peaks(unittest.TestCase):
    def test_long_range(self):
        d=io_diagnosis.Summary()
        a=io_activity.Summary()
        for i in range(499):
            r=sample(1700000000+i*1200)
            r["activity"]["changes"]=[["sda","mergerfs.service",2000000,0]]
            d.add(r)
            a.add(r)
        episodes=[e for e in d.result()["episodes"] if e["kind"]=="io"]
        self.assertEqual(len(episodes),499)
        self.assertEqual(episodes[-1]["start"],1700000000)
        self.assertEqual(len(a.events),250)
        self.assertEqual(len(a.older),249)
        self.assertEqual(a.result()["older"][-1][0],1700000000)

    def test_night_and_transfer(self):
        d=io_diagnosis.Summary("Europe/Berlin")
        ts=datetime(2026,12,25,5,59,tzinfo=ZoneInfo("Europe/Berlin")).timestamp()
        d.add(sample(ts))
        d.add(sample(ts+60,"stream"))
        d.add(sample(ts+120))
        r=sample(ts+180,"unknown")
        r["activity"]["changes"]=[["sda","icewhale-files.service",20000000,0],
                                 ["sdb","icewhale-files.service",0,20000000]]
        d.add(r)
        d.add(sample(ts+240,"unknown"))
        day,night=d.result()["days"]["2026-12-25"]
        self.assertEqual((day["peaks"],day["maintenance"],day["copy"],day["unknown"]),(3,0,1,1))
        self.assertEqual((night["peaks"],night["maintenance"],night["stream"]),(2,1,1))
        self.assertEqual(d.result()["episodes"][0]["context"]["transcode"],5)

    def test_cached_peak(self):
        from fastapi import FastAPI
        app=FastAPI()
        checks=[]
        system_analysis.install(app,checks.append)
        route=next(r.endpoint for r in app.routes if r.path=="/api/system-analysis/peak")
        ts=time.time()-86400
        with TemporaryDirectory() as folder,patch.object(system_analysis,"DB",str(Path(folder)/"test.db")):
            with system_analysis.connect() as db:
                db.execute("INSERT INTO samples VALUES (?,?)",(ts,json.dumps(sample(ts))))
            self.assertEqual(route("check",ts)[:3],[ts,35,10])
            self.assertEqual(checks,["check"])
