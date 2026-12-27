"""A local timetable fixture for the preview host and linter."""

from pathlib import Path

from .client import MCPError, PROTOCOL, UI_MIME

LABEL = "Built-in transit demo"
URI = "ui://northline/departures"
DEFAULT_STATION = "Harbor Exchange"

# Trip, platform, ordered (local time, station) pairs.
TRIPS = (
    ("N12", "2", (("08:12", DEFAULT_STATION), ("08:19", "Glass Market"), ("08:28", "Tide Gardens"))),
    ("C18", "1", (("08:18", DEFAULT_STATION), ("08:24", "Foundry Lane"), ("08:33", "Cobalt Pier"))),
    ("N26", "2", (("08:26", DEFAULT_STATION), ("08:33", "Glass Market"), ("08:42", "Tide Gardens"))),
    ("C34", "3", (("08:34", "Cobalt Pier"), ("08:43", "Foundry Lane"), ("08:49", DEFAULT_STATION))),
)
STATIONS = list(dict.fromkeys(stops[0][1] for _, _, stops in TRIPS))


def tool(name, title, description, properties, ui, required=()):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    defaults = {key: field["default"] for key, field in properties.items() if "default" in field}
    if defaults:
        schema["examples"] = [defaults]
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description, "inputSchema": schema,
            "_meta": {"ui": ui}}


def result(text, **data):
    return {"content": [{"type": "text", "text": text}], "structuredContent": data}


class DemoClient:
    server_info = {"name": "Northline Transit", "version": "1.0"}
    protocol = PROTOCOL

    def tools(self):
        return [
            tool("departure_board", "Departure board", "Show trains that start at the selected station.",
                 {"station": {"type": "string", "default": DEFAULT_STATION, "enum": STATIONS}},
                 {"resourceUri": URI, "visibility": ["model"]}),
            tool("trip_stops", "Trip stops", "Read a train's stops and scheduled times.",
                 {"tripId": {"type": "string", "enum": [trip for trip, _, _ in TRIPS]}},
                 {"visibility": ["app"]}, required=["tripId"]),
            tool("list_stations", "Station directory", "List the starting stations in this timetable.",
                 {}, {"visibility": ["model"]}),
        ]

    def resources(self):
        return [{"uri": URI, "name": "Northline departures", "mimeType": UI_MIME}]

    def read(self, uri):
        if uri != URI:
            raise MCPError(f"Unknown resource: {uri}")
        sdk = Path(__file__).with_name("web").joinpath("view-client.js").read_text(encoding="utf-8")
        return {"contents": [{**self.resources()[0], "text": VIEW.replace("/* VIEW_CLIENT */", sdk),
                              "_meta": {"ui": {"csp": {}, "prefersBorder": True}}}]}

    def call(self, name, arguments):
        definition = next((item for item in self.tools() if item["name"] == name), None)
        if definition is None:
            raise MCPError(f"Unknown tool: {name}")
        schema = definition["inputSchema"]
        if not isinstance(arguments, dict) or arguments.keys() - schema["properties"].keys():
            raise MCPError(f"Expected arguments for {name}: {list(schema['properties'])}")
        if name == "list_stations":
            return result(", ".join(STATIONS), stations=STATIONS.copy())
        if name == "trip_stops":
            for trip, _, stops in TRIPS:
                if arguments.get("tripId") == trip:
                    return result(f"{trip}: " + ", ".join(f"{time} {stop}" for time, stop in stops),
                                  tripId=trip, stops=[{"time": time, "station": stop} for time, stop in stops])
            raise MCPError("Choose a trip ID from the departure board.")
        station = arguments.get("station", DEFAULT_STATION)
        if station not in STATIONS:
            raise MCPError("Choose a station: " + ", ".join(STATIONS))
        departures = [{"tripId": trip, "platform": platform, "time": stops[0][0], "destination": stops[-1][1]}
                      for trip, platform, stops in TRIPS if stops[0][1] == station]
        lines = [f"{d['time']} to {d['destination']}, platform {d['platform']} ({d['tripId']})" for d in departures]
        return result(f"{station} departures:\n" + "\n".join(lines), station=station, departures=departures)

    def close(self):
        pass


VIEW = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Northline departures</title>
<style>
* {box-sizing:border-box}
:root {--paper:#faf8f2;--ink:#11243c;--muted:#4c6073;--blue:#1857c7;--line:#ccd3d7;color-scheme:light}
:root[data-theme=dark] {--paper:#102033;--ink:#f4f6fb;--muted:#aec0d5;--blue:#91baff;--line:#43566c;color-scheme:dark}
body {margin:0;background:var(--paper);color:var(--ink);font:16px/1.4 system-ui,sans-serif}
main {max-width:52rem;margin:auto;padding:clamp(16px,4vw,32px)}
header {display:flex;align-items:center;gap:9px;color:var(--blue);font-size:.78rem;font-weight:750;letter-spacing:.08em}
header svg {width:26px;height:20px}
h1 {font-size:clamp(1.8rem,6vw,3.1rem);line-height:1.05;letter-spacing:-.05em;margin:.5em 0 .18em}
p {margin:0 0 1.25em;color:var(--muted)}
details {border-top:1px solid var(--line)}
details:last-child {border-bottom:1px solid var(--line)}
summary {display:grid;grid-template-columns:4.5em 1fr auto;align-items:center;gap:.5em;padding:12px 2px;cursor:pointer}
summary::-webkit-details-marker {display:none}
summary:focus-visible {outline:2px solid var(--blue);outline-offset:1px}
summary:hover strong {color:var(--blue)}
time {font-variant-numeric:tabular-nums;font-weight:700;color:var(--blue);font-size:1.3em}
strong,small {display:block}
small {color:var(--muted);font-size:.8rem}
.action {color:var(--blue);font-size:.84em}
ol {border-inline-start:2px solid var(--blue);margin:0 0 14px 1.2em;padding-inline-start:1.3em}
li {padding:.25em 0}
li::marker {color:var(--blue)}
@media(max-width:340px) {summary {grid-template-columns:3.5em 1fr auto} main {padding:12px}}
</style></head>
<body><main>
<header><svg aria-hidden="true" viewBox="0 0 30 20" fill="none" stroke="currentColor" stroke-width="3">
<path d="M1 16h8l9-12h11M1 10h6l6-8M17 16l5-6h7"/></svg>NORTHLINE TRANSIT</header>
<h1 id="station">Departures</h1><p>Sample timetable · Local times</p>
<section id="board" aria-label="Departures" aria-live="polite">Loading departures…</section>
</main><script>/* VIEW_CLIENT */</script><script>
const board = document.getElementById('board');
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}
function departureRow(train) {
  const row = document.createElement('details');
  const summary = document.createElement('summary');
  const route = document.createElement('span');
  route.append(element('strong', train.destination), element('small', train.tripId + ' · Platform ' + train.platform));
  const action = element('span', 'Stops +');
  action.className = 'action';
  summary.append(element('time', train.time), route, action);
  const detail = document.createElement('div');
  detail.setAttribute('aria-live', 'polite');
  row.append(summary, detail);
  let loaded = false;
  row.addEventListener('toggle', async () => {
    action.textContent = row.open ? 'Stops −' : 'Stops +';
    if (!row.open || loaded) return;
    loaded = true;
    detail.textContent = 'Loading stops…';
    try {
      const app = await connection;
      const response = await app.callTool('trip_stops', {tripId: train.tripId});
      const list = document.createElement('ol');
      for (const stop of response.structuredContent.stops) {
        list.append(element('li', stop.time + ' · ' + stop.station));
      }
      detail.replaceChildren(list);
    } catch (error) {
      loaded = false;
      detail.textContent = error.message + ' Close and reopen to retry.';
    }
  });
  return row;
}
const connection = McpAppLite.connect({name:'northline-board', version:'1.0'}, {
  onToolResult(result) {
    if (result.isError || !result.structuredContent) {
      board.textContent = result.content?.[0]?.text || 'Departures unavailable.';
      return;
    }
    const {station, departures} = result.structuredContent;
    document.getElementById('station').textContent = station;
    board.replaceChildren(...departures.map(departureRow));
  }
});
connection.catch(error => { board.textContent = error.message; });
</script></body></html>"""
