# Health Assistant Postman guide

Import [postman_collection.json](postman_collection.json) and check the [coverage report](API_ALIGNMENT.md). Choose requests individually. The collection includes uploads, configuration changes, synchronization and persistent memory writes. Use isolated development storage for fixtures.

## Setup

- For REST, set `base_url` to the value of `base_url_local` or the intended `base_url_azure` without a trailing slash. Requests already include `/api`. For a protected host set `function_key` privately. The collection sends `x-functions-key` by default. The health check, Withings callback and webhook requests opt out.
- For MCP, set `mcp_url` to the [gateway endpoint](../../docs/devops/MCP_GATEWAY_DESIGN.md) and `mcp_access_token` to a delegated Entra bearer token with `mcp.access`. Check `mcp_protocol_version`, initialize, retain `mcp_session_id` when issued, send the initialized notification and list tools. A tool call can access private records or trigger source sync.
- Review `athlete_id`, `workout_id` and other fixture variables before sending. Keep keys, tokens, session IDs and private responses out of exported environments and commits.
- Sample OAuth codes cannot authorize accounts. For the OneDrive callback, the host requires a separate Function credential. Read [backend limitations](../../docs/devops/BACKENDS.md) before testing consent.

## Agent context

Follow the [agent guide](../../docs/gpt/GPT_ACTIONS_GUIDE.md) for startup and freshness checks. Confirm each preference or observation write with the user. Use the [REST contracts](../../api_docs/README.md) for direct HTTP requests.

## Test Requests

### Real Data Tests (Recommended)

The collection includes three real FIT files from the `data/` folder with actual workout data:

#### 1. Strength Training - Apple Watch

- **File**: `test_payload_2026-01-04-163358-Functional Strength Training-Robert's Apple Watch Ultra 3.json`
- **Size**: 11 KB
- **Tests**: Functional strength training metrics, HR tracking without power data

#### 2. Indoor Cycling - RunGap (Short)

- **File**: `test_payload_2026-01-10-211457-Indoor Cycling-RunGap.json`
- **Size**: 52 KB  
- **Tests**: Power, cadence, HR zones, shorter workout metrics

#### 3. Indoor Cycling - RunGap (Long)

- **File**: `test_payload_2026-01-12-183000-Indoor Cycling-RunGap.json`
- **Size**: 121 KB
- **Tests**: Full metrics including TSS, Intensity Factor, Normalized Power, aerobic efficiency, larger file parsing

**To use these:**

1. Import the collection
2. Navigate to "Real Data Tests" folder
3. Run any of the three requests
4. The collection embeds the request bodies. Review the destination before uploading.

### 1. Process FIT File - Local Development

**Endpoint:** `POST http://localhost:7071/api/process_fit`

**Required Payload Fields:**

- `athlete_id` - Athlete identifier (e.g., "rob")
- `source_file_name` - Original file name (e.g., "2026-01-13-workout.fit")
- `file_content_b64` - Base64-encoded FIT file content

**Optional Fields:**

- `source_item_id` - Source item ID (if available)
- `source_file_path` - Source file path (e.g., `/Apps/HealthFit/...`)
- `source_drive_id` - Source drive ID (if available)
- `source_etag` - Source ETag for versioning (if available)
- `file_size_bytes` - Original file size

**Expected Success Response (200):**

```json
{
  "status": "success",
  "workout_id": "rob_2026-01-13T14:30:00_uuid",
  "athlete_id": "rob",
  "sport": "running",
  "duration_sec": 3600,
  "metrics": {
    "distance_m": 10000,
    "avg_power_watts": 250,
    "avg_hr_bpm": 145
  }
}
```

**Expected Duplicate Response (200):**

```json
{
  "status": "skipped",
  "reason": "File already processed",
  "workout_id": "existing_workout_id"
}
```

### 2. Test Invalid Payload

Tests validation by omitting required fields.

**Expected Error Response (400):**

```json
{
  "error": "Missing required fields: ['source_file_name', 'file_content_b64']"
}
```

### 3. Test Invalid Base64

Tests base64 decoding error handling.

**Expected Error Response (400):**

```json
{
  "error": "Invalid base64 encoding"
}
```

## How to Get Base64 Content for Testing

### Option 1: Use Pre-Generated Test Files (Recommended)

The `data/` folder contains 8 real FIT files with pre-generated JSON payloads:

**Available Test Files:**

- `2026-01-04` - Functional Strength Training (Apple Watch)
- `2026-01-06` - Indoor Cycling (HealthFit)
- `2026-01-07` - Outdoor Walking (Apple Watch)
- `2026-01-07` - Functional Strength Training (Apple Watch)
- `2026-01-08` - Indoor Cycling (HealthFit)
- `2026-01-10` - Functional Strength Training (Apple Watch)
- `2026-01-10` - Indoor Cycling (RunGap) ✓ Pre-converted
- `2026-01-12` - Indoor Cycling (RunGap) ✓ Pre-converted

Three are already converted to JSON payloads and included in the Postman collection. To convert additional files:

```bash
cd tests/data
python3 << 'EOF'
import base64, json
from pathlib import Path

fit_file = "2026-01-06-220813-Indoor Cycling-HealthFit.fit"
with open(fit_file, 'rb') as f:
    b64 = base64.b64encode(f.read()).decode('utf-8')

payload = {
    "athlete_id": "rob",
    "source_file_name": fit_file,
    "file_content_b64": b64
}

with open(f"test_payload_{fit_file.replace('.fit', '.json')}", 'w') as out:
    json.dump(payload, out, indent=2)
EOF
```

### Option 2: Convert Your Own Files

### Using Python

```python
import base64

with open('your_workout.fit', 'rb') as f:
    content = f.read()
    b64_content = base64.b64encode(content).decode('utf-8')
    print(b64_content)
```

### Using Command Line (macOS/Linux)

```bash
base64 -i your_workout.fit
```

### Using PowerShell (Windows)

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("your_workout.fit"))
```

## Tips

1. **Start with Real Data**: Use the "Real Data Tests" folder in the collection - these are actual workouts with complete metrics
2. **File Size Testing**:
   - Small file (11 KB): Strength Training test - fastest to process
   - Medium file (52 KB): Short cycling workout - tests basic metrics
   - Large file (121 KB): Long cycling workout - tests TSS, aerobic efficiency, full metrics
3. **Idempotency Test**: Send the same payload twice to verify duplicate detection
4. **Storage**: Ensure Azure Table Storage is configured (local emulator or Azure)
5. **Logs**: Check function logs for detailed processing information
6. **Different Sports**: Test files include cycling, strength training, and walking for comprehensive coverage

## Troubleshooting

### Connection Issues

- **Connection Refused**: Make sure the function app is running (`func start`)
- **Timeout**: Large FIT files may take longer to process (expect <1 second for 121 KB file)
- **Port conflicts**: Try different port if 7071 is in use

### Request Errors

- **500 Errors**: Check function logs for parsing or storage errors
- **400 Bad Request**: Verify JSON payload structure and required fields
- **401 Unauthorized**: Check the inherited Function key for protected REST requests or the delegated bearer token for MCP
- **404 Not Found**: Check endpoint URL and workout_id

### Data Issues

- **Storage Errors**: Verify Azure Storage connection string in local.settings.json
- **Duplicate detection**: Sending same payload twice should return "skipped" status
- **Missing metrics**: Some workouts naturally lack certain data (e.g., power on non-power devices)

## Additional Resources

- [API reference](../../api_docs/README.md) - REST contracts and MCP mapping
- [Test Data Files](../data/README.md) - FIT file details and conversion scripts
- [Main Testing Guide](../README.md) - Test strategy and suite overview
- [API Alignment Report](./API_ALIGNMENT.md) - Collection consistency verification
