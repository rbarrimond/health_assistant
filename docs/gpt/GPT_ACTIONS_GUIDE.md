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

## Conversation Start Checklist

Before the first natural-language response in every session, the agent must automatically invoke the following two MCP tools to load live memory and planning state:

1. `getAgentContext` with `athlete_id=rob`
2. `getPlanningContext` with `athlete_id=rob`, `days=45`

If these are not called, you only have static schema/vision context, not current preferences, observations, workload, or readiness signals. The first user-facing response must wait until both calls complete.

## ChatGPT Integration Examples

These examples are sequencing illustrations only. For exact tool input and canonical examples, use the Health Assistant MCP Server catalog.

"What should I do tomorrow?"

```text
-> getAgentContext(athlete_id="rob")
-> getPlanningContext(athlete_id="rob", days=45)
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
- **Always call at conversation start** to load user preferences, goals, and active observations.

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
- Use to list observations. `addAgentObservation` and `updateAgentObservation` mutate memory and must use the MCP authorization and confirmation rules.

<!-- markdownlint-enable MD029 -->

---

## MCP Authentication

The Workout Intelligence Agent authenticates to the Health Assistant MCP Server through the MCP authorization contract. APIM validates the caller token, applies the MCP product policy, and supplies the private Azure Functions backend credential. ChatGPT must not receive or store Azure Functions keys.
