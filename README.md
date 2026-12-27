# Health Assistant - Workout Intelligence System

Azure Function App that parses FIT workout files from multiple sources (OneDrive Personal, Garmin Connect, direct upload), integrates body metrics from Withings, and provides a comprehensive Semantic API for training intelligence powered by ChatGPT.

The [Workout Intelligence Agent](docs/gpt/INSTRUCTIONS.md) uses the **Health Assistant (Native Entra)** connector. Azure API Management hosts the MCP server. This repository implements the Azure Functions REST backend, source integrations and training analytics.

## Quick Navigation

| Role | Start Here |
| --- | --- |
| **First time?** | [Architecture Overview](#architecture) below |
| **Deploying?** | [DEPLOYMENT.md](./docs/devops/DEPLOYMENT.md) |
| **Setting up dashboards?** | [MONITORING.md](./docs/devops/MONITORING.md) → Power BI section |
| **Building integrations?** | [SEMANTIC_LAYER_API.md](./docs/gpt/SEMANTIC_LAYER_API.md) |
| **Agent memory system?** | [AGENT_MEMORY.md](./docs/gpt/AGENT_MEMORY.md) |
| **Configuring backends?** | [BACKENDS.md](./docs/devops/BACKENDS.md) → OneDrive, Withings, Garmin |
| **Understanding the data model?** | [WORKOUT_SCHEMA.md](./docs/gpt/WORKOUT_SCHEMA.md) |
| **Chaos testing?** | [CHAOS.md](./docs/devops/CHAOS.md) |
| **Design philosophy?** | [WORKOUT_INTELLIGENCE_AGENT_VISION.md](./docs/gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md) |

## Architecture

```text
Data Sources
├── OneDrive Personal (/Apps/HealthFit) - FIT files via OAuth + Microsoft Graph
├── Garmin Connect - FIT activity sync + physiometrics sync
├── Withings - Body metrics via authorized sync
├── Intervals.icu - Physiometrics and training-state sync via API
└── Direct Upload - Manual FIT file ingestion
    ↓
Azure Functions App (HTTP, timer and queue triggers)
    ├── FIT Ingestion Layer
   │   ├── FIT Parser (fitdecode library)
    │   ├── Metric Computation (TSS, IF, NP, EF)
    │   └── Zone Calculation (HR/Power zones)
    ├── Backend Integration Layer
    │   ├── OneDrive OAuth + scheduled sync
    │   ├── Garmin activity + physiometrics sync
    │   ├── Intervals.icu physiometrics sync
    │   ├── Withings OAuth + Webhook
    │   └── Idempotency Tracking
    └── Handler Architecture
        ├── FitPayloadIngestionHandler
        ├── OneDriveSyncHandler
        ├── GarminSyncHandler
        ├── GarminPhysiometricsSyncHandler
        ├── IntervalsSyncHandler
        ├── PlanningContextPreSyncHandler
        ├── WeeklyRollupPreSyncHandler
        ├── QueryHandler
        ├── PhysiometricsHandler
        ├── WithingsHandler
        ├── ConfigHandler
        ├── HealthHandler
        └── AgentMemoryHandler
    ↓
Azure Table Storage (domain + operational tables)
    ├── Workouts (queryable subset, with metadata and laps in Blob Storage)
    ├── WeeklyRollups (aggregated training summaries)
    ├── IngestionState / SourceIngestionState (idempotency + source tracking)
    ├── Physiometrics (body composition and wellness snapshots)
    ├── AgentPreferences / AgentObservations (persistent agent memory)
    ├── OneDriveTokens / WithingsTokens / GarminTokens (OAuth/session persistence)
    └── Operational support tables (WebhookDeduplication, AsyncIngestionOperations, RateLimitDeferrals, GarminActivityIndex)
    ↓
Semantic Layer API (read + operations surfaces)
    ├── Agent Memory System
    │   ├── /api/agent/context (primary context loader)
    │   ├── /api/agent/preferences (training goals)
    │   └── /api/agent/observations (training insights)
    ├── Planning & Analysis (WorkoutProjection)
    │   ├── /api/planning/context (compact workout projections optimized for planning and LLM consumption)
    │   ├── /api/workouts (lightweight projections with optional filters)
    │   ├── /api/workouts/{workout_id} (full detail: zones, efficiency, metrics)
    │   ├── /api/rollups/weekly (aggregated summaries)
    │   └── /api/analysis/* and /api/training-state/*
    └── Configuration & Health
        ├── /api/physiometrics/* (body metrics)
        ├── /api/config/* (system configuration)
        └── /api/health (health check)
    ↓
Read Interfaces
├── Workout Intelligence Agent via Entra OAuth and native MCP
├── Power BI Dashboards (training analytics visualization)
└── Application Insights (system monitoring & telemetry)
```

### Data Flow

- **Ingestion Triggers**:
  - Weekly timer trigger for OneDrive sync (Microsoft Graph delta query)
  - Weekly timer triggers for Garmin activity sync and Garmin physiometrics sync
  - Weekly timer trigger for Intervals.icu physiometrics sync
  - Queue triggers for deferred retry and async ingestion workflows
  - Withings sync for body metrics and a separate notification endpoint
  - HTTP endpoint for manual FIT file uploads
  - Daily backup export to Azure Blob Storage
  - Weekly timer trigger for persisted rollup computation
  
- **Input**:
  - Base64-encoded FIT files + metadata (from OneDrive, Garmin Connect, or direct upload)
  - Withings, Garmin, and Intervals physiometric payloads (weight, composition, vitals, readiness/training-state signals)
  
- **Processing**:
  - FIT parsing with fitdecode library
  - Metric extraction (100+ fields)
  - Zone computation (HR: HRmax/LTHR/HRR; Power: 7-zone Coggan)
  - Training load calculation (TSS, IF, NP)
  - Aerobic efficiency metrics (EF, HR drift, decoupling)
  - Weekly rollup aggregation
  
- **Storage**:
  - Azure Tables with composite keys for efficient querying
  - Immutable workout records with embedded zone definitions
  - Time-series body metrics with Withings, Garmin, and Intervals integrations
  - Agent memory, OAuth/session state, and async operational tracking
  
- **Read Layer**:
  - Semantic API endpoints optimized for LLM consumption
  - Summary-first approach (full time-series on demand)
  - Built-in query protections (max results, date ranges)
  - Agent context on the first request needing live athlete data

## Configuration

### Required Environment Variables

For local Functions and Azurite set `AzureWebJobsStorage` to `UseDevelopmentStorage=true`. The application can use separate connection strings or a managed identity. See [storage configuration and precedence](docs/devops/DEPLOYMENT.md#infrastructure-and-storage).

**Azure Functions Runtime**:

- `FUNCTIONS_WORKER_RUNTIME`: Set to `python`

### Optional Configuration

**Athlete Settings**:

- `DEFAULT_ATHLETE_ID`: Default athlete identifier (default: `'rob'`)
- `DEFAULT_FTP`: Default Functional Threshold Power for power zones (default: `250` watts)
- `DEFAULT_MAX_HR`: Default maximum heart rate for HR zones (default: `190` bpm)

**Heart Rate Zone Configuration**:

- `HR_ZONE_BASIS`: Zone calculation method (default: `'HRmax'`)
  - `'HRmax'` - Percentage of maximum heart rate
  - `'LTHR'` - Lactate Threshold Heart Rate
  - `'HRR'` - Heart Rate Reserve (Karvonen method)
- `HR_ZONE_REFERENCE_BPM`: Reference HR for zone calculation (default: `0` = auto-detect from workout)
- `HR_RESTING_BPM`: Resting heart rate for HRR method (default: `60` bpm)

  Source snapshots may store heart-rate basis as null when upstream providers do not supply an explicit basis; runtime zone basis still falls back to `HR_ZONE_BASIS` and then `HRmax`.

**OneDrive Personal Integration** (see [BACKENDS.md](./docs/devops/BACKENDS.md) for setup):

- `ONEDRIVE_CLIENT_ID`: Azure app registration client ID (consumer/personal accounts)
- `ONEDRIVE_CLIENT_SECRET`: Azure app registration client secret
- `ONEDRIVE_REDIRECT_URI`: OAuth redirect URI (points to `/api/onedrive/callback`)
- `ONEDRIVE_SCOPES`: Space-delimited OAuth scopes (default: `'Files.ReadWrite offline_access'`)
- `ONEDRIVE_FOLDER_PATH`: Target folder path (default: `'/Apps/HealthFit'`)
- `ONEDRIVE_SYNC_LOOKBACK_DAYS`: Sync window in days (default: `30`)
- `ONEDRIVE_SYNC_TIMER_SCHEDULE`: Safety-net timer cron for OneDrive sync (default: `0 0 0 * * 1`)
- `PLANNING_PRESYNC_FRESHNESS_TTL_SEC`: Freshness skip window for planning pre-sync sources except OneDrive (default: `3600`)

**Withings Integration** (see [BACKENDS.md](./docs/devops/BACKENDS.md) for setup):

- `WITHINGS_CLIENT_ID`: Withings app client ID
- `WITHINGS_CLIENT_SECRET`: Withings app client secret
- `WITHINGS_REDIRECT_URI`: OAuth redirect URI (points to `/api/withings/callback`)

**Garmin Connect Integration** (see [BACKENDS.md](./docs/devops/BACKENDS.md) for setup):

- `GARMIN_EMAIL`: Garmin Connect account email (stored in Key Vault in Azure)
- `GARMIN_PASSWORD`: Garmin Connect account password (stored in Key Vault in Azure)
- `GARMIN_SYNC_LOOKBACK_DAYS`: Activity sync window in days (default: `30`)
- `GARMIN_PHYSIOMETRICS_SYNC_LOOKBACK_DAYS`: Physiometrics sync window in days (default: `7`)
- `GARMIN_SYNC_TIMER_SCHEDULE`: Safety-net timer cron for Garmin activity sync (default: `0 0 3 * * 1`)
- `GARMIN_PHYSIOMETRICS_SYNC_TIMER_SCHEDULE`: Safety-net timer cron for Garmin physiometrics sync (default: `0 30 3 * * 1`)
- `INTERVALS_SYNC_TIMER_SCHEDULE`: Safety-net timer cron for Intervals physiometrics sync (default: `0 0 2 * * 1`)
- `WEEKLY_ROLLUP_PRESYNC_LOOKBACK_DAYS`: JIT pre-sync lookback window before weekly rollup compute (default: `8`)
- `WEEKLY_ROLLUP_PRESYNC_RETRY_MAX_ATTEMPTS`: Max retries per pre-sync source (default: `3`)
- `WEEKLY_ROLLUP_PRESYNC_RETRY_BASE_DELAY_SEC`: Exponential backoff base delay in seconds (default: `1`)

Planning-context note:

- `GET /api/planning/context` attempts incremental OneDrive sync before every planning read. Check returned dates because the response can succeed with stale data.
- `ONEDRIVE_SYNC_TIMER_SCHEDULE` remains a safety net and does not replace request-time OneDrive planning hydration.

**API Documentation** (source contract and legacy manifest artifacts):

- `PUBLIC_BASE_URL`: Externally reachable base URL (auto-detected if not set)
- `API_DOCS_DIR`: API documentation directory path (default: `./api_docs`)
- `PLUGIN_LOGO_URL`: Legacy plugin-manifest logo URL
- `PLUGIN_CONTACT_EMAIL`: Legacy plugin-manifest contact email
- `PLUGIN_LEGAL_URL`: Legacy plugin-manifest legal/terms URL

**Advanced Configuration**:

- `PHYSIOMETRICS_PATH`: Custom path to physiometrics.json configuration file

### Configuration Precedence

The system loads configuration in this order (highest priority first):

1. **Azure Table Storage** - Physiometrics table (runtime updates, no redeployment needed)
2. **Environment Variables** - Function App settings or local.settings.json
3. **Filesystem** - `config/physiometrics.json` (local development)
4. **Hard Defaults** - Built-in fallback values

See [config/README.md](./config/README.md) for detailed physiometrics configuration.

## Project Structure

```text
health_assistant/
├── function_app.py                 # Azure Functions route and trigger adapter
├── host.json                       # Azure Functions host configuration
├── pyproject.toml                  # Build/dependency metadata
├── requirements.txt                # Runtime dependency lock surface
├── TrainingAnalyticsPlatform/
│   ├── analytics/                  # Semantic read/query composition
│   ├── handlers/                   # Ingestion + API orchestration handlers
│   ├── ingestion/                  # FIT parsing and normalization pipeline
│   ├── integrations/               # OneDrive/Garmin/Withings/Intervals clients
│   ├── models/                     # Domain models and analytics contracts
│   ├── platform/                   # Configuration, exceptions, logging, shared types
│   └── storage/                    # Azure Table and state persistence layers
├── config/                         # Local config templates and constants
├── api_docs/                       # OpenAPI and plugin artifacts
├── docs/
│   ├── devops/                     # Operations, deployment, monitoring, backend docs
│   ├── gpt/                        # GPT-facing contracts and context
│   └── CHANGELOG.md                # Versioned change history
├── tests/                          # Pytest suite + test data + Postman assets
└── scripts/                        # Utility, backfill, and diagnostics scripts
```

## Implemented Capabilities

### 🏋️ FIT Parsing & Metric Extraction

**Core Workout Metrics** (100+ fields per workout):

- **Temporal**: Start time, end time, duration, moving time, elapsed time
- **Heart Rate**: Average, max, samples, missing %, resting HR, time in zones (7 zones)
- **Power**: Average, max, normalized power (NP), variability index, FTP, time in zones (7 zones)
- **Cadence**: Average, max (cycling RPM or running cadence)
- **Distance & Elevation**: Total distance, elevation gain, ascent/descent
- **Speed**: Average, max speed
- **Sport Classification**: Activity type, sub-type, device manufacturer
- **Indoor Detection**: Automatic inference (GPS, power, location)

**Supported File Sources**:

- HealthFit exports (.fit)
- Apple Watch workouts (.fit)
- RunGap exports (.fit)
- Garmin devices (.fit)
- Direct FIT file uploads

### 📊 Zone Computation & Training Load

**Heart Rate Zones** (3 calculation methods):

- **HRmax Method**: Percentage of maximum heart rate (default)
- **LTHR Method**: Lactate Threshold Heart Rate zones
- **HRR/Karvonen Method**: Heart Rate Reserve calculation
- **Time-in-Zone**: Seconds and derived minutes for each of 7 zones
- **Zone Boundaries**: Embedded in each workout record (10 fields)

**Power Zones** (7-zone Coggan model):

- **FTP-Based**: Zones calculated from Functional Threshold Power
- **Time-in-Zone**: Granular tracking across all intensity levels
- **Zone Boundaries**: Watts per zone embedded in workout (14 fields)

**Training Stress Metrics**:

- **TSS** (Training Stress Score): `(duration_hours × NP × IF × 100) / FTP`
- **Intensity Factor (IF)**: `normalized_power / FTP`
- **Normalized Power (NP)**: 30-second rolling average power
- **Variability Index (VI)**: `NP / average_power`
- **Work (kJ)**: Total kilojoules expended

### 💪 Aerobic Efficiency & Decoupling

**Efficiency Factor (EF)**: Power ÷ Heart Rate ratio

- First half EF
- Second half EF
- Overall workout EF

**Heart Rate Drift & Decoupling**:

- HR drift percentage (first half → second half)
- Aerobic decoupling: `((EF_first / EF_second) - 1) × 100`
  - **Positive sign** = efficiency decline (aerobic fatigue/stress during workout)
  - **Negative sign** = efficiency improvement (aerobic warming up or economy gain)
- Decoupling threshold detection (>5% = significant aerobic stress)

**Physiological Extraction**:

- Resting HR from FIT user_profile
- FTP extraction from device data
- Auto-detection of zone reference values

### 🔄 Backend Integrations

**OneDrive Personal** (OAuth + Microsoft Graph):

- Delegated authentication (consumer/personal accounts)
- Configurable safety-net timer trigger (weekly by default)
- Configurable lookback window (default: 30 days)
- HTTP endpoint for manual sync: `POST /api/onedrive/sync`
- Idempotent ingestion (hash-based deduplication)
- Filename-based date filtering when available
- Refresh token persistence in Table Storage

**Withings Health Platform**:

- OAuth 2.0 integration with refresh token management
- Checkpoint-based measurement fetch through `POST /api/withings/sync`
- Metrics: Weight, body fat %, muscle mass, bone mass, hydration
- Time-series tracking with Azure Table Storage
- CRUD endpoints for physiometrics data

**Garmin Connect** (`garminconnect` email/password login):

- Login using `GARMIN_EMAIL` + `GARMIN_PASSWORD`
- Configurable safety-net timer triggers for both activity sync and physiometrics sync
- Configurable lookback windows for activity (default: 30 days) and physiometrics (default: 7 days)
- HTTP endpoint for manual sync: `POST /api/garmin/sync`
- HTTP endpoint for manual physiometrics sync: `POST /api/garmin/physiometrics/sync`
- FIT file download and parsing

**Backup & Export**:

- Daily backup export to Azure Blob Storage (2 AM UTC)
- JSON export of all workout data
- Disaster recovery support

### 🤖 Agent Memory System

**Persistent Context** (stored in Azure Tables):

- **User Preferences** (`AgentPreferences` table):
  - Current training goals
  - Training phase (base, build, peak, recovery)
  - Preferred sports (priority-ordered)
  - FTP test frequency tracking
  - Last FTP test date
  
- **Training Observations** (`AgentObservations` table):
  - Pattern recognition (e.g., "consistent Z2 quality improvement")
  - Performance flags (e.g., "high decoupling on recent rides")
  - Insights with workout references
  - Priority levels (low, normal, high)
  - Status tracking (active, resolved, archived)
  - Optional expiration dates

**GPT Integration**:

- Primary context endpoint: `GET /api/agent/context`
- Loads non-archived preferences and observations on the first request that needs athlete context. Resolved records can be present.
- Requires explicit user confirmation in the agent before any preference or observation change
- Separates ephemeral conversation from persistent facts

### HTTP and MCP contracts

[Both OpenAPI documents](api_docs/README.md) cover 42 REST operations on 38 paths. The semantic spec supplies 18 MCP tools plus a health diagnostic. The operations spec covers direct administration, provider integration, manual ingestion, queue status and the legacy assets. Both specs include health and two training-state reads.

### Scheduled work

The [Function bindings](function_app.py) define the following defaults in UTC. Environment settings can override the four source timers.

| Job | Default schedule | Override |
| --- | --- | --- |
| OneDrive workouts | Monday 00:00 | `ONEDRIVE_SYNC_TIMER_SCHEDULE` |
| Intervals.icu | Monday 02:00 | `INTERVALS_SYNC_TIMER_SCHEDULE` |
| Garmin activities | Monday 03:00 | `GARMIN_SYNC_TIMER_SCHEDULE` |
| Garmin physiometrics | Monday 03:30 | `GARMIN_PHYSIOMETRICS_SYNC_TIMER_SCHEDULE` |
| Weekly rollups | Monday 05:00 | Fixed binding |
| Backup export | Daily 02:00 | Fixed binding |

Three queue triggers consume Withings notifications (`WITHINGS_QUEUE`), asynchronous ingestion and deferred retries. Defaults are `async-ingestion` and `rate-limit-deferrals`. Check `ONEDRIVE_ASYNC_QUEUE_NAME` and `DEFERRED_RETRY_QUEUE_NAME` against infrastructure settings.

### 🎯 API Design Principles

**Summary-First Approach**:

- Endpoints return aggregated summaries by default
- Full time-series data available on demand
- Optimized for LLM token consumption

**Built-in Protections**:

- Max workout results: 200 per query
- Max date lookback: 365 days
- Max weekly rollups: 52 weeks
- Many handlers default to `rob`. Supply required inputs from the live tool schema. A default athlete ID is not an authorization check.

**Query Optimization**:

- Efficient Azure Table Storage queries
- Composite partition/row keys for performance
- Minimal cross-partition queries

### 🧪 Testing & Quality

**Comprehensive Test Suite** (maintained via pytest and CI):

- **Unit Tests**: Run `python -m pytest tests --collect-only -q` for the current inventory
- **Integration Tests**: Real FIT file parsing with actual workout data
- **Handler Tests**: HTTP behavior and error mapping
- **Endpoint Tests**: Azure Functions integration tests
- **Test Execution**: ~1-2 seconds total runtime
- **Code Coverage**: High coverage across all core modules

**Test Data**:

- 8 real FIT workout files (strength training, cycling, walking)
- 3 pre-generated JSON payloads for Postman testing
- Files from HealthFit, Apple Watch, and RunGap

**Continuous Testing**:

- Pytest framework with fixtures
- Mock-based testing for external dependencies
- Frozen time testing for temporal logic
- Parametrized tests for edge cases

### Storage and authentication

The [storage layer](TrainingAnalyticsPlatform/storage/storage_infrastructure.py) manages 15 Azure tables. [Terraform provisions seven of them](docs/devops/DEPLOYMENT.md#infrastructure-and-storage). `Workouts` holds a queryable subset. The `workouts` Blob container holds `{workout_id}/metadata.json`, `canonical.parquet` and lap artifacts. See the [ingestion contract](docs/devops/data_architecture/INGESTION_SCHEMA.md) for versions and payloads. The training-state routes compute their results on demand.

The [native MCP endpoint](docs/devops/MCP_GATEWAY_DESIGN.md) validates Entra tokens. Direct REST calls require Function authorization except health, provider callbacks and Withings notifications.

## Local Development

### Prerequisites

- Python 3.13 to match CI
- Azure Functions Core Tools v4
- Azurite for isolated development storage
- Azure Storage Explorer (optional, for debugging)

### Setup Steps

1. **Clone the repository**:

   ```bash
   git clone https://github.com/rbarrimond/health_assistant.git
   cd health_assistant
   ```

2. **Create Python virtual environment**:

   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies**:

   ```bash
   pip install -r requirements.txt
   pip install -e ".[dev]"  # Install with dev dependencies for testing
   ```

4. **Create local configuration**:

   Create `local.settings.json` in the project root:

   ```json
   {
     "IsEncrypted": false,
     "Values": {
       "AzureWebJobsStorage": "UseDevelopmentStorage=true",
       "FUNCTIONS_WORKER_RUNTIME": "python",
       "DEFAULT_ATHLETE_ID": "rob",
       "DEFAULT_FTP": "250",
       "DEFAULT_MAX_HR": "190",
       "HR_ZONE_BASIS": "HRmax"
     },
     "ConnectionStrings": {
       "AzureWebJobsStorageRemote": "DefaultEndpointsProtocol=https;AccountName=<your_account>;AccountKey=<your_key>;EndpointSuffix=core.windows.net"
     }
   }
   ```

   **Note**: `local.settings.json` is in `.gitignore` and should never be committed. The local Functions runtime reads `Values`, while ad hoc scripts may explicitly opt into `ConnectionStrings` when they need remote storage access.

5. **Configure physiometrics** (optional, for custom zones):

   ```bash
   cp config/physiometrics.json.example config/physiometrics.json
   # Edit config/physiometrics.json with your athlete metrics
   ```

6. **Start Azurite in a separate terminal, then start the Functions host**

   ```bash
   func start
   ```

   Or use VS Code task: **Terminal → Run Task → func: host start**

7. **Verify health endpoint**:

   ```bash
   curl http://localhost:7071/api/health
   ```

   Should return:

   ```json
   {
     "status": "healthy",
     "timestamp": "2026-02-05T10:30:00.000000+00:00",
     "storage": "ok"
   }
   ```

### Testing the Function

**Using curl with a real FIT file**:

```bash
# Test with pre-generated payload
curl -X POST http://localhost:7071/api/process_fit \
  -H "Content-Type: application/json" \
  -d @tests/data/test_payload_example.json
```

**Using Postman**:

1. Import collection from `tests/postman/postman_collection.json`
2. Run requests in the "Real Data Tests" folder
3. See [tests/postman/README.md](./tests/postman/README.md) for detailed guide

**Query workouts**:

```bash
# Get planning context
curl "http://localhost:7071/api/planning/context?athlete_id=rob&days=30"

# List recent workouts
curl "http://localhost:7071/api/workouts?athlete_id=rob&limit=10"

# Get weekly rollups
curl "http://localhost:7071/api/rollups/weekly?athlete_id=rob&weeks=8"
```

### Running Tests

**Full test suite**:

```bash
pytest
```

**With coverage report**:

```bash
pytest --cov=TrainingAnalyticsPlatform --cov=function_app --cov-report=html
# Open htmlcov/index.html for detailed coverage report
```

**Run specific test file**:

```bash
pytest tests/test_fit_parser.py -v
```

**Run specific test class**:

```bash
pytest tests/test_semantic_layer.py::TestPlanningContext -v
```

**Run with verbose output**:

```bash
pytest -vv
```

### Development Workflow

1. **Make code changes** in `TrainingAnalyticsPlatform/` or `function_app.py`
2. **Run tests** to verify: `pytest tests/test_<module>.py`
3. **Test locally** with `func start`
4. **Check coverage**: `pytest --cov`
5. **Commit with tests**: Ensure all tests pass before pushing

### Debugging

**VS Code Launch Configuration**:

The project includes launch configurations for:

- Attaching to Python Functions
- Running pytest with debugging
- Debugging specific test files

Press **F5** to start debugging with Functions host.

**Enable verbose logging**:

Set environment variable:

```bash
export AZURE_FUNCTIONS_LOGGING_LEVEL=DEBUG
```

**View Application Insights locally**:

Application Insights telemetry is automatically sent when the connection string is configured.

### Local Development Issues

**Storage connection fails**:

- Check Azure Storage Account is accessible
- Try using Storage Emulator for local development

**OneDrive sync not working**:

- Ensure OAuth credentials are configured
- Complete authorization flow: `GET /api/onedrive/authorize`
- Check refresh token is persisted in Table Storage

**Tests failing**:

- Ensure all dev dependencies are installed: `pip install -e ".[dev]"`
- Clear pytest cache: `pytest --cache-clear`
- Check Python version: `python --version` (CI uses 3.13)

## Deployment

[GitHub Actions](.github/workflows/deploy.yml) runs tests on a push to `main` or manual dispatch, then publishes the app using a publish profile and remote Oryx build. The [deployment guide](docs/devops/DEPLOYMENT.md) covers prerequisites, release boundaries, verification and rollback. Infrastructure and the MCP catalog are managed in [azure-infra](https://github.com/rbarrimond/azure-infra).

## Integration with OneDrive Personal

See [OneDrive setup](docs/devops/BACKENDS.md#healthfit-onedrive-integration). The browser supplies the provider `code` and the latest server-issued `state`. Both callbacks are anonymous at the Function host. The protected authorization endpoint binds a single-use state to the configured athlete for ten minutes. Restart consent after expiry or a failed exchange.

### Sync Behavior

- **Lookback window**: Default 30 days (configurable via `ONEDRIVE_SYNC_LOOKBACK_DAYS`)
- **Date filtering**: Uses workout date from filename when available (format: `YYYY-MM-DD`)
- **Fallback**: Uses OneDrive `lastModifiedDateTime` if filename parsing fails
- **Idempotency**: Hash-based deduplication prevents duplicate ingestion
- **Error handling**: Continues processing on individual file failures

## Integration with Withings

**Complete setup guide**: See [docs/BACKENDS.md](./docs/devops/BACKENDS.md#withings-integration)

### Authorization & Webhook Setup

1. **Authorize Withings access**:

   ```bash
   curl -H "x-functions-key: $FUNCTION_KEY" "https://$FUNCTION_APP.azurewebsites.net/api/withings/authorize?athlete_id=rob"
   ```

2. **Complete browser authorization**:

- Sign in to Withings account
- Grant permissions for body metrics
- Redirect back to callback endpoint
- Refresh token persisted in Table Storage

3. **Fetch measurements** with authenticated `POST /api/withings/sync`. Check the returned sync result and `Physiometrics` dates. The callback attempts a webhook subscription. The webhook accepts HEAD and empty verification pings. For a linked weight notification the app queues a sync in `withings-webhooks`. The worker rechecks the link and calls the authenticated checkpoint-based sync. Notification fields never supply measurements or advance the checkpoint. Check retries and the poison queue on failure.

### Supported Metrics

- Weight (kg)
- Body fat percentage
- Muscle mass (kg)
- Bone mass (kg)
- Hydration percentage
- Timestamps and device info

## Integration with ChatGPT

The [tool guide](docs/gpt/GPT_ACTIONS_GUIDE.md) describes how the Workout Intelligence Agent uses Health Assistant (Native Entra). The [MCP guide](docs/devops/MCP_GATEWAY_DESIGN.md) covers the native URL and OAuth setup. Do not import the backend REST spec as a ChatGPT Action.

1. Skip live calls for questions that need no athlete data. Start the first data-dependent request with `getAgentContext`.
2. Use `getPlanningContext` for readiness, planning or fresh-source questions. Its default window is 45 days. Reserve `force=true` for an explicit refresh request.
3. Use the narrowest relevant reads for details or historical questions. Report missing evidence or stale timestamps.
4. State the proposed change and get explicit confirmation before writing any [preference or observation](docs/gpt/AGENT_MEMORY.md). Athlete metrics remain outside the agent's write scope.

## Monitoring & Analytics

**Complete guide**: See [docs/MONITORING.md](./docs/devops/MONITORING.md)

### Application Insights

**Automatic telemetry collection**:

- Function execution logs
- Request/response tracking
- Exception logging
- Custom metrics and events
- Performance counters

**Query examples**:

```kusto
// Failed function executions
requests
| where success == false
| project timestamp, name, resultCode, duration
| order by timestamp desc

// OneDrive sync performance
traces
| where message contains "OneDrive sync"
| summarize count() by bin(timestamp, 1h)
```

### Power BI Dashboards

**Connect to Azure Table Storage**:

1. Open Power BI Desktop
2. Get Data → Azure → Azure Table Storage
3. Enter storage account connection string
4. Load `Workouts`, `WeeklyRollups`, and `Physiometrics` tables

**Pre-built visualizations** (see [docs/MONITORING.md](./docs/devops/MONITORING.md)):

- Training volume trends (weekly TSS, duration)
- Time-in-zone distribution (HR and power)
- Aerobic decoupling analysis
- Body weight and composition trends
- FTP progression tracking
- Sport distribution (cycling, running, strength)

### Health Checks

**Endpoint**: `GET /api/health`

**Response**:

```json
{
  "status": "healthy",
  "timestamp": "2026-02-05T10:30:00.000000+00:00",
  "storage": "ok"
}
```

Returns HTTP 503 with `"status": "degraded"` if storage connectivity fails.

**Automated Monitoring**:

- Set up Azure Monitor alerts on health endpoint
- Configure Application Insights availability tests
- Alert on function execution failures

## Performance & Scaling

The app shares a B2 plan. Measure planning latency with and without provider sync, inspect queue age and distinguish MCP throttling from provider delays. See [scaling and performance](docs/devops/DEPLOYMENT.md#scaling-and-performance).

## Documentation

### Core Documentation

|Document|Purpose|Audience|
|-|-|-|
|[DEPLOYMENT.md](./docs/devops/DEPLOYMENT.md)|Azure deployment procedures|DevOps, Infrastructure|
|[BACKENDS.md](./docs/devops/BACKENDS.md)|OneDrive, Withings, Garmin integration|Developers, Users|
|[SEMANTIC_LAYER_API.md](./docs/gpt/SEMANTIC_LAYER_API.md)|Complete API reference (read + operations surfaces)|Developers, GPT Config|
|[WORKOUT_SCHEMA.md](./docs/gpt/WORKOUT_SCHEMA.md)|Data model (100+ fields)|Developers, Data Analysts|
|[AGENT_MEMORY.md](./docs/gpt/AGENT_MEMORY.md)|GPT memory system architecture|GPT Developers|
|[MONITORING.md](./docs/devops/MONITORING.md)|Power BI dashboards & monitoring|Athletes, Analysts|

### Design & Context

|Document|Purpose|Audience|
|-|-|-|
|[WORKOUT_INTELLIGENCE_AGENT_VISION.md](./docs/gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md)|System design philosophy|Architects, Contributors|
|[GPT_ACTIONS_GUIDE.md](./docs/gpt/GPT_ACTIONS_GUIDE.md)|ChatGPT integration guide|GPT Developers|
|[INSTRUCTIONS.md](./docs/gpt/INSTRUCTIONS.md)|GPT agent instructions|GPT Configuration|
|[CYCLING_CONTEXT.md](./docs/gpt/context/CYCLING_CONTEXT.md)|Cycling training context|Athletes, GPT|
|[MOVESMETHOD_CONTEXT.md](./docs/gpt/context/MOVESMETHOD_CONTEXT.md)|Training methodology|Athletes, Coaches|
|[ROB_CONTEXT.md](./docs/gpt/context/ROB_CONTEXT.md)|Personal athlete context|Athletes|

### Testing Documentation

|Document|Purpose|Audience|
|-|-|-|
|[tests/README.md](./tests/README.md)|Comprehensive test documentation|Developers|
|[tests/data/README.md](./tests/data/README.md)|Test data files guide|Developers|
|[tests/postman/README.md](./tests/postman/README.md)|Postman testing guide|Testers, Developers|
|[config/README.md](./config/README.md)|Configuration management|Users, Developers|

## Use Cases

### 1. Daily Training Planning

**User**: "What should I do tomorrow?"

**GPT Agent Flow**:

1. Load context: `GET /api/agent/context?athlete_id=rob`
2. Get training history: `GET /api/planning/context?days=45`
3. Analyze recent workouts, identify patterns
4. Provide recommendation based on load, recovery, goals

### 2. Performance Analysis

**User**: "How's my aerobic decoupling looking?"

**GPT Agent Flow**:

1. Query efficiency trends: `GET /api/analysis/efficiency?days=90`
2. Identify decoupling patterns
3. Reference specific workouts with high decoupling
4. Provide insights and training recommendations

### 3. Body Composition Tracking

**User**: "Show my weight trends this month"

**GPT Agent Flow**:

1. Get physiometrics history: `GET /api/physiometrics/history?days=30`
2. Analyze weight, body fat %, muscle mass trends
3. Correlate with training volume
4. Provide insights on composition changes

### 4. Training Load Management

**User**: "What's my TSS load this week?"

**GPT Agent Flow**:

1. Get weekly rollups: `GET /api/rollups/weekly?weeks=8`
2. Compare current week vs. recent averages
3. Identify load spikes or drops
4. Recommend adjustments based on training phase

### 5. FTP Testing Reminders

**GPT Agent** (proactive):

- Checks `last_ftp_test_date` from preferences
- Compares to `ftp_test_frequency_weeks` setting
- Reminds athlete when test is due
- Tracks after test completion

## Contributing

**Development Setup**:

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Make changes with tests
4. Run test suite: `pytest`
5. Commit with descriptive messages
6. Push and create Pull Request

**Code Standards**:

- CI uses Python 3.13
- Type hints for all function signatures
- Pydantic models for data validation
- Comprehensive docstrings
- 100% test coverage for new features

**Testing Requirements**:

- Add tests for all new features
- Maintain test execution time <3 seconds
- Use pytest fixtures for common setup
- Mock external dependencies

## Troubleshooting

### Common Issues

**"Unable to connect to storage"**:

- Verify `AzureWebJobsStorage` connection string
- Check storage account firewall rules
- Ensure Function App has network access to storage

**"OneDrive authorization failed"**:

- Verify `ONEDRIVE_CLIENT_ID` and `ONEDRIVE_CLIENT_SECRET`
- Check redirect URI matches Azure app registration
- Ensure OAuth consent granted for required scopes

**"FIT file parsing error"**:

- Verify FIT file is not corrupted
- Check file size is reasonable (<10 MB)
- Review Application Insights logs for detailed error
- Try with known-good test files from `tests/data/`

**"Workouts not syncing from OneDrive"**:

- Check OneDrive refresh token in Table Storage (`IngestionState` table)
- Verify timer trigger is running (check Application Insights)
- Test manual sync: `POST /api/onedrive/sync`
- Check lookback window configuration

**"Withings metrics not appearing"**:

- Check token availability without logging credentials.
- Inspect the `POST /api/withings/sync` result and checkpoint. A successful webhook ping only verifies reachability.

**"High aerobic decoupling values"**:

- This is a training metric, not a bug!
- >5% decoupling indicates aerobic stress from workout
- Review efficiency trends: `GET /api/analysis/efficiency`
- Consider if Z2 workouts are truly low intensity

### Debug Mode

**Enable verbose logging**:

```bash
# Local development
export AZURE_FUNCTIONS_LOGGING_LEVEL=DEBUG

# Azure Function App Settings
az functionapp config appsettings set \
  --name <app-name> \
  --resource-group <resource-group> \
  --settings "AZURE_FUNCTIONS_LOGGING_LEVEL=DEBUG"
```

**View detailed logs**:

- Local: Console output from `func start`
- Azure: Application Insights → Logs → traces table

## License

This project is personal software for training analytics. Not licensed for commercial use.

## Support & Contact

**Issues**: Create an issue in the GitHub repository
**Email**: <rbarrimond+health-assistant@users.noreply.github.com>
**Documentation**: See [docs/](./docs/) directory for comprehensive guides

---

**Built with**: Python, Azure Functions, Azure Table Storage, Microsoft Graph API, Withings API, fitdecode, Pydantic, pytest
