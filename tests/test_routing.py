import base64
import copy
import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
import os
import tempfile
import unittest
from pathlib import Path
from pbx import PBX, Conflict, handler, render
import routing


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pbx = PBX(self.root / "data", self.root / "config")
        self.pbx.create("2001", "Support")
        self.pbx.create("2002", "Office")
        self.cfg = {
            "groups":[{"number":"6000","name":"Support team","members":["2001","2002"],"timeout":30}],
            "trunks":[{"id":"test-peer","peer_ip":"192.0.2.20","port":5060}],
            "inbound":[{"trunk":"test-peer","did":"+15550101234","target":"6000"}],
            "outbound":[{"trunk":"test-peer","prefix":"9","length":11,"strip":1,"extensions":["2001"]}],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_render_routing(self):
        self.pbx.save_routing(0,self.cfg)
        self.assertTrue(self.pbx.status()["pending_changes"])
        self.pbx.publish()
        current = self.root / "config/current"
        sip=(current / "pjsip.conf").read_text()
        dial=(current / "extensions.conf").read_text()
        self.assertFalse(self.pbx.status()["pending_changes"])
        self.assertIn("Dial(PJSIP/2001&PJSIP/2002,30)",dial)
        self.assertIn("match=192.0.2.20/32",sip)
        self.assertIn("context=pbx2-in-test-peer",sip)
        self.assertIn("Goto(pbx2-internal,6000,1)",dial)
        self.assertIn("[pbx2-user-2001]",dial)
        self.assertNotIn("[pbx2-user-2002]",dial)
        self.assertIn("Dial(PJSIP/${EXTEN:1}@trunk-test-peer,60)",dial)
        incoming=dial.split("[pbx2-in-test-peer]",1)[1].split("[pbx2-user-2001]",1)[0]
        self.assertNotIn("include =>",incoming)
        self.assertNotIn("@trunk-",incoming)

    def test_referential_integrity(self):
        self.pbx.save_routing(0,self.cfg)
        with self.assertRaises(ValueError):
            self.pbx.delete("2001")
        with self.assertRaises(ValueError):
            self.pbx.create("6000","Collision")
        self.pbx.save_routing(1,routing.empty())
        self.pbx.delete("2001")

    def test_conflict_and_persistence(self):
        self.pbx.save_routing(0,self.cfg)
        with self.assertRaises(Conflict):
            self.pbx.save_routing(0,routing.empty())
        other=PBX(self.root/"data",self.root/"config")
        self.assertEqual(other.get_routing(),{"version":1,"config":self.cfg})

    def test_invalid_values(self):
        mutations=[
            ("groups",0,"number","2001"),
            ("groups",0,"members",["9999"]),
            ("groups",0,"members",["2001","2001"]),
            ("groups",0,"timeout",True),
            ("trunks",0,"peer_ip","0.0.0.0"),
            ("trunks",0,"peer_ip","192.0.2.20/24"),
            ("trunks",0,"id","test\ninclude=bad"),
            ("trunks",0,"port",65536),
            ("inbound",0,"target","9999"),
            ("inbound",0,"did","_X."),
            ("outbound",0,"prefix","9!"),
            ("outbound",0,"strip",2),
            ("outbound",0,"length",4),
            ("outbound",0,"extensions",[]),
        ]
        for kind,index,field,value in mutations:
            cfg=copy.deepcopy(self.cfg)
            cfg[kind][index][field]=value
            with self.subTest(kind=kind,field=field,value=value), self.assertRaises(ValueError):
                self.pbx.save_routing(0,cfg)

    def test_reject_overlap(self):
        self.cfg["outbound"].append({"trunk":"test-peer","prefix":"91","length":11,"strip":2,"extensions":["2001"]})
        with self.assertRaises(ValueError):
            self.pbx.save_routing(0,self.cfg)

    def test_different_extensions_can_use_matching_patterns(self):
        route=copy.deepcopy(self.cfg["outbound"][0])
        route["extensions"]=["2002"]
        self.cfg["outbound"].append(route)
        self.assertEqual(self.pbx.save_routing(0,self.cfg)["version"],1)

    def test_http_routing_api(self):
        password = "test-password-at-least-20"
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.pbx, password))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = "http://127.0.0.1:" + str(server.server_port)
        auth = "Basic " + base64.b64encode(("admin:" + password).encode()).decode()

        def req(path, data=None, authorized=True, csrf=True):
            headers = {}
            if authorized:
                headers["Authorization"] = auth
            if csrf:
                headers["X-PBX-Request"] = "1"
            if data is not None:
                headers["Content-Type"] = "application/json"
            return urllib.request.urlopen(urllib.request.Request(
                url + path, headers=headers, data=json.dumps(data).encode() if data is not None else None),
                timeout=3)
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                req("/api/routing", authorized=False)
            self.assertEqual(e.exception.code, 401)
            with req("/routing") as response:
                self.assertIn(b"Call routing", response.read())
            with req("/api/routing") as response:
                self.assertEqual(json.load(response)["version"], 0)
            submitted = {"version": 0, "config": self.cfg}
            with self.assertRaises(urllib.error.HTTPError) as e:
                req("/api/routing", submitted, csrf=False)
            self.assertEqual(e.exception.code, 403)
            with req("/api/routing", submitted) as response:
                self.assertEqual(json.load(response)["version"], 1)
            with self.assertRaises(urllib.error.HTTPError) as e:
                req("/api/routing", submitted)
            self.assertEqual(e.exception.code, 409)
            with req("/api/status") as response:
                status = json.load(response)
                self.assertEqual(status["trunks_count"], 1)
                self.assertTrue(status["pending_changes"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_fresh_defaults_have_no_trunk_or_outbound(self):
        pjsip,dial=render([("2001","Support","a"*48)])
        self.assertNotIn("trunk-",pjsip)
        self.assertNotIn("trunk-",dial)


if __name__ == "__main__":
    unittest.main()
