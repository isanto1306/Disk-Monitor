import json
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from app import system_analysis as sa


def test_sensors():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        with patch.multiple(sa, SYS=root, PROC=root, CACHE=root, PROFILE=root/'profile', DB=root/'db', HARDWARE={}, PREV=None):
            def write(path, **values):
                d = root/path
                d.mkdir(exist_ok=True, parents=True)
                for k,v in values.items():
                    (d/k).write_text(str(v))
                return d
            write('.', stat='cpu 10 0 0 10 0 0 0 0', meminfo='MemTotal: 8000000 kB\nMemAvailable: 6000000 kB')
            cpu = "processor: {}\nphysical id: 0\ncore id: {}\nmodel name: Test CPU\n"
            write(".", cpuinfo="\n".join(cpu.format(i,i//2) for i in range(4)))
            write("devices/system/cpu/cpu0/cpufreq",cpuinfo_max_freq=4400000)
            details = sa.cpu_info()[0]
            assert (details["cores"],details["threads"],details["maxClock"]) == (2,4,"4400 MHz")
            gpu = write("bus/pci/devices/0000:01:00.0", vendor="0x1002",device="0x1234",
                        uevent="DRIVER=amdgpu",mem_info_vram_total=536870912, **{"class":"0x030000"})
            drm = write("class/drm/card0")
            (drm/"device").symlink_to(gpu)
            ids = root/"pci.ids"
            ids.write_text("1002  AMD\n\t1234  Test GPU\n")
            cards = sa.gpu_info(ids)
            assert len(cards)==1 and cards[0]["part"]=="Test GPU" and cards[0]["vram"]=="512 MiB"
            assert cards[0]["driver"]=="amdgpu"
            write(gpu/"power",runtime_status="suspended")
            assert "vram" not in sa.gpu_info(ids)[0]
            with patch.object(sa.subprocess, 'run') as run:
                run.return_value.stdout = '\nMemory Device\n Size: 16 GB\n Type: DDR5\n Total Width: 72 bits\n Data Width: 64 bits\n Type Detail: Registered (Buffered)\n'
                sa.HARDWARE.update(sa.get_hardware())
            m = sa.HARDWARE['modules'][0]
            assert m['Total Width']=='72 bits' and sa.estimate([m])[0] is None
            for kind in ['DDR3','DDR4','DDR5']:
                assert sa.estimate([{'Type':kind,'Size':'16 GiB','Type Detail':'Unregistered (Unbuffered)'}])[1]=='generic'
            assert sa.estimate([])[0] is None
            sa.HARDWARE['modules']=[{'Part Number':'CT16G4SFRA32A.8FF1'}]*2
            assert sa.sample()['ram_w']==2.4
            write('class/hwmon/hwmon1',name='drivetemp',temp1_input=30000)
            write('class/hwmon/hwmon2',name='amdgpu',power1_label='Memory',power1_input=5000000)
            write('class/hwmon/hwmon3',name='jc42',temp1_input=40500)
            d=write('class/hwmon/hwmon4',name='board',fan1_input=1200,power1_label='DIMM A1',power1_input=1200000)
            write('class/hwmon/hwmon5',name='pmbus',power1_average=55000000)
            sensors,w=sa.hwmon()
            assert w is None and sorted(sensors.values())==[1.2,5,40.5,55,1200]
            write(d,power2_label='DIMM B1',power2_input=1300000)
            assert sa.hwmon()[1]==2.5
            write(d,power3_label='DRAM',power3_input=3100000)
            assert sa.sample()['ram_w']==3.1
            for i in range(2):
                pkg=write('class/powercap/pkg'+str(i),name='package-'+str(i),energy_uj=0,max_energy_range_uj=10000000000)
                write(pkg/'sub',name='dram',energy_uj=0,max_energy_range_uj=10000000000)
            prev={'energy':sa.rapl()}
            for i in range(2):
                pkg=write('class/powercap/pkg'+str(i),energy_uj=600000000)
                write(pkg/'sub',energy_uj=120000000)
            now=sa.rapl()
            assert sa.ram_power(sa.profile(),now,prev,60,3.1)==(4,'rapl')
            assert sa.delta_energy(now,prev['energy'],60)==1/3
            assert sa.ram_power(sa.profile(),now,None,60,None)==(None,'pending')
            app=FastAPI()
            sa.install(app,lambda r:None)
            routes={r.path:r.endpoint for r in app.routes}
            history=routes['/api/system-analysis']
            save=routes['/api/system-analysis/ram-profile']
            save(sa.RamProfile(watts=7),None)
            assert sa.sample()['ram_w']==7
            save(sa.RamProfile(watts=None),None)
            assert sa.sample()['ram_w'] is None
            save(sa.RamProfile(automatic=True),None)
            assert sa.profile()['source']=='auto'
            with sa.connect() as db:
                for i,source in enumerate([None,'manual','rapl','hwmon']):
                    row={'ts':time.time()+i,'ram_wh':1}
                    if source: row['ram_source']=source
                    db.execute('INSERT INTO samples VALUES (?,?)',(row['ts'],json.dumps(row)))
            result=history(None)
            assert result['ram_sources']==dict(manual=1,rapl=1,hwmon=1)
            assert result['totals']['ram_wh']==3


if __name__=='__main__':
    test_sensors()
    print('OK')
