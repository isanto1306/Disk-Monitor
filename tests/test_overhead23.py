import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import stability as s
import system_analysis as analysis


class Overhead(unittest.TestCase):
    def test_dashboard(self):
        load = Mock(return_value={"available": True})
        with patch.object(s, "_cache", {}), patch.object(s, "_backoff", 0), patch.object(s.time, "monotonic") as clock:
            for now in range(60):
                clock.return_value = now
                s.cached(("state", "test"), load)
            self.assertEqual(load.call_count, 4)
            s._backoff = 200
            clock.return_value = 89
            s.cached(("state", "test"), load)
            self.assertEqual(load.call_count, 4)
            s.invalidate(("state", "test"))
            s.cached(("state", "test"), load)
            self.assertEqual(load.call_count, 5)

    def test_transactions(self):
        with TemporaryDirectory() as tmp, patch.object(analysis, "DB", Path(tmp)/"test.db"), patch.object(s, "latest", None):
            prev = {}
            root = Path(tmp)
            with patch.object(s, "written", side_effect=[100, 10, 4106, 4106, 6154, 8292]):
                s.record({"dt":0}, prev, None, root, root)
                for table in ("samples","bursts"):
                    with s.transaction(table), analysis.connect() as db:
                        db.execute("INSERT INTO "+table+" VALUES (?,?)",(1,"{}"))
                    db.close()
                row = {"dt":60,"ts":120}
                s.record(row, {}, prev, root, root)
            log = s.Summary()
            log.add({"ts":60,"stability":{"self":[2,1,3]}})
            log.add(row)
            self.assertEqual(log.result()["writes"], [[8192,1],[4096,1],[2048,1]])
            with analysis.connect() as db:
                self.assertEqual(db.execute("SELECT payload FROM samples").fetchone(), ("{}",))
            db.close()

    def test_unavailable(self):
        self.assertIsNone(s.delta(None, 100))
        self.assertIsNone(s.delta(500, 100))
        self.assertEqual(s.delta(500, 500), 0)
