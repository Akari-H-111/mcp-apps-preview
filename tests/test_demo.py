"""Exercise the local fixture through the same preview and CLI used for other servers."""

import json
from pathlib import Path
import os
from queue import Queue
import subprocess
import sys
from threading import Thread
import unittest
from urllib.request import urlopen

from mcp_apps_preview.client import MCPError, UI_MIME
from mcp_apps_preview.demo import DemoClient, LABEL, URI
from mcp_apps_preview.server import Preview


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.preview = Preview(DemoClient(), LABEL)

    def test_default_board_and_stop_lookup(self):
        board = self.preview.call("departure_board", {}, "host")
        self.assertIn("08:12 to Tide Gardens", board["content"][0]["text"])
        first = board["structuredContent"]["departures"][0]
        self.assertEqual(first, {"time": "08:12", "destination": "Tide Gardens", "tripId": "N12", "platform": "2"})
        itinerary = self.preview.call("trip_stops", {"tripId": first["tripId"]}, "app")
        self.assertEqual(itinerary["structuredContent"]["stops"], [
            {"time": "08:12", "station": "Harbor Exchange"},
            {"time": "08:19", "station": "Glass Market"},
            {"time": "08:28", "station": "Tide Gardens"},
        ])
        resource = self.preview.resource(URI)
        self.assertEqual(resource["mimeType"], UI_MIME)
        self.assertIn("ui/initialize", resource["text"])
        self.assertIn("app.callTool('trip_stops'", resource["text"])

    def test_station_selection_and_invalid_inputs(self):
        board = self.preview.call("departure_board", {"station": "Cobalt Pier"}, "host")
        self.assertEqual([train["tripId"] for train in board["structuredContent"]["departures"]], ["C34"])
        for tool, args, caller in [("departure_board", {"station": ""}, "host"),
                                   ("trip_stops", {}, "app"), ("trip_stops", {"tripId": "missing"}, "app"),
                                   ("list_stations", {"station": "unused"}, "host")]:
            with self.subTest(tool=tool, args=args), self.assertRaises(MCPError):
                self.preview.call(tool, args, caller)
        with self.assertRaises(PermissionError):
            self.preview.call("trip_stops", {"tripId": "N12"}, "host")

    def test_cli_lint(self):
        call = subprocess.run([sys.executable, "-m", "mcp_apps_preview", "lint", "--demo", "--json",
                               "--call", "departure_board", "{}", "--call", "trip_stops", '{"tripId":"N12"}'],
                              capture_output=True, text=True)
        self.assertEqual(call.returncode, 0, call.stderr)
        report = json.loads(call.stdout)
        self.assertEqual((report["counts"]["error"], report["counts"]["warning"]), (0, 0))

    def test_cli_serve(self):
        process = subprocess.Popen([sys.executable, "-u", "-m", "mcp_apps_preview", "serve", "--demo", "--port", "0"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            startup = Queue()

            def read_address():
                startup.put((process.stdout.readline(), process.stdout.readline()))

            reader = Thread(target=read_address, daemon=True)
            reader.start()
            message, address = startup.get(timeout=8)
            self.assertIn(LABEL.encode(), message)
            url = address.decode().split()[0]
            with urlopen(url + "api/server", timeout=5) as response:
                info = json.load(response)
            self.assertIs(info["demo"], True)
            self.assertEqual(info["label"], LABEL)
            self.assertEqual(info["tools"][0]["name"], "departure_board")
        finally:
            process.terminate()
            process.wait(timeout=5)
            reader.join(timeout=5)
            process.stdout.close()
            process.stderr.close()

    def test_timetable_consistency_in_lean(self):
        # Use the installed executable directly so that a test never downloads Lean.
        lean = (Path(os.environ.get("ELAN_HOME", Path.home() / ".elan")) / "toolchains" /
                "leanprover--lean4---v4.34.1" / "bin" / "lean")
        if not lean.is_file():
            self.skipTest("Lean 4.34.1 is optional")

        stations = self.preview.call("list_stations", {}, "host")["structuredContent"]["stations"]
        boards = []
        for station in stations:
            board = self.preview.call("departure_board", {"station": station}, "host")["structuredContent"]
            self.assertEqual(board["station"], station)
            for train in board["departures"]:
                boards.append((train["tripId"], station, train["time"], train["destination"]))

        tools = self.preview.describe()["tools"]
        trip_tool = next(tool for tool in tools if tool["name"] == "trip_stops")
        trip_ids = trip_tool["inputSchema"]["properties"]["tripId"]["enum"]
        itineraries = []
        for trip in trip_ids:
            itinerary = self.preview.call("trip_stops", {"tripId": trip}, "app")["structuredContent"]
            stops = [(stop["station"], stop["time"]) for stop in itinerary["stops"]]
            for _, time in stops:
                self.assertRegex(time, r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
            itineraries.append((itinerary["tripId"], stops))
            self.assertEqual(itinerary["tripId"], trip)

        def literal(value):
            if isinstance(value, str):
                return json.dumps(value, ensure_ascii=False)
            left, right = ("(", ")") if isinstance(value, tuple) else ("[", "]")
            return left + ", ".join(map(literal, value)) + right

        # Lean checks this finite snapshot of public responses each time the fixture changes.
        proof = f"""
import Std
def boards : List (String × String × String × String) := {literal(boards)}
def trips : List (String × List (String × String)) := {literal(itineraries)}
def agrees (row : String × String × String × String) (trip : String × List (String × String)) : Bool :=
  let (id, origin, time, dest) := row
  id == trip.1 && trip.2.head? == some (origin, time) &&
    (trip.2.getLast?.map Prod.fst) == some dest
example : (boards.map Prod.fst).Nodup := by decide
example : (trips.map Prod.fst).Nodup := by decide
example : boards.all (fun row => trips.any (agrees row)) := by decide
example : trips.all (fun trip => boards.any (fun row => agrees row trip)) := by decide
example : trips.all (fun trip => trip.2.length >= 2 &&
  decide ((trip.2.map Prod.snd).Pairwise (· < ·))) := by decide
"""
        check = subprocess.run([str(lean), "--stdin"], input=proof, text=True, capture_output=True, timeout=45)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
