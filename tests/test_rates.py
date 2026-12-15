"""Safety and measurement checks for the manual speed test."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI, HTTPException
from app import benchmark as bench


def test_confirmation():
    app=FastAPI()
    bench.install(app,lambda r:None)
    start=app.routes[-1].endpoint
    req=type("Request",(),{"headers":{}})()
    payload=bench.TestRequest(device="sda",sequence="4",confirmed=False)
    with patch.object(bench,"run_test") as run:
        for confirmed,headers in [(True,{}),(False,{"x-disk-monitor-test":"confirmed"})]:
            payload.confirmed=confirmed
            req.headers=headers
            try:
                start(req,payload)
            except HTTPException as e:
                assert e.status_code==403
            else:
                raise AssertionError()
        run.assert_not_called()
        payload.confirmed=True
        start(req,payload)
        run.assert_called_once()
        assert not payload.write


def test_mappings():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        base=root/"block/sda"
        base.mkdir(parents=True)
        (base/"diskseq").write_text("5")
        (base/"sda1").mkdir()
        (base/"sda1/partition").touch()
        part=root/"class/block/sda1"
        (part/"holders").mkdir(parents=True)
        (part/"dev").write_text("8:1")
        with patch.object(bench,"SYS",root),patch.object(bench,"HOST",root):
            assert bench.identity("sda","5")==base
            for name,seq in [("sda","4"),("../sda","5"),("sda1","5")]:
                try:
                    bench.identity(name,seq)
                except HTTPException:
                    continue
                raise AssertionError()
            (root/"mountinfo").write_text("1 2 8:1 / /media/test rw - ext4 /dev/sda1 rw\n2 2 9:0 / /media/raid rw - ext4 /dev/md0 rw\n")
            assert list(bench.data_mount(base))==[("/media/test","1")]
            (part/"holders/md0").touch()
            assert not list(bench.data_mount(base))


if __name__=="__main__":
    test_confirmation()
    test_mappings()
    print("Safety checks OK")
