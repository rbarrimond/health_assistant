# Health Assistant API Specifications

This directory contains the OpenAPI specifications for the Health Assistant API.

## Files

### `openapi.yaml` (Semantic and Agent Memory API)

- **Purpose**: Semantic reads and agent-memory writes for the conversational integration
- **Operations**: Semantic/read operation set for GPT Actions (kept below ChatGPT's per-spec limit)
- **Scope**: Agent context, preferences, observations, planning, workouts, rollups, analysis, physiometrics reads, training state
- **Auth**: Function key required for most endpoints
- **Use Case**: Published contract for GPT Actions and the semantic surface to preserve during plugin migration

### `openapi.operations.yaml` (Operations/Admin API)

- **Purpose**: Internal operational and administrative API reference
- **Operations**: Full operations/admin surface (ingestion, config, OAuth/webhooks, and maintenance)
- **Scope**: Operational endpoints for config, ingestion, OAuth flows, webhooks, maintenance, and training-state reads
- **Auth**: Function key required for most endpoints
- **Use Case**: Internal documentation and admin tooling; this file is not published or visible to the plugin

## Why Two Specs?

ChatGPT Actions has a limit of 30 operations per OpenAPI specification. The two specs serve different purposes:

- **openapi.yaml**: Semantic/read endpoints optimized for GPT Actions
- **openapi.operations.yaml**: Administrative/operational endpoints

The specs are **independent** with minimal overlap (`/api/health` and the two training-state paths appear in both). Each maintains only the schemas required by its endpoints, avoiding unnecessary duplication.

## Endpoint Categorization

### Semantic and Agent Memory (openapi.yaml)

- `GET /api/agent/context` - Agent memory context
- `/api/agent/preferences` - GET/POST user preferences
- `/api/agent/observations` - GET/POST training observations
- `/api/agent/observations/{observation_id}` - PATCH observation status
- `/api/agent/preferences/{preference_id}` - PATCH preference item
- `GET /api/planning/context` - Planning decisions (returns WorkoutProjection[] — v3.2.0+)
- `GET /api/workouts` - List workouts (returns WorkoutProjection[] — v3.2.0+; lightweight 30-field model)
- `GET /api/workouts/{workout_id}` - Workout detail (returns WorkoutDetail with full metrics, zones, efficiency)
- `GET /api/workouts/{workout_id}/laps/{lap_index}` - Lap detail
- `GET /api/rollups/weekly` - Weekly summaries
- `GET /api/analysis/zones` - Zone distribution
- `GET /api/analysis/efficiency` - Efficiency trends
- `GET /api/physiometrics/current` - Current metrics
- `GET /api/physiometrics/history` - Body metrics trends
- `GET /api/training-state/current` - Current training state
- `GET /api/training-state/history` - Training state history

### Operations/Admin (openapi.operations.yaml)

Administrative and operational endpoints:

- `/api/health` - Health check (also in semantic spec)
- `/api/physiometrics/update` - POST metric updates
- `/api/config/*` - Configuration endpoints (reload, update, history)
- `/api/process_fit` - POST FIT file ingestion
- `/api/onedrive/*` - OneDrive OAuth and sync
- `/api/withings/*` - Withings integration
- `/api/operations/rollups/weekly/compute` - Force rollup persistence with `weeks` option for prior completed weeks
- `/api/workouts/{workout_id}/recalculated` - Recalculated zones
- `/api/.well-known/ai-plugin.json` - Legacy plugin-manifest artifact
- `/api/openapi.yaml` - Spec endpoint
- `/api/logo.svg` - Logo asset

## Usage

### ChatGPT Actions Setup

1. Navigate to your GPT configuration
2. Add Action → Import from URL
3. Use: `https://health.azure.barrimond.net/api/openapi.yaml`
4. Configure authentication with function key

### Internal Reference

Use `openapi.operations.yaml` for:

- Complete API documentation
- Admin tooling development
- Integration reference
- Postman/testing collections

## Migration from Custom GPT to Plugin

The migration changes the conversational integration while preserving the connected application's metrics, memory, and provider orchestration.

- **Tools**: Map the published `openapi.yaml` semantic operations to MCP tools. The unpublished `openapi.operations.yaml` remains an internal reference and is not a plugin input or tool-discovery source.
- **Skills and references**: Adapt `docs/gpt/INSTRUCTIONS.md` and the Actions guide into plugin skills. Load modality references when relevant rather than assuming a flat uploaded knowledge base.
- **Context loading**: Replace the mandatory conversation-start fetch with question-specific retrieval in the new plugin. Keep the existing GPT startup behavior until that migration is implemented.
- **Refresh ownership**: Keep provider-specific update eligibility, cadence, throttling, and pre-sync logic in the connected application. The plugin requests semantic context; it does not orchestrate individual providers.
- **Memory**: Preserve the existing structured JSON response and preference/observation lifecycle. The `instruction_addendum` is a supplementary summary. Preserve the existing confirmation requirement for preference writes.
- **Metrics**: Keep canonical calculations in the backend and preserve the conversational restriction against workout or physiometric metric writes.
- **Packaging**: Introduce the new plugin package and MCP connection separately from the existing `ai-plugin.json` metadata. Retain the GPT integration during migration and verify parity before switching clients.
- **Deferred work**: Leave temporal interpretation and uncertainty-rule refinements for a later change.

These are migration plans, not a description of an already deployed MCP integration. Preserve the working authentication configuration while implementing and validating the new connection.

## Version

The two OpenAPI specs are versioned independently and are kept in sync with the deployed API contracts for their respective surfaces.
