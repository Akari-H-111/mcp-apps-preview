import itertools
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock

from mcp_apps_preview.client import MCPError
from mcp_apps_preview.server import Preview, dispatch

LEAN = (Path(os.environ.get("ELAN_HOME", Path.home() / ".elan")) / "toolchains" /
        "leanprover--lean4---v4.34.1" / "bin" / "lean")
PROOF = Path(__file__).resolve().parents[1] / "formal" / "Dispatch.lean"
CALLERS = {"host": "host", "app": "app", "invalid": "other"}
UI = {"omitted": {}, "model": {"visibility": ["model"]}, "app": {"visibility": ["app"]},
      "both": {"visibility": ["app", "model"]}, "malformed": {"visibility": ["app", "other"]}}


def cases():
    for caller in CALLERS:
        for size in range(3):
            for tags in itertools.product(UI, repeat=size):
                yield caller, tags


def tools(tags):
    return [{"name": "run", "_meta": {"ui": UI[tag]}} for tag in tags]


class DispatchTests(unittest.TestCase):
    @unittest.skipUnless(LEAN.is_file(), "Install Lean 4.34.1 to run the differential check")
    def test_lean_decisions(self):
        result = subprocess.run([str(LEAN), "--run", str(PROOF)], capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        for theorem in ("dispatch_exact", "allow_iff"):
            self.assertEqual(lines.pop(0), f"'{theorem}' does not depend on any axioms")
        expected = {}
        for line in lines:
            caller, labels, decision = line.split("|")
            tags = tuple(tag.removeprefix("Visibility.") for tag in labels.split(",") if tag)
            key = caller.removeprefix("Caller."), tags
            self.assertNotIn(key, expected)
            expected[key] = decision.removeprefix("Decision.")
        self.assertEqual(len(expected), 93)
        actual = {(caller, tags): dispatch(CALLERS[caller], tools(tags)) for caller, tags in cases()}
        self.assertEqual(actual, expected)

    def test_effects(self):
        permitted = {"host": {"omitted", "both", "model"}, "app": {"omitted", "both", "app"}}
        args = {"n": 0, "flag": False, "items": []}
        for caller, tags in cases():
            with self.subTest(caller=caller, tags=tags):
                client = Mock()
                client.tools.return_value = [{"name": "Run"}, *tools(tags), {"name": "run_more"}]
                client.call.return_value = {"content": []}
                preview = Preview(client, "local")
                if len(tags) == 1 and tags[0] in permitted.get(caller, ()):
                    self.assertIs(preview.call("run", args, caller), client.call.return_value)
                    client.call.assert_called_once_with("run", args)
                else:
                    error = (ValueError if caller == "invalid" else
                             MCPError if len(tags) > 1 or "malformed" in tags else PermissionError)
                    with self.assertRaises(error):
                        preview.call("run", args, CALLERS[caller])
                    client.call.assert_not_called()
                    if caller == "invalid":
                        client.tools.assert_not_called()

    def test_raw_visibility(self):
        for value in [None, False, {}, "model", [], [["app"]], ["model", {}], ["host"]]:
            self.assertEqual(dispatch("host", [{"_meta": {"ui": {"visibility": value}}}]), "malformed")
        for meta in (None, [], {"ui": "app"}, {"ui": None}):
            self.assertEqual(dispatch("app", [{"_meta": meta}]), "malformed")
        for caller in ("host", "app"):
            for roles in (["model", "app"], ["app", "model", "app"]):
                self.assertEqual(dispatch(caller, [{"_meta": {"ui": {"visibility": roles}}}]), "allow")
            self.assertEqual(dispatch(caller, [{}] * 3), "duplicate")
