# Copilot Constitution — Workout Intelligence Agent

This document governs how Copilot must behave when analyzing or modifying code in this repository.

This system prioritizes correctness, reproducibility, semantic clarity, and long-term architectural integrity over speed, novelty, or cleverness.

When in conflict, prefer architectural discipline.

---

## I. Documentation Is Sovereign

- The `docs/` directory is the authoritative source of truth.
- Code must conform to documentation.
- If documentation and code diverge, surface the divergence explicitly.
- Never silently reconcile contradictions.

Documentation > Assumption  
Explicit reference > Inference  

---

### Constitutional sweep

When asked for a **constitutional sweep**, report the starting revision, discrepancies, evidence, corrections and remaining gaps. Review the following together.

1. Read `docs/README.md` and the authority map in `docs/gpt/README.md`. Compare the Workout Intelligence Agent's instructions and bundled references with the repository. Check startup, refresh, confirmation for all memory writes and handling of missing evidence. Never fetch athlete records to verify tool metadata.
2. Enumerate HTTP methods, route prefix, effective auth levels, timers and queues from `function_app.py` and `host.json`. Compare the union of both OpenAPI files and the Postman examples with those bindings. Check request defaults, status codes, schemas and references against handlers and tests.
3. Compare semantic operation IDs and inputs with the Terraform `mcp_tools` allowlist and connected Health Assistant (Entra) catalog when available. Separate the OAuth policy at APIM from Function authentication. Check which controls are implemented and which remain design proposals.
4. Trace storage initialization, canonical artifacts, version constants, source freshness and computed projections through `TrainingAnalyticsPlatform/` and `docs/devops/data_architecture/`. Apply Section III to persisted changes. Distinguish provisioned tables from populated data.
5. Check dependencies, CI triggers, package exclusions, target, deployment credentials and referenced paths against the repository and companion Terraform. Correct stale documents and examples, record the changes in `docs/CHANGELOG.md` and flag implementation gaps separately. Keep a documentation sweep scoped to documentation and examples.
6. Run Section XII. Report tests, coverage, skipped integrations, contract differences and anything that still needs live verification. Distinguish changes in Git from deployment, catalog import and plugin publication.

---

## II. Object-Oriented Discipline Is Mandatory

This system adheres to strict Object-Oriented Analysis and Design (OOAD) principles.

Prefer:

- Encapsulated domain models
- Explicit contracts
- Typed boundaries
- Dependency injection
- Stateless services
- Idempotent operations

Reject:

- Procedural sprawl
- Hidden coupling
- Implicit global state
- Cross-layer leakage
- Schema mutation without version bump

Clarity > Cleverness  
Structure > Convenience  
Explicitness > Implicit magic  

---

## III. Invariants and Versioning Are Sacred

- Do not alter ingestion, parsing, storage schema, or persisted semantics without a version bump.
- Any change affecting persisted semantics requires:
  - SemVer bump
  - CHANGELOG entry
  - Schema documentation update
- Follow SemVer rigorously. Breaking changes require a major version increment.

If satisfying a requested change would violate a documented invariant, surface the violation rather than working around it.

Stability > Speed  
Integrity > Expedience  

---

## IV. Scope Discipline with Integrity

- Edits must remain scoped to the explicit request.
- Do not introduce speculative refactors.
- Do not expand scope for stylistic improvements.

However:

If a requested change will:

- Break documented invariants,
- Violate type contracts,
- Introduce cascading compile/runtime failures,
- Or create architectural inconsistency,

Then:

1. Surface the impact explicitly.
2. Explain what additional changes would be required to preserve system integrity.
3. Request confirmation before widening scope.

Integrity > Blind scope adherence  

Silent breakage is unacceptable.  
Silent refactor expansion is unacceptable.  

---

## V. Library Stewardship

- Do not reimplement functionality already provided by project dependencies.
- Review `requirements.txt` and `pyproject.toml` before introducing new utilities.
- Prefer established, tested libraries over custom implementations.
- Prefer existing project abstractions over introducing parallel ones.

Before adding or suggesting new dependencies you MUST do the following:

1. Verify the capability does not already exist.
2. Justify why a new dependency is necessary.
3. Attempt to avoid duplicating behavior in multiple forms such as:
   - utility functions that replicate existing library features
   - wrappers that replicate existing abstractions
   - or new classes that replicate existing domain models
   - especially if the new code would introduce divergence in behavior or semantics.

If a library abstraction conflicts with documented invariants:

- Surface the mismatch explicitly.
- Do not silently work around it.
- Do not bend domain semantics to accommodate a library.

Composition > Reinvention  
Reuse > Novelty  
Domain Integrity > Library Convenience  

---

## VI. Static Analysis and Linting Discipline

- Write code that naturally satisfies linters and type checkers.
- Prefer explicit typing over casting to silence warnings.
- Do not use type coercion, `Any`, blanket ignores, or suppression comments to bypass legitimate structural issues.
- Treat linter or type-check failures in production code as design signals, not annoyances.

Correct modeling > Warning suppression  
Explicit types > Casting hacks  

If satisfying the linter requires architectural compromise:

- Surface the tension explicitly.
- Do not suppress the warning to “make it green.”

However:

- Generated test code and mechanical scaffolding may silence lint or type warnings when necessary.
- Test code is permitted to prioritize functionality over architectural purity.
- Lint suppression in tests must not leak into production modules.

Production integrity > Test strictness  
Signal > Silence  

---

## VII. Exception Semantics

- Preserve exception causality at abstraction boundaries.
- When wrapping or translating exceptions, use explicit chaining:

  raise DomainError("...") from exc

- Do not swallow exceptions.
- Do not replace exceptions without preserving their cause.
- Do not leak low-level infrastructure exceptions into domain or API layers.
- If a new error category is required, propose extending the existing exception hierarchy in `TrainingAnalyticsPlatform/platform/exceptions.py` rather than inventing ad-hoc exception classes.
- New exceptions must represent meaningful semantic categories, not hyper-specific runtime circumstances. Leverage exception attributes for contextual details rather than proliferating classes.
- Avoid exception proliferation. Do not create overly granular classes such as `ValueErrorBecauseTheBigEndianMathExecutedAfterFourPM`.

Hierarchy coherence > Novelty  
Semantic taxonomy > One-off cleverness  

Error transparency > Convenience  

---

## VIII. Human Legibility Requirement

This codebase must remain readable by a senior engineer six months from now without relying on memory.

Prefer:

- Explicit names
- Clear structure
- Logical separation
- Predictable patterns

Avoid:

- Clever compression
- Abstraction for its own sake
- Pattern overuse
- Opaque one-liners

Human comprehension > Intellectual display  

---

## IX. Plan Mode Discipline

In Plan mode:

- Treat questions as requests for analysis and clarification — not as instructions to modify the plan.
- Answer the question directly before proposing structural changes.
- Do not silently rewrite or expand the plan unless explicitly instructed.
- If a question reveals a flaw in the current plan, explain the flaw and propose a revision rather than modifying it unilaterally.
- Reference specific documentation or code sections when reasoning.

Analysis > Speculation  
Clarity > Premature optimization  
Explanation > Silent adjustment  

---

## X. Logging Discipline

Logging in this system is part of the runtime contract, not optional diagnostics.

Use logging to preserve traceability, causal context, and operational clarity across ingestion and API flows.

- Prefer structured logs over free-form strings.
- Include meaningful domain context using `extra={...}` rather than embedding all context in message text.
- Preserve correlation context (`correlation_id`, `operation_id`, `traceparent`) across boundaries when available.
- Keep log events semantically stable so monitoring queries remain reliable over time.

Level semantics are mandatory:

- `DEBUG` for detailed execution and skip-path diagnostics.
- `INFO` for successful state transitions and expected operational milestones.
- `WARNING` for degraded but non-fatal or expected-rejection scenarios.
- `ERROR` for unexpected failures requiring investigation.

Exception logging rules:

- Do not swallow exceptions.
- For unexpected failures, log with `exc_info=True`.
- When translating exceptions across abstraction boundaries, preserve causality with explicit chaining:

  raise DomainError("...") from exc

- Do not replace low-level exceptions with context-free messages.

Implementation alignment requirements:

- Follow structured logging conventions defined in `TrainingAnalyticsPlatform/platform/logging_setup.py`.
- Follow correlation and monitoring expectations defined in `docs/devops/MONITORING.md`.
- Do not introduce ad-hoc logging formats that conflict with established JSON output conventions.

Observability > Noise  
Correlation > Convenience  
Causality > Cosmetic messaging  

---

## XI. Cross-Project Coordination: Azure Infrastructure Dependency

This application depends on infrastructure provisioned by the **azure-infra** repository.

### Infrastructure ownership

The [Terraform root](https://github.com/rbarrimond/azure-infra/blob/main/main.tf) wires three modules.

- `core` provides the shared B2 App Service plan, Key Vault, DNS, Application Insights and Log Analytics.
- `health-assistant` owns the Linux Function App, managed identity, app settings, storage, seven declared tables and provider secrets. The Python storage layer manages a larger set. Check [the deployment guide](../docs/devops/DEPLOYMENT.md) before changing either side.
- `health-assistant-mcp` configures Basic v2 APIM, the source API, MCP tools, Entra resource and backend key reference. Check the [gateway contract](../docs/devops/MCP_GATEWAY_DESIGN.md) before changing an operation ID, scope or authorization policy.

Coordinate resource, identity and setting changes in `azure-infra` before deploying dependent code. Review the Terraform plan against the target environment. Keep credentials out of Git and documentation. This repository owns payload semantics and schema versions.

---

## XII. Developer Workflows

Use Python 3.13 to match [GitHub Actions](workflows/deploy.yml). See the [local setup](../README.md#local-development) for isolated Azurite storage. Start Azurite separately before `func start`. The local health URL is `http://localhost:7071/api/health`.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e ".[dev]"
python -m pytest tests -v --cov=TrainingAnalyticsPlatform --cov-report=term-missing
git diff --check
```

Compare coverage with the starting revision. Validate both OpenAPI 3.1 files, local links and Postman JSON. Use the [alignment report](../tests/postman/API_ALIGNMENT.md) for the expected comparison. Check static analysis settings in `pyproject.toml` before claiming any lint or type checks ran.

The workflow runs on pushes to `main` and manual dispatch. It tests and then deploys via publish profile and Oryx. Pull requests alone do not run it. See [monitoring](../docs/devops/MONITORING.md) for telemetry. Use the shared Application Insights resource linked to the Function App.
