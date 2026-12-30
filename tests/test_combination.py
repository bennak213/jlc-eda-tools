"""Offline combination checks. Never contact the live editor or modify the user's library."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from eda_agent import ROOT, combination as b


def part(i,mpn,code):
    return dict(id=i,part=mpn,model=mpn,code=code,category="battery",vendor="",package="")


class ComboTests(unittest.TestCase):
    def setUp(self):
        self.dest=dict(projectName="Demo",project="A",board="Board",schematic="S",
                       pageName="P2",page="P",session="demo",sheet="s",build="v",
                       width=1170,height=825,titlePosition="3")
        rows=[part(0,"TP4056-42-ESOP8","C16581"),part(1,"TPS63070RNMR","C109322"),
              part(2,"TP4056-42-ESOP8","C725790"),
              dict(part(3,b.pair.USB_MODEL,b.pair.USB_CODE),package=b.pair.USB_FOOTPRINT)]
        self.db=SimpleNamespace(root=ROOT/"local-library",get=rows.__getitem__)
        self.parts=rows[:2]
        self.config=dict(mode="power",ids=[0,1],prefix="P2",typec=True,
                         versions=[b.pair.CHARGER,b.pair.CONVERTER],session="demo")

    def approved(self):
        if not b.options(self.db,[0,1])['powerPair']:
            self.skipTest("The two approved revisions are not installed")

    def build(self,**overrides):
        self.approved()
        return b.module_job(self.db,self.parts,self.dest,["USB1","U1","C1","R1"],self.config|overrides)

    def test_selection_and_size(self):
        frames=b.pack(self.dest,[(670,335),(677,234)])
        self.assertEqual(len(frames),2)
        self.assertGreaterEqual(frames[0][3],335)
        self.assertGreaterEqual(frames[0][1]-frames[0][3],frames[1][1]+10)
        for ids in ([],[1,1],[True],['0']):
            with self.assertRaises(ValueError):
                b.selection(self.db,ids)
        with self.assertRaises(ValueError):
            b.pack(self.dest,[(1101,200)])
        with self.assertRaises(ValueError):
            b.draw(self.db,"../../","")

    def test_checked_pair(self):
        j=self.build()
        b.check_page(j)
        self.assertFalse(b.layout_preview.review(j,'')[1])
        c=j["plan"]["components"]
        self.assertEqual(len(c),26)
        self.assertEqual(len(j["layout"]["frames"]),3)
        self.assertEqual(len(j["layout"]["noConnect"]),7)
        self.assertEqual(sum(len(p["pins"]) for p in c.values()),84)
        self.assertFalse(set(c)&{"USB1","U1","R1","C1"})
        pins={p["code"]:p["pins"] for p in c.values()}
        self.assertEqual(pins["C16581"]["5"],pins["C109322"]["12"])
        self.assertEqual(pins["C16581"]["1"],"P2_GND")
        self.assertEqual(pins["C109322"]["7"],"P2_5V")
        self.assertEqual(pins["C109322"]["2"],"P2_PG")
        self.assertEqual(pins["C2840392"]["A4B9"],"P2_IN5V")
        self.assertNotEqual(pins["C2840392"]["A5"],pins["C2840392"]["B5"])
        self.assertEqual(sum(p["code"]=="C2907044" for p in c.values()),2)
        self.assertFalse(b.options(self.db,[2,1])["powerPair"])
        with self.assertRaises(ValueError):
            self.build(versions=self.config["versions"][::-1])
        with self.assertRaises(ValueError):
            self.build(prefix="bad name")

    def test_selected_connector_is_used_once(self):
        expected=self.build()
        for index in range(3):
            ids=[0,1]
            ids.insert(index,3)
            options=b.options(self.db,ids)
            self.assertTrue(options["powerPair"])
            self.assertEqual(options["usbId"],3)
            versions=self.config["versions"].copy()
            versions.insert(index,"")
            parts=b.selection(self.db,ids)
            args=(self.db,parts,self.dest,["USB1","U1","C1","R1"])
            self.assertEqual(expected,b.module_job(*args,self.config|dict(versions=versions)))
            with self.assertRaises(ValueError):
                b.module_job(*args,self.config|dict(versions=versions,typec=False))
        self.assertFalse(b.options(self.db,[3])["powerPair"])
        self.assertFalse(b.options(self.db,[3,1,2])["powerPair"])
        self.db.get(3)["package"]="OTHER"
        self.assertFalse(b.options(self.db,[3,0,1])["powerPair"])

    def test_isolation_and_frame_checks(self):
        j=self.build(mode="modules",typec=False)
        b.check_page(j)
        self.assertEqual(len(j["layout"]["frames"]),2)
        self.assertEqual(len(j["plan"]["components"]),23)
        pins={p["code"]:p["pins"] for p in j["plan"]["components"].values()}
        self.assertNotEqual(pins["C16581"]["5"],pins["C109322"]["12"])
        self.assertNotEqual(pins["C16581"]["1"],pins["C109322"]["4"])
        j["layout"]["frames"][1][0]=35
        with self.assertRaisesRegex(ValueError,"覆盖"):
            b.check_page(j)

    def test_bare_parts(self):
        geometry={"U"+str(i+1):dict(name=p["part"],code=p["code"],footprint="TEST",
                                    body=[-10,-10,10,10],pins={"1":[-20,0,"left","IN"]})
                  for i,p in enumerate(self.parts)}
        job=b.loose_job(self.parts,self.dest,[],geometry)
        b.check_page(job)
        self.assertTrue(job["plan"]["placementOnly"])
        self.assertEqual(job["plan"]["components"]["U1"]["pins"]["1"],"")
        self.assertEqual(job["layout"]["wires"],[])
        self.assertEqual(job["layout"]["noConnect"],[])
        geometry["U1"]["code"]="C123"
        with self.assertRaises(ValueError):
            b.loose_job(self.parts,self.dest,[],geometry)

    def test_confirmation_and_replay(self):
        self.approved()
        info=dict(used=[],named=[],schematic="S")
        with TemporaryDirectory() as tmp,patch.object(b,"WORK",Path(tmp)), \
             patch.object(b,"target",return_value=self.dest) as target, \
             patch.object(b.batch,"inspect_target",return_value=info), \
             patch.object(b.batch,"invoke",return_value=dict(ready=True,timings={})) as invoke:
            r=b.preview(self.db,self.config)
            invoke.reset_mock()
            with self.assertRaises(ValueError):
                b.draw(self.db,r["ticket"],"确认绘制")
            target.return_value=self.dest|{"page":"P1"}
            with self.assertRaises(ValueError):
                b.draw(self.db,r["ticket"],r["action"])
            invoke.assert_not_called()
            target.return_value=self.dest
            invoke.side_effect=[dict(used=[],baseline="[]"),TimeoutError("mock timeout")]
            with self.assertRaisesRegex(ValueError,"部分完成"):
                b.draw(self.db,r["ticket"],r["action"])
            with self.assertRaisesRegex(ValueError,"重复放置"):
                b.draw(self.db,r["ticket"],r["action"])
            self.assertEqual(invoke.call_count,2)
            self.assertFalse((Path(tmp)/r["ticket"]/"result.json").exists())
