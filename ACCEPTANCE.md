# MCP Apps Preview 0.2.0rc1

A tool change during a call can attach an old response to a new view. The revised host captures the tool and its arguments and invalidates obsolete callbacks. It also checks the target frame before delivering an asynchronous reply. Switching tools does not cancel work at the server.

## Design review

The following checks use fixed requests and the local demo. X marks a dependency. Zero indicates that the named check excludes that parameter by construction.

| Requirement | Response parser | Dispatch decision | View lifetime | Layout and controls |
| --- | --- | --- | --- | --- |
| Correlate a transport response with its request | X | 0 | 0 | 0 |
| Decide which classified tool the caller may invoke | 0 | X | 0 | 0 |
| Attach a result to its initiating view through the API | X | X | X | 0 |
| Complete the browser workflow at multiple widths | X | X | X | X |

Check the client and dispatch decision first. Then test the view lifetime and the complete UI. The two low-level checks do not depend on each other. No representative usage distribution was available for an estimate of joint success or information content.

## Replay

Use Python 3.9 or newer. The two Lean tests require 4.34.1 through Elan. Install Chrome and use Node.js 22 or newer for the optional browser suite.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m mcp_apps_preview lint --demo --call departure_board '{}' --call trip_stops '{"tripId":"N12"}' --call list_stations '{}' --json
python3 -B -m mcp_apps_preview serve --demo --port 8912
```

While the demo runs, open a second terminal and run `npm ci --prefix qa` and `npm test --prefix qa`. Repeat with `QA_DPR=2 npm test --prefix qa` for double density. The test sets the Chrome process and the emulated viewport to the same scale. In a separate diagnostic, overriding only the viewport from 1× to 2× halved the embedded width in headless Chrome.

- All 25 Python tests passed locally with no skips. They include CLI validation, the HTTP API, JSON and SSE replies, pagination, a stdio fixture and a finite timetable consistency check in Lean. The three demo tool calls produced zero lint warnings or errors.
- In [Dispatch.lean](formal/Dispatch.lean), two theorems cover every list of classified matches. Lean reported no axiom dependencies. The [comparison](tests/test_contract_dispatch.py) checked 93 decisions and their effects. Six approvals forwarded a call once each. The remaining 87 cases forwarded none. The [model guide](formal/MODEL.md) identifies every assumption.
- Chrome checked nine responsive widths, theme propagation, a request from the transit view, malformed JSON, retry, the keyboard shortcut, delayed responses, tab focus, expanded view and export payloads. Display mode reported 960 × 540. Phone and chat reported widths of 390 and 720.
- A wheel installed into an isolated package directory served seven routes and passed demo lint. The package includes the local demo and the web client.

## Startup and input checks

The [Chrome suite](qa/browser.mjs) holds the app’s initialization notification, switches the host to dark mode and phone width, then releases the notification. The app must receive both changes. A separate check enters the numeric ID 9007199254740993 and verifies that the form reports a range error without making a call. Responses and exports still use JavaScript number precision.

## Operating limits

This is a local development host for trusted fixtures. The browser retains 200 recent messages and shortens long details. The full result and the lint report remain available as separate exports. Review the contents before sharing. The transport and iframe are outside the formal dispatch model. The linter checks a documented subset of the January 2026 Apps contract. It cannot certify all connected servers.

No live third-party MCP service, hosted CI run, screen reader, physical phone or production traffic was part of these checks. Before offering a hosted service, define tenant boundaries, data handling, cancellation and backpressure, capacity targets and operational monitoring. Preserve the preceding wheel for rollback and test the connected server again whenever its tool declarations change.
