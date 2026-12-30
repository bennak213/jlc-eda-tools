"""Exercise both protocols without remote access, a real key, or a user profile."""
import base64
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from eda_agent import ai_service as service, ai_drafts as drafts


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=SimpleNamespace(root=Path(tmp.name))
        self.config=dict(source="manual",kind="chat",base="https://vision.example/v1/",
                         model="vision-test",key="dummy-key-for-unit-tests",cache=True)

    def test_settings_key_bound_to_server_and_protocol(self):
        with patch.object(service,"_protect",side_effect=lambda data,decode=False:data[::-1]):
            status=service.save(self.store,self.config)
            self.assertTrue(status["hasKey"])
            self.assertNotIn("sealed",status)
            self.assertNotIn(self.config["key"],json.dumps(status))
            self.assertNotIn(self.config["key"],service.location(self.store,"settings.json").read_text())
            keep=self.config|dict(key="",keep=True,model="vision-new")
            service.save(self.store,keep)
            self.assertEqual(service.active(self.store)["secret"],self.config["key"])
            for change in [dict(base="https://other.example"),dict(kind="messages")]:
                with self.assertRaises(ValueError):
                    service.save(self.store,keep|change)
            service.save(self.store,keep|dict(keep=False))
            self.assertFalse(service.public(self.store)["hasKey"])
            service.save(self.store,dict(source="off",cache=False))
            self.assertIsNone(service.active(self.store))

    def test_address_and_key(self):
        for base in ["http://bad.test","https://key@bad.test","https://bad.test?key=123",
                     "http://localhost.other:99","file:///tmp","https://bad.test:66000","https://localhost/#secret"]:
            with self.assertRaises(ValueError):
                service.proposed(self.store,self.config|dict(base=base))
        with self.assertRaises(ValueError):
            service.proposed(self.store,self.config|dict(key="k\r\nx-test: hi"))
        cfg=service.proposed(self.store,self.config|dict(base="http://127.0.0.1:8000/v1/chat/completions"))
        self.assertEqual(cfg["base"],"http://127.0.0.1:8000/v1")

    def test_only_color_sample_and_secret_not_in_body(self):
        for kind in ("messages","chat"):
            response=(dict(content=[dict(type="text",text="BLUE")]) if kind=="messages"
                      else dict(choices=[dict(message=dict(content="BLUE"))]))
            with patch("secrets.choice",return_value="BLUE"),patch.object(drafts,"build_opener") as opener:
                call=opener.return_value.open
                call.return_value=BytesIO(json.dumps(response).encode())
                self.assertTrue(drafts.test_connection(self.store,self.config|dict(kind=kind))["ok"])
                req=call.call_args.args[0]
                head=dict((k.lower(),v) for k,v in req.header_items())
                self.assertNotIn(self.config["key"].encode(),req.data)
                msg=json.loads(req.data)["messages"]
                self.assertEqual(len(msg),1)
                prompt,photo=msg[0]["content"]
                self.assertIn("solid color",prompt["text"])
                if kind=="messages":
                    self.assertTrue(req.full_url.endswith("/v1/messages"))
                    self.assertEqual(head["x-api-key"],self.config["key"])
                    data=photo["source"]["data"]
                else:
                    self.assertTrue(req.full_url.endswith("/v1/chat/completions"))
                    self.assertEqual(head["authorization"],"Bearer "+self.config["key"])
                    data=photo["image_url"]["url"].split(",")[1]
                with Image.open(BytesIO(base64.b64decode(data))) as image:
                    self.assertEqual(image.size,(96,96))
                    self.assertEqual(image.getcolors(),[(96*96,(0,0,255))])
                self.assertFalse(service.location(self.store,"settings.json").exists())
        with patch("secrets.choice",return_value="RED"),patch.object(drafts,"request_image",return_value="BLUE"):
            with self.assertRaisesRegex(ValueError,"识别失败"):
                drafts.test_connection(self.store,self.config)

    def test_cache_lifecycle(self):
        self.assertEqual(service.count(self.store),0)
        self.assertFalse(service.location(self.store,"drafts.sqlite3").exists())
        for i in range(3):
            service.put(self.store,"key",dict(index=i))
        self.assertEqual(service.count(self.store),1)
        self.assertEqual(service.get(self.store,"key"),dict(index=2))
        self.assertEqual(service.count(self.store,clear=True),0)
        self.assertIsNone(service.get(self.store,"key"))
