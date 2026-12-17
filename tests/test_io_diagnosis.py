import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import io_diagnosis as diag


class DiagnosisTest(unittest.TestCase):
    def test_handles_and_privacy(self):
        with tempfile.TemporaryDirectory() as root:
            pid=Path(root)/"21"
            (pid/"fdinfo").mkdir(parents=True)
            (pid/"stat").write_text("21 (Plex Media Scan) D "+"0 "*18+"1234")
            (pid/"mountinfo").write_text("42 1 0:27 / /privateMovies rw - fuse.mergerfs data rw\n")
            fd=pid/"fdinfo/6"
            fd.write_text("pos: 235\nmnt_id:\t42\n")
            c=diag.Capture({}, {})
            c.observe(pid,("21","1234","plex"),"Plex Media Scan","Docker abc","D","rchar: 9\nwchar: 8",(300,100))
            changes=[["sdi","mergerfs.service",9000000,0]]
            self.assertFalse(c.finish([])["clients"])
            result=c.finish(changes)
            self.assertEqual(result["clients"],[["Docker abc","Plex Media Scan"]])
            self.assertNotIn("privateMovies",json.dumps(result))
            self.assertEqual(result["groups"][0][1:6],["Plex Media Scanner",1,1,300,100])
            fd.write_text("mnt_id: 43")
            self.assertFalse(c.finish(changes)["clients"])
            self.assertEqual(diag.tool("movies-ffprobe"),"ffprobe")
            self.assertEqual(diag.tool("MediaInfo"),"mediainfo")
            self.assertEqual(diag.tool("ffmpeg"),"ffmpeg")

    def test_episodes(self):
        s=diag.Summary()
        s.add({})
        k="zimaos-movies.service"
        for ts in (100,160,400):
            a=dict(ready=True,event=True,changes=[["sdi","mergerfs.service",3000000,0]],
                   waiting=[["movies","123",k],["movies","124",k]],top=[],
                   diagnosis=dict(groups=[[k,"ffmpeg",3,1,250,0,1]],clients=[[k,"movies"]]))
            s.add(dict(ts=ts,dt=60,activity=a,disks={"sdi":{"busy_pct":99}},
                       network={"peers":[["10.0.0.3","lan","in","Plex",1,2000]]}))
        result=s.result()
        rows=[e for e in result["episodes"] if e["kind"]=="io"]
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1]["seconds"],120)
        self.assertEqual(rows[1]["blocked"][0][-1],2)
        self.assertEqual(rows[1]["candidates"][0],["sdi","mergerfs.service",2])
        self.assertEqual(rows[1]["peers"][0][1],4000)
        self.assertEqual(result["tools"][0][4],750)


if __name__=="__main__":
    unittest.main()
