"""Offline regression tests. Never change a user's libraries or contact vendors."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"skills/jlc-image-schematic/scripts"
sys.path.insert(0, str(SCRIPTS))
import reference_db as db
import reference_pdf as pdf
import reference_sources as sources
import references
import new_design
sys.path.pop(0)


class Ranking(unittest.TestCase):
    def test_application_diagram_and_single_sheet(self):
        self.assertEqual(pdf.rank(["Applications information\nFigure 44. Application Diagram"])[0]["figure"],"44")
        sheet="VDDIO U1 C1 C2 C3 SDA SCL GND\nSheet:\nTitle:"
        self.assertEqual(pdf.rank([sheet])[0]["page"],1)
        self.assertFalse(pdf.rank([sheet+"\nPCB layout"]))

    def test_section_beats_cover_and_toc(self):
        pages = ["Typical Application Circuit", "8.2 Typical Application........35",
                 "8.2 Typical Application\nVIN VOUT R1 R2 C1 C2\nFigure 8-1. USB PD Power Supply",
                 "Design Parameters","Functional Block Diagram\nVIN VOUT R1 R2 R3 C4 C5"]
        cards = pdf.rank(pages)
        self.assertEqual([c["page"] for c in cards],[3,1])
        self.assertEqual(cards[0]["figure"],"8-1")

    def test_chinese_simplified_and_ocr(self):
        pages = ["图 1 简化应用原理图","图 2 引脚排列","10 典型应用原理图\n图 5 典型应用原理图"]
        self.assertEqual(pdf.rank(pages)[0]["page"],3)
        self.assertEqual(pdf.rank(["TYPICAL APPLICATION\nTEST CONDITION\nSim ified Schematic",
                                  "TypicaI AppIication\nFigure 31 ． 24V lnput\nDesign Parameters"])[0]["page"],2)
        self.assertEqual(pdf.rank(["Schematic & PIN Configuration","内部框图","PCB layout"]),[])

    def test_cross_page_caption_and_ambiguous(self):
        pages = ["Typical applications\nFigure 9 shows a typical network application circuit.",
                 "Figure 9. Half duplex connection"]
        self.assertEqual(pdf.rank(pages)[0]["page"],2)
        self.assertNotIn("referencedFrom",pdf.rank(pages+pages[1:])[0]["signals"])
        self.assertEqual(pdf.rank(["参见图5的典型应用电路","图5 系统接法"])[0]["page"],2)

    def test_local_priority(self):
        local = {"approved":[1],"traces":[1]}
        self.assertEqual(references.decide(local,[],False,""),"approved")
        local["approved"]=[]
        self.assertEqual(references.decide(local,[],False,""),"trace")
        self.assertEqual(references.decide(local,[{}],True,""),"reference")
        self.assertEqual(references.decide(local,[{"board":"A"}],True,"B"),"search")


class Search(unittest.TestCase):
    def test_non_ti_product_filters_layout_and_other_sites(self):
        page = '''<a href="eval-abc-layout.pdf">Layout</a>
            <a href="https://elsewhere.org/eval-abc.pdf">Evaluation guide</a>
            <a href="eval-abc-schematic.pdf">Schematic</a>'''
        hits=sources.product_links("ABC","https://www.analog.com/",page,hosts=("analog.com",))
        self.assertEqual(hits,[sources.Link("evm","https://www.analog.com/eval-abc-schematic.pdf")])

    def test_retry_incomplete_pdf(self):
        with patch.object(sources,"check_url"),patch.object(sources,"build_opener") as opener:
            response=opener.return_value.open.return_value.__enter__.return_value
            response.read.side_effect=[b"%PDF-start",b"%PDF-body%%EOF"]
            self.assertEqual(sources.download("https://ti.com/file.pdf",sources.TI)[1],b"%PDF-body%%EOF")
            self.assertEqual(response.read.call_count,2)

    def test_direct_parallel_and_partial_failure(self):
        start = threading.Barrier(2,timeout=3)
        def get(url,hosts,pdf):
            start.wait()
            if url.endswith("fail.pdf"):
                raise OSError("unavailable")
            return url,b"%PDF-foo"
        good,bad=sources.search("IC123","TI",urls=[sources.Link("datasheet","https://ti.com/d.pdf"),
            sources.Link("evm","https://ti.com/fail.pdf")],fetch=get)
        self.assertEqual(len(good),1)
        self.assertIn("unavailable",bad[0]["error"])

    def test_product_and_links(self):
        def get(url,hosts,pdf):
            if pdf:
                return url,b"%PDF-payload"
            return url,b'''<a href="/tool/TPS55EVM-1">board</a>
                <a href="/lit/pdf/A" data-navtitle="evaluation board|user guide|PDF">pdf</a>
                <a href="/tool/TPS55EVM-2">board</a>
                <a data-navtitle="evaluation board|user guide|PDF" href="/lit/pdf/B">pdf</a>'''
        hits,err=sources.search('TPS55','ti',board="TPS55EVM-1",fetch=get)
        self.assertFalse(err)
        self.assertEqual([r[0].board for r in hits],["","TPS55EVM-1"])
        self.assertEqual(sources.product_links("ABC","https://example.org/abc",'<a href="/abc.pdf">Data Sheet</a>'),
                         [sources.Link("datasheet","https://example.org/abc.pdf")])

    def test_invalid_sources(self):
        for url in ("http://ti.com/d", "https://ti.com.evil.org", "file:///file",
                    "https://ti.com:123/d", "https://test@ti.com/"):
            with self.assertRaises(ValueError):
                sources.check_url(url,sources.TI)
        with patch.object(sources.socket,"getaddrinfo",return_value=[(None,None,None,None,("127.0.0.1",443))]):
            with self.assertRaises(ValueError):
                sources.check_url("https://ti.com/file.pdf",sources.TI)


class Archive(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path=Path(work.name)
        self.base=self.path/"references.sqlite3"
        self.meta=db.metadata(["TPS55 TPS55X QFN Rev.1.1"],"TPS55",part="TPS55X",source="local.pdf",
                              package="qfn",vendor="TI")
        self.raw=b"pdf-data"
        self.info=dict(sha256=hashlib.sha256(self.raw).hexdigest(),sections={},ocr={},
                       candidates=[{"page":1,"image":"circuit-1.png"}])
        self.images={"circuit-1.png":b"png-data"}

    def save(self,**updates):
        return db.save(self.base,self.raw,{**self.meta,**updates},self.info,self.images)

    def test_dedupe_alias_version_and_export(self):
        a=self.save()
        self.info["textCacheHit"]=True
        self.assertEqual(self.save(),a)
        self.assertNotEqual(self.save(revision="rev2"),a)
        self.assertEqual(len(db.find(self.base,"tps55x",vendor="ti",package="qfn")),2)
        self.assertEqual(db.find(self.base,"TPS552"),[])
        self.assertFalse(db.find(self.base,"TPS55",vendor="ST"))
        self.assertEqual(db.find(self.base,"TPS55")[0]["revision"],"rev2")
        with db.connect(self.base) as c:
            self.assertEqual(c.execute("select count(*) from pdfs").fetchone()[0],1)
        dest=self.path/"export"
        db.export(self.base,a,dest,pdf=True)
        self.assertEqual((dest/"source.pdf").read_bytes(),self.raw)
        self.assertEqual((dest/"circuit-1.png").read_bytes(),b"png-data")
        with self.assertRaises(FileExistsError):
            db.export(self.base,a,dest)
        self.assertFalse((self.path/"modules.sqlite3").exists())

    def test_bad_data_and_wrong_database(self):
        with self.assertRaises(ValueError):
            db.metadata(["TPS552882"],"TPS55288",source="wrong")
        with self.assertRaises(ValueError):
            db.metadata(["TPS55 board"],"TPS55",source="wrong",board="EVM-001")
        a=self.save()
        with db.connect(self.base,True) as c:
            c.execute("UPDATE crops SET png=X'01'")
        with self.assertRaises(ValueError):
            db.export(self.base,a,self.path/"bad")
        with db.connect(self.base,True) as c:
            c.execute("UPDATE refs SET model='bad'")
        with self.assertRaises(ValueError):
            db.find(self.base)
        with contextlib.closing(sqlite3.connect(self.path/"modules.sqlite3")) as conn:
            conn.execute("CREATE TABLE modules(dummy INTEGER)")
        with self.assertRaises(ValueError),db.connect(self.path/"modules.sqlite3",True):
            pass

    def test_cache_avoids_network(self):
        self.save()
        args=["references.py","--reference-db",str(self.base),"find","TPS55","--online","--vendor","TI"]
        with patch.object(references,"search",side_effect=AssertionError("network")), \
                patch.object(sys,"argv",args), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(references.main(),0)
        self.assertFalse(json.loads(out.getvalue())["online"])

    def test_no_automatic_vendor_returns_queries(self):
        args=["references.py","--reference-db",str(self.base),"find","IP5306","--online","--vendor","INJOINIC"]
        with patch.object(references,"search",side_effect=AssertionError("network")), \
                patch.object(sys,"argv",args), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(references.main(),0)
        result=json.loads(out.getvalue())
        self.assertFalse(result["online"])
        self.assertIn("site:injoinic.com",result["queries"][0])

    def test_board_documents_and_historical_revisions(self):
        a=self.save(kind="evm",source="one.pdf")
        b=self.save(kind="evm",source="two.pdf")
        c=self.save(kind="evm",source="one.pdf",revision="new")
        args=["references.py","--reference-db",str(self.base),"find","TPS55"]
        with patch.object(sys,"argv",args),contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(references.main(),0)
        self.assertEqual({r["id"] for r in json.loads(out.getvalue())["references"]},{b,c})
        self.assertTrue(db.find(self.base,"TPS55")[-1]["id"]==a)


@unittest.skipUnless(importlib.util.find_spec("pymupdf"),"PyMuPDF not installed")
class Document(unittest.TestCase):
    def setUp(self):
        import pymupdf
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path=Path(work.name)
        with pymupdf.open() as doc:
            p=doc.new_page()
            p.insert_text((40,205),"8.2 Typical Application")
            p.draw_rect(pymupdf.Rect(130,280,450,445))
            p.insert_text((100,300),"IC123 R1 L1 R2 C1 C2 VIN VOUT")
            p.insert_text((70,485),"Figure 8-1. Power Supply")
            doc.new_page()
            self.data=doc.tobytes()

    def test_new_design_compatibility_and_ocr_off(self):
        f=self.path/"input.pdf"
        f.write_bytes(self.data)
        with patch.object(new_design,"CACHE",self.path), patch.object(pdf,"ocr_engine",return_value=None):
            info=new_design.evidence(f,self.path)
        self.assertEqual(info["sections"]["application"],[1])
        self.assertEqual(info["ocr"]["skipped"],[2])
        self.assertTrue(info["circuitCandidates"][0]["cropped"])
        for name in ("page-1.png","circuit-1.png"):
            self.assertTrue((self.path/name).read_bytes().startswith(b"\x89PNG"))
        self.assertFalse((self.path/"references.sqlite3").exists())

    def test_scan_recognition_cached_and_manual(self):
        rows=[(2,dict(lines=[dict(y=210,h=32,text="Typical Application Schematic")]))]
        with patch.object(pdf,"ocr_engine",return_value="windows"), \
                patch.object(pdf,"windows_ocr",return_value=rows) as ocr:
            first=pdf.analyze(self.data,cache=self.path)[0]
            second=pdf.analyze(self.data,cache=self.path,selected=[2])[0]
        self.assertIn(2,first["ocr"]["pages"])
        self.assertEqual(second["ocr"]["cached"],[2])
        self.assertTrue(second["candidates"][0]["manual"])
        self.assertEqual(ocr.call_count,1)
        with self.assertRaises(ValueError):
            pdf.analyze(self.data,cache=self.path,mode="off",selected=[3])
