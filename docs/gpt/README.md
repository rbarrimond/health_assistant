# Health Assistant MCP Documentation Architecture

Version: 2.0.1

This document defines documentation authority boundaries for the Workout Intelligence Agent's MCP-facing behavior, semantics, and tool catalog.

The public integration is the **Health Assistant MCP Server**, exposed by Azure API Management. The Health Assistant REST API is its internal tool-generation backend; ChatGPT must not be configured to call it through the legacy Custom GPT Actions model.

## Authority by Subject

1. The **Health Assistant MCP Server catalog** is authoritative for GPT-facing tool discovery:
   - tool names and descriptions
   - input parameters, defaults, bounds, and examples
   - output schemas and canonical examples
   - authentication and authorization metadata
   - read, mutation, confirmation, and call-order guidance
2. The source REST API specification in `api_docs/openapi.yaml` is authoritative for generating and validating the MCP tool catalog. It is not the public ChatGPT transport contract.
3. The **Workout Intelligence Agent Control Layer Instructions** are authoritative for behavior, safety, and reasoning constraints.
4. `GPT_ACTIONS_GUIDE.md` is authoritative for MCP tool call ordering and runtime usage flow.
5. `SEMANTIC_LAYER_API.md` is authoritative for semantic interpretation and coaching-language intent.
6. `AGENT_MEMORY.md` is authoritative for memory storage boundaries and lifecycle semantics.

Apply each source within its stated subject. The Control Layer Instructions govern safety, behavior, and write confirmation. Use the live MCP catalog for callable tool contracts, the source OpenAPI for the backend contract, and live tool responses for current facts.

## Routing Guide

- Tool contract question (name, params, schema, auth, example): use the Health Assistant MCP Server catalog.
- Source REST contract question: use `api_docs/openapi.yaml`.
- Call sequencing question (what to call first, fallback flow): use `GPT_ACTIONS_GUIDE.md`.
- Interpretation question (how to reason about training semantics): use `SEMANTIC_LAYER_API.md` and the Control Layer Instructions.
- Memory persistence question (what should be stored vs computed): use `AGENT_MEMORY.md`.

## Plugin references

Use `WIA_REFERENCE_GUIDE.md` in the plugin’s bundled `references/` for document ownership. The control instructions govern behavior and the connected Health Assistant (Entra) catalog defines callable tools. Repository edits reach the bundle only when published.

## Non-Goals For Markdown Guides

Markdown guides should not duplicate:

- endpoint inventory tables that mirror OpenAPI
- request/response payload structures copied from OpenAPI
- parameter constraints that already exist in OpenAPI schemas

Keep markdown focused on cognitive direction, semantic framing, and operational intent.
