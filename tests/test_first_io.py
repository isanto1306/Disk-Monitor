"""Simulated counters only. No real device access."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import wake_audit as w


class FirstIO(unittest.TestCase):
    def test_one_event_per_transition_and_minute_pattern(self):
        self.sample(0,0)
        w.standby("sda","ACTIVE")
        events=[]
        for t in range(1,601):
            w.standby("sda","STANDBY")
            e=self.sample(t,t//60)
            if e:
                events.append(e)
        self.assertEqual(len(events),1)
        self.assertTrue(events[0]["transition"])
        self.assertEqual(w.summary(events,0)[0]["period"],60)
        w.standby("sda","ACTIVE")
        w.standby("sda","STANDBY")
        self.assertTrue(self.sample(601,11)["transition"])
        w.standby("sda","ACTIVE")
        w.standby("sda","STANDBY")
        w.standby("sda","ACTIVE")
        self.assertIsNone(self.sample(602,12))

    def test_history(self):
        rows=[dict(ts=t,device="sdi",status="STANDBY",sources=[["mergerfs.service","","group",None,None]]) for t in (0,59,120,180)]
        r=w.summary(rows,0)[0]
        self.assertEqual((r["legacy"],r["transitions"],r["period"]),(4,0,60))
        self.assertIsNone(w.cadence([0,5,10,15]))
        self.assertIsNone(w.cadence([0,25,103,145]))

    def test_merger_hint(self):
        with tempfile.TemporaryDirectory() as root:
            proc=Path(root)
            pid=proc/"9"
            (pid/"fdinfo").mkdir(parents=True)
            (pid/"mountinfo").write_text("12 2 0:1 / /private rw - fuse.mergerfs mergerfs rw")
            (pid/"fdinfo/3").write_text("mnt_id: 12")
            (pid/"comm").write_text("photos")
            (pid/"cgroup").write_text("0::/system.slice/photos.service")
            traffic={"9":{"logical":256}}
            self.assertEqual(list(w.merger_clients(proc,traffic,set())),[["photos.service","photos","client"]])
            (pid/"fdinfo/3").write_text("mnt_id: 11")
            self.assertFalse(list(w.merger_clients(proc,traffic,set())))

    def setUp(self):
        w._states.clear()

    def sample(self,t,n,seq="10"):
        return w.observe("sda",dict(seq=seq,reads=n,writes=0,sectors_read=n*8,sectors_written=0,timestamp=t),t)

    def test_period_summary_and_fast_changes(self):
        with tempfile.TemporaryDirectory() as root, patch.object(w,"DB",Path(root)/"log.db"):
            for i in range(110):
                w.persist(dict(device="sdi",ts=1000+i*120,idle=90,v=16,status="STANDBY",transition=True))
            for ts in (14200,14205,14212):
                w.persist(dict(device="sdi",ts=ts,idle=3,v=17,status="STANDBY",transition=True))
            r=w.history(0)
            x=r["summary"][0]
            self.assertEqual((x["events"],x["transitions"],x["conflict"],x["repeated"]),(113,110,1,2))
            self.assertEqual(len(r["first"]),100)
            self.assertEqual([e["category"] for e in r["first"][:3]],["repeated","repeated","conflict"])
            self.assertEqual(w.history(14200)["summary"][0]["events"],3)
            self.assertFalse(w.history(14213)["first"])

    def test_idle(self):
        for t in range(301):
            self.assertIsNone(self.sample(t,99))
        e=self.sample(301,100)
        self.assertEqual((e["status"],e["read"],e["idle"]),("idle",4096,301))
        self.assertIsNone(self.sample(302,101))
        self.assertIsNone(self.sample(303,102))

    def test_status(self):
        self.sample(0,0)
        w.standby("sda","STANDBY_ESTIMATED")
        self.assertEqual(self.sample(1,1)["status"],"STANDBY_ESTIMATED")
        w.standby("sda","ACTIVE")
        w.standby("sda","STANDBY")
        self.assertEqual(self.sample(2,2)["status"],"STANDBY")
        for t,n,seq in [(3,3,"11"),(4,0,"11"),(100,5,"11")]:
            w.standby("sda","STANDBY")
            self.assertIsNone(self.sample(t,n,seq))

    def test_sources(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            cid="a"*64
            name="Docker "+cid[:12]
            group="system.slice/docker-"+cid+".scope"
            path=p/"fs/cgroup"/group
            path.mkdir(parents=True)
            (path/"io.stat").write_text("8:0 rbytes=4096 wbytes=0")
            (p/"12").mkdir()
            (p/"12/cgroup").write_text("0::/"+group)
            bucket={"sda":{"x":{"pid":12,"last_seen_epoch":999,"process":"ffmpeg","path":"/private"}}}
            prev={(group,path.stat().st_ino):{"8:0":(0,0)}}
            with patch.object(w.io,"baselines",((985,{"8:0":"sda"},prev),)),patch.object(w.io,"last_labels",({name:"plex"},{})),patch.object(w,"DB",p/"log.db"):
                e=w.discover(dict(ts=1000,device="sda",idle=300),p,p,bucket,{})
                self.assertEqual(e["sources"],[[name,"ffmpeg","both","plex",None]])
                self.assertNotIn("/private",str(e))
                with patch.object(w.time,"time",return_value=995):
                    w.record("sda","manual-refresh","dd")
                w.persist(e)
                self.assertEqual(w.history(990)["first"][0]["local"],["manual-refresh","dd"])
                self.assertEqual(w.history(1001)["first"],[])
                e=w.discover(dict(ts=1000,device="sdb",idle=300),p,p,bucket,{})
                self.assertEqual(e["sources"],[])
                (p/"12/cgroup").write_text("0::/system.slice/zimaos-movies.service")
                e=w.discover(dict(ts=1000,device="sda",idle=300),p,p,bucket,{})
                self.assertEqual(e["sources"][0][2],"group")
                self.assertEqual(e["sources"][1][:3],["zimaos-movies.service","ffmpeg","fd"])
                e=w.discover(dict(ts=1200,device="sda",idle=300),p,p,bucket,{})
                self.assertEqual(e["sources"],[])


if __name__=="__main__":
    unittest.main()
