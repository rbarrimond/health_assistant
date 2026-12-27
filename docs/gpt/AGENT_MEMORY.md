# Agent Memory System

Version: 2.3.2

> **Document role:** Memory architecture and behavioral storage guidance.
> Tool contracts (names, parameters, payload schemas, auth) are normative in the **Health Assistant MCP Server catalog**.
>
> **Behavior authority:** Reasoning and safety rules are governed by the **Workout Intelligence Agent Control Layer Instructions**.

## Plugin references

Use `WIA_REFERENCE_GUIDE.md` in the plugin’s bundled `references/` for document ownership. The control instructions govern behavior and the connected Health Assistant (Native Entra) catalog defines callable tools. Repository edits reach the bundle only when published.

## Overview

The Agent Memory System provides lightweight external memory for the Workout Intelligence Agent using Azure Table Storage. MCP tools expose this memory while preserving a hybrid approach: persistent facts in Table Storage plus ChatGPT native conversation memory.

## Behavioral Alignment

This document covers memory storage semantics. Behavior authority lives in:

- Workout Intelligence Agent Control Layer Instructions for reasoning and safety rules
- `GPT_ACTIONS_GUIDE.md` for MCP tool call order

Require explicit user confirmation before creating or updating any preference or observation, including status changes.

## Architecture

```text
┌─────────────────┐
│ GPT Agent       │
│ (ChatGPT)       │
└────────┬────────┘
         │
         │ 1. Invoke getAgentContext (when needed)
         │
┌────────▼────────────────────────────────────────┐
│ Agent Memory Handler                            │
│                                                 │
│  • Retrieves non-archived preference items      │
│  • Retrieves non-archived observations          │
│  • Builds instruction addendum                  │
└────────┬────────────────────────────────────────┘
         │
         │ Queries Table Storage
         │
┌────────▼─────────────────────────────────────┐
│ Azure Table Storage                          │
│                                              │
│  ┌─────────────────────┐                     │
│  │ AgentPreferences    │                     │
│  │  - Preference items │                     │
│  │  - Stable IDs       │                     │
│  └─────────────────────┘                     │
│                                              │
│  ┌─────────────────────┐                     │
│  │ AgentObservations   │                     │
│  │  - Pattern/flag     │                     │
│  │  - Status lifecycle │                     │
│  │  - Optional expiry  │                     │
│  └─────────────────────┘                     │
└──────────────────────────────────────────────┘
```

The context response is structured JSON containing `athlete_id`, `preferences`, `active_observations`, `instruction_addendum`, and `retrieved_at`. The addendum is a convenience summary alongside the structured records, not a replacement for them or an authority above the control-layer instructions. Despite the `active_observations` field name, the default filter includes non-archived observations, including resolved records.

## What Gets Stored

### Preference Items (AgentPreferences table)

- `category`: semantic grouping (goal, schedule, timezone, constraints)
- `summary`: compact preference statement
- `details`: optional extended context
- `priority`: low / normal / high
- `status`: active / resolved / archived
- stable identifiers and timestamps for lifecycle tracking

### Observations (AgentObservations table)

- category, summary, details
- optional workout references
- priority and status lifecycle
- optional expiration to prevent stale context accumulation

## What Does NOT Get Stored

❌ Raw workout metrics (stored in workout domain storage)
❌ Computed analytics (derived on demand)
❌ LLM interpretations as persistent truth
❌ Full conversation transcripts

## Design Intent

- **Persistent context, not persistent reasoning**
- **Lifecycle-aware records** (status transitions and archival)
- **Separation of concerns** between memory facts and analytics data
- **Deterministic retrieval** for conversation grounding

## API Contract Source

For MCP tool names and payload contracts, use the Health Assistant MCP Server catalog. The source REST contracts remain in `api_docs/openapi.yaml`.

Memory endpoint families:

- agent context retrieval
- preference item lifecycle operations
- observation lifecycle operations

Default list/query behavior excludes records with `status=archived`. On list requests, `status=archived` returns archived records alone. Use `status=all` for active, resolved and archived records together.

## Future Enhancements

- TTL policies for low-priority observations
- Preference conflict detection (active contradictory goals)
- Better deduplication and merge hints for repeated observations
- Optional source attribution fields for externally injected memory
