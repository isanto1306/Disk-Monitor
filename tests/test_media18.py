"""Synthetic kernel counters and fake process directories only."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import io_activity as io, io_diagnosis as diag, wake_audit as wake


class Media(unittest.TestCase):
    def test_worker(self):
        with tempfile.TemporaryDirectory() as root:
            proc=Path(root)
            pid=proc/"42"
            pid.mkdir()
            (pid/"io").write_text("read_bytes: 4096\nwrite_bytes: 8192")
            (pid/"cgroup").write_text("0::/system.slice/docker-"+("1"*64)+".scope")
            (proc/"uptime").write_text("200.0 0")
            hz=os.sysconf("SC_CLK_TCK")
            old={}
            for start,ticks,expected in [(100,10,None),(100,40,50.0),(150,50,None)]:
                cur={}
                f=["S"]+["0"]*21
                f[11],f[19],f[21]=str(hz*ticks),str(hz*start),"1024"
                (pid/"stat").write_text("42 (ffmpeg) "+" ".join(f))
                c=diag.Capture(cur,old)
                c.configure(proc,60)
                io.tasks(proc,{},set(),capture=c)
                row=c.finish([])["workers"][0]
                self.assertEqual(row[:4],["Docker "+"1"*12,"ffmpeg","42",expected])
                self.assertEqual(row[4],os.sysconf("SC_PAGE_SIZE")/1024)
                self.assertEqual(row[5],200-start)
                old=cur

    def test_modes(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            for args,result in [(["-f","null"],"analysis"),(["-f","segment","-segment_time","4"],"stream"),(["-f","segment"],"unknown"),([],"unknown")]:
                (p/"cmdline").write_bytes("\0".join(["Plex Transcoder","/private/token",*args]).encode())
                self.assertEqual(diag.plex_mode(p),result)

    def test_photo_and_peak(self):
        s=diag.Summary()
        for i in range(5):
            s.add(dict(ts=100+i*60,dt=60,activity=dict(ready=True,event=True,
                changes=[["md0","zimaos-photos.service",0,100+i]],
                top=[["app","1","service",3,4]],diagnosis=dict(workers=[["plex","Plex Transcoder","1",i,23,360,"stream"]]))))
        result=s.result()
        self.assertEqual(result["photos"],[["md0",510,5,104,340,5,1]])
        e=result["episodes"][0]
        self.assertEqual(e["modes"][0][-3:],[5,4,23])
        self.assertEqual(e["process_io"][0][-1],35)

    def test_minute_hints(self):
        wake._states.clear()
        self.addCleanup(wake._states.clear)
        cache={"sdi":{"x":{"process":"reader","path":"/private","last_seen_epoch":1}}}
        for t in range(301):
            if t<300:
                cache["sdi"]["x"]["last_seen_epoch"]=t
            n=t//60
            wake.observe("sdi",dict(seq="A",timestamp=t,reads=n,writes=0,sectors_read=n,sectors_written=0),t,
                         lambda:wake.burst_sources("sdi",t,cache,{}))
        x=wake.summary([],0)[0]
        self.assertEqual((x["period"],x["matched"],x["related"]),(60,4,[("reader",4)]))
        self.assertNotIn("/private",str(x))
        self.assertFalse(wake.burst_sources("sdi",310,cache,{}))
