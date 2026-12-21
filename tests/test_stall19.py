"""Simulated Linux counters. Neither media nor SMTP are accessed."""
import os
import sys
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import io_activity as io, io_diagnosis as diag, email_notifications as mail


class Stall(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.pid=self.root/"42"
        (self.pid/"fdinfo").mkdir(parents=True)
        (self.pid/"cgroup").write_text("0::/system.slice/docker-"+("1"*64)+".scope")
        self.before={}
        self.ticks=0
        self.n=0

    def poll(self,cpu=100,pos=48,dt=60,start=100,reads=33591296,chars=1072949,ino=99):
        self.n+=1
        self.ticks+=round(cpu*os.sysconf("SC_CLK_TCK")*dt/100)
        fields=["S"]+["0"]*21
        fields[11],fields[19],fields[21]=str(self.ticks),str(start),"1500"
        (self.pid/"stat").write_text("42 (ffmpeg) "+" ".join(fields))
        (self.root/"uptime").write_text(str(10000+60*self.n))
        (self.pid/"io").write_text(f"read_bytes: {reads}\nwrite_bytes: 4096\nrchar: {chars}\nwchar: {44330823+11760*self.n}\n")
        if pos is None:
            (self.pid/"fdinfo/7").unlink(missing_ok=True)
        else:
            (self.pid/"fdinfo/7").write_text(f"pos: {pos}\nmnt_id: 8\nino: {ino}\n")
        now={}
        c=diag.Capture(now,self.before)
        c.configure(self.root,dt)
        now["pids"]=io.tasks(self.root,self.before.get("pids",{}),set(),capture=c)[0]
        self.before=now
        return c.finish([])["stalls"]

    def test_ffmpeg_logging_only(self):
        for _ in range(30):
            self.assertFalse(self.poll())
        stalls=self.poll()
        self.assertEqual(stalls,[["Docker "+"1"*12,"ffmpeg","42",100,1800,"100"]])
        self.assertFalse(self.poll(pos=512))
        s=diag.Summary()
        s.add(dict(ts=1800,activity=dict(diagnosis=dict(stalls=stalls))))
        self.assertEqual(s.result()["stalls"][0][4],1800)

    def test_breaks(self):
        for change in (dict(cpu=79),dict(pos=None),dict(dt=120),dict(start=900),
                       dict(reads=33591300),dict(chars=1072950),dict(ino=100)):
            for _ in range(29):
                self.poll()
            self.assertFalse(self.poll(**change))
            self.assertFalse(self.poll())
            self.before={}

    def test_no_evidence(self):
        for _ in range(32):
            self.assertFalse(self.poll(pos=0))

    def test_mail(self):
        mail._stall_sent.clear()
        mail._stall_retry=0
        cfg=mail._default_config()
        cfg.update(enabled=True,language="de")
        now=time.monotonic()
        row=("Docker x","ffmpeg","42",99.9,1800,"100","immich-server")
        with patch.object(mail,"_smtp_send") as send,patch.object(mail,"_record_send_success"):
            mail._check_stalls(cfg,(now,[row]))
            cfg["notify_ffmpeg_stall"]=True
            mail._check_stalls(cfg,(now-120,[row]))
            mail._check_stalls(dict(cfg,enabled=False),(now,[row]))
            send.assert_not_called()
            mail._check_stalls(cfg,(now,[row]))
            mail._check_stalls(cfg,(now,[row]))
            send.assert_called_once()
            self.assertIn("immich-server",send.call_args.args[2])
            self.assertNotIn("Laufwerk",send.call_args.args[2])
            mail._check_stalls(cfg,(now,[]))
            mail._check_stalls(cfg,(now,[row]))
            self.assertEqual(send.call_count,2)
        mail._stall_sent.clear()
