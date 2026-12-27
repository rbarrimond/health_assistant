# Health Assistant API contracts

The Workout Intelligence Agent uses the **Health Assistant (Entra)** MCP catalog. Connect using the [gateway guide](../docs/devops/MCP_GATEWAY_DESIGN.md). The YAML files document the HTTP backend and supply the gateway import.

| Source | HTTP operations | Consumer |
| --- | ---: | --- |
| [Semantic API](openapi.yaml) | 19 | The Terraform map exposes 18 as MCP tools. `healthCheck` stays REST-only. |
| [Operations API](openapi.operations.yaml) | 25 | Operators, integrations, OAuth callbacks and legacy assets |
| Union | 41 | [Function bindings](../function_app.py) across 38 paths |

Both contracts include `GET /api/health` and the current and historical training-state reads. Keep the shared responses in sync. A history row contains fewer fields than the current snapshot. Examples use an empty test store.

## Consumers and authorization

- MCP uses Entra OAuth at APIM. The [agent guide](../docs/gpt/GPT_ACTIONS_GUIDE.md) covers the 14 read tools and four memory writes. Require explicit confirmation before any preference or observation change. Planning can trigger provider sync even though it is a read tool.
- Direct calls to protected Functions need `x-functions-key`. The semantic spec describes the gateway-facing bearer token. APIM supplies the backend key. Keep credentials out of URLs and chat.
- Anonymous bindings are `GET /api/health`, `GET /api/withings/callback` and `GET` or `POST /api/withings/webhook`. The OneDrive callback inherits Function authorization. See [provider limitations](../docs/devops/BACKENDS.md).
- The legacy manifest and REST assets are separate from MCP discovery. Publishing a repository change does not refresh the running gateway or bundled agent references.

## Checking changes

Compare the contracts with the effective bindings, [Postman coverage](../tests/postman/API_ALIGNMENT.md), Terraform tool map and connected catalog. Validate both OpenAPI 3.1 documents. Check response examples against handler output, including missing measurements and inclusive date ranges.
