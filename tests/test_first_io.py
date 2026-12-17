"""Simulated counters only. No real device access."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import wake_audit as w


class FirstIO(unittest.TestCase):
    def setUp(self):
        w._states.clear()

    def sample(self,t,n,seq="10"):
        return w.observe("sda",dict(seq=seq,reads=n,writes=0,sectors_read=n*8,sectors_written=0,timestamp=t),t)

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
