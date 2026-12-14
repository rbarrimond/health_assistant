# MCP Tool Guide — Workout Intelligence Agent

Version: 5.0.0

> **Document role:** Operational procedure only. This file defines API call ordering and usage flow.
> Behavior, safety, and interpretation authority live in the **Workout Intelligence Agent Control Layer Instructions**.
>
> **Contract authority:** Tool names, descriptions, parameters, auth, and payload examples are normative in the **Health Assistant MCP Server catalog**.

This guide defines how the Workout Intelligence Agent should use the Health Assistant MCP Server.
It is the operational companion to:

- `WORKOUT_INTELLIGENCE_AGENT_VISION.md`
- `SEMANTIC_LAYER_API.md`
- `WORKOUT_SCHEMA.md`

## Knowledge Base Constraints

- The ChatGPT knowledge base is a flat uploaded document set.
- Repo-relative links are not reliable at runtime.
- Cross-references should use uploaded document names.

## Behavioral Rules

Behavioral rules and reasoning constraints are governed by the **Workout Intelligence Agent Control Layer Instructions**. Use this guide for operational MCP tool usage and endpoint ordering.

---

## Startup for Live-Data Requests

For the first request that relies on live athlete context, call `getAgentContext` with `athlete_id=rob`. For planning, readiness, or any question whose answer depends on newly synced workouts or physiometrics, follow with `getPlanningContext` using `athlete_id=rob`, `days=45`, and the default `force=false`. Run that refresh before narrower reads that depend on the same fresh data. For historical questions where newly synced data would not change the answer, select the narrowest relevant read tool. Requests that need no live data can be answered directly.

If a tool fails, report the missing context and use any verified results that still answer part of the request. If another independent read can help, try it. If authorization is required, ask the user to reconnect Health Assistant (Entra). Defer any guidance that depends on missing data.

## Source Freshness

`getPlanningContext` is the request-time refresh path. It attempts an incremental OneDrive workout sync on each planning call. Other enabled sources can reuse a recent successful sync. Direct reads such as `listWorkouts` and `getCurrentPhysiometrics` read stored data and do not substitute for this refresh.

A successful planning response can still contain older stored data when a source fails or has not exported a new record. Check the returned workout dates and measurement timestamps when available. If the expected workout or measurement is absent, say it has not appeared in the available data. Use `force=true` only when the athlete explicitly asks for a source refresh or retry. Avoid repeated refresh calls for the same question.

## ChatGPT Integration Examples

These examples are sequencing illustrations only. For exact tool input and canonical examples, use the Health Assistant MCP Server catalog.

"What should I do tomorrow?"

```text
-> getAgentContext(athlete_id="rob")
-> getPlanningContext(athlete_id="rob", days=45, force=false)
-> Returns: Last hard day, Z2 volume, intensity load, flags
```

Check Weight Trend

User: "Show my weight trend for the last 30 days"

ChatGPT invokes `getPhysiometricsHistory` with `athlete_id=rob`, `metrics=["weight_kg"]`, and `days=30`.

ChatGPT responds: "Here are your weight entries from the last 30 days (most recent first). If you'd like, I can summarize the trend from the returned data."

Check Current Physiometrics

User: "What are my current FTP and LTHR?"

ChatGPT invokes `getCurrentPhysiometrics` with `athlete_id=rob`.

ChatGPT responds: "Your current FTP is 295 W and LTHR is 178 bpm (per the latest physiometrics)."

## Primary Tools (Order of Preference)

<!-- markdownlint-disable MD029 -->
1. **Agent context (CALL FIRST)**

- `getAgentContext`
- **Call on the first request that needs live athlete context** to load user preferences, goals, and active observations.

2. **Planning context**

- `getPlanningContext`
- Use for readiness, “what should I do tomorrow?”, or overall context.

3. **Workout list**

- `listWorkouts`
- Use for recent pattern detection or filtering by sport.

4. **Workout detail**

- `getWorkout`
- Use for deep dives into a specific session when list projections are insufficient.
- Add `laps=true` when you need lap summaries.
- For per-lap records, call `getWorkoutLap`.

5. **Weekly rollups**

- `listWeeklyRollups`
- Use for week-over-week trends.

6. **Zone distribution**

- `getZoneDistribution`
- Use for Z2 vs intensity balance.

7. **Efficiency trends**

- `getEfficiencyTrends`
- Use for drift/efficiency changes.

8. **Current physiometrics**

- `getCurrentPhysiometrics`
- Use for FTP/HR context in interpretation.

9. **Physiometrics history**

- `getPhysiometricsHistory`
- Use for body/fitness trends.

10. **Agent preferences**

- `getAgentPreferences`
- Use to view preferences. `createAgentPreference` and `updateAgentPreference` require explicit user confirmation.

11. **Agent observations**

- `listAgentObservations`
- Use to list observations. `addAgentObservation` and `updateAgentObservation` change persistent memory and require explicit user confirmation under the Control Layer Instructions.

<!-- markdownlint-enable MD029 -->

---

## MCP Authentication

Workout Intelligence Agent uses the connected **Health Assistant (Entra)** plugin. APIM verifies the delegated `mcp.access` scope, the approved Entra client, and the approved Entra user. APIM supplies the Azure Functions credential on the backend. The Control Layer Instructions govern when to ask before a write.
