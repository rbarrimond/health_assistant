# Health Assistant MCP gateway

Version: 1.1.0

## Current architecture

The Workout Intelligence Agent uses **Health Assistant (Entra)**. The [Terraform root](https://github.com/rbarrimond/azure-infra/blob/main/main.tf) maps the exposed tool names to REST operations. The [gateway module](https://github.com/rbarrimond/azure-infra/tree/main/modules/health-assistant-mcp) implements the Entra resource, APIM source API, tools, policies, Key Vault reference and diagnostics. The APIM SKU defaults to `BasicV2_1`.

```text
Workout Intelligence Agent → Health Assistant (Entra) → APIM /health-assistant-mcp/mcp
  → APIM source API → HTTPS Function App /api/... → application handlers and storage
```

The Function App exposes REST, timers and queues. No native MCP route is registered in [function_app.py](../../function_app.py). Retiring APIM requires a replacement for protocol handling, discovery, delegated authorization, tool selection, throttling and telemetry. Keep this migration separate from documentation changes.

## Authentication and authorization

1. Obtain the URL and scope from the Terraform outputs `health_assistant_mcp_server_url` and `health_assistant_mcp_scope`. Configure the connector for Microsoft Entra OAuth. The metadata URL is `health_assistant_mcp_oauth_protected_resource_url`.
2. The MCP and source policies validate the bearer token using tenant-specific v2 OpenID metadata, the resource application's client ID as audience and the delegated `mcp.access` scope. The module adds client (`azp`) and user (`oid`) checks only for nonempty lists. Check both lists in the target environment. No APIM subscription key is required.
3. The MCP policy limits calls by request IP to 60 per 60 seconds. It returns a bearer challenge pointing to `/.well-known/oauth-protected-resource` on JWT rejection.
4. The source policy replaces `x-functions-key` with a Key Vault-backed named value and removes `Authorization` before calling the Function App. Never give the MCP client the backend key.

## MCP tool surface

The module imports [the semantic API](../../api_docs/openapi.yaml) from Git after converting it to OpenAPI 3.0.3. The explicit Terraform map selects 18 tools. `healthCheck` is a REST diagnostic only. The operations spec is excluded.

| Tool | Operation | Risk |
|---|---|---|
| `getAgentContext` | `GET /api/agent/context` | Read |
| `getAgentPreferences` | `GET /api/agent/preferences` | Read |
| `createAgentPreference` | `POST /api/agent/preferences` | Memory write |
| `updateAgentPreference` | `PATCH /api/agent/preferences/{preference_id}` | Memory write |
| `listAgentObservations` | `GET /api/agent/observations` | Read |
| `addAgentObservation` | `POST /api/agent/observations` | Memory write |
| `updateAgentObservation` | `PATCH /api/agent/observations/{observation_id}` | Memory write |
| `getPlanningContext` | `GET /api/planning/context` | Read with source refresh |
| `listWorkouts` | `GET /api/workouts` | Read |
| `getWorkout` | `GET /api/workouts/{workout_id}` | Read |
| `getWorkoutLap` | `GET /api/workouts/{workout_id}/laps/{lap_index}` | Read |
| `listWeeklyRollups` | `GET /api/rollups/weekly` | Read |
| `getZoneDistribution` | `GET /api/analysis/zones` | Read |
| `getEfficiencyTrends` | `GET /api/analysis/efficiency` | Read |
| `getCurrentPhysiometrics` | `GET /api/physiometrics/current` | Read |
| `getPhysiometricsHistory` | `GET /api/physiometrics/history` | Read |
| `getCurrentTrainingState` | `GET /api/training-state/current` | Read |
| `getTrainingStateHistory` | `GET /api/training-state/history` | Read |

For live athlete context, start with `getAgentContext`. Use `getPlanningContext` for planning, readiness and freshness-dependent reads. OneDrive incremental sync is attempted on every planning request. Other enabled sources can reuse recent successes on the same worker. Check returned dates before claiming freshness.

All four memory mutations require explicit user confirmation under the [control layer](../gpt/INSTRUCTIONS.md). The `x-mcp` hints describe intent. They do not enforce confirmation at the Function handler. No tool in the catalog edits workout or physiometric metrics.

## Design goals and implementation gaps

The [original design proposal](https://github.com/rbarrimond/health_assistant/blob/0476afcc5b4dfab425fac64b2456185744f2237d/docs/devops/MCP_GATEWAY_DESIGN.md) records the earlier isolation, audit and authorization goals. Check these against the deployed policies before relying on them.

- The Terraform backend URL uses the public DNS hostname. These modules do not establish a private endpoint, private DNS path or APIM-only ingress. Verify network restrictions separately.
- An approved caller and the `athlete_id` request field are different concepts. The policies do not bind that field to an Entra identity. Keep the single-athlete assumption explicit. Multi-athlete access requires an authorization design.
- Separate write quotas, per-user throttling, a mandatory approval check at the backend and a dedicated audit event per mutation are design goals. The current gateway policy does not implement them.
- The live catalog controls callable inputs. Terraform supplies tool descriptions independently of the OpenAPI text. A Git edit does not automatically refresh APIM, the connected tool schema or the agent's bundled files.

## Verification

1. Compare the source operation IDs with the Terraform tool map and the connected catalog. Review [the API alignment report](../../tests/postman/API_ALIGNMENT.md) and both OpenAPI documents before a release.
2. Verify the public discovery response, exact resource URL, authorization server and delegated scope. Confirm that a request without a valid bearer token receives a 401 challenge.
3. With an approved test account, initialize MCP and list tools. Compare required parameters and available tools. Keep ingestion, configuration, provider OAuth and webhook functions outside the catalog.
4. Use isolated fixtures for mutation and provider-refresh tests. Tool discovery alone does not establish the behavior of live reads, writes or sync. Check [deployment and rollback](DEPLOYMENT.md) and diagnostics independently.
