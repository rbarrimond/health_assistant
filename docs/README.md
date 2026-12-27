# Documentation Overview

This directory contains all documentation for the Health Assistant / Workout Intelligence Agent system.

## File Organization

Documentation is organized by audience:

- **`gpt/`** — Workout Intelligence Agent instructions and source references
- **`gpt/context/`** — Domain-specific context (optional upload)
- **`devops/`** — Developer & operations reference (do not upload to ChatGPT)

---

## Health Assistant MCP Plugin Integration

The Workout Intelligence Agent uses **Health Assistant (Entra)**. APIM exposes the MCP endpoint and verifies delegated OAuth tokens. The Function App serves REST operations. The [gateway guide](devops/MCP_GATEWAY_DESIGN.md) distinguishes implemented policies from design goals.

## Agent instructions and bundled references

Core agent behavior and API contracts for ChatGPT:

- **[gpt/README.md](./gpt/README.md)** — GPT documentation architecture, authority hierarchy, and routing map
- **[gpt/INSTRUCTIONS.md](./gpt/INSTRUCTIONS.md)** — Behavioral rules, reasoning constraints, and safety guidelines
- **[gpt/GPT_ACTIONS_GUIDE.md](./gpt/GPT_ACTIONS_GUIDE.md)** — Operational MCP tool usage patterns and call order
- **[gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md](./gpt/WORKOUT_INTELLIGENCE_AGENT_VISION.md)** — Philosophy, design principles, operating model
- **[gpt/AGENT_MEMORY.md](./gpt/AGENT_MEMORY.md)** — Memory system mechanics, storage contracts
- **[gpt/SEMANTIC_LAYER_API.md](./gpt/SEMANTIC_LAYER_API.md)** — Semantic interpretation and cognitive guidance for training decisions
- **[gpt/WORKOUT_SCHEMA.md](./gpt/WORKOUT_SCHEMA.md)** — Workout data model and field definitions

---

## Domain context

Athlete-specific and training-specific knowledge:

- **[gpt/context/ROB_CONTEXT.md](./gpt/context/ROB_CONTEXT.md)** — Athlete profile, training history
- **[gpt/context/CYCLING_CONTEXT.md](./gpt/context/CYCLING_CONTEXT.md)** — Cycling training concepts
- **[gpt/context/MOVESMETHOD_CONTEXT.md](./gpt/context/MOVESMETHOD_CONTEXT.md)** — Moves Method philosophy
- [TC5000_INDOOR_WALKING_CONTEXT.md](gpt/context/TC5000_INDOOR_WALKING_CONTEXT.md) — Indoor walking context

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

1. Check the [deployment guide](devops/DEPLOYMENT.md) and verify the APIM resource metadata, Entra scope and client access.
2. Compare the [source contracts](../api_docs/README.md), Terraform allowlist and live tool catalog.
3. Connect Health Assistant (Entra) and use the Workout Intelligence Agent control layer and bundled references. Keep Function credentials out of the connector. Publishing a plugin is separate from merging documentation.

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
