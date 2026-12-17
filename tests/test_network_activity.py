import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import network_activity as net, system_analysis as sa


class NetworkTest(unittest.TestCase):
    def test_connections(self):
        def snapshot(rx,tx,sk="abc"):
            addr = '[{"ifname":"eth0","addr_info":[{"local":"192.168.178.191","prefixlen":24}]},{"ifname":"tailscale0","addr_info":[{"local":"100.80.1.1","prefixlen":32}]}]'
            listen = "LISTEN 0 128 *:32400 *:*"
            raw = f"0 0 [::ffff:192.168.178.191]:32400 [::ffff:192.168.178.22]:54222 sk:{sk} bytes_sent:{tx} bytes_received:{rx}\n"
            raw += "ESTAB 0 0 100.80.1.1:445 100.80.1.2:31222 sk:fd\n0 0 192.168.178.191:45678 [2606:4700:4700::1111]:443 sk:fe"
            with patch.object(net,'run',side_effect=[addr,listen,raw]):
                current = {}
                peers,cut = net.connections(current,self.prev)
                self.prev = current
                self.assertFalse(cut)
                return peers
        self.prev={}
        self.assertIsNone(snapshot(10,20)[0][4])
        rows=snapshot(15,1020)
        self.assertEqual(rows[0],["192.168.178.22","lan","in","Plex",5,1000])
        self.assertEqual(rows[1][1],"vpn")
        self.assertEqual(rows[2][1:4],["public","out","HTTPS"])
        self.assertIsNone(snapshot(1,2)[0][4])
        self.assertIsNone(snapshot(100,300,"fff")[0][4])
        with patch.object(net,'run',return_value=None):
            self.assertEqual(net.connections({},{}),(None,False))

    def test_history(self):
        s=net.Summary()
        s.add({})
        n=dict(devices={"eth0":[2500,60,120]},peers=[["10.0.0.4","lan","in","SMB",1,2]],cut=False,names={},dock=[])
        for ts in (3601,3661,7201):
            s.add(dict(network=n,dt=60,ts=ts,activity={"event":True},io_pressure=25),3600)
        data=s.result()
        self.assertEqual(data["links"]["eth0"],[2500,180,360,1,2,180])
        self.assertEqual(data["peers"][0][4:],[3601,3661,2,4,2,2])
        self.assertEqual(len(data["hours"]),2)

    def test_names(self):
        with tempfile.TemporaryDirectory() as d,patch.object(sa,"CACHE",Path(d)):
            app=FastAPI()
            calls=[]
            sa.install(app,lambda req:calls.append(req))
            save=next(r.endpoint for r in app.routes if r.path.endswith("/network-label"))
            for name in ("Apple TV Wohnzimmer",""):
                save(sa.NetworkLabel(address="192.168.178.22",name=name),None)
                self.assertEqual(sa.network_labels().get("192.168.178.22",""),name)
            self.assertEqual(len(calls),2)

    def test_links(self):
        with tempfile.TemporaryDirectory() as d,patch.object(net,'connections',return_value=([],False)):
            p=Path(d)
            (p/"net").mkdir()
            (p/"class/net/eth0").mkdir(parents=True)
            (p/"class/net/eth0/speed").write_text("2500")
            def measure(old,x):
                (p/"net/dev").write_text("eth0: "+str(x)+" 0 0 0 0 0 0 0 2000 0 0 0 0 0 0 0")
                result={}
                info=net.collect(p,p,result,old,{"dt":60})
                return result,info["devices"]["eth0"]
            prev,data=measure({},50)
            self.assertEqual(data,[2500,None,None])
            prev,data=measure(prev,100)
            self.assertEqual(data,[2500,50,0])
            self.assertIsNone(measure(prev,1)[1][1])


if __name__=="__main__":
    unittest.main()
