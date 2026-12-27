"""Standard-library MCP client for Streamable HTTP and stdio servers.

It advertises MCP Apps support (extension io.modelcontextprotocol/ui) so servers
that check client capabilities expose their UI-linked tools.
"""

import itertools
import json
import os
import shlex
import subprocess
import threading
import urllib.error
import urllib.request
from http.client import HTTPException

from . import __version__

PROTOCOL = "2025-11-25"
UI_EXTENSION = "io.modelcontextprotocol/ui"
UI_MIME = "text/html;profile=mcp-app"


class MCPError(RuntimeError):
    """A transport or JSON-RPC error. `code` is the JSON-RPC error code when known."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def _unwrap(data, ident):
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0" or "method" in data:
        raise MCPError("Expected a JSON-RPC 2.0 response")
    if type(data.get("id")) is not int or data["id"] != ident:
        raise MCPError(f"Expected response ID {ident}")
    if ("result" in data) == ("error" in data):
        raise MCPError("Expected either result or error")
    if "error" in data:
        error = data["error"]
        if not isinstance(error, dict) or not isinstance(error.get("message"), str):
            raise MCPError("Invalid JSON-RPC error")
        raise MCPError(error["message"], error.get("code"))
    if not isinstance(data["result"], dict):
        raise MCPError("Expected an MCP result object")
    return data["result"]


def _sse_result(response, ident):
    lines = []
    for raw in itertools.chain(response, [b""]):
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].removeprefix(" "))
        elif not line and lines:
            payload = "\n".join(lines)
            lines.clear()
            if not payload.strip():
                continue
            data = json.loads(payload)
            if isinstance(data, dict) and "method" not in data and data.get("id") == ident:
                return _unwrap(data, ident)
    raise MCPError(f"No SSE response for request {ident}")


class _Base:
    client_info = {"name": "mcp-apps-preview", "version": __version__}

    def __init__(self):
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.server_info, self.instructions, self.protocol, self.capabilities = None, "", None, {}

    def request(self, method, params=None):
        raise NotImplementedError

    def notify(self, method, params=None):
        raise NotImplementedError

    def connect(self):
        result = self.request("initialize", {
            "protocolVersion": PROTOCOL, "clientInfo": self.client_info,
            "capabilities": {"extensions": {UI_EXTENSION: {"mimeTypes": [UI_MIME]}}}})
        info = result.get("serverInfo")
        if not isinstance(info, dict) or not nonblank(info.get("name")):
            raise MCPError("initialize requires serverInfo with a name")
        if not nonblank(result.get("protocolVersion")) or not isinstance(result.get("capabilities"), dict):
            raise MCPError("initialize requires protocolVersion and capabilities")
        self.server_info = info
        self.instructions = result.get("instructions") or ""
        self.protocol = result.get("protocolVersion")
        self.capabilities = result.get("capabilities") or {}
        self.notify("notifications/initialized")
        return result

    def list_all(self, method, key):
        items, cursor, seen = [], None, set()
        for _ in range(100):
            result = self.request(method, {"cursor": cursor} if cursor is not None else {})
            if not isinstance(result, dict) or not isinstance(result.get(key), list):
                raise MCPError(f"{method} must return a {key} array")
            items.extend(result[key])
            cursor = result.get("nextCursor")
            if cursor is None:
                return items
            if not isinstance(cursor, str) or cursor in seen:
                raise MCPError(f"{method} returned an invalid or repeated cursor")
            seen.add(cursor)
        raise MCPError(f"{method} pagination did not terminate")

    def tools(self):
        return self.list_all("tools/list", "tools")

    def resources(self):
        if "resources" not in self.capabilities:
            return []
        return self.list_all("resources/list", "resources")

    def read(self, uri):
        return self.request("resources/read", {"uri": uri})

    def call(self, name, arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def close(self):
        pass


class HTTPClient(_Base):
    """Streamable HTTP: JSON-RPC over POST; accepts JSON or SSE responses."""

    def __init__(self, url, headers=None, timeout=60):
        super().__init__()
        self.url, self.timeout, self.extra = url, timeout, dict(headers or {})
        self.session_id = None

    def _post(self, message, expect):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": self.protocol or PROTOCOL, **self.extra}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        request = urllib.request.Request(self.url, data=json.dumps(message).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                self.session_id = response.headers.get("Mcp-Session-Id") or self.session_id
                if not expect:
                    return None
                if "text/event-stream" in response.headers.get("Content-Type", "").lower():
                    return _sse_result(response, message["id"])
                return _unwrap(json.loads(response.read().decode("utf-8")), message["id"])
        except urllib.error.HTTPError as exc:
            with exc:
                raise MCPError(f"HTTP {exc.code}: {exc.read(300).decode(errors='replace')}") from exc
        except urllib.error.URLError as exc:
            raise MCPError(f"Server unreachable at {self.url}: {exc.reason}") from exc
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            raise MCPError(f"Invalid HTTP response to {message['method']}: {exc}") from exc

    def request(self, method, params=None):
        with self._lock:
            return self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}}, True)

    def notify(self, method, params=None):
        with self._lock:
            self._post({"jsonrpc": "2.0", "method": method, "params": params or {}}, False)


class StdioClient(_Base):
    """stdio: newline-delimited JSON-RPC with a child process."""

    def __init__(self, command, timeout=60, env=None, cwd=None):
        super().__init__()
        argv = shlex.split(command) if isinstance(command, str) else list(command)
        self.process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        encoding="utf-8", bufsize=1, env={**os.environ, **(env or {})}, cwd=cwd)
        self.timeout = timeout
        self._responses = {}
        self._eof = False
        self._arrived = threading.Condition()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(message, dict) or "method" in message:
                    continue
                ident = message.get("id")
                with self._arrived:
                    if type(ident) is int and ident in self._responses and self._responses[ident] is None:
                        self._responses[ident] = message
                        self._arrived.notify_all()
        except (OSError, ValueError):
            pass
        finally:
            with self._arrived:
                self._eof = True
                self._arrived.notify_all()

    def _write(self, message):
        if self.process.poll() is not None:
            raise MCPError("stdio server exited")
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as exc:
            raise MCPError(f"Cannot write to stdio server: {exc}") from exc

    def request(self, method, params=None):
        with self._arrived:
            ident = next(self._ids)
            self._responses[ident] = None
        try:
            with self._lock:
                self._write({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
            with self._arrived:
                done = self._arrived.wait_for(lambda: self._responses[ident] is not None or self._eof,
                                              timeout=self.timeout)
                if self._responses[ident] is None:
                    reason = "stdio closed" if done else "timeout"
                    raise MCPError(f"No response to {method} ({reason})")
                return _unwrap(self._responses[ident], ident)
        finally:
            with self._arrived:
                self._responses.pop(ident)

    def notify(self, method, params=None):
        with self._lock:
            self._write({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except OSError:
                pass


def open_client(url=None, stdio=None, headers=None):
    if bool(url) == bool(stdio):
        raise ValueError("Give exactly one of --url or --stdio")
    client = HTTPClient(url, headers) if url else StdioClient(stdio)
    try:
        client.connect()
    except Exception:
        client.close()
        raise
    return client


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def valid_uri(value):
    return isinstance(value, str) and value.startswith("ui://") and len(value) > 5 and not any(
        ch.isspace() for ch in value)


def valid_visibility(value):
    return isinstance(value, list) and bool(value) and all(v in ("model", "app") for v in value)


def ui_link(tool):
    """(resourceUri, visibility, used_deprecated_key) for a tool per SEP-1865."""
    meta = tool.get("_meta", {})
    if not isinstance(meta, dict) or not isinstance(meta.get("ui", {}), dict):
        raise MCPError("Expected objects for _meta and _meta.ui")
    ui = meta.get("ui", {})
    uri = ui.get("resourceUri", meta.get("ui/resourceUri"))
    deprecated = "ui/resourceUri" in meta
    if uri is None and ("resourceUri" in ui or deprecated):
        raise MCPError("resourceUri must be a string")
    return uri, ui.get("visibility", ["model", "app"]), deprecated


__all__ = ["HTTPClient", "StdioClient", "MCPError", "open_client", "ui_link", "UI_MIME"]
