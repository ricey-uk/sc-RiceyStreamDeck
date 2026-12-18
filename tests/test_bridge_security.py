"""Checks that the loopback servers refuse requests from other websites.

Run from the repository root:  python3 -m unittest discover -s tests
Needs loguru and pillow, the same as the plugin itself.
"""

import http.client
import os
import socket
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "streamcontroller"))

from uk_ricey_SCRiceyStreamDeck import bridge as bridge_mod  # noqa: E402

WS_KEY = "dGhlIHNhbXBsZSBub25jZQ=="


class RequestAllowedTests(unittest.TestCase):
    def test_loopback_host_without_origin(self):
        self.assertTrue(bridge_mod._request_allowed("127.0.0.1:4000", None, 4000))
        self.assertTrue(bridge_mod._request_allowed("localhost:4000", None, 4000))

    def test_foreign_host_is_refused(self):
        self.assertFalse(bridge_mod._request_allowed("evil.example:4000", None, 4000))
        self.assertFalse(bridge_mod._request_allowed(None, None, 4000))

    def test_origin_must_be_our_inspector(self):
        ok = bridge_mod._request_allowed
        self.assertTrue(ok("127.0.0.1:5000", "http://127.0.0.1:4000", 4000))
        self.assertTrue(ok("127.0.0.1:5000", "http://localhost:4000", 4000))
        self.assertFalse(ok("127.0.0.1:5000", "https://evil.example", 4000))
        self.assertFalse(ok("127.0.0.1:5000", "http://127.0.0.1:9999", 4000))
        self.assertFalse(ok("127.0.0.1:5000", "null", 4000))
        self.assertFalse(ok("127.0.0.1:5000", "http://127.0.0.1:notaport", 4000))

    def test_js_json_cannot_close_a_script_tag(self):
        out = bridge_mod._js_json("</script><script>alert(1)</script>")
        self.assertNotIn("<", out)
        self.assertNotIn(">", out)


class LiveServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        pi_dir = os.path.join(cls.tmp.name, "bundle", "propertyinspector")
        os.makedirs(pi_dir)
        with open(os.path.join(pi_dir, "pi.html"), "w", encoding="utf-8") as fh:
            fh.write("<html><body>PI</body></html>")
        cls.bridge = bridge_mod.StarDeckBridge(cls.tmp.name, lambda: {}, lambda s: None)
        cls.bridge.start()
        cls.http_port = cls.bridge._http_port
        cls.ws_port = cls.bridge._ws_port

    @classmethod
    def tearDownClass(cls):
        cls.bridge.stop()
        cls.tmp.cleanup()

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=5)
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", "replace")
        conn.close()
        return resp.status, body

    def ws_status(self, extra_headers):
        sock = socket.create_connection(("127.0.0.1", self.ws_port), timeout=5)
        lines = [
            "GET / HTTP/1.1",
            f"Host: 127.0.0.1:{self.ws_port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {WS_KEY}",
            "Sec-WebSocket-Version: 13",
            *extra_headers,
            "",
            "",
        ]
        sock.sendall("\r\n".join(lines).encode("ascii"))
        status = sock.recv(256).split(b"\r\n", 1)[0].decode("ascii")
        sock.close()
        return status

    def test_index_served_to_loopback(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("Web Inspector", body)

    def test_rebinding_host_refused(self):
        status, _ = self.get("/", {"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_cross_site_origin_refused_over_http(self):
        status, _ = self.get("/", {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_ws_without_origin_accepted(self):
        self.assertIn("101", self.ws_status([]))

    def test_ws_from_own_inspector_accepted(self):
        self.assertIn("101", self.ws_status([f"Origin: http://127.0.0.1:{self.http_port}"]))

    def test_ws_from_other_site_refused(self):
        self.assertIn("403", self.ws_status(["Origin: https://evil.example"]))

    def test_inspector_context_cannot_break_out_of_script(self):
        payload = "%3C/script%3E%3Cscript%3Ealert(1)%3C/script%3E"
        status, body = self.get(f"/propertyinspector/inspector.html?context={payload}")
        self.assertEqual(status, 200)
        self.assertNotIn("alert(1)</script>", body)
        self.assertIn('const uuid = "__global__"', body)


if __name__ == "__main__":
    unittest.main()
