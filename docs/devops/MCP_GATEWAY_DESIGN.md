# Native Health Assistant MCP

Version: 2.0.0

## Connection

Configure Health Assistant (Native Entra) for Streamable HTTP at `https://func-healthassistant-prod-59o7.azurewebsites.net/api/mcp`. The [Terraform module](https://github.com/rbarrimond/azure-infra/tree/main/modules/health-assistant-mcp) owns the Entra application and scope. Use the `health_assistant_mcp_server_url` and `health_assistant_mcp_scope` outputs for the target environment. Register the connector’s exact redirect URI on the approved OAuth client. Use delegated authorization code flow with PKCE and request offline access for renewal. Never supply a Function key.

The [Function App](../../function_app.py) uses an empty host prefix and explicitly preserves `/api` on existing routes. Both `/.well-known/oauth-protected-resource` and `/.well-known/oauth-protected-resource/api/mcp` publish [MCP discovery metadata](https://modelcontextprotocol.io/specification/latest/basic/authorization). Anonymous host bindings allow the [authorization adapter](../../TrainingAnalyticsPlatform/platform/health_auth.py) to issue a bearer challenge before SDK dispatch.

## Authorization and transport

- Require an Entra v2 RS256 access token for the configured tenant, issuer and audience. Validate time claims, delegated `mcp.access`, approved `azp` and the single allowed user `oid`. See [Microsoft’s claims guidance](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation). Application-only grants are refused.
- The sole approved user maps to `DEFAULT_ATHLETE_ID`. Reject a different athlete in any tool. Multiple configured users disable the endpoint. Direct REST access remains a separate operator credential boundary.
- Accept POST bodies up to 64 KiB on the configured Azure hostname. Reject foreign origins. The `HealthSecurity` table enforces 60 calls per user per UTC minute across workers. Storage failure denies dispatch. Authenticated GET and DELETE return 405.
- The [native adapter](../../TrainingAnalyticsPlatform/platform/health_mcp.py) uses the Python MCP SDK and the deployed [semantic spec](../../api_docs/openapi.yaml). It calls only the mapped adapters in process. It forwards no caller credentials and makes no loopback HTTP calls. The server is stateless.

## MCP tool surface

The 18 tools below exclude the health check and operational APIs.

| Tool | REST adapter | Access |
| --- | --- | --- |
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

All four memory mutations require explicit user confirmation under the [control layer](../gpt/INSTRUCTIONS.md). The SDK marks memory changes as writes. They do not enforce confirmation at the Function handler. No tool in the catalog edits workout or physiometric metrics.

## Verification

Run `python -m pytest tests/test_health_mcp.py tests/test_provider_security.py`. The tests use offline signing keys and synthetic records. Confirm the deployed resource URL, scope, 401 challenge, SDK initialization and tool catalog. Verify caller and athlete rejection with isolated fixtures. Monitor authorization failures, 429 responses and queue health. A successful discovery request alone cannot confirm a delegated session.
