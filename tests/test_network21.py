import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import network_drives as nd, io_diagnosis as diag

RAW=r"""0 session 0 share reconnects
Total time spent processing by command. Time units are jiffies (1000 per second)
  SMB3 CMD      Number  Total Time      Fastest Slowest
  8             2091244 1153672512              0       8992
  9             43354   3579667         0       2721
  372769 slow responses from nas for command 8
  34 slow responses from nas for command 9

1) \\nas\video
SMBs: 188 since 2026-12-13 14:36:10 UTC
Bytes read: 0  Bytes written: 0
Reads: 0 total 0 failed
Writes: 0 total 0 failed
2) \\nas\Multimedia
SMBs: 4218289 since 2026-12-13 07:13:10 UTC
Bytes read: 6935045390151  Bytes written: 181360853052
Closes: 578187 total 11 failed
Reads: 2091244 total 6 failed
Writes: 43354 total 0 failed
"""
class Remote(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for folder in ("1","42/fdinfo","fs/cifs","module/cifs/parameters"):
            (self.root/folder).mkdir(parents=True)
        self.stats=self.root/"fs/cifs/Stats"
        self.stats.write_text(RAW)
        (self.root/"module/cifs/parameters/slow_rsp_threshold").write_text("1")
        lines=["%d 0 0:%d / /%s/nas/%s rw - cifs //nas/%s rw\n"%(j*8+i,i,p,name,name)
              for j,p in enumerate(("media","DATA/.media","var/lib/casaos_data/.media"))
              for i,name in enumerate(("Multimedia","video","photo","surveillance","music","Mix","Bilder","Dokumente"),1)]
        (self.root/"1/mountinfo").write_text("".join(lines)+"40 0 0:42 / /test ro - nfs4 nas:/test ro\n")
        (self.root/"42/mountinfo").write_text("11 0 0:1 / /multimedia ro - cifs //nas/Multimedia ro\n")
        (self.root/"42/fdinfo/3").write_text("pos:\t10\nmnt_id:\t11\n")
        (self.root/"42/stat").write_text("42 (test) "+"0 "*19+"5")
        self.prev={}
    def sample(self):
        cur=dict(network_pids={"plex":self.root/"42"},driveCandidates=[(10,self.root/"42","Plex Transcoder","plex","5",True)])
        out=nd.collect(self.root,self.root,cur,self.prev,dict(dt=60))
        self.prev=cur
        return out
    def test_passive(self):
        before=Path.open
        def guarded(path,*args,**kw):
            self.assertTrue(path.is_relative_to(self.root))
            return before(path,*args,**kw)
        with patch.object(Path,"open",guarded):
            v=self.sample()
        self.assertEqual(len(v["drives"]),9)
        self.assertEqual(v["drives"][0]["opened"],["plex"])
        self.assertIsNone(v["drives"][0]["volume"])
        self.assertEqual(v["drives"][-1]["proto"],"NFS")
        self.assertEqual(v["stats"]["readMax"],8992)
        self.assertEqual(v["stats"]["threshold"],1)
    def test_deltas(self):
        self.sample()
        self.stats.write_text(RAW.replace("90151","90251").replace("53052","53055").replace("372769","372770").replace("2091244","2091246").replace("1153672512","1153674012").replace("6 failed","7 failed").replace("0 share","2 share"))
        out=self.sample()
        self.assertEqual(out["drives"][0]["volume"],[100,3,1])
        self.assertEqual(out["stats"]["readSlow"],1)
        self.assertEqual(out["stats"]["readTime"],1500)
        self.assertEqual(out["stats"]["tree"],2)
        r=dict(ts=100,dt=60,netDrives=out,activity=dict(ready=True,event=True,changes=[],top=[["cifsd","1","—",5,0]],diagnosis=dict(workers=[["plex","Plex Transcoder","42",10,10,10,"analysis"]])))
        s=nd.Summary()
        s.add(r)
        self.assertEqual(s.result()["drives"][0]["plex"],1)
        d=diag.Summary()
        d.add(r)
        e=d.result()["episodes"][0]
        self.assertEqual(e["remote"],[("//nas/Multimedia",1)])
        self.assertTrue({"slow","cifs","smb","analysis"}<=set(e["context"]))
        self.stats.write_text(RAW)
        self.assertIsNone(self.sample()["drives"][0]["volume"])
    def test_missing(self):
        self.sample()
        self.stats.unlink()
        self.assertEqual(self.sample()["stats"],{})
        self.stats.write_text(RAW)
        self.assertIsNone(self.sample()["drives"][0]["volume"])
