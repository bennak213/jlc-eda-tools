"""Offline checks for plan review and the editable common-parts list."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills/jlc-image-schematic/scripts"))
import batch
import common_parts
import new_design
import part_book
import review_card
sys.path.pop(0)


def sample(code="C1591"):
    return part_book.row_for(dict(code=code,model="CL10B104KB8NNNC" if code=="C1591" else "CC0603KRX7R9BB104",
                                   maker="Samsung" if code=="C1591" else "Yageo",package="C0603",
                                   spec="容值:100nF;精度:±10%;额定电压:50V;温度系数:X7R;"))


class CommonParts(TestCase):
    def test_preference_workbook_is_repo_local(self):
        self.assertEqual(part_book.BOOK, Path(__file__).resolve().parents[1]/"local-library/常用器件库.xlsx")

    def read(self,ids):
        catalog={code:sample(code) for code in ("C1591","C14663")}
        with patch.object(common_parts,"read_book",return_value=(ids,catalog)):
            return common_parts.load(Path(__file__))

    def test_only_listed_parts(self):
        self.assertEqual(self.read({}),[])
        self.assertEqual(self.read({6:"C14663"}),[])
        self.assertEqual(self.read({6:"C1591",10:"C1591"}),[])
        parts=self.read({6:"C1591"})
        for term in ("100nF","104","0.1 μF","100 nF 16 V 0603 X7R","C1591","CL10B104KB8NNNC"):
            result=common_parts.pick(parts,term)
            self.assertEqual(result["preferred"]["code"],"C1591")
            self.assertEqual(result["stock"],"unknown")
        for term in ("1uF","100nF 100V","100nF ±5%","100nF C0402","100nF C0G","100nF 薄膜","C14663"):
            self.assertEqual(common_parts.pick(parts,term)["status"],"no-match",term)

    def test_priority_and_outage(self):
        parts=self.read({6:"C1591"})
        before=repr(parts)
        decision,rows=new_design.candidates("100nF",[],parts,{})
        self.assertEqual(rows[0]["立创编号"],"C1591")
        decision,rows=new_design.candidates("100nF",rows,parts,{"C1591":"out"})
        self.assertEqual(rows,[])
        self.assertEqual(decision["status"],"out")
        self.assertEqual([p["code"] for p in decision["alternatives"]],["C14663"])
        self.assertEqual(common_parts.pick(parts,"104",{"C1591":"out","C14663":"out"})["alternatives"],[])
        self.assertEqual(repr(parts),before)

    def test_catalog(self):
        for spec,kind,value in (("阻值:10kΩ;精度:±1%;","电阻","10kΩ"),("CPU内核:ARM;CPU最大主频:168MHz;","单片机","168MHz"),
                                ("电感值:4.7uH;","电感","4.7uH"),("","待分类","待核对")):
            row=part_book.row_for(dict(code="C123",model="TEST",maker="maker",package="example",spec=spec))
            self.assertEqual((row[1],row[5]),(kind,value))
        self.assertEqual(row[7],"待核对")


class Filing(TestCase):
    @staticmethod
    def item(code,spec):
        return dict(code=code,model="Example",maker="Example",package="SMD",spec=spec,
                    datasheet="https://item.szlcsc.com/datasheet/Example/1234.html")

    def test_four_categories_and_price_columns(self):
        rows=[("阻值:10kΩ;工作电压:75V","电阻"),("容值:1uF;额定电压:6.3V","电容"),
              ("电感值:1uH;额定电流:2A","电感"),("CPU内核:MCU;CPU最大主频:48MHz","其他器件")]
        for spec,tab in rows:
            entry=part_book.category_row(self.item("C123",spec))
            self.assertEqual(entry["sheet"],tab)
            fields=entry["fields"]
            self.assertNotIn("厂商型号",fields)
            self.assertEqual(fields[part_book.PRICE],"待查")
            if tab=="电容":
                self.assertEqual(fields["耐压 (V)"],6.3)
            else:
                self.assertNotIn("耐压 (V)",fields)

    def test_move_merge_keep_unknown_and_retry(self):
        rows={6:["C123","A"],8:["c123","B"],9:["C456",""],12:["wrong","保留"]}
        fetch=lambda codes:{"C123":self.item("C123","阻值:10kΩ")}
        pending,items,errors=part_book.organize(rows,{},fetch,lambda code,url:(url,0.0031))
        self.assertEqual(set(pending),{9,12})
        self.assertEqual(set(pending),set(errors))
        self.assertEqual(list(items),["C123"])
        self.assertEqual(items["C123"]["fields"][part_book.NOTE],"A\nB")
        self.assertEqual(rows[6][1],"A")
        pending,after,_=part_book.organize({6:["C123","B"]},items,lambda codes:self.fail(),lambda c,url:("",None))
        self.assertEqual(after,items)
        self.assertFalse(pending)

    def test_offer_must_match_sku_and_currency(self):
        html='<script type="application/ld+json">{"@graph":[{"@type":"Product","sku":"C123","offers":{"price":0.0123,"priceCurrency":"CNY"}}]}</script>'
        self.assertEqual(part_book.extract_quote(html,"C123"),(True,0.0123))
        self.assertEqual(part_book.extract_quote(html,"C124"),(False,None))
        self.assertEqual(part_book.extract_quote(html.replace("CNY","USD"),"C123"),(True,None))
        self.assertEqual(part_book.extract_quote(html.replace("0.0123","0"),"C123"),(True,None))
        self.assertEqual(part_book.item_url("https://unrelated.test/1234.html"),"")


class Review(TestCase):
    def setUp(self):
        self.job=dict(plan=dict(project="P",page="S",components={"C1":dict(code="C1591")},
                                decisions=["100 nF"],sources=["test"],unresolved=[]),layout={})
        self.args=SimpleNamespace(project="project",page="page",share=[],mode="draw",reply=None)

    def test_no_writes_before_confirmation(self):
        with patch.object(batch,"checked_client",side_effect=AssertionError("online")):
            for reply in (None,"修改参数","确认绘制","更换参考图"):
                self.args.reply=reply
                with self.assertRaisesRegex(ValueError,"本人"):
                    batch.invoke(self.job,self.args)
        self.args.reply=review_card.card(self.job,self.args)["action"]
        review_card.verify(self.job,self.args)
        self.job["plan"]["decisions"].append("改为 0402")
        with self.assertRaises(ValueError):
            review_card.verify(self.job,self.args)

    def test_target_and_alternative(self):
        self.args.reply=review_card.card(self.job,self.args)["action"]
        self.args.page="second"
        with self.assertRaises(ValueError):
            review_card.verify(self.job,self.args)
        self.args.unavailable=["C1591"]
        with self.assertRaisesRegex(ValueError,"缺货"):
            review_card.card(self.job,self.args)
        self.job["plan"]["components"]["C1"]["code"]="C14663"
        alt=review_card.card(self.job,self.args)
        self.assertIn("确认换用 C14663",alt["action"])
        with self.assertRaises(ValueError):
            review_card.verify(self.job,self.args)
        self.args.reply=alt["action"]
        review_card.verify(self.job,self.args)

    def test_new_page(self):
        self.args.page=None
        self.assertIsNone(review_card.card(self.job,self.args)["action"])
        self.args.new_page="电源"
        self.args.reply=review_card.card(self.job,self.args)["action"]
        self.args.page="new-uuid"
        review_card.verify(self.job,self.args)
        self.args.new_page="其他"
        with self.assertRaises(ValueError):
            review_card.verify(self.job,self.args)
