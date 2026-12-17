"""Simulated sysfs and procfs only. No actual storage commands."""
import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
with patch.dict(os.environ,DISK_MONITOR_USERNAME="testuser",DISK_MONITOR_PASSWORD="pass-for-local-tests",
                DISK_MONITOR_SESSION_SECRET="test-secret-only-for-local-sandbox-1234567"):
    import main as m
    import entrypoint as ep
    import wake_audit as audit


class Standby(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.disk=self.root/"sda"
        self.disk.mkdir()
        (self.disk/"diskseq").write_text("101")
        (self.disk/"stat").write_text("90 0 100 0 0 0 0 0 0 0 0")
        for p in (patch.multiple(m,SYS_BLOCK=self.root,previous_stats={},disk_activity={},
                                 smart_cache={},usb_runtime_power_state={},storage_usage_cache={}),
                  patch.object(audit,"DB",self.root/"audit.db"),
                  patch.object(m,"save_disk_activity_state"),patch.object(m,"get_disk_type",return_value="HDD"),
                  patch.object(m,"get_devices",return_value=[("sda",self.disk)]),
                  patch.object(m,"get_device_transport",return_value="usb"),
                  patch.object(m,"run_command",side_effect=AssertionError("unexpected command")),
                  patch.object(m,"get_zimaos_standby",side_effect=AssertionError("unexpected probe")),
                  patch.object(m,"get_smartctl_power_state",side_effect=AssertionError("unexpected probe"))):
            p.start()
            self.addCleanup(p.stop)

    def simulate_io(self):
        m.update_disk_activity("sda",self.disk)
        self.assertFalse(m.fresh_block_io("sda"))
        (self.disk/"stat").write_text("91 0 150 0 0 0 0 0 0 0 0")
        m.update_disk_activity("sda",self.disk)
        self.assertTrue(m.fresh_block_io("sda"))

    def test_setup_then_restart(self):
        marker=self.root/"marker"
        with patch.object(ep,"CACHE_WAS_EMPTY_AT_PROCESS_START",True),patch.object(ep,"FIRST_START_SMART_CHECK_FILE",marker),patch.object(asyncio,"sleep",AsyncMock()),patch.object(m,"smart_full_check_worker") as worker,patch.object(m,"get_smart_full_check_state",return_value={"results":[{"device":"sda","success":True}]}),patch.object(ep,"seed_first_run_storage_usage",AsyncMock(return_value={"available":True})) as seed:
            asyncio.run(m.run_startup_smart_check())
            self.assertTrue(marker.exists())
            seed.assert_awaited_once()
            m.disk_activity["sda"]={"status":"ACTIVE"}
            asyncio.run(m.run_startup_smart_check())
            worker.assert_called_once_with("first-install")
            m.run_command.assert_not_called()
            m.get_smartctl_power_state.assert_not_called()

    def test_cmd_log(self):
        m.get_device_transport.return_value="ata"
        with patch.object(m,"get_zimaos_standby",side_effect=[{"available":True,"standby":True},{"available":True,"standby":False}]),patch.object(m,"run_command",return_value={"returncode":0}) as cmd, patch.object(time,"sleep"):
            m.wake_disk_for_smart("sda","first-install")
            self.assertEqual(cmd.call_args.args[0][0],"dd")
            self.assertEqual(audit.history(0)["wakes"],1)
            self.assertEqual(audit.history(0)["events"][0][2],"first-install")
            self.assertEqual(audit.history(time.time()+60)["count"],0)

    def test_full_check_reasons(self):
        for reason in ("first-install","full-check"):
            with patch.object(m,"wake_disk_for_smart",return_value={}) as wake,patch.object(m,"read_smart_now",return_value={"health":"OK"}) as smart,patch.object(m,"save_smart_full_check_state"),patch.object(m,"update_smart_full_check_state"),patch.object(m,"manual_awake_until",{}):
                m.smart_full_check_worker(reason)
                wake.assert_called_once_with("sda",reason)
                smart.assert_called_once_with("sda",reason)

    def test_active_only(self):
        disk={"device":"sda","type":"HDD","current_access":["file"],"activity":{"status":"ACTIVE"}}
        self.assertFalse(m.can_refresh_filesystem_usage_without_wake([disk]))
        self.simulate_io()
        self.assertTrue(m.can_refresh_filesystem_usage_without_wake([disk]))
        self.assertFalse(m.can_refresh_filesystem_usage_without_wake([disk,dict(disk,device="sdb")]))
        m.update_disk_activity("sda",self.disk)
        self.assertFalse(m.can_refresh_filesystem_usage_without_wake([disk]))
        with patch("os.statvfs") as stat:
            m.get_filesystem_usage_for_mount("/media/test",[disk],"test",False)
            stat.assert_not_called()

    def test_usb_bridge_rejects(self):
        m.smart_cache["sda"]={"health":"OK"}
        self.simulate_io()
        for code in (2,3):
            with patch.object(m,"run_command",return_value={"returncode":code,"output":"unavailable"}) as command:
                self.assertIsNone(m.read_smart_now("sda","automation-natural-wake"))
                command.assert_called_once()
                self.assertIn("standby,2,3",command.call_args.args[0])
                self.assertEqual(m.smart_cache["sda"],{"health":"OK"})
        (self.disk/"diskseq").write_text("102")
        self.assertFalse(m.fresh_block_io("sda"))
        self.assertFalse(m.hdd_is_confirmed_awake_for_automation("sda",self.disk)[0])

    def test_usb_misclassified(self):
        for kind in ("SSD","FLASH","HDD","UNKNOWN"):
            self.assertFalse(m.get_smart_data("sda",kind,{"status":"IDLE"})["available"])
            self.assertFalse(m.can_refresh_filesystem_usage_without_wake([{"device":"sda","type":kind}]))
        m.run_command.assert_not_called()

    def test_fd_passive(self):
        (self.root/"fd").mkdir()
        (self.root/"fdinfo").mkdir()
        (self.root/"fd/8").symlink_to("/nonexistent/movies")
        (self.root/"mountinfo").write_text("14 1 8:1 / /media/test rw - ext4 /dev/sda1 rw")
        (self.root/"fdinfo/8").write_text("mnt_id:\t14")
        with patch("os.stat",side_effect=AssertionError("stat target")):
            result=m.get_process_fd_targets(self.root,{os.makedev(8,1):["sda"]},{})
        self.assertIn("sda",result)


if __name__=="__main__":
    unittest.main()
