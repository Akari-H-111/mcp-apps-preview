# MCP Apps Preview

Run an MCP tool locally and inspect the view it returns alongside the request, result and messages. Switch between chat, phone and fixed display sizes without calling the tool again.

**[Try the transit demo](#try-the-transit-demo)** · [Connect a server](#connect-a-server) · [Lint rules](docs/REFERENCE.md#lint-rules) · [View client](docs/REFERENCE.md#inline-view-client)

[![Harbor Exchange departure board in the local preview host](docs/timetable.png)](docs/studio.png)

## Try the transit demo

Use Python 3.9 or later. The example runs from the checkout with the standard library and fictional data.

```sh
git clone https://github.com/Akari-H-111/mcp-apps-preview.git
cd mcp-apps-preview
python3 -B -m mcp_apps_preview serve --demo --port 8912 --open
```

1. In the [local preview](http://127.0.0.1:8912/), expand **08:12** at Harbor Exchange. The app calls `trip_stops` to show the route. Look for **08:19 · Glass Market**.
2. Choose **Cobalt Pier** in the request panel. Select **Run tool** or press Ctrl/⌘ + Enter. The timetable now includes **08:34**.
3. Switch to **Phone** and change the theme. The status strip shows the view’s dimensions and the scale used to fit your screen.

On macOS, `Launch.command` also starts the demo. Only the built-in demo runs a tool on startup.

## Connect a server

Use a trusted test server with sample data. Replace the URL or stdio command and tool arguments with your own. The default host opens on `127.0.0.1:8790` and loads views from a separate origin on `localhost:8790`.

```sh
python3 -m mcp_apps_preview serve --url http://127.0.0.1:8000/mcp --open
```

The host keeps a draft for each tool in memory. Switching tools discards late replies from the previous view. The server may still complete a request you started.

<details>
<summary>Run the bundled FastMCP dice server with Python 3.10 or later</summary>

From the checkout in a POSIX shell, create an isolated environment and start the server.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[example]'
python examples/dice_server.py
```

In a second terminal in the same checkout, run the host.

```sh
.venv/bin/mcp-apps-preview serve --url http://127.0.0.1:8001/mcp --open
```

</details>

## Inspect and export

**Messages** keeps the latest 200 entries and shortens long payloads. **Result** and **Lint** export the full parsed JSON. Review the files before sharing them.

JavaScript numbers have limited precision. The request form rejects numbers outside the safe integer range. Numeric IDs in a server response may still round in the view and export. Use strings for large IDs when the schema allows it.

[Full workbench](docs/studio.png) · [Lint report](docs/studio-lint.png) · [Inline client example](docs/REFERENCE.md#inline-view-client)

## Run checks from a terminal

```sh
python3 -m mcp_apps_preview lint --demo --json
python3 -m mcp_apps_preview lint --url http://127.0.0.1:8000/mcp
python3 -m mcp_apps_preview lint --stdio "python my_server.py" --call my_tool '{"id": 1}' --json
```

The first command works offline. The others require your own server. `--call` invokes the named tool. Exit codes are 0 for a pass, 1 for lint errors and 2 for invocation or connection failure.

Run `python3 -B -m unittest discover -s tests -v` for the test suite. The [Lean model](formal/MODEL.md) covers tool dispatch. Separate comparisons and [browser tests](ACCEPTANCE.md) check the implementation. This host implements part of the [January 2026 MCP Apps protocol](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx). It cannot certify an app.

[Project background](docs/REFERENCE.md#why-this-exists) · [Checks](https://github.com/Akari-H-111/mcp-apps-preview/actions) · [MIT license](LICENSE)

Independent project. No affiliation with the Model Context Protocol project.
