import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import io_activity as io


class ActivityTest(unittest.TestCase):
    def test_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"mapping"
            file.write_text("b05e32d67418 movies-test\nbad wrong\n66865ff74a5c bad/name")
            with patch.object(io,"NAME_FILE",file), patch.object(io,"SOCKET",Path(tmp)/"absent"):
                summary = io.Summary()
                summary.by_device = {"md0":{"Docker b05e32d67418":[1,2]}}
                self.assertEqual(summary.result()["names"],{"Docker b05e32d67418":"movies-test"})
                self.assertEqual(len(io.container_names()),1)
                with patch.object(io,"SOCKET") as sock, patch.object(io,"DockerList") as client:
                    sock.is_socket.return_value = True
                    response = client.return_value.getresponse.return_value
                    response.status = 200
                    response.read.return_value = b'[{"Id":"b05e32d67418","Names":["/new-name"]}]'
                    self.assertEqual(io.container_names()["Docker b05e32d67418"],"new-name")
                    client.return_value.request.assert_called_once_with("GET","/containers/json?all=1")

    def test_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root/"proc"
            pid = proc/"42"
            pid.mkdir(parents=True)
            group = "system.slice/docker-"+"a"*64+".scope"
            cg = root/"fs/cgroup"/group
            cg.mkdir(parents=True)
            (proc/"diskstats").write_text("8 128 sdi\n8 64 sde\n")
            (pid/"cgroup").write_text("0::/../../"+group)
            history = io.Summary()
            history.add({})
            prev = {}
            def sample(value, start, wait):
                nonlocal prev
                (pid/"stat").write_text("42 (Plex Media Serv) D "+"0 "*18+str(start))
                (pid/"io").write_text(f"read_bytes: {value}\nwrite_bytes: 0")
                (cg/"io.stat").write_text(f"8:128 rbytes={value} wbytes=0\n8:64 rbytes=0 wbytes={value}")
                row = dict(ts=value,dt=60 if prev else 0,iowait=wait)
                current = {}
                row["activity"] = io.collect(proc,root,current,prev,row)
                prev = current
                history.add(row)
                return row["activity"]
            self.assertFalse(sample(10,1,0)["ready"])
            self.assertFalse(sample(20,1,19)["event"])
            event = sample(70,1,20)
            self.assertEqual(event["top"][0][3:], [50,0])
            self.assertEqual(event["blocked"],1)
            self.assertEqual(sample(80,2,50)["top"],[])
            self.assertEqual(sample(1,2,0)["changes"],[])
            result = history.result()
            name = "Docker "+"a"*12
            self.assertEqual(result["devices"],{"sdi":{name:[70,0]},"sde":{name:[0,70]}})
            self.assertEqual(result["hints"][name],"Plex Media Serv")
            self.assertEqual(result["count"],2)
            (cg/"io.stat").unlink()
            (pid/"io").unlink()
            self.assertEqual(io.collect(proc,root,{},prev,dict(dt=60))["groups"],0)
            self.assertEqual(io.owner("0::/system.slice/zimaos-movies.service"),"system.slice/zimaos-movies.service")
            self.assertEqual(io.owner("0::/foo/../../bar.service"),"")


if __name__ == "__main__":
    unittest.main()
