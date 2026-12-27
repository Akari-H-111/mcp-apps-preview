import base64
import io
import json
import sys
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock, patch

from mcp_apps_preview.client import HTTPClient, MCPError, StdioClient, UI_MIME, open_client
from mcp_apps_preview.lint import lint
from mcp_apps_preview.server import serve

URI = "ui://local/board"
TOOL = {"name": "board", "_meta": {"ui": {"resourceUri": URI}}}
ITEM = {"uri": URI, "mimeType": UI_MIME, "text": "<!doctype html><html>Station</html>"}


def fixture():
    client = Mock(protocol="local", server_info={"name": "fixture", "demo": True})
    client.tools.return_value = [TOOL]
    client.resources.return_value = [{"uri": URI}]
    client.read.return_value = {"contents": [ITEM]}
    client.call.return_value = {"content": [{"type": "text", "text": "ok"}]}
    return client


class HostTests(unittest.TestCase):
    def setUp(self):
        self.client = fixture()
        self.server = serve(self.client, "local", 0)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def request(self, path, data=None, status=200):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            if data is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, data if isinstance(data, bytes) else json.dumps(data))
            response = conn.getresponse()
            body = json.load(response)
            self.assertEqual(response.status, status, body)
            if status != 200:
                self.assertTrue(body["error"])
            return body
        finally:
            conn.close()

    def test_call_validation(self):
        self.assertIs(self.request("/api/server")["demo"], False)
        request = {"caller": "host", "name": "board"}
        for body in [b"bad", b"\xff", [], 1, {}, dict(request, arguments=None),
                     dict(request, caller=[]), dict(request, arguments={"n": float("nan")}),
                     *(dict(request, name=x) for x in [None, 0, True, "", " ", {}])]:
            with self.subTest(body=body):
                self.request("/api/call", body, 400)
        self.client.tools.assert_called_once()
        self.request("/api/call", dict(request, name="Board"), 403)
        self.client.call.assert_not_called()
        self.request("/api/call", request)
        self.client.call.assert_called_once_with("board", {})
        self.client.call.return_value = {"content": {}}
        self.request("/api/call", request, 502)
        self.client.call.side_effect = MCPError("Missing station", -32602)
        self.assertEqual(self.request("/api/call", request, 502)["code"], -32602)

    def test_tool_identity(self):
        for catalog in [None, {}, [None], [{"name": 1}], [TOOL, TOOL], [dict(TOOL, inputSchema=False)],
                        [dict(TOOL, _meta={"ui": {"visibility": ["app", {}]}})],
                        [dict(TOOL, _meta={"ui": {"resourceUri": []}})]]:
            with self.subTest(catalog=catalog):
                self.client.tools.return_value = catalog
                self.request("/api/server", status=502)
                self.request("/api/call", {"caller": "host", "name": "board"}, 502)
                self.assertFalse(self.request("/api/lint")["ok"])
        self.client.call.assert_not_called()

    def test_exact_resource(self):
        path = "/api/resource?uri=" + URI
        self.request(path + "&uri=" + URI, status=400)
        self.client.read.assert_not_called()
        other = dict(ITEM, uri="ui://local/other")
        self.client.read.return_value = {"contents": [other, ITEM]}
        self.assertEqual(self.request(path), ITEM)
        for entries, rule in [
            ([other], "resource-uri-echo"), ([ITEM, ITEM], "resource-uri-echo"),
            ([{}], "resource-uri-echo"), ([], "resource-empty"), (True, "resource-empty"),
            ([dict(ITEM, mimeType="text/plain")], "resource-mime"),
            ([dict(ITEM, text=42)], "resource-content"), ([dict(ITEM, blob="AA==")], "resource-content"),
            ([dict(ITEM, _meta={"ui": False})], "resource-meta-shape"),
            ([{"uri": URI, "mimeType": UI_MIME, "blob": "?"}], "resource-blob")
        ]:
            with self.subTest(entries=entries):
                self.client.read.return_value = {"contents": entries}
                self.request(path, status=502)
                self.assertIn(rule, {e["rule"] for e in lint(self.client).errors})
        blob = base64.b64encode("<html>08:12 → 08:28</html>".encode()).decode()
        item = {"uri": URI, "mimeType": UI_MIME, "blob": blob}
        self.client.read.return_value = {"contents": [item]}
        self.assertEqual(self.request(path), item)
        self.assertTrue(lint(self.client).to_json()["ok"])

    def test_lint_fallback(self):
        for content in ([], [None], [{"type": "text", "text": " "}], [{"type": "image"}]):
            self.client.call.return_value = {"content": content}
            self.assertEqual([e["rule"] for e in lint(self.client, {"board": {}}).errors], ["text-fallback"])

    def test_lint_accumulates_errors(self):
        self.client.tools.return_value = [TOOL, TOOL, {"name": "bad", "_meta": []}]
        self.client.resources.return_value = [{"uri": URI}, {"uri": URI}, {"uri": []}]
        item = dict(ITEM, text='<html><script src="https://example.org/tool.js"></script></html>',
                    _meta={"ui": {"csp": {"resourceDomains": [{}]}}})
        self.client.read.return_value = {"contents": [item]}
        report = lint(self.client, {"board": {}, "other": {}})
        self.assertEqual({f["rule"] for f in report.errors}, {
            "tool-meta-shape", "duplicate-tool", "duplicate-resource", "resource-uri",
            "csp-shape", "call-failed"})
        self.client.read.assert_called_once_with(URI)
        self.client.call.assert_not_called()


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = HTTPClient("http://localhost/fixture")

    def response(self, body, kind="application/json"):
        stream = io.BytesIO(body)
        stream.headers = {"Content-Type": kind}
        with patch("urllib.request.urlopen", return_value=stream):
            return self.client.request("tools/list")

    def test_http_response_identity(self):
        for body in [b"bad", b"[]", b'{"jsonrpc":"2.0","id":1,"result":{}}',
                     b'{"jsonrpc":"2.0","id":4,"result":[]}', b'{"jsonrpc":"2.0","id":5,"error":"bad"}',
                     b'{"jsonrpc":"2.0","id":6,"result":{},"error":{}}']:
            with self.subTest(body=body), self.assertRaises(MCPError):
                self.response(body)
        with self.assertRaises(MCPError) as failure:
            self.response(b'{"jsonrpc":"2.0","id":7,"error":{"message":"Failed","code":-1}}')
        self.assertEqual(failure.exception.code, -1)

    def test_sse(self):
        body = (b': heartbeat\n\ndata: {"method":"progress"}\n\n'
                b'data: {"jsonrpc":"2.0","id":2,"result":{}}\n\n'
                b'data: {"jsonrpc":"2.0","id":1,\r\ndata: "result":{"tools":[]}}\r\n\r\n'
                b'data: later\n\n')
        self.assertEqual(self.response(body, "text/event-stream"), {"tools": []})

    def test_pagination(self):
        self.client.request = Mock(side_effect=[{"tools": [TOOL], "nextCursor": "p2"}, {"tools": []}])
        self.assertEqual(self.client.tools(), [TOOL])
        self.client.request.assert_called_with("tools/list", {"cursor": "p2"})
        for page in [{}, {"tools": {}}, {"tools": [], "nextCursor": 0}, {"tools": [], "nextCursor": "again"}]:
            self.client.request = Mock(return_value=page)
            with self.assertRaises(MCPError):
                self.client.tools()
            self.assertLessEqual(self.client.request.call_count, 2)

    def test_stdio_correlates_reply_and_handles_eof(self):
        source = """import sys
input()
print('[]')
print('{"jsonrpc":"2.0","id":true,"result":{"wrong":true}}')
print('{"jsonrpc":"2.0","id":2,"result":{"early":true}}')
print('{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}', flush=True)
input()
"""
        client = StdioClient([sys.executable, "-c", source], timeout=5)
        self.addCleanup(client.close)
        self.assertEqual(client.tools(), [])
        with self.assertRaisesRegex(MCPError, "stdio closed"):
            client.tools()

    def test_failed_connect_closes_client(self):
        with patch("mcp_apps_preview.client.StdioClient") as make:
            make.return_value.connect.side_effect = MCPError("initialize failed")
            with self.assertRaises(MCPError):
                open_client(stdio=["fixture"])
            make.return_value.close.assert_called_once_with()
