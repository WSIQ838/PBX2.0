import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from pbx import PBX, handler, render


class PBXTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pbx = PBX(self.root / "data", self.root / "config")

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_publish_delete(self):
        item = self.pbx.create("2001", "Support")
        self.assertEqual(len(item["secret"]), 48)
        self.assertEqual(self.pbx.list(), [{"number":"2001","name":"Support"}])
        self.assertTrue(self.pbx.status()["pending_changes"])
        old = os.readlink(self.root / "config/current")
        self.pbx.publish()
        current = self.root / "config/current"
        self.assertNotEqual(old, os.readlink(current))
        self.assertFalse(self.pbx.status()["pending_changes"])
        self.assertIn("password=" + item["secret"], (current / "pjsip.conf").read_text())
        self.assertIn("Dial(PJSIP/2001,30)", (current / "extensions.conf").read_text())
        self.pbx.delete("2001")
        self.pbx.publish()
        self.assertNotIn("2001", (current / "extensions.conf").read_text())
        self.assertEqual(self.pbx.list(), [])

    def test_invalid_and_duplicate(self):
        for number, name in [("01","a"),("2002\n[evil]","a"),("2002","a\ninclude=x"),("2002",None)]:
            with self.assertRaises(ValueError):
                self.pbx.create(number, name)
        self.pbx.create("2002", "Sales")
        with self.assertRaises(ValueError):
            self.pbx.create("2002", "Other")

    def test_persistence(self):
        self.pbx.create("2003", "Office")
        other = PBX(self.root / "data",self.root / "config")
        self.assertEqual(other.list(), self.pbx.list())
        self.assertTrue(other.status()["pending_changes"])

    def test_render_is_internal_only(self):
        pjsip, dial = render([("2001","Support","a"*48)])
        self.assertIn("context=pbx2-internal",pjsip)
        self.assertNotIn("_X",dial)
        self.assertNotIn("trunk",pjsip)

    def test_http(self):
        password = "test-password-at-least-20"
        server = ThreadingHTTPServer(("127.0.0.1",0),handler(self.pbx,password))
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        url = "http://127.0.0.1:" + str(server.server_port)
        auth = "Basic " + base64.b64encode(("admin:"+password).encode()).decode()
        def request(path, method="GET", authenticated=True, csrf=True, data=None):
            headers = {}
            if authenticated: headers["Authorization"] = auth
            if csrf: headers["X-PBX-Request"] = "1"
            if data is not None: headers["Content-Type"]="application/json"
            req = urllib.request.Request(url+path,headers=headers,method=method,data=json.dumps(data).encode() if data is not None else None)
            return urllib.request.urlopen(req,timeout=3)
        try:
            self.assertEqual(request("/healthz",authenticated=False).status,200)
            with self.assertRaises(urllib.error.HTTPError) as exc:
                request("/api/extensions",authenticated=False)
            self.assertEqual(exc.exception.code,401)
            with self.assertRaises(urllib.error.HTTPError) as exc:
                request("/api/extensions","POST",csrf=False,data={"number":"2001","name":"Office"})
            self.assertEqual(exc.exception.code,403)
            with request("/api/extensions","POST",data={"number":"2001","name":"Office"}) as resp:
                self.assertEqual(resp.status,201)
                self.assertIn("secret",json.load(resp))
            with request("/api/extensions") as resp:
                self.assertNotIn("secret",json.load(resp)[0])
            self.assertEqual(request("/api/publish","POST").status,200)
            self.assertEqual(request("/api/extensions/2001","DELETE").status,200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
