# Canonical Data Architecture
<!-- markdownlint-disable MD024 -->

Version: 2.2.5

=====================================================================

## Section I. Philosophy

This architecture enforces strict separation between:

1. Deterministic telemetry (physics)
2. Structural metadata
3. Semantic enrichment

### Core Principles

- Canonical Parquet stream is the single source of metric truth
- All derived metrics are deterministic projections
- CanonicalAnalyticsEngine is the sole computation layer for derived analytics at read time
- AI analysis is advisory and never mutates canonical data
- Raw FIT JSON is preserved for full archival integrity
- Vendor platforms may be ingestion sources or publication sinks, but never canonical authorities
- Architecture optimized for recomputability and sovereignty

=====================================================================

## Section II. Workout Ingestion Artifacts

The ingestion layout uses five artifact paths and a Workouts row. [StorageInfrastructure](../../../TrainingAnalyticsPlatform/storage/storage_infrastructure.py) builds the paths from `workout_id`. Immutability is a design goal. The storage helpers allow overwrite, so reprocessing can replace an artifact.

---------------------------------------------------------------------

### 1. Raw FIT Archive (Immutable)

Path:
/workouts/{workout_id}/raw_fit.json.gz

Purpose:

- Full structural preservation
- Schema evolution insurance
- Vendor forensic capability
- Reprocessing while the source archive is retained

Preserve the original archive before reprocessing.

---------------------------------------------------------------------

### 2. AI Structural Analysis (Advisory)

Path:
/workouts/{workout_id}/fit_analysis.json

Purpose:

- Classify unknown FIT fields
- Detect device quirks
- Detect summary vs record discrepancies
- Recommend canonical promotion candidates
- Provide semantic enrichment guidance

Rules:

- Cannot modify canonical.parquet
- Versioned independently
- Treated as enrichment metadata only

---------------------------------------------------------------------

### 3. Canonical Record Stream (Authoritative)

Path:
/workouts/{workout_id}/canonical.parquet

Derived strictly from FIT `Record` messages.

Persistence contract:

- Ingestion persists source-derived canonical record streams to `canonical.parquet` without using 1 Hz cadence as an acceptance gate.
- Semantic read paths (API metrics hydration, weekly rollup assembly) perform strict validation first and may retry with `resample=True` to tolerate sparse gaps; fallback emits distortion telemetry and thresholded warnings.

Canonical fields include:

- timestamp_utc
- elapsed_sec
- power_watts (nullable)
- heart_rate_bpm (nullable)
- cadence_rpm (nullable)
- speed_mps (nullable)
- distance_m (nullable)
- elevation_m (nullable)
- temperature_c (nullable)
- respiration_rate_brpm (nullable)
- lr_balance_pct (nullable)
- rr_intervals_sec (immutable tuple of floats, default empty)

This file is the authoritative substrate for all metrics.

---------------------------------------------------------------------

### 4. Lap Messages (Contextual)

Path:
/workouts/{workout_id}/laps.json

Purpose:

- Preserve vendor segmentation
- Structured workout definitions
- Manual lap markers

Laps preserve FIT message semantics for client interpretation. `intervals_json`
is not used in the current architecture. A future iteration may populate
`intervals_json` from FIT `workout` and `workout_step` messages when present.

Laps are never flattened into canonical telemetry.

---------------------------------------------------------------------

### 5. Metadata Messages

Path:
/workouts/{workout_id}/metadata.json

Contains structured FIT messages:

- file_id
- file_creator
- device_info
- sport
- sub-sport
- activity
- session
- event

Provides fast metadata access without decompressing `raw_fit.json.gz`.

---------------------------------------------------------------------

### Timezone Resolution Contract

Timezone semantics are deterministic and shared across ingestion, projection, and
historical remediation paths.

**Offset derivation (`local_tz_offset`)** — each model uses its own authoritative
local-time evidence. Session timing is never used as offset evidence:

1. **HealthFit**: filename `YYYY-MM-DD-HHMMSS` vs FIT UTC start (authoritative).
2. **Garmin**: API `source_start_time_local` vs `source_start_time_utc` (authoritative).
3. **Base / Payload fallback**: `activity.local_timestamp` vs `activity.timestamp`,
   then `device_settings.utc_offset`.

**Canonical timezone resolution** — applied after `local_tz_offset` is established:

1. Explicit IANA hint from source metadata (HealthFit ignores all metadata keys).
2. **Zwift override**: FIT `manufacturer == "zwift"` → athlete home timezone when configured.
3. Offset-to-IANA conversion using athlete home timezone as disambiguation hint.
4. Fall back to UTC offset string.

Invariants:

- `local_tz_offset` is always an offset derived from source-local evidence, never from session timing.
- `timezone` is canonical timezone context (IANA when resolvable, offset fallback).
- Non-Zwift `UTC+00:00` workouts must not be coerced to athlete home timezone.

=====================================================================

## Section III. Workout Table

One Azure Table row per workout.

PartitionKey = athlete_id
RowKey = workout_id

Operational Note:
The Workouts table implementation may use an ingestion-optimized keying
scheme (athlete_id|YYYY-MM + timestamp prefix). Logical identifiers remain
workout_id and athlete_id as specified here.

Identity Model:

- `ingestion_id` is the source-system identity used for idempotency.
- `workout_id` is the semantic identity derived from FIT timestamps and sport.

Implementation note: current storage paths use `workout_id` for blob prefixes. A move to the proposed `ingestion_id` prefix would require a migration for existing readers and stored data.

---------------------------------------------------------------------

### Required Deterministic Fields

- workout_id
- athlete_id
- start_time_utc
- sport
- sub_sport
- device_source
- gear_id
- duration_sec
- distance_m
- has_power
- has_hr
- has_gps

Computed deterministically from canonical.parquet and metadata.

---------------------------------------------------------------------

### Optional Enrichment Fields

- environment (indoor | outdoor)
- virtual_platform (Zwift | Garmin | Other) - based on recording device
- commute_flag
- race_flag
- structured_flag
- analysis_version

These may be AI-assisted but never override deterministic telemetry.

---------------------------------------------------------------------

### Versioning Fields

- ingestion_version
- canonical_schema_version
- analysis_model_version

---------------------------------------------------------------------

### Immutable Zone Provenance Fields

- hr_zone_model
- hr_zone_basis
- hr_zone_reference_bpm
- pwr_zone_model
- ftp_watts

These fields capture the model source and reference basis used to compute zones
at read time. When persisted, they must remain immutable for the workout.

=====================================================================

## Section IV. Derived Projections (Lazy Computation)

This section separates pass-through fields from deterministic projections.

Pass-through fields (not computed):

- laps.json (pass-through artifact sourced from FIT lap messages)

Derived fields (computed from canonical.parquet):

- Normalized Power (NP)
- Intensity Factor (IF)
- Training Stress Score (TSS)
- HR and power zone distributions
- Power Curve scalars and power_curve_json artifact
- Durability
- Decoupling
- Efficiency Factor
- Surge Detection
- climbs_json artifact

Derived outputs remain deterministic projections over the canonical substrate.
No scalar duplication unless required for query optimization.

---------------------------------------------------------------------

### Workout Detail Read Contract (`GET /api/workouts/{workout_id}`)

The single-workout detail read path is canonical-required.

Read-time source boundaries:

- Identity and lookup: Workouts table row
- Metrics payload (`WorkoutMetricsModel`): derived from `canonical.parquet`
- Lap payload (`laps`): sourced from `laps.json` when requested

Failure semantics:

- If canonical records are missing, unreadable, empty, or fail canonical validation,
  the API returns an explicit server error rather than emitting a partial metrics model.
- This preserves deterministic recomputability and prevents mixed-provenance metric payloads.

=====================================================================

## Section V. Wellness Domain: Blob-First Ingestion (v3.1.0)

### Architecture Paradigm

**Blob-First Ingestion Model**: `Fetch → Archive Raw Payload → Validate → Upsert`

Garmin and Intervals.icu sync handlers archive provider payloads in `external-sources`. Verify provider coverage and retention before assuming a record can be replayed.

**Single Canonical Table**: `Physiometrics` (Azure Table Storage)

**On-Demand Projection**: `TrainingState` computed fresh on request from source records

### PhysiometricsSnapshot v4.3.0 (selected fields)

**Table**: `Physiometrics`

```text
PartitionKey: {athlete_id}|{YYYY-MM}
RowKey: DD
```

This partitioning strategy enables efficient range queries for monthly rollups while maintaining daily granularity at the row level.

**Schema**: Canonical 27-field model with metric-by-metric source precedence

```python
# Metadata (4 fields)
athlete_id: str                # Athlete identifier
effective_date: str            # YYYY-MM-DD (local athlete timezone)
data_sources: str              # CSV of contributing sources (e.g., "withings,intervals,garmin")
canonical_version: str         # Schema version (default: "4.3.0")
last_updated_utc: datetime     # Timestamp of last upsert

# Body composition (Withings exclusive) - 5 fields
weight_kg: Optional[float]              # Body weight
fat_mass_kg: Optional[float]            # Fat mass
muscle_mass_kg: Optional[float]         # Muscle mass
bone_mass_kg: Optional[float]           # Bone mass
body_fat_pct: Optional[float]           # Body fat percentage

# Recovery metrics (Intervals primary) - 4 fields
hrv_ln_rmssd: Optional[float]           # HRV (natural log of RMSSD)
hrv_sdnn_ms: Optional[float]            # HRV SDNN (ms)
sleep_duration_sec: Optional[float]     # Sleep duration in seconds
resting_hr_bpm: Optional[float]         # Resting heart rate (Intervals only; Garmin ignored)

# Activity (Intervals exclusive) - 1 field
steps: Optional[int]                    # Daily step count (Intervals only; Garmin ignored)

# Nutrition (Intervals exclusive) - 4 fields
calories_kcal: Optional[float]          # Daily calorie intake
carbs_g: Optional[float]                # Carbohydrate intake
protein_g: Optional[float]              # Protein intake
fat_g: Optional[float]                  # Fat intake

# Extended recovery/body metrics - 1 field
spo2_pct: Optional[float]               # Blood oxygen saturation percentage

# Performance baselines (Garmin primary; manual/chatgpt fallback for selected gaps) - 5 fields
ftp_watts: Optional[float]                     # Functional threshold power
cycling_vo2max_ml_kg_min: Optional[float]      # Cycling VO2Max estimate
hr_lthr_bpm: Optional[float]                   # Lactate threshold heart rate
hr_lthr_cycling_bpm: Optional[float]           # Cycling-specific lactate threshold heart rate
hr_max_bpm: Optional[float]                    # Maximum heart rate

# Training state (Garmin exclusive) - 7 fields
training_load: Optional[float]          # Garmin cumulative training load
recovery_time_minutes: Optional[int]    # Garmin recovery time estimate
readiness_score: Optional[float]        # Garmin readiness score (0-100)
training_status_label: Optional[str]    # Garmin raw training status feedback token (e.g., "PRODUCTIVE_3", "MAINTAINING_2", "UNPRODUCTIVE_5", "PEAKING_1", "DETRAINING")
load_focus_low_aerobic_pct: Optional[float]     # Garmin load focus: low aerobic percentage
load_focus_high_aerobic_pct: Optional[float]    # Garmin load focus: high aerobic percentage
load_focus_anaerobic_pct: Optional[float]       # Garmin load focus: anaerobic percentage

# Extended training metrics (Garmin exclusive) - 5 fields
training_effect_aerobic: Optional[float]        # Aerobic training effect (0-5)
training_effect_anaerobic: Optional[float]      # Anaerobic training effect (0-5)
training_stress_score: Optional[float]          # Training stress score
training_stress_balance: Optional[float]        # Training stress balance
atp_probability: Optional[float]                # ATP/energy availability (0-100)
```

See [the wellness models](../../../TrainingAnalyticsPlatform/models/wellness.py) for the complete field list.

### Source Precedence: Metric Ownership with Explicit Fallbacks

Most fields use single-source ownership. A small set of training baseline metrics uses explicit fallback to preserve user-provided training configuration when Garmin values are unavailable.

| Field Group | Source precedence | Rationale |
| ----------- | --------------- | --------- |
| **Body composition** (5) | Withings (primary), Intervals (fallback for weight/body fat) | Preserve continuity when Withings payloads are absent |
| **Recovery metrics** (4) | Intervals (primary) | Primary HRV/sleep tracking source; Garmin resting HR less reliable |
| **Activity** (1) | Intervals | Garmin step count less accurate |
| **Nutrition** (4) | Intervals | Explicit nutrition logging |
| **Extended recovery/body** (1) | Intervals (primary), Garmin (fallback) | Preserve oxygen saturation for wellness context |
| **Performance baselines** | Garmin for VO2max and cycling LTHR, recency-aware Garmin/chatgpt/manual for FTP/generic LTHR, Garmin for HRmax in the consolidation resolver | Preserve config-originated baseline values until newer Garmin baseline rows arrive |
| **Training state** (3) | Garmin | Proprietary training load algorithms |
| **Extended training** (5) | Garmin | Proprietary recovery/readiness models |

**Key Rules**:

- **Intervals resting HR is Intervals-only** (no Garmin/manual/chatgpt fallback)
- **Intervals steps take precedence** over Garmin (Garmin values ignored)
- **Withings body composition primary** with Intervals fallback for `weight_kg` and `body_fat_pct`
- **FTP/LTHR are recency-aware across source-qualified rows**: compare `effective_date` first, then `updated_at_utc`; use `garmin -> chatgpt -> manual` only as a tie-breaker when timestamps are equivalent
- **Cycling LTHR is Garmin-exclusive**: captured as `hr_lthr_cycling_bpm` and exposed separately from generic `hr_lthr_bpm`
- **Cycling HR-zone reference semantics**: when canonical analytics use `LTHR` basis for a cycling workout, zone reference precedence is `hr_lthr_cycling_bpm -> hr_lthr_bpm -> runtime fallback`; non-cycling workouts continue using generic `hr_lthr_bpm`
- **HRmax** uses Garmin in `SourcePrecedenceResolver.METRIC_SOURCES`. The storage API can also record explicit configuration values.

### Ingestion and source resolution

The [wellness handlers](../../../TrainingAnalyticsPlatform/handlers/wellness_sync.py) implement provider-specific sync. See [backend setup](../BACKENDS.md) for OAuth and [scheduled work](../../../README.md#scheduled-work) for the timer defaults.

- The webhook accepts HEAD and empty verification pings. For a linked weight notification the app queues a sync in `withings-webhooks`. The worker rechecks the link and calls the authenticated checkpoint-based sync. Notification fields never supply measurements or advance the checkpoint. Check retries and the poison queue on failure.
- Garmin physiometrics use `POST /api/garmin/physiometrics/sync` or the Monday 03:30 UTC default timer. Garmin activity sync has its own timer and endpoint.
- Intervals.icu uses `POST /api/intervals/sync` or the Monday 02:00 UTC default timer.
- Planning can invoke enabled sync paths. Provider failures can leave stored data unchanged. Resolve sources at read time using the effective date and [metric precedence](../../../TrainingAnalyticsPlatform/handlers/wellness_consolidation.py). The Function App registers no nightly consolidation timer or consolidation HTTP route.

### Physiometrics Storage Identity

- `PartitionKey = athlete_id`
- `RowKey = YYYY-MM-DD|source`
- `effective_date` remains the athlete-local date used for time-window queries
- `data_source` records the canonical source identifier (`withings`, `garmin`, `intervals`, `manual`, `chatgpt`)

This storage identity is intentionally source-qualified. Daily rows from different sources must coexist; using `effective_date` alone is a storage bug because it destroys provenance and breaks metric-precedence consolidation.

The [consolidation resolver](../../../TrainingAnalyticsPlatform/handlers/wellness_consolidation.py) owns the field-by-field source map. Check the [storage read path](../../../TrainingAnalyticsPlatform/storage/physiometrics_storage.py) for persisted aliases and configuration values.

### Replay and recovery

Check the source, target date, checkpoint, input availability and provider-specific retry policy. A missing archive can require a new provider fetch. Acknowledged notifications and successful planning responses alone cannot establish that measurements were stored. Verify the source-qualified rows and timestamps. Test reprocessing with isolated storage before replacing a production record.

### Schema Versioning

- **Canonical Version**: `canonical_version` field tracks schema evolution (SemVer)
- **Current Version**: `4.3.0` (cycling LTHR and Garmin metric alias deduplication)
- **Breaking Changes**: Require major version bump + migration script
- **Additive Changes**: Minor version bump (backward compatible)
- **Bug Fixes**: Patch version bump

**Version History**:

- `3.0.0`: Simplified schema (25 fields); removed visceral_fat, metabolic_age, subjective wellness, sport_info, extended body metrics, menstrual tracking, raw JSON blobs, nested structures
- `2.5.0`: Extended body composition + subjective wellness + sport_info
- `2.0.0`: Base canonical schema with HRV/sleep/readiness

=====================================================================

## Section VI. Training State Domain: On-Demand Projection

The HTTP reads compute training state on demand.

### Architectural Decision

**TrainingState is a pure projection** computed from:

1. **Workouts table** (TSS history for rolling 7-day and 28-day windows)
2. **Physiometrics table** (HRV, readiness, Garmin training state)

Terraform and `MANAGED_TABLE_NAMES` include a table named `TrainingState`. The current and history methods in [PhysiometricsService](../../../TrainingAnalyticsPlatform/analytics/physiometrics_service.py) do not read it or upsert their results there.

### TrainingStateSnapshot Model

**Purpose**: Read-only projection exposed via API

**Schema**:

```python
athlete_id: str                           # Athlete identifier
effective_date: str                       # YYYY-MM-DD (target date)

# Rolling training stress (computed from Workouts)
cts_rolling_7d: Optional[float]           # Chronic training stress (7-day avg)
cts_rolling_28d: Optional[float]          # Chronic training stress (28-day avg)
ats_rolling: Optional[float]              # Acute training stress (7-day)
fatigue_index: Optional[float]            # ATS/CTS ratio (higher = more fatigued)

# Readiness and recovery (from Physiometrics)
readiness_score: Optional[float]          # Composite readiness (0-100)
garmin_readiness_score: Optional[float]   # Garmin native readiness
garmin_training_status: Optional[str]     # Garmin training status label passthrough
garmin_training_load: Optional[float]     # Garmin native 7-day training load passthrough
garmin_recovery_time_hours: Optional[float]  # Garmin recovery estimate converted to hours
garmin_load_focus_low_aerobic_pct: Optional[float]   # Garmin load focus low aerobic percentage
garmin_load_focus_high_aerobic_pct: Optional[float]  # Garmin load focus high aerobic percentage
garmin_load_focus_anaerobic_pct: Optional[float]     # Garmin load focus anaerobic percentage
mood: Optional[int]                       # User-reported mood (1-5)
soreness: Optional[int]                   # User-reported soreness (1-5)

# Recovery prediction (computed)
pred_recovery_days: Optional[int]         # Predicted days to full recovery

# Provenance
data_sources: str                         # "workouts,physiometrics"
canonical_version: str                    # "5.1.0"
computed_at_utc: datetime                 # When projection was computed
```

### On-Demand Computation

The current projection uses the UTC date and returns `computed_at_utc` plus the current fields above. `mood`, `soreness` and `pred_recovery_days` currently return null. The history response places `athlete_id` and `computed_at_utc` at the top level. Each `data_points` entry contains the date, load, readiness and Garmin signals. See the [response schemas](../../../api_docs/openapi.yaml).

History reads a shared workout window, resolves TSS once per workout and reuses prefetched physiometrics as of each date. A `days` lookback defaults to 45 and is capped at 90. The service includes both endpoints, so a 45-day difference yields 46 daily entries. Supplying `since` sets the start directly. `until` defaults to the UTC date.

### Computation Rules

**Chronic Training Stress (CTS)**:

- 7-day CTS = Sum(TSS last 7 days) / 7
- 28-day CTS = Sum(TSS last 28 days) / 28

**Acute Training Stress (ATS)**:

- ATS = 7-day CTS (acute load is short-term average)

**Fatigue Index**:

- Fatigue Index = ATS / CTS (28-day)
- A zero 28-day denominator yields null. The ratio describes relative load. It does not establish a diagnosis or prescribe training.

**Composite readiness**

The service averages the normalized HRV and inverse fatigue components. It returns null if the HRV input is missing or the fatigue index is absent or nonpositive. `garmin_readiness_score` is an independent provider value. It never substitutes for `readiness_score`.

### Reproducibility

The same source records, effective date and calculation version yield the same metric values. The computation timestamp changes. Source corrections can change historical projections. Missing syncs can leave the underlying inputs stale.

=====================================================================

## Section VII. Gear Domain

Proposed Gear table (outside the current managed table list)
PartitionKey = athlete_id
RowKey = gear_id (UUID)

Fields:

- gear_name
- gear_type
- is_ebike
- has_power_meter
- attributes

Relationships:

- Workout references gear_id
- Vendor gear IDs optional
- Supports equipment-based analytics

=====================================================================

## Section VIII. Data Flow Architecture (Blob-First Reproducible)

```text
WORKOUT INGESTION:
  FIT Source (OneDrive / Garmin Connect / Direct Upload)
    → Obtain FIT input
    → Parse + Validate (BaseFitModel)
    → Store blobs in workouts container:
       - raw_fit.json.gz (decoded archive)
       - fit_analysis.json (advisory)
       - canonical.parquet (authoritative telemetry)
       - laps.json (contextual)
       - metadata.json (structural)
    → Insert Workouts table row
    → Record IngestionState (terminal marker)
    → Semantic layer computes lazily (NP, IF, TSS, zones, etc.)

WELLNESS INGESTION
  Withings sync, Garmin physiometrics and Intervals.icu
    → Provider-specific fetch and normalization
    → Source-specific Physiometrics rows

SEMANTIC LAYER
  Workouts and Physiometrics → read-time analytics and training-state projections
  Weekly rollup workflow → persisted WeeklyRollups
```

### Determinism & Reproducibility

- **Canonical Parquet** (Workouts): Single source of metric truth; recomputable from raw FIT.
- **Physiometrics Blobs** (external-sources): Provider payloads where the sync path implements archival.
- **TrainingState**: Pure computation over canonicalized Workouts + Physiometrics; deterministic and replayable.
- **SourceIngestionState**: Audit trail of processor runs; enables forensic replay and version tracking.

### Replay Safety

The ingestion-state checks help detect repeats. Forced reprocessing can still overwrite blobs and update tables. Check archive coverage, storage retention and migration compatibility before replay. Preserve original inputs and verify regenerated projections against known fixtures.

=====================================================================

## Section IX. Governance

- Canonical parquet is immutable
- Raw FIT (as compressed JSON) archive guarantees long-term sovereignty
- AI analysis is advisory and versioned
- No recomputation depends on vendor-derived scalars
- Zone provenance is immutable per workout and must include:
  hr_zone_model, hr_zone_basis, hr_zone_reference_bpm, pwr_zone_model, ftp_watts
- System optimized for deterministic reproducibility

=====================================================================

## Section X. Deterministic Contract Integration

This architecture explicitly integrates with:

- CANONICAL_ANALYTICS_SURFACE.md
- CANONICAL_ANALYTICS_DETERMINISTIC_FORMULA_CONTRACT.md

Rules:

- All derived metrics MUST conform to the deterministic formula contract.
- Canonical parquet schema changes require schema version bump.
- Formula contract changes require minor version bump.
- Breaking storage or ingestion changes require major version bump.
- AI enrichment layers must not alter deterministic outputs.

Terminology Crosswalk:

- `intervals_json` (analytics/API surface) = pass-through representation of
  ingest lap artifact (`laps.json`)
- `climbs_json` and `power_curve_json` = deterministic computed artifacts from
  canonical telemetry

Forward Compatibility:

- If future lap resampling or lap normalization is introduced, it must be
  version-gated and documented as an explicit behavior change.

Versioning Policy:

- MAJOR: Storage model or canonical schema changes
- MINOR: Additional deterministic metrics or enrichment layers
- PATCH: Documentation or clarification updates only

=====================================================================

## Section XI. Schema Evolution Policy

Canonical schema evolution must follow:

1. Backward compatibility where possible
2. Nullable-first column additions
3. Raw FIT archive retained to allow reprocessing
4. Analysis model versioning independent of canonical schema

No telemetry field may be removed without a MAJOR version increment.

=====================================================================
