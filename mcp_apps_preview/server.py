"""Local MCP Apps preview host: a web page that renders any server's ui:// views.

The page is a spec-following web host: it wraps each view in a cross-origin
sandbox proxy (127.0.0.1 <-> localhost), injects the declared CSP, runs the
ui/initialize handshake, delivers tool input and results, proxies app-initiated
tools/call with visibility enforcement, and logs every JSON-RPC message.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .client import MCPError, UI_MIME, ui_link, nonblank, valid_visibility, valid_uri
from .lint import lint, resource_item, resource_html

WEB = Path(__file__).with_name("web")
STATIC = {"/": ("host.html", "text/html"), "/host.js": ("host.js", "text/javascript"),
          "/host.css": ("host.css", "text/css"), "/sandbox.html": ("sandbox.html", "text/html"),
          "/view-client.js": ("view-client.js", "text/javascript")}
MAX_BODY = 2_000_000
ROLES = {"host": "model", "app": "app"}


def _tool_link(tool):
    uri, visibility, _ = ui_link(tool)
    if not valid_visibility(visibility):
        raise MCPError(f"Invalid visibility for tool {tool.get('name')!r}")
    if uri is not None and not valid_uri(uri):
        raise MCPError(f"Invalid resource URI for tool {tool.get('name')!r}")
    if not isinstance(tool.get("inputSchema", {}), dict):
        raise MCPError(f"Invalid input schema for tool {tool.get('name')!r}")
    return uri, visibility


def dispatch(caller, matches):
    if not isinstance(caller, str) or caller not in ROLES:
        return "invalid"
    if not matches:
        return "missing"
    if len(matches) != 1:
        return "duplicate"
    try:
        _, visibility = _tool_link(matches[0])
    except MCPError:
        return "malformed"
    return "allow" if ROLES[caller] in visibility else "hidden"


class Preview:
    def __init__(self, client, label, *, demo=False):
        self.client, self.label, self.demo = client, label, demo

    def _tools(self):
        tools = self.client.tools()
        if not isinstance(tools, list) or any(
                not isinstance(t, dict) or not nonblank(t.get("name")) for t in tools):
            raise MCPError("tools/list must return tools with nonempty names")
        return tools

    def describe(self):
        tools = []
        seen = set()
        for tool in self._tools():
            name = tool["name"]
            if name in seen:
                raise MCPError(f"Duplicate tool {name!r}")
            seen.add(name)
            uri, visibility = _tool_link(tool)
            tools.append({"name": name, "title": tool.get("title"), "description": tool.get("description", ""),
                          "inputSchema": tool.get("inputSchema", {}), "ui": uri, "visibility": visibility})
        tools.sort(key=lambda t: (t["ui"] is None, t["name"]))
        return {"version": __version__, "server": self.client.server_info, "protocol": self.client.protocol,
                "label": self.label, "tools": tools, "demo": self.demo}

    def call(self, name, arguments, caller):
        if not nonblank(name) or not isinstance(arguments, dict):
            raise ValueError("Expected a nonempty tool name and an object for arguments")
        tools = self._tools() if isinstance(caller, str) and caller in ROLES else []
        matches = [t for t in tools if t["name"] == name]
        decision = dispatch(caller, matches)
        if decision == "allow":
            result = self.client.call(name, arguments)
            if not isinstance(result, dict) or not isinstance(result.get("content"), list):
                raise MCPError(f"Expected a content array from tool {name!r}")
            return result
        if decision == "invalid":
            raise ValueError("caller must be host or app")
        if decision == "missing":
            raise PermissionError(f"Unknown tool {name!r}")
        if decision == "hidden":
            raise PermissionError(f"Tool {name!r} visibility does not include {ROLES[caller]!r}")
        if decision == "duplicate":
            raise MCPError(f"Duplicate tool {name!r}")
        raise MCPError(f"Invalid tool definition for {name!r}")

    def resource(self, uri):
        if not valid_uri(uri):
            raise PermissionError("Only ui:// resources are rendered")
        item = resource_item(self.client.read(uri), uri)
        if item.get("mimeType") != UI_MIME:
            raise MCPError(f"Expected {UI_MIME} for {uri}")
        resource_html(item)
        return item


def make_handler(preview):
    class Handler(BaseHTTPRequestHandler):
        server_version = "mcp-apps-preview/" + __version__

        def log_message(self, fmt, *args):
            pass

        def _send(self, status, body, kind="application/json", extra=None):
            try:
                data = body if isinstance(body, bytes) else json.dumps(body, allow_nan=False).encode("utf-8")
            except (ValueError, TypeError, RecursionError):
                status, data = 502, b'{"error":"Invalid JSON from server"}'
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in STATIC:
                name, kind = STATIC[parsed.path]
                extra = {"Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-src http://127.0.0.1:* http://localhost:*; img-src 'self' data:"} if name == "host.html" else None
                return self._send(200, (WEB / name).read_bytes(), kind, extra)
            try:
                if parsed.path == "/api/server":
                    return self._send(200, preview.describe())
                if parsed.path == "/api/lint":
                    return self._send(200, lint(preview.client).to_json())
                if parsed.path == "/api/resource":
                    uris = parse_qs(parsed.query, keep_blank_values=True).get("uri", [])
                    if len(uris) != 1:
                        return self._send(400, {"error": "Expected one resource URI"})
                    return self._send(200, preview.resource(uris[0]))
            except PermissionError as exc:
                return self._send(403, {"error": str(exc)})
            except MCPError as exc:
                return self._send(502, {"error": str(exc), "code": exc.code})
            self._send(404, {"error": "Not found"})

        def do_POST(self):
            if self.path != "/api/call":
                return self._send(404, {"error": "Not found"})
            raw = self.headers.get("Content-Length", "")
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 18:
                return self._send(400, {"error": "Invalid Content-Length"})
            length = int(raw)
            if length > MAX_BODY:
                return self._send(413, {"error": "Request too large"})
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                json.dumps(body, allow_nan=False)
            except (ValueError, RecursionError):
                return self._send(400, {"error": "Invalid JSON"})
            if not isinstance(body, dict):
                return self._send(400, {"error": "Expected a JSON object"})
            try:
                return self._send(200, preview.call(body.get("name"), body.get("arguments", {}), body.get("caller")))
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            except PermissionError as exc:
                return self._send(403, {"error": str(exc)})
            except MCPError as exc:
                return self._send(502, {"error": str(exc), "code": exc.code})

    return Handler


def serve(client, label, port=8790, *, demo=False):
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(Preview(client, label, demo=demo)))
