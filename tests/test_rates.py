from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from app import system_analysis as sa


def test_drive_counters():
    with TemporaryDirectory() as tmp, patch.object(sa, "PROC", Path(tmp)):
        assert sa.drive_counters("sda") is None
        (Path(tmp)/"diskstats").write_text(
            "8 1 sda1 1 0 100 0 2 0 99 0 0 0 0\n"
            "8 0 sda 1 0 4096 0 2 0 2048 0 0 0 0\n"
            "259 0 nvme0n1 1 0 8192 0 2 0 4096 0 0 0 0\n")
        assert sa.drive_counters("sda")["read"] == 4096
        assert sa.drive_counters("sda")["write"] == 2048
        assert sa.drive_counters("nvme0n1")["read"] == 8192
        assert sa.drive_counters("sdb") is None


if __name__ == "__main__":
    test_drive_counters()
