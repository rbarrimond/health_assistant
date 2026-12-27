# Health Assistant API contracts

The Workout Intelligence Agent uses the **Health Assistant (Native Entra)** MCP catalog. Connect using the [gateway guide](../docs/devops/MCP_GATEWAY_DESIGN.md). The YAML files document the HTTP backend and supply the native tool catalog.

| Source | HTTP operations | Consumer |
| --- | ---: | --- |
| [Semantic API](openapi.yaml) | 19 | The native adapter exposes 18 as MCP tools. `healthCheck` stays REST-only. |
| [Operations API](openapi.operations.yaml) | 26 | Operators, integrations, OAuth callbacks and legacy assets |
| Union | 42 | [Function bindings](../function_app.py) across 38 paths |

Both contracts include `GET /api/health` and the current and historical training-state reads. Keep the shared responses in sync. A history row contains fewer fields than the current snapshot. Examples use an empty test store.

## Consumers and authorization

- MCP uses Entra OAuth on the Function App. The [agent guide](../docs/gpt/GPT_ACTIONS_GUIDE.md) covers the 14 read tools and four memory writes. Require explicit confirmation before any preference or observation change. Planning can trigger provider sync even though it is a read tool.
- Direct calls to protected Functions need `x-functions-key`. The native endpoint validates bearer tokens and dispatches in process. Keep credentials out of URLs and chat.
- Anonymous REST bindings include health, both provider callbacks and Withings webhook HEAD, GET and POST. See [provider setup](../docs/devops/BACKENDS.md).
- The legacy manifest and REST assets are separate from MCP discovery. Publishing a repository change does not refresh the running Function or bundled agent references.

## Checking changes

Compare the contracts with the effective bindings, [Postman coverage](../tests/postman/API_ALIGNMENT.md), native tool map and connected catalog. Validate both OpenAPI 3.1 documents. Check response examples against handler output, including missing measurements and inclusive date ranges.
