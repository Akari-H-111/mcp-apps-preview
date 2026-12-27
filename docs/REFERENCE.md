# MCP Apps Preview reference

[Back to the quick start](../README.md) · [View client source](../mcp_apps_preview/web/view-client.js)

## Lint rules

| Severity | Rule | Spec requirement |
|---|---|---|
| error | `resource-scheme` | `resourceUri` MUST use `ui://` |
| error | `resource-missing` | The referenced resource MUST exist (`resources/read`) |
| error | `resource-mime`, `listed-mime` | mimeType MUST be `text/html;profile=mcp-app` |
| error | `resource-content`, `resource-blob`, `html-document` | Content MUST be a valid HTML5 document in `text` or base64 `blob` |
| error | `visibility` | `_meta.ui.visibility` ⊆ `{"model", "app"}` |
| error | `text-fallback` (with `--call`) | Tools MUST return a meaningful `content` array even when UI is available |
| warning | `deprecated-resource-uri` | The host also recognizes the earlier flat key |
| warning | `csp-resource-undeclared`, `csp-connect-undeclared` | Hosts MUST block undeclared domains. The view's scripts or fetches will fail |
| warning | `csp-origin`, `csp-unknown-key`, `prefers-border` | Malformed `_meta.ui` values |
| info | `no-handshake`, `cdn-sdk`, `app-only-without-view`, … | Advisory |

## Inline view client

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

- Some examples import the App SDK from a CDN inside the view, and
  strict-CSP or offline hosts can't run that.
- The reference sandbox proxy takes its CSP from a TypeScript dev server. The
  static `sandbox.html` here injects the CSP in-page and runs on any static
  host.
- Size notifications depend on layout, and layout may not happen in hidden
  panes. The smart-display preset shows how a view behaves in a fixed
  container.

Use `python3 -m mcp_apps_preview lint --demo --json` for a local check. The command exits with 0 for a pass, 1 for reported lint errors and 2 for an invocation or connection failure.
