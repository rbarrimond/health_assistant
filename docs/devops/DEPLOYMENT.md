# Deploying Health Assistant

The Function App, Entra registration and Workout Intelligence Agent plugin have separate release paths. A change to one can leave the others on older contracts.

| Component | How it changes | Check after release |
| --- | --- | --- |
| Python Function App | [Deploy workflow](../../.github/workflows/deploy.yml) in this repository | Tests, Oryx build, indexed functions and storage health |
| Entra resource and MCP settings | Reviewed Terraform plan and apply in [azure-infra](https://github.com/rbarrimond/azure-infra) | Protected resource metadata, challenge, grants, tool names and inputs |
| Workout Intelligence Agent | Update the skill and its bundled references separately | Compare with [the control layer](../gpt/INSTRUCTIONS.md) and [tool guide](../gpt/GPT_ACTIONS_GUIDE.md) |

## Before deployment

1. Follow [local setup](../../README.md#local-development) with Python 3.13 and isolated development storage. The package metadata still declares Python 3.10 as its minimum. CI only exercises 3.13.
2. Run `python -m pytest tests -v --cov=TrainingAnalyticsPlatform`. Review skipped integration tests separately. Do not point the suite at production.
3. Compare the [semantic](../../api_docs/openapi.yaml) and [operations](../../api_docs/openapi.operations.yaml) contracts with [function_app.py](../../function_app.py). Follow the [alignment checklist](../../tests/postman/API_ALIGNMENT.md). Review names, caller permissions, response shapes and versions before changing the native tool contract.
4. For resource changes, review the [Terraform root](https://github.com/rbarrimond/azure-infra/blob/main/main.tf) and its target environment. Check storage, Key Vault references, queues, DNS, provider settings, the Entra client and user lists, and the app's deployment target. Avoid creating a parallel Function App or deleting the shared resource group.

## Infrastructure and storage

The [Health module](https://github.com/rbarrimond/azure-infra/tree/main/modules/health-assistant) configures a Linux Function App with Always On, HTTPS, a managed identity, Key Vault references and a health check at `/api/health`. It uses the shared core B2 plan and Application Insights.

Terraform declares `HealthSecurity` for OAuth state and throttling, plus seven tables with the following default names. The [storage layer](../../TrainingAnalyticsPlatform/storage/storage_infrastructure.py) also attempts to create missing managed tables at initialization.

| Owner | Tables |
| --- | --- |
| Terraform and application | `Workouts`, `WeeklyRollups`, `IngestionState`, `Physiometrics`, `OneDriveTokens`, `TrainingState`, `SourceIngestionState` |
| Application only | `WithingsTokens`, `GarminTokens`, `WebhookDeduplication`, `AgentPreferences`, `AgentObservations`, `RateLimitDeferrals`, `AsyncIngestionOperations`, `GarminActivityIndex` |

The training-state routes compute projections on demand. The table's existence does not imply that they read persisted snapshots. The Azurite helper creates a smaller historical list including `WorkoutLaps`. Use `MANAGED_TABLE_NAMES` for current table coverage. Check [ingestion versions](data_architecture/INGESTION_SCHEMA.md) and the `workouts` container for canonical files and laps.

For Tables, an explicit connection string takes priority, followed by `AZURE_TABLES_CONNECTION_STRING`, `AZURE_STORAGE_CONNECTION_STRING`, `AzureWebJobsStorage` and finally `AZURE_STORAGE_ACCOUNT_URL` with `DefaultAzureCredential`. The host also needs working storage for timers and queues. Configure provider credentials through [BACKENDS.md](BACKENDS.md). Never put keys in plugin settings, committed Postman values, logs or documentation.

## CI/CD with GitHub Actions

A push to `main` or manual dispatch starts the deploy job. A pull request alone does not run it. The workflow installs `requirements.txt` and `.[dev]`, then runs `python -m pytest tests/ -v`. A failing test step blocks the deployment.

The workflow targets `func-healthassistant-prod-59o7` through `Azure/functions-action@v1` using `AZURE_FUNCTIONAPP_PUBLISH_PROFILE`. It submits the repository root with [`.funcignore`](../../.funcignore) filtering and enables a remote Oryx build. Set `API_DOCS_DIR=/home/site/wwwroot/api_docs` on the Linux worker. The checkout includes `api_docs/`. Check that a protected `GET /api/openapi.yaml` returns the expected semantic version and that an authenticated MCP client can list 18 tools. A 200 JSON-RPC response can still contain an error. The filter excludes `docs/`, tests, scripts and local Python packages. This workflow does not update Terraform or publish a ChatGPT plugin.

A documentation merge with `[skip ci]` leaves the deployed Function package unchanged. The deployed YAML supplies the native catalog. Deploy to update it.

## Verification and troubleshooting

- **Function health.** Request `GET /api/health` without credentials. The handler lists storage tables and reports 200 on success or 503 on degraded storage. A healthy response does not verify OAuth, provider sync, queue processing or analytics.
- **MCP.** Follow [gateway verification](MCP_GATEWAY_DESIGN.md#verification). Only the connector uses Entra bearer tokens. Direct protected Function requests use a Function key. Use `x-functions-key` in operator tooling to avoid putting keys in URLs.
- **OneDrive.** The browser supplies the provider `code` and the latest server-issued `state`. Both callbacks are anonymous at the Function host. The protected authorization endpoint binds a single-use state to the configured athlete for ten minutes. Restart consent after expiry or a failed exchange.
- **Withings.** The webhook accepts HEAD and empty verification pings. For a linked weight notification the app queues a sync in `withings-webhooks`. The worker rechecks the link and calls the authenticated checkpoint-based sync. Notification fields never supply measurements or advance the checkpoint. Check retries and the poison queue on failure.
- **Timers and queues.** Check the six timer bindings and all three queue consumers against the [schedule summary](../../README.md#scheduled-work). Check telemetry and queue outcomes independently of HTTP health. A planning response can succeed after a source failure.
- **Missing files or failed deployment.** Check the workflow target, publish profile, ignore rules and Oryx logs. For access failures distinguish the MCP bearer challenge from Function-key validation. See [monitoring](MONITORING.md) for investigation.

## Scaling and performance

The Function App shares plan capacity with other applications. Inspect CPU, memory, queue age, provider throttling and planning latency before scaling.

## Rollback

Restore the last compatible Function revision through the deployment workflow. Review Terraform separately for changes to the OAuth resource, settings or scope. Check storage schema compatibility before rolling back ingestion code. Verify health, authentication and discovery again before restoring normal usage. Restoring code does not revert persisted data.
