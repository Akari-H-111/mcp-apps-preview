# Preview dispatch

## Proof in Lean 4.34.1

The input is a caller and the list of tool definitions that match the requested name. Each entry records the visibility of one tool. A malformed definition has its own value. The caller is the host, an app or an invalid value.

| Condition in order | Decision |
| --- | --- |
| Invalid caller | `invalid` |
| No matches | `missing` |
| Two or more matches | `duplicate` |
| One malformed match | `malformed` |
| Host with an app-only tool, or app with a model-only tool | `hidden` |
| One remaining match | `allow` |

- [dispatch_exact](Dispatch.lean#L45) proves that the function returns a decision if and only if the independent rules in `Contract` derive it. The theorem covers lists of every length.
- [allow_iff](Dispatch.lean#L65) gives the six ways to qualify. The host needs a single tool with model visibility. An app needs a single tool with app visibility. Both callers can use a tool that declares both roles or omits visibility.

## Link to Python

[Preview.call](../mcp_apps_preview/server.py#L77) checks the request and filters by exact name. An invalid caller skips discovery. The production function [dispatch](../mcp_apps_preview/server.py#L37) checks the matching definitions. A valid visibility list contains one or more entries drawn from `model` and `app`. Order and repetition do not change membership. Invalid UI metadata, a bad resource URI or a malformed schema object can also produce `malformed`.

[The differential test](../tests/test_contract_dispatch.py) compares Lean with Python for each caller and every ordered list of zero, one or two entries. Five possible values per entry give 3 × (1 + 5 + 25) = 93 comparisons. Two entries represent the entire duplicate branch. The test checks both axiom reports and rejects duplicate or missing rows. A separate test exercises the same cases through `Preview.call` with unrelated tool names present. It checks that the client receives exactly one unchanged call on approval and none on rejection.

The proof starts after name matching and classification. Python parsing, classification, actual calls, HTTP, stdio, lint and browser behavior fall outside the theorem. The comparison covers finite fixtures. The CLI can explicitly exercise tools from either role during lint.

## Replay from the project root

```sh
lean +leanprover/lean4:v4.34.1 --run formal/Dispatch.lean
python3 -B -m unittest discover -s tests -p 'test_contract*.py' -v
```

The differential test uses the installed Lean 4.34.1 binary under Elan. Without that toolchain it reports a skip. Check for a pass on `test_lean_decisions` when replaying the comparison.
