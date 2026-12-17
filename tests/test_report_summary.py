import sys
import unittest
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.report_summary import Report,copy_hint,MIN_TRANSFER


class ReportTest(unittest.TestCase):
    def test_dst(self):
        for month,day,hours in [(3,29,5),(10,25,7),(12,17,6)]:
            zone=ZoneInfo("Europe/Berlin")
            lo=datetime(2026,month,day,tzinfo=zone).timestamp()
            hi=datetime(2026,month,day,6,tzinfo=zone).timestamp()
            self.assertEqual(Report(lo,hi,"Europe/Berlin").result()["night"],3600*hours)
            self.assertEqual(Report(hi,hi+60,"Europe/Berlin").result()["night"],0)

    def test_missing_and_overlap(self):
        s=Report(0,600,"UTC")
        for ts,dt in [(30,60),(60,60),(300,240),(360,60)]:
            s.add({"ts":ts,"dt":dt,"cpu":5})
        result=s.result()
        self.assertEqual(result["cover"]["system"],120)
        self.assertEqual(result["cover"]["night_cpu"],120)
        self.assertNotIn("tcp",result["cover"])

    def test_transfer(self):
        k="icewhale-files.service"
        rows=[["sda",k,MIN_TRANSFER,0],["sdb",k,0,MIN_TRANSFER]]
        a=dict(changes=rows,event=True)
        self.assertEqual(copy_hint(a,{}),("sda","sdb",MIN_TRANSFER))
        self.assertIsNone(copy_hint(dict(changes=[["sda",k,MIN_TRANSFER,MIN_TRANSFER]]),{}))
        self.assertIsNone(copy_hint(dict(changes=[rows[0],["md0",k,0,MIN_TRANSFER]]),{}))
        self.assertEqual(copy_hint(dict(changes=rows[1:]),dict(peers=[["ip","lan","out","SMB",MIN_TRANSFER,0]]))[0],"SMB")
        s=Report(0,600,"UTC")
        for ts in (60,120,360):
            s.add(dict(ts=ts,dt=60,activity=a,io_pressure=30,iowait=4))
        r=s.result()
        self.assertEqual(r["counts"]["copyPeaks"],3)
        self.assertEqual(r["counts"]["nightPeaks"],3)
        self.assertEqual(r["copyCount"],2)


if __name__=="__main__":
    unittest.main()
