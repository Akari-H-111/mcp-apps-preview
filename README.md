# mcp-apps-preview

A local workbench for developers who build MCP Apps. Browse a server’s tools, run a request, inspect the rendered view and export the result or a diagnostic report.

## Try it with sample data

Run with Python 3.9 or later from the project root. No external service or Python runtime dependency is required for the built-in example.

```sh
python3 -B -m mcp_apps_preview serve --demo --port 8912 --open
```

On macOS you can also double-click `Launch.command`. The demo opens [Northline Transit](http://127.0.0.1:8912/). Expand the 08:12 train to load stops through the app-only tool. Choose **Cobalt Pier** and **Run tool** to see a different timetable. The data are fictional.

![Preview with a local transit timetable and request inspector](docs/studio.png)

The demo runs its first request automatically. Connecting a development server loads tool descriptions and waits for you to run a tool. Choose a preset for chat, phone or a fixed display. The status strip shows the actual view size and the scale used to fit the workbench.

The host keeps each draft in memory by tool name. Selecting another tool discards late responses from the previous view. A server can still complete work after you leave a view. Use trusted test services with non-sensitive data. The host keeps up to 200 diagnostic entries and shortens long payloads. Result and lint exports contain their original JSON. Check them before sharing.

The command line supports stdio and Streamable HTTP. The host uses a separate local sandbox origin and implements a subset of the [MCP Apps protocol](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx). It targets the January 2026 revision. It does not certify arbitrary apps. See the [formal model](formal/MODEL.md) and [acceptance evidence](ACCEPTANCE.md).

## Use it

```bash
python3 -m pip install .
mcp-apps-preview lint  --url http://127.0.0.1:8000/mcp
mcp-apps-preview lint  --stdio "python my_server.py" --call my_tool '{"id": 1}' --json
mcp-apps-preview serve --url http://127.0.0.1:8000/mcp --open
```

`serve` opens http://127.0.0.1:8790. Views load from `http://localhost:8790`,
which is a different origin, as the spec requires for web hosts.

Try the bundled example (FastMCP from the MCP Python SDK 1.x: `pip install "mcp>=1.26,<2"`):

```bash
python examples/dice_server.py &
mcp-apps-preview serve --url http://127.0.0.1:8001/mcp --open
```

### Lint rules

| Severity | Rule | Spec requirement |
|---|---|---|
| error | `resource-scheme` | `resourceUri` MUST use `ui://` |
| error | `resource-missing` | The referenced resource MUST exist (`resources/read`) |
| error | `resource-mime`, `listed-mime` | mimeType MUST be `text/html;profile=mcp-app` |
| error | `resource-content`, `resource-blob`, `html-document` | Content MUST be a valid HTML5 document in `text` or base64 `blob` |
| error | `visibility` | `_meta.ui.visibility` ⊆ `{"model", "app"}` |
| error | `text-fallback` (with `--call`) | Tools MUST return a meaningful `content` array even when UI is available |
| warning | `deprecated-resource-uri` | The host also recognizes the earlier flat key |
| warning | `csp-resource-undeclared`, `csp-connect-undeclared` | Hosts MUST block undeclared domains; the view's scripts or fetches will fail |
| warning | `csp-origin`, `csp-unknown-key`, `prefers-border` | Malformed `_meta.ui` values |
| info | `no-handshake`, `cdn-sdk`, `app-only-without-view`, … | Advisory |

### Inline view client

```html
<script>/* paste mcp_apps_preview/web/view-client.js here */</script>
<script>
McpAppLite.connect({name: 'my-view', version: '1.0.0'}, {
  onToolResult: result => render(result.structuredContent),
}).then(app => {
  button.onclick = async () => render((await app.callTool('refresh', {})).structuredContent);
});
</script>
```

## Why this exists

It was extracted from a hackathon entry,
[Show Your Work](https://github.com/Akari-H-111/algebraic-constraint-compiler).
That project needed its MCP Apps certificate card to run inside a custom
smart-display host with a strict CSP. Along the way we hit problems that a
small, local tool solves:

- The reference examples import the App SDK from a CDN inside the view, and
  strict-CSP or offline hosts can't run that.
- The reference sandbox proxy takes its CSP from a TypeScript dev server. The
  static `sandbox.html` here injects the CSP in-page and runs on any static
  host.
- Size notifications depend on layout, and layout may not happen in hidden
  panes. The smart-display preset shows how a view behaves in a fixed
  container.

Use `python3 -m mcp_apps_preview lint --demo --json` for a local check. The command exits with 0 for a pass, 1 for reported lint errors and 2 for an invocation or connection failure.

## Develop

```bash
python -m unittest discover -s tests -v   # standard library only; includes a fake stdio MCP server
```

MIT licensed. Not affiliated with the Model Context Protocol project.
