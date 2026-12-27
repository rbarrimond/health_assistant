"""Stateless MCP transport over the existing in-process Health HTTP adapters."""
import asyncio
from functools import lru_cache
import json
import logging
import re

import azure.functions as func
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
import yaml

from .http_constants import OPENAPI_SPEC_PATH

_LOG = logging.getLogger(__name__)
# Operation IDs are pinned. Neither a URL nor a function name comes from the caller.
_HANDLERS = {
    "getAgentContext": "get_agent_context",
    "getAgentPreferences": "get_agent_preferences",
    "createAgentPreference": "update_agent_preferences",
    "updateAgentPreference": "update_agent_preference",
    "listAgentObservations": "list_agent_observations",
    "addAgentObservation": "add_agent_observation",
    "updateAgentObservation": "update_agent_observation",
    "getPlanningContext": "planning_context",
    "listWorkouts": "list_workouts",
    "getWorkout": "get_workout_detail",
    "getWorkoutLap": "get_workout_lap_detail",
    "listWeeklyRollups": "weekly_rollups",
    "getZoneDistribution": "zone_distribution",
    "getEfficiencyTrends": "efficiency_trends",
    "getCurrentPhysiometrics": "get_current_physiometrics",
    "getPhysiometricsHistory": "get_physiometrics_history",
    "getCurrentTrainingState": "get_current_training_state",
    "getTrainingStateHistory": "get_training_state_history",
}


@lru_cache(maxsize=1)
def _catalog():
    with open(OPENAPI_SPEC_PATH, encoding="utf-8") as stream:
        spec = yaml.safe_load(stream)
    catalog = {}
    for path, operations in spec["paths"].items():
        for method, op in operations.items():
            name = op["operationId"]
            if name not in _HANDLERS:
                continue
            parameters = op.get("parameters", [])
            fields = {p["name"]: dict(p["schema"], description=p.get("description", "")) for p in parameters}
            required = [p["name"] for p in parameters if p.get("required")]
            write = method != "get"
            if write:
                body = op["requestBody"]["content"]["application/json"]["schema"]
                if "$ref" in body:
                    body = spec["components"]["schemas"][body["$ref"].split("/")[-1]]
                fields.update(body["properties"])
                required.extend(body.get("required", []))
            if "athlete_id" not in fields or name in catalog:
                raise ValueError("Invalid athlete tool definition")
            summary = op["summary"] + ". " + op.get("description", "").strip()
            if write:
                summary += " Confirm this persistent memory change with the user before calling."
            tool = types.Tool(
                name=name, description=summary.strip(),
                inputSchema={"type": "object", "properties": fields,
                             "required": required, "additionalProperties": False},
                annotations=types.ToolAnnotations(
                    readOnlyHint=not write, destructiveHint=write,
                    idempotentHint=not write and name != "getPlanningContext",
                    openWorldHint=name == "getPlanningContext"),
            )
            catalog[name] = (tool, method.upper(), path, [p["name"] for p in parameters if p["in"] == "path"])
    if catalog.keys() != _HANDLERS.keys():
        raise ValueError("Incomplete Health MCP catalog")
    return catalog


def _error(message):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=message)])


def _dispatch(name, arguments, athlete):
    import function_app
    if name not in _HANDLERS or arguments.get("athlete_id", athlete) != athlete:
        return _error("Tool or athlete unavailable.")
    _, method, path, route_keys = _catalog()[name]
    values = dict(arguments, athlete_id=athlete)
    route = {key: str(values.pop(key)) for key in route_keys}
    if any(not re.fullmatch(r"[A-Za-z0-9_.:|-]{1,256}", v) for v in route.values()):
        return _error("Invalid record identifier.")
    params = {}
    if method == "GET":
        params = {k: ",".join(v) if isinstance(v, list) else str(v) for k, v in values.items()}
    request = func.HttpRequest(method, "https://localhost" + path.format(**route),
                               route_params=route, params=params,
                               headers={"Content-Type": "application/json"},
                               body=b"" if method == "GET" else json.dumps(values).encode())
    response = getattr(function_app, _HANDLERS[name])(request)
    if response.status_code >= 400:
        return _error(f"Health Assistant request failed (HTTP {response.status_code}).")
    return json.loads(response.get_body())


def _server(athlete):
    server = Server("health-assistant", instructions=(
        "Use getAgentContext first for live questions. Use getPlanningContext for planning, "
        "readiness or fresh data. Only force a refresh on request. Confirm every preference "
        "or observation change with the user. Do not invent missing metrics."))

    @server.list_tools()
    async def list_tools():
        return [item[0] for item in _catalog().values()]

    @server.call_tool()
    async def call_tool(name, arguments):
        try:
            result = await asyncio.to_thread(_dispatch, name, arguments, athlete)
            if isinstance(result, list):
                return [types.TextContent(type="text", text=json.dumps(result))]
            return result
        except Exception:
            _LOG.error("Health MCP operation failed")
            return _error("Health Assistant unavailable.")

    return server


async def handle(req: func.HttpRequest, host: str, athlete: str) -> func.HttpResponse:
    # Functions has no persistent ASGI lifespan. Each invocation owns its task group.
    manager = StreamableHTTPSessionManager(
        app=_server(athlete), stateless=True, json_response=True, max_request_body_size=65536,
        security_settings=TransportSecuritySettings(
            allowed_hosts=[host, host + ":443"], allowed_origins=["https://" + host]),
    )
    # Forward only protocol headers. Normalize casing for ASGI and discard the bearer token.
    headers = {k.lower(): v for k, v in req.headers.items() if k.lower() in {
        "host", "origin", "accept", "content-type", "mcp-protocol-version", "mcp-session-id",
    }}
    request = func.HttpRequest("POST", f"https://{host}/api/mcp",
                               headers=headers, body=req.get_body())
    async with manager.run():
        return await func.AsgiMiddleware(manager.handle_request).handle_async(request)
