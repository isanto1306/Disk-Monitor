import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import stability as s


class MeterTests(unittest.TestCase):
    def test_skip_identical(self):
        with TemporaryDirectory() as root, patch.object(s, "_saved", {}):
            path = Path(root) / "data.json"
            s.save_cache(path, {"a":1}, "smart")
            with patch.object(Path, "write_bytes", side_effect=AssertionError):
                s.save_cache(path, {"a":1}, "smart")
            s.save_cache(path, {"a":2}, "smart")
            self.assertEqual(path.read_text(), '{"a":2}')
            path.unlink()
            s.save_cache(path, {"a":2}, "smart")
            with patch.object(Path, "write_bytes", side_effect=ValueError):
                with self.assertRaises(ValueError):
                    s.save_cache(path, {"a":2}, "smart", force=True)

    def test_deltas(self):
        with TemporaryDirectory() as tmp, patch.object(s,"latest",None):
            root=Path(tmp)
            prev={}
            s.record({"dt":0},prev,None,root,root)
            with patch.object(s,"written",side_effect=[300,500,None,None]):
                with s.account("energy"):
                    pass
                with s.account("history"):
                    pass
            for index,key in enumerate(s.API_KEYS):
                for _ in range(index+1):
                    s.api_call(key)
            row={"dt":58.5,"ts":100}
            s.record(row,{},prev,root,root)
            log=s.Summary()
            log.add({"ts":40,"dt":60,"stability":{"writes":[999,0,0]}})
            log.add(row)
            rates=log.result()["rates"]
            self.assertEqual(rates[7],[200,58.5])
            self.assertEqual(rates[6],[0,0])
            self.assertEqual(rates[9:],[[n,58.5] for n in range(1,5)])
            self.assertEqual(row["stability"]["self"][2],10)
