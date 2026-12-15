from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from app import board_info as board


def test_inventory():
    bios = """Handle 1, DMI type 9
System Slot Information
 Designation: PCIEX16
 Type: x16 PCI Express
 Current Usage: In Use
Handle 2, DMI type 9
System Slot Information
 Designation: M.2
 Type: M.2 Socket 3
 Current Usage: Available
Handle 3, DMI type 17
Memory Device
 Size: No Module Installed
 Locator: DIMM 1
Handle 4, DMI type 8
Port Connector Information
 Port Type: USB
"""
    modes = """Supported link modes: 10baseT/Full
                       1000baseT/Full 2500baseT/Full
 Supported pause frame use: No
 Advertised link modes: 10000baseT/Full"""
    assert board.maximum_speed(modes)==2500
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        def create(name, **values):
            d=root/name
            d.mkdir(parents=True)
            for k,v in values.items():
                (d/k).write_text(v)
            return d
        with patch.object(board,"command",return_value=""):
            assert board.inventory(root)["lan"]==[["adapters","—",""]]
        create("class/net/eth0",type="1",speed="1000",carrier="1").joinpath("device").mkdir()
        create("class/net/eth1",type="1",speed="-1",carrier="0").joinpath("device").mkdir()
        create("class/net/docker0",type="1")
        create("bus/usb/devices/usb1",maxchild="8",speed="480")
        create("bus/usb/devices/1-2",product="Test",speed="480")
        create("bus/usb/devices/1-2:1.0")
        create("bus/pci/devices/0000:01:00.0",max_link_speed="8.0 GT/s PCIe",max_link_width="4")
        with patch.object(board,"command",side_effect=[bios,modes,modes]):
            g=board.inventory(root)
        assert len(g["lan"])==3 and g["lan"][1][-1]=="slow" and g["lan"][2][-1]=="down"
        assert g["slots"][0][-1]=="used" and "Gen3" in g["slots"][-1][1]
        assert g["storage"][0][-1]=="free" and g["ram"][0][-1]=="free"
        assert len(g["usb"])==3 and g["usb"][0][1]=="1"


if __name__=="__main__":
    test_inventory()
    print("Inventory OK")
