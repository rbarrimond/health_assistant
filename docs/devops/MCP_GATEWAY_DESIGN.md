# Health Assistant MCP Gateway Design

Version: 1.0.0

## Decision Summary

Expose the Health Assistant capabilities to ChatGPT through one Azure API Management (APIM) MCP server. This server is the public integration contract for the chatbot and its plugins/tools; it replaces the legacy Custom GPT Actions/OpenAPI integration.

The existing Python and Azure Functions REST API remains an internal domain backend, converted into MCP tools by APIM. The legacy Custom GPT Actions/OpenAPI integration must not be presented as a separate production integration.

Do not expose the existing Azure Functions hostname directly to ChatGPT or plugin clients in production.

## Target Architecture

```text
ChatGPT chatbot
ChatGPT plugin/tool
Other MCP client
                  |
                  v
        Azure API Management
   OAuth/JWT + subscription limits
   MCP protocol + tool allowlist
   REST API import as tool source
                  |
                  v
        Private Function backend
          health.azure.barrimond.net
                  |
                  v
           Health data storage
```

Recommended production access flow:

1. The client authenticates to Microsoft Entra ID.
2. The client sends a bearer token to APIM.
3. APIM validates issuer, audience, tenant, and an allowed application or role.
4. APIM applies the MCP product policy.
5. APIM forwards the request to the private Health Assistant Function App.
6. APIM supplies the backend Function key from a Key Vault-backed named value.
7. Application Insights receives correlated gateway and backend telemetry.

The existing Azure Functions function keys remain as backend credentials. They must not be sent to or stored by ChatGPT.

## Authentication and Authorization

Use Microsoft Entra OAuth 2.1/OAuth 2.0 access tokens for MCP and delegated plugin access.

Create or assign:

- A Microsoft Entra application for the MCP protected resource.
- An application ID URI for the protected resource.
- An application role or delegated scope for ChatGPT/MCP access.
- A separate ChatGPT/plugin client registration if ChatGPT cannot reuse the MCP client registration.
- Optional service principals for non-interactive automation.

APIM policy requirements:

- Validate the access token issuer and audience.
- Restrict accepted client application IDs or require an approved role.
- Reject missing, expired, wrong-audience, or wrong-tenant tokens with `401`.
- Return `403` for valid tokens that lack an approved role or scope.
- Map the authenticated subject or client ID to a rate-limit counter.
- Never pass the caller's bearer token to Azure Functions.

The legacy Custom GPT Actions/OpenAPI configuration is not the MCP integration contract. The MCP connector must use APIM MCP authorization and OAuth metadata rather than the Custom GPT Actions setup. If an opaque fallback credential is required by a ChatGPT integration, APIM may accept a separately provisioned credential, but it must be stored and rotated in Key Vault rather than in ChatGPT configuration.

Athlete identity remains an application parameter:

- Keep `athlete_id` bounded to the authenticated tenant or application.
- Do not allow a client to change to an arbitrary athlete until user-to-athlete authorization is implemented.
- For the initial personal deployment, the gateway should enforce `athlete_id=rob` or reject conflicting athlete IDs.

## MCP Tool Surface

Expose only the normative ChatGPT semantic API from [openapi.yaml](../../api_docs/openapi.yaml).

The initial tool allowlist is:

| Tool | Operation | Risk |
|---|---|---|
| `getAgentContext` | `GET /api/agent/context` | Read |
| `getAgentPreferences` | `GET /api/agent/preferences` | Read |
| `createAgentPreference` | `POST /api/agent/preferences` | Memory write |
| `updateAgentPreference` | `PATCH /api/agent/preferences/{preference_id}` | Memory write |
| `listAgentObservations` | `GET /api/agent/observations` | Read |
| `createAgentObservation` | `POST /api/agent/observations` | Memory write |
| `updateAgentObservation` | `PATCH /api/agent/observations/{observation_id}` | Memory write |
| `getPlanningContext` | `GET /api/planning/context` | Read |
| `listWorkouts` | `GET /api/workouts` | Read |
| `getWorkout` | `GET /api/workouts/{workout_id}` | Read |
| `getWorkoutLap` | `GET /api/workouts/{workout_id}/laps/{lap_index}` | Read |
| `listWeeklyRollups` | `GET /api/rollups/weekly` | Read |
| `getZoneDistribution` | `GET /api/analysis/zones` | Read |
| `getEfficiencyTrends` | `GET /api/analysis/efficiency` | Read |
| `getCurrentPhysiometrics` | `GET /api/physiometrics/current` | Read |
| `getPhysiometricsHistory` | `GET /api/physiometrics/history` | Read |
| `getCurrentTrainingState` | `GET /api/training-state/current` | Read |
| `getTrainingStateHistory` | `GET /api/training-state/history` | Read |

Do not expose ingestion, OAuth, webhook, backup, configuration, or operational endpoints as MCP tools. They belong in the operations API, not the public MCP contract.

Prefer read tools plus agent-memory writes in the initial MCP server. Write tools that modify domain data or external integration state are not part of this personal assistant gateway.

## OpenAPI-to-MCP Metadata Contract

The MCP server does not independently understand training analytics, workout semantics, or athlete workflow. APIM creates MCP tools from the imported REST API, and ChatGPT receives a tool catalog derived primarily from:

- The MCP server name and description.
- The operation name and description.
- The operation ID, which can become or seed the tool name.
- Path and method semantics.
- Parameter names, types, required flags, constraints, defaults, and descriptions.
- Request-body property names, types, constraints, and descriptions.
- Response schemas and response descriptions.
- Examples attached to parameters, requests, or responses.
- Tags and operation-level metadata when APIM preserves them.

OpenAPI gives APIM the structural surface. It does not automatically supply domain judgment such as “use planning context before a workout recommendation” or “prefer workout projections before workout detail.” That knowledge must be written into operation descriptions, MCP tool descriptions, server instructions, or the ChatGPT control layer.

Enhance [openapi.yaml](../../api_docs/openapi.yaml) with the following MCP-facing contract:

### Operation-level metadata

Every public MCP operation needs:

- An imperative, stable `summary`, such as `Get workout detail` rather than an implementation-oriented label.
- A `description` that explains:
  - The domain result returned.
  - When ChatGPT should call the tool.
  - When ChatGPT should not call it.
  - Whether it reads or mutates state.
  - Any preconditions or data freshness behavior.
  - The relationship to other tools.
- A unique, stable, verb-first `operationId` that becomes the canonical MCP tool identity.
- A tag that identifies the domain category, such as `planning`, `workouts`, `physiometrics`, `training-state`, or `agent-memory`.
- Response examples for realistic ChatGPT interpretation.
- Explicit success, bad-request, not-found, and server-error descriptions.
- Side-effect declarations where APIM or ChatGPT tooling supports them.

Example of the intended operation form:

```yaml
getPlanningContext:
  get:
    summary: Get planning context for training decisions
    description: |
      Use this as the starting point for short-horizon workout planning.
      It returns recent workout projections, planning state, and source
      freshness context. Prefer this over listing every workout for broad
      planning questions. Call with force=true only when source hydration
      is explicitly required; normal calls use the 60-minute freshness gate.
    operationId: getPlanningContext
    tags: [planning]
```

The existing planning, workout, and training-state descriptions are close to this standard. The next work is to add the same `use when`, `do not use`, call-order, and side-effect guidance consistently across every operation.

### Parameter and request metadata

Every MCP-exposed parameter needs:

- A domain-oriented description, not only a type.
- Meaningful units and canonical identifiers.
- A default and bounded range.
- Date format and inclusive/exclusive semantics.
- An explanation of how conflicting parameters interact.
- Enum values that describe meaning, not only codes.
- Explicit athlete authorization behavior.

For example, `days=45` is not sufficient; the tool description should explain that it controls lookback, defaults to 45, is capped at 90 for training-state history, and is ignored or replaced when `since` and `until` are supplied.

Request body properties require property-level descriptions and examples. This is especially important for agent-memory writes:

- `category` and `status` should explain their lifecycle values.
- `priority` should explain operational significance.
- `expires_days` should explain expiration relative to the write time.
- `workout_ids` should explain whether IDs are evidence references or required dependencies.
- Athlete identity should be authorization-bound rather than silently accepted as caller-supplied data.

### Response metadata

Response schemas must describe the meaning of fields and units. Type-only schemas such as `number` or `string` are not enough for MCP decisions.

Add schema descriptions for:

- Metric units and canonical names.
- UTC versus local timestamps.
- Stored versus computed values.
- Rollup versus raw values.
- Active, resolved, and archived agent-memory states.
- Projection versus detailed workout representations.
- Partial success or source degradation.

Where the API uses nested response families, preserve their names and descriptions. This lets ChatGPT distinguish:

- A workout projection versus workout detail.
- Current state versus historical state.
- A stored physiometric sample versus an inferred training metric.
- A preference versus an observation.
- A successful result versus a source-refresh fallback.

### MCP-only catalog metadata

Keep catalog-specific metadata outside business contract response semantics. It may be:

- APIM policy configuration.
- APIM MCP Tool blade fields.
- A versioned APIM Bicep/Terraform/ARM/AzAPI automation source.
- Vendor extensions in OpenAPI if a build step copies them into MCP tool definitions.

Useful catalog metadata includes:

- Tool name.
- Human-readable title.
- MCP description.
- Read-only or mutating classification.
- Idempotency.
- Risk level.
- Initial call order or prerequisites.
- Maximum payload size.
- Tool-specific rate limit.
- Required scope or role.
- Whether the tool may write athlete memory.
- Whether it is safe for ChatGPT to call proactively.

Vendor extensions such as `x-mcp-*` or a nested `x-mcp` object may document this intent, but they should not be assumed by APIM to alter MCP tool definitions unless explicitly copied into APIM configuration. APIM tool descriptions and catalog entries should remain the runtime source of truth.

## MCP Instructions

The MCP server should publish concise server instructions or a server description explaining its domain and orchestration rules. OpenAPI alone should not carry the entire behavior contract.

The initial instructions should state:

- This server provides athlete workout, planning, physiometric, training-state, and agent-memory tools.
- Health Assistant is deterministic; it does not derive medical diagnoses or guarantee coaching outcomes.
- Start with context only for context-dependent questions.
- Use workout projections before workout detail.
- Use planning context for short-horizon planning.
- Use historical tools for trend questions rather than current-state tools.
- Do not call mutation tools unless the athlete or plugin explicitly requests a memory change.
- Never infer a parameter, athlete ID, metric unit, or write value that was not supplied or established by prior tool responses.
- If a tool reports stale or partial source status, surface that uncertainty.

These instructions supplement, and do not replace, the ChatGPT control-layer instructions.

## APIM Terraform Resources

Terraform in `azure-infra` should own all new Azure resources. The Health Assistant repository should own the source REST contract and runtime behavior.

### Required

- `azurerm_api_management`
- `azurerm_api_management_api`
- `azurerm_api_management_api_policy` or global policy
- `azurerm_api_management_backend`
- `azurerm_api_management_named_value` for secret-free policy references
- `azurerm_api_management_product`
- `azurerm_api_management_subscription`
- `azurerm_api_management_api_diagnostic`
- `azurerm_monitor_diagnostic_setting`

The APIM SKU should be:

- **Production**: Standard v2 or a higher tier that supports MCP servers and network-isolated backends.
- **Development**: Basic v2 only if MCP availability and VNet behavior are validated for the target provider API.

MCP server creation is not currently represented as a dedicated resource in the installed AzureRM provider schema. Terraform may create the APIM instance, REST API import, backend, products, policies, and diagnostic settings. Expose/configure the MCP tool catalog through the APIM REST/ARM API or an approved `azapi` resource until AzureRM provider support exists.

Do not add MCP server configuration through an opaque manual Azure portal-only step. Record every MCP catalog change in Terraform or a versioned automation script.

### Network isolation

For production:

- Create APIM virtual network integration or private connectivity as supported by the chosen v2 tier.
- Create the Function App private endpoint.
- Add a private DNS zone for `privatelink.azurewebsites.net`.
- Bind `health.azure.barrimond.net` and the Function App default hostname to private resolution.
- Set the Function App public network access to disabled.
- Permit outbound traffic only from APIM to the Function backend.

For an initial deployment, public APIM to public Function App may be acceptable only when the backend uses a high-entropy Function key and APIM IP restrictions are enforced. Private connectivity is the recommended target.

### Key Vault and identities

Create or reuse:

- System-assigned APIM managed identity.
- A Key Vault secret containing the Health Assistant host/function key used by APIM.
- Key Vault secret access for the APIM identity.
- Optional Key Vault secrets for the plugin bearer fallback.
- A service or delegated Entra app registration for MCP authorization.

Do not create a second application API key in source control. Named values should reference Key Vault secret URIs or use APIM managed identity only where Azure supports direct identity authentication.

## Backend Policy

The API policy should enforce:

```xml
<inbound>
    <base />
    <validate-azure-ad-token
        tenant-id="{{health-assistant-tenant-id}}"
        header-name="Authorization"
        failed-validation-httpcode="401"
        failed-validation-error-message="Unauthorized">
        <audiences>
            <audience>{{health-assistant-api-audience}}</audience>
        </audiences>
        <required-claims>
            <claim name="scp" match="any">
                <value>Health.Read</value>
                <value>Health.Write</value>
            </claim>
        </required-claims>
    </validate-azure-ad-token>
    <check-header name="Ocp-Apim-Subscription-Key" failed-check-httpcode="401"
        failed-check-error-message="Missing APIM subscription" />
    <set-header name="x-functions-key" exists-action="override">
        <value>{{health-assistant-function-key}}</value>
    </set-header>
    <set-header name="Authorization" exists-action="delete" />
    <rate-limit-by-key calls="60" renewal-period="60"
        counter-key="@(context.Request.Headers.GetValueOrDefault(&quot;X-User-Id&quot;, context.Subscription.Id))" />
    <forward-request timeout="30" />
</inbound>
```

The example is illustrative; the final claims and scope names must match the Entra app registration.

Additional policy controls:

- Restrict request body size to 1 MB.
- Add `traceparent`/correlation ID propagation.
- Remove caller-supplied backend authorization and Function key headers.
- Rate limit read operations at 60 calls/minute and write tools at 10 calls/minute initially.
- Constrain query parameters and route parameters with existing OpenAPI validation.
- Cache only public, side-effect-free, deterministic read responses for a very short TTL if cache correctness is verified.
- Never cache agent-memory writes or personalized data broadly.

## API and MCP Catalog Lifecycle

1. Import [openapi.yaml](../../api_docs/openapi.yaml) into APIM as the REST API.
2. Set `service_url` to the private or public Health Assistant Function backend.
3. Add the APIM product and subscription.
4. Apply policy at API or MCP server scope.
5. Create the MCP server from the imported API.
6. Select the tool allowlist above.
7. Publish the MCP server URL and Protected Resource Metadata.
8. Publish the MCP endpoint as the only ChatGPT-facing server URL.
9. Deploy Terraform and verify MCP tools and backend forwarding.

The MCP catalog must remain a subset of the APIM imported API and must not accidentally include operations, not in [openapi.yaml](../../api_docs/openapi.yaml).

## ChatGPT Integration

The ChatGPT chatbot and its plugins/tools must connect to the same APIM MCP server URL and use the same approved tool catalog and authorization policy.

- Register the APIM MCP endpoint as the ChatGPT MCP connector/server.
- Configure Entra OAuth or the supported MCP authorization flow at the MCP server.
- Remove direct Function hostname, Function-key, Custom GPT Actions/OpenAPI, and legacy plugin-manifest artifact instructions from user-facing setup.
- Keep the MCP tool catalog versioned and health-checked.
- Treat [openapi.yaml](../../api_docs/openapi.yaml) as the source for generating the internal MCP tool catalog, not as the public ChatGPT transport contract.

Do not configure ChatGPT to call APIM through a legacy Custom GPT REST Action. A REST import may feed APIM's tool generation, but the transport exposed to ChatGPT remains MCP.

## Observability

Send APIM gateway and MCP server telemetry to the existing Log Analytics/Application Insights stack.

Minimum diagnostic fields:

- `correlation_id`
- `operation_id`
- `subscription_id`
- `caller_subject` or approved client ID
- `mcp_tool_name`
- `http_method`
- `backend_response_status`
- `latency_ms`
- `rate_limit_result`

Create alerts for:

- `401`/`403` spikes.
- Backend `5xx` spikes.
- MCP tool call latency above 1 second or 95th percentile degradation.
- Function key named-value resolution failures.
- Private DNS or private endpoint reachability failures.
- APIM capacity exhaustion.

Do not log access tokens, function keys, OpenAI prompts, or full request bodies.

## Security and Abuse Controls

- Validate all query, path, and JSON payload values in the existing API handlers.
- Keep `athlete_id` authorization-bound.
- Limit agent-memory writes to the selected athlete.
- Apply a smaller write-tool rate limit than read-tool limits.
- Add an operation allowlist and request body size limit.
- Use APIM IP allowlisting only for plugin flows that have stable source addresses; Entra validation is the primary control.
- Rotate Key Vault and plugin credentials independently.
- Keep direct Function host access disabled outside a deployment break-glass path.
- Exclude secrets and access tokens from diagnostics.

## Deployment Sequence

1. Add Entra app registrations and APIM variables to `azure-infra`.
2. Add APIM, backend, named values, product, subscription, and diagnostics in Terraform.
3. Add private networking for the Function App and APIM.
4. Import the source REST API and generate the MCP tool catalog.
5. Configure MCP tool allowlisting and policy.
6. Deprecate Custom GPT Actions/OpenAPI routing in favor of the MCP-only integration.
7. Validate direct Function host access is blocked.
8. Validate unauthorized, wrong-audience, read, and memory-write requests.
9. Register the APIM MCP endpoint in ChatGPT.
10. Monitor gateway and backend telemetry during a staged rollout.

## Acceptance Criteria

- APIM exposes the selected MCP tools over MCP.
- Unauthenticated requests receive `401`.
- Valid but unauthorized callers receive `403`.
- Direct Function App access is blocked in production.
- APIM supplies the backend Function key.
- Only the documented MCP allowlist is callable.
- Plugin and MCP requests include correlation context.
- Read and write policies return correct `429` behavior.
- ChatGPT uses the APIM MCP endpoint, not the direct Function hostname, legacy Custom GPT Actions, or REST manifest.
- Secrets are absent from Terraform state, application source, and logs.
