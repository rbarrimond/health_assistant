# Documentation Overview

This directory contains all documentation for the Health Assistant / Workout Intelligence Agent system.

## File Organization

Documentation is organized by audience:

- **`gpt/`** — Agent Knowledge (upload to the Workout Intelligence Agent using the Health Assistant MCP Server plugin)
- **`gpt/context/`** — Domain-specific context (optional upload)
- **`devops/`** — Developer & operations reference (do not upload to ChatGPT)

---

## Health Assistant MCP Plugin Integration

**Active integration**: Health Assistant MCP Server plugin for ChatGPT

The public integration is the MCP server endpoint published by Azure API Management.

- **MCP server**: APIM-hosted MCP endpoint
- **Authentication**: Microsoft Entra OAuth bearer token
- **Source REST contract**: `api_docs/openapi.yaml`
- **Legacy Custom GPT Actions/OpenAPI setup**: deprecated; do not configure it as the public MCP transport

**Setup**:
1. Deploy the Azure infrastructure, including APIM and private Function connectivity.
2. Publish the Health Assistant MCP server from the source REST API.
3. Register the APIM MCP endpoint as the ChatGPT plugin/server.
4. Configure MCP OAuth authentication.
5. Upload the agent knowledge documents from `docs/gpt/`.

---

## Agent Knowledge (Upload to ChatGPT)

Core agent behavior and API contracts for ChatGPT:

- **[gpt/README.md](./gpt/README.md)** — GPT documentation architecture, authority hierarchy, and routing map
- **[gpt/INSTRUCTIONS.md](./gpt/INSTRUCTIONS.md)** — Behavioral rules, reasoning constraints, and safety guidelines
- **[gpt/GPT_ACTIONS_GUIDE.md](./gpt/GPT_ACTIONS_GUIDE.md)** — Operational MCP tool usage patterns and call order
- **[gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md](./gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md)** — Philosophy, design principles, operating model
- **[gpt/AGENT_MEMORY.md](./gpt/AGENT_MEMORY.md)** — Memory system mechanics, storage contracts
- **[gpt/SEMANTIC_LAYER_API.md](./gpt/SEMANTIC_LAYER_API.md)** — Semantic interpretation and cognitive guidance for training decisions
- **[gpt/WORKOUT_SCHEMA.md](./gpt/WORKOUT_SCHEMA.md)** — Workout data model and field definitions

---

## Domain Context (Optional ChatGPT Upload)

Athlete-specific and training-specific knowledge:

- **[gpt/context/ROB_CONTEXT.md](./gpt/context/ROB_CONTEXT.md)** — Athlete profile, training history
- **[gpt/context/CYCLING_CONTEXT.md](./gpt/context/CYCLING_CONTEXT.md)** — Cycling training concepts
- **[gpt/context/MOVESMETHOD_CONTEXT.md](./gpt/context/MOVESMETHOD_CONTEXT.md)** — Moves Method philosophy

---

## Developer & Operations Reference

**Do not upload to ChatGPT. For developers only.**

### Operations & Infrastructure

- **[devops/OPERATIONS_API.md](./devops/OPERATIONS_API.md)** — Operations workflow playbook (runbook guidance)
- **[devops/DEPLOYMENT.md](./devops/DEPLOYMENT.md)** — Deployment procedures and infrastructure setup
- **[devops/MONITORING.md](./devops/MONITORING.md)** — Monitoring, logging, observability
- **[devops/CHAOS.md](./devops/CHAOS.md)** — Chaos engineering and reliability testing
- **[devops/BACKENDS.md](./devops/BACKENDS.md)** — Backend services and integrations

### API Contract Source of Truth

- **`api_docs/openapi.yaml`** — Source REST contract used to generate and validate MCP tools
- **`api_docs/ai-plugin.json`** — Legacy plugin-manifest artifact; deprecated for the MCP-only integration
- **`api_docs/openapi.operations.yaml`** — Normative operations/admin API contract
- **[devops/MCP_GATEWAY_DESIGN.md](./devops/MCP_GATEWAY_DESIGN.md)** — Azure APIM REST/MCP gateway architecture and Terraform resource plan

### Development

- **[devops/data_architecture/INGESTION_SCHEMA.md](./devops/data_architecture/INGESTION_SCHEMA.md)** — Ingestion versioning and schema requirements
- **[CHANGELOG.md](./CHANGELOG.md)** — Version history and change log

### Data Architecture

- **[devops/data_architecture/CANONICAL_DATA_ARCHITECTURE.md](./devops/data_architecture/CANONICAL_DATA_ARCHITECTURE.md)** — Architecture philosophy and data flow
- **[devops/data_architecture/CANONICAL_ANALYTICS_SURFACE.md](./devops/data_architecture/CANONICAL_ANALYTICS_SURFACE.md)** — Deterministic analytics contract
- **[devops/data_architecture/CANONICAL_ANALYTICS_DETERMINISTIC_FORMULA_CONTRACT.md](./devops/data_architecture/CANONICAL_ANALYTICS_DETERMINISTIC_FORMULA_CONTRACT.md)** — Metric formulas and invariants
- **[devops/data_architecture/INGESTION_SCHEMA.md](./devops/data_architecture/INGESTION_SCHEMA.md)** — Ingestion contracts and version registry

---

## Quick Start

### For Health Assistant MCP Plugin Setup

1. Deploy this application and the APIM MCP gateway (see [devops/DEPLOYMENT.md](./devops/DEPLOYMENT.md)).
2. Verify the APIM MCP endpoint and Protected Resource Metadata.
3. Register the APIM MCP server with ChatGPT as the Health Assistant plugin/tool.
4. Configure Microsoft Entra OAuth authentication; do not configure an Azure Functions function key in ChatGPT.
5. Upload agent knowledge files from `gpt/` (7 core files).
6. Optionally upload context files from `gpt/context/` (3 files).
7. Save and publish the MCP plugin.

### For Developers

1. Start with [gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md](./gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md) for system design
2. Review [gpt/README.md](./gpt/README.md) for authority boundaries before editing docs
3. Use `api_docs/openapi.yaml` and `api_docs/openapi.operations.yaml` for contract updates
4. Review [gpt/SEMANTIC_LAYER_API.md](./gpt/SEMANTIC_LAYER_API.md) for semantic interpretation guidance
5. See [devops/OPERATIONS_API.md](./devops/OPERATIONS_API.md) for workflow/runbook guidance
6. Follow [devops/DEPLOYMENT.md](./devops/DEPLOYMENT.md) for getting started
7. Check module docstrings in `config/constants.py` and `TrainingAnalyticsPlatform/models/constants.py` for constants architecture

---

## Documentation Governance

- Update OpenAPI first for any API contract change.
- Keep markdown docs contract-light and cognition/operations focused.
- Do not duplicate request/response schema examples outside OpenAPI.
- If semantic behavior changes, update both OpenAPI descriptions/examples and GPT semantic guidance docs.

---

## Cross-References

All relative links within each folder remain valid. Cross-folder references use appropriate relative paths (e.g., `../devops/DEPLOYMENT.md` or `../../api_docs/openapi.yaml`).
