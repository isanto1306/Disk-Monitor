import os
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
with patch.dict(os.environ,DISK_MONITOR_USERNAME="tester",DISK_MONITOR_PASSWORD="local-only-testing",
                DISK_MONITOR_SESSION_SECRET="local-only-token-for-synthetic-testing-1234567"):
    import main
    import stability as s
    import email_notifications as mail
    import io_diagnosis as diag


def point(ts,mi=0,ff=1,blocked=0,boot=None):
    k="icewhale-files.service"
    groups=[[k,"mediainfo",mi,mi,0,0,0],[k,"ffmpeg",ff,0,0,0,0]]
    return dict(ts=ts,dt=60,stability={"boot":boot},ffmpeg=ff,activity={"blocked":blocked,"diagnosis":{"groups":groups}})


class Stability(unittest.TestCase):
    def setUp(self):
        s._cache.clear()
        s._backoff=0

    def test_december28(self):
        log=s.Summary()
        for i in range(34):
            log.add(point(i*60))
        log.add(point(2040,387,13,396))
        log.add(dict(point(2100,256,157,302),ram_pct=86,iowait=87.8,ffmpeg=158))
        log.add(point(2706,0,0))
        data=log.result()
        end,ts,reboot,before=data["incidents"][0]
        self.assertEqual((end,ts,reboot,len(before)),(2100,2706,False,31))
        self.assertEqual(data["maxima"][0][2:],[387,2040,387,2040])
        self.assertEqual(before[-1][9],158)
        self.assertIn("growth",before[-2][1])
        self.assertIn("io",before[-1][1])
        self.assertEqual(data["count"],2)

    def test_restart(self):
        summary=s.Summary()
        summary.add(point(100,boot="1"))
        summary.add(point(160,boot="2"))
        self.assertTrue(summary.result()["incidents"][0][2])

    def test_load_and_timer(self):
        val=Mock(return_value={"available":True})
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(lambda i:s.cached("timer",val),range(120)))
        self.assertEqual(val.call_count,1)
        with patch.object(s.time,"monotonic",return_value=time.monotonic()+70):
            s._backoff=time.monotonic()+100
            s.cached("timer",val)
            self.assertEqual(val.call_count,1)
            s.change_timer(lambda:None)()
            s.cached("timer",val)
            self.assertEqual(val.call_count,2)

    def test_dashboard_only(self):
        with patch.object(main,"discover_zimaos_local_storage",return_value="http://localhost"),patch.object(main,"http_get_json",return_value={"standby":True}) as get:
            for i in range(5):
                main.check_power_state("sda","HDD",{},transport="ata")
            self.assertEqual(get.call_count,1)
            main.get_zimaos_standby("sda")
            self.assertEqual(get.call_count,2)
            main.check_power_state("sda","HDD",{},transport="ata")
            self.assertEqual(get.call_count,3)

    def test_version(self):
        with patch.object(main,"urlopen") as url:
            url.return_value.__enter__.return_value.read.return_value=b'{}'
            main.http_get_json("http://localhost")
            self.assertEqual(url.call_args.args[0].get_header("User-agent"),"Disk-Monitor/"+main.app.version)

    def test_mail(self):
        snapshot=(time.monotonic(),["blocked"],158,302,86,[("icewhale-files.service",413)])
        cfg={"enabled":True}
        with patch.object(mail,"_send_event",return_value=True) as send,patch.object(mail,"_resolve_language",return_value="de"),patch.object(mail,"_overload_active",False),patch.object(mail,"_overload_retry",0):
            mail._check_overload(cfg,snapshot)
            send.assert_not_called()
            cfg["notify_overload"]=True
            for i in range(3):
                mail._check_overload(cfg,snapshot)
            send.assert_called_once()

    def test_burst(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"42").mkdir()
            (root/"42/stat").write_text("42 (mediainfo) D 1")
            (root/"meminfo").write_text("MemTotal: 100 kB\nMemAvailable: 14 kB")
            self.assertEqual(s.brief(root)[1:],[86,None,None,1,0,1,0])

    def test_counters_above_detail_cap(self):
        capture=diag.Capture({}, {})
        fields=["D"]+["0"]*22
        for i in range(387):
            capture.worker(None,(str(i),"5","service"),"mediainfo","service",fields)
        self.assertEqual(capture.finish([])["owners"][0][1:3],[387,387])

    def test_api_history(self):
        import system_analysis as sa
        import json
        from fastapi import FastAPI
        app=FastAPI()
        sa.install(app,lambda r:None)
        history=next(r.endpoint for r in app.routes if r.path=="/api/system-analysis")
        now=time.time()-1000
        with TemporaryDirectory() as tmp,patch.object(sa,"DB",str(Path(tmp)/"s.db")),patch.object(sa.io_activity,"container_names",return_value={}):
            with sa.connect() as db:
                for r in (point(now,387,13,396,"before"),point(now+606,boot="after")):
                    r.update(services={},disks={},ram_wh=None,io_pressure=35,cpu=5,iowait=30)
                    r["activity"].update(ready=True,event=True,groups=1,hints={},top=[],waiting=[],changes=[])
                    db.execute("INSERT INTO samples VALUES (?,?)",(r["ts"],json.dumps(r)))
                db.execute("INSERT INTO bursts VALUES (?,?)",(now+10,json.dumps([now+10,86,0,66,302,158,256,0])))
            result=history(None,report_zone="Europe/Berlin")
            json.dumps(result,allow_nan=False)
            self.assertEqual(result["count"],2)
            self.assertTrue(result["stability"]["incidents"][0][2])
            self.assertEqual(result["stability"]["rapid"][0][5],158)
