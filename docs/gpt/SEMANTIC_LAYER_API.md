# Health Assistant MCP Semantic Layer

Version: 9.0.1

The Health Assistant MCP Server is the **read + agent-memory write tool surface** for the Workout Intelligence Agent. It exposes meaningful, human-centric training tools rather than raw table access. Azure API Management generates these tools from the source REST API.

> **Document role:** Semantic interpretation and cognitive direction.
>
> **Behavior authority:** Safety and reasoning policy are governed by the **Workout Intelligence Agent Control Layer Instructions**.
>
> **Contract authority:** Tool names, descriptions, input/output schemas, auth requirements, and canonical examples are defined in the **Health Assistant MCP Server catalog**. The source REST contract remains `api_docs/openapi.yaml`.
>
> - Agent-memory architecture and storage semantics: `AGENT_MEMORY.md`
> - GPT call ordering: `GPT_ACTIONS_GUIDE.md`

## Plugin references

Use `WIA_REFERENCE_GUIDE.md` in the plugin’s bundled `references/` for document ownership. The control instructions govern behavior and the connected Health Assistant (Entra) catalog defines callable tools. Repository edits reach the bundle only when published.

**Phase 1 Note:** This system is currently deployed for single-athlete use. Most tools default `athlete_id` to `"rob"` when not provided. Multi-athlete architecture exists, but strict enforcement is deferred to Phase 2.

---

## Quick Reference

### 🎯 Core Concept

The semantic layer answers **meaningful questions** about training, not raw database queries.

### 🔑 Most Important Question

"Given what I've actually done, what does tomorrow look like?"

Use planning context first for short-horizon decisions, then invoke narrower tools only when deeper detail is required.

### Retrieval Strategy (Cognitive)

1. Load live athlete context for data-dependent requests. Use planning context for planning, readiness, and answers that depend on newly synced data. Follow the startup and recovery rules in `GPT_ACTIONS_GUIDE.md`.
2. Prefer **summary views first** (planning, weekly rollups, zones, efficiency).
3. Use **detail views on demand** (workout detail and lap detail) only when summary payloads are insufficient.
4. Use **memory writes intentionally** (preferences/observations) for durable user constraints and persistent coaching facts.
5. Avoid endpoint over-fetching when a narrower question can be answered from already loaded context.

For tool-level contract details and examples, use the Health Assistant MCP Server catalog.

---

## Scope Protections

- `athlete_id` selects the athlete’s records and generally defaults to `rob`.
- APIM checks delegated scope and any configured client and user allowlists. These policies do not map the caller to the requested `athlete_id`.
- Summary-first response philosophy (time series requested explicitly)
- Prefer bounded windows over broad historical sweeps unless the user asks for longitudinal analysis.

---

## Semantic Rules (Non-OpenAPI)

These are behavioral semantics and interpretation constraints, not transport contracts.

### Training state

Use `getCurrentTrainingState` for a UTC snapshot and `getTrainingStateHistory` for daily projections. The relative window defaults to 45 days and caps at 90. An explicit `since` sets the start directly. Both endpoints are included, so a two-day lookback can yield three rows. Use the returned count and effective dates.

Report Garmin readiness separately from the composite readiness score. Do not substitute one for the other or recompute a missing score. A null fatigue index can reflect a zero denominator.

### Zone Time Units

- Canonical storage uses **seconds** (`hr_z2_sec`, `pwr_z2_sec`, `intensity_sec`)
- Summary views convert to **minutes** (`cumulative_z2_minutes`, `cumulative_intensity_minutes`)
- Detection thresholds:
  - `last_hard_day` > 5 minutes intensity
  - `last_long_day` > 60 minutes Z2

### Training-State Resolution

- Training-state endpoints compute state on demand.
- Workload metrics (`cts_rolling_7d`, `cts_rolling_28d`, `ats_rolling`, `fatigue_index`) come from workouts.
- Physiometrics are resolved **as-of effective date** using source ownership rules (not latest-row wins).
- Composite `readiness_score` consumes HRV recovery input only when Intervals-derived data is present.
- `garmin_readiness_score`, `garmin_training_status`, `garmin_training_load`, `garmin_recovery_time_hours`, and Garmin load-focus percentages are Garmin-native passthroughs.

### Interpretation Guardrails

- Do not interpret one low-readiness snapshot as a trend without checking recent history.
- Do not treat absent data as negative signal; represent missingness explicitly.
- Prefer explicit uncertainty statements when signals disagree (e.g., load suggests fatigue while subjective markers are absent).

---

## Philosophy

This layer:

- **Shapes data for reasoning** — coherent payloads optimized for LLM planning
- **Constrains scope** — explicit bounds for performance and reliability
- **Encodes domain semantics** — training-language contracts, not raw-table exposure
- **Stays stable** — versioned MCP tool contracts

---

## Design Principles

- **Meaning over mechanics**: APIs are consumed as coaching decision surfaces, not raw records.
- **Bounded retrieval**: no unbounded scans through API-level defaults and maxima.
- **Stable contracts**: schema evolution should preserve GPT integration reliability.
- **Readability-first payloads**: compact structures favor deterministic assistant behavior.

---

## Implementation Notes

- **Date handling**: use ISO date/time inputs; assume UTC unless offset is explicit.
- **Error semantics**: invalid parameters return 4xx; unexpected failures return 5xx.
- **Projection strategy**: tool-level projection behavior is defined in the MCP catalog and source OpenAPI contract.
- **Agent memory usage**: preference/observation records are intended for persistent context grounding, not derived analytics.

## Out of Scope For This Document

- endpoint path inventories
- method/parameter contract details
- request/response payload examples

Those remain canonical in the Health Assistant MCP Server catalog.

For schema details and concrete payload examples, use the Health Assistant MCP Server catalog.
