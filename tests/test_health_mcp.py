"""Exercise the Function, real token validation and SDK transport with offline keys."""
import asyncio
import json
from pathlib import Path
import time
from unittest.mock import Mock

import azure.functions as func
from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.data.tables import TableEntity
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

import function_app
from TrainingAnalyticsPlatform.platform import health_auth as auth
from TrainingAnalyticsPlatform.platform import health_mcp as mcp

HOST = "test.azurewebsites.net"
URL = f"https://{HOST}/api/mcp"
TENANT, AUDIENCE, USER, CLIENT = [str(i) * 8 + "-1111-4111-8111-111111111111" for i in range(1, 5)]
SCOPE = f"api://health-assistant-mcp-test/mcp.access"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    for k, v in {
        "WEBSITE_HOSTNAME": HOST, "DEFAULT_ATHLETE_ID": "rob", "HEALTH_MCP_TENANT_ID": TENANT, "HEALTH_MCP_AUDIENCE": AUDIENCE,
        "HEALTH_MCP_SCOPE": SCOPE, "HEALTH_MCP_USERS": USER, "HEALTH_MCP_CLIENTS": CLIENT,
        "HEALTH_SECURITY_TABLE": "HealthLimits",
    }.items():
        monkeypatch.setenv(k, v)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [dict(jwk, kid="test")]})
    auth._keys.cache_clear()
    monkeypatch.setattr(auth, "_table", Mock(side_effect=AssertionError("Unexpected storage access")))


def token(key=KEY, **overrides):
    now = int(time.time())
    claims = dict(iss=ISSUER, aud=AUDIENCE, iat=now, nbf=now, exp=now+600, tid=TENANT,
                  ver="2.0", oid=USER, azp=CLIENT, scp="extra mcp.access")
    return jwt.encode({**claims, **overrides}, key, algorithm="RS256", headers={"kid": "test"})


def request(method="tools/list", params=None, bearer=None, verb="POST", headers=None, body=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if not method.startswith("notifications/"):
        message["id"] = 1
    h = {"Host": HOST, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if bearer:
        h["Authorization"] = "Bearer " + bearer
    req = func.HttpRequest(verb, URL, headers={**h, **(headers or {})},
                           body=body if body is not None else json.dumps(message).encode())
    return asyncio.run(function_app.health_mcp(req))


def test_discovery_and_challenge():
    assert json.loads(function_app.health_resource_metadata(None).get_body()) == {
        "resource": URL, "authorization_servers": [ISSUER], "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
    }
    res = request(headers={"x-functions-key": "unused", "x-health-gateway": "unused"})
    assert res.status_code == 401
    assert f'https://{HOST}/.well-known/oauth-protected-resource/api/mcp' in res.headers["WWW-Authenticate"]
    assert SCOPE in res.headers["WWW-Authenticate"]


@pytest.mark.parametrize("setting", [
    "HEALTH_MCP_USERS", "HEALTH_MCP_CLIENTS", "HEALTH_MCP_AUDIENCE", "HEALTH_MCP_TENANT_ID",
    "HEALTH_MCP_SCOPE", "HEALTH_SECURITY_TABLE", "WEBSITE_HOSTNAME",
])
def test_disabled_or_missing_configuration(monkeypatch, setting):
    monkeypatch.setenv(setting, "")
    assert request().status_code == 404
    assert function_app.health_metadata(None).status_code == 404


@pytest.mark.parametrize("claims,status", [
    ({"iss": "https://invalid.test/"}, 401), ({"aud": "health"}, 401), ({"tid": USER}, 401),
    ({"aud": [AUDIENCE, "health"]}, 401), ({"ver": "1.0"}, 401), ({"exp": 1}, 401),
    ({"nbf": 4102444800}, 401), ({"scp": "mcp.access.all"}, 403), ({"azp": USER}, 403),
    ({"oid": CLIENT}, 403), ({"oid": None}, 403), ({"scp": None}, 403), ({"idtyp": "app"}, 403),
])
def test_deny_ineligible_tokens(claims, status):
    assert request(bearer=token(**claims)).status_code == status
    auth._table.assert_not_called()


def test_invalid_signature_and_transport():
    assert request(bearer=token(rsa.generate_private_key(public_exponent=65537, key_size=2048))).status_code == 401
    assert request(bearer="invalid").status_code == 401
    assert request(headers={"Host": "elsewhere.test"}).status_code == 421
    assert request(headers={"Origin": "https://elsewhere.test"}).status_code == 403
    assert request(bearer=token(), verb="GET").status_code == 405
    assert request(bearer=token(), body=b"X"*65537).status_code == 413
    assert request(bearer=token()).status_code == 503


@pytest.fixture
def signed_in(monkeypatch):
    take = Mock(return_value=True)
    monkeypatch.setattr(auth, "_take", take)
    return token()


def test_protocol(signed_in):
    r = request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "offline", "version": "1"}}, signed_in)
    assert r.status_code == 200
    result = json.loads(r.get_body())["result"]
    assert result["serverInfo"]["name"] == "health-assistant"
    assert "tools" in result["capabilities"]
    assert request("notifications/initialized", bearer=signed_in).status_code == 202
    tools = json.loads(request(bearer=signed_in).get_body())["result"]["tools"]
    assert len(tools) == 18
    assert {t["name"] for t in tools} == mcp._HANDLERS.keys()
    assert {t["name"] for t in tools if not t["annotations"]["readOnlyHint"]} == {
        "createAgentPreference", "updateAgentPreference", "addAgentObservation", "updateAgentObservation"}
    assert all(not t["inputSchema"]["additionalProperties"] for t in tools)
    assert auth._take.call_count == 3


def call(bearer, name, **arguments):
    res = request("tools/call", {"name": name, "arguments": arguments}, bearer)
    assert res.status_code == 200
    return json.loads(res.get_body())["result"]


def test_athlete_is_bound(signed_in, monkeypatch):
    target = Mock(return_value=func.HttpResponse('{"ok":true}'))
    monkeypatch.setattr(function_app, "get_agent_context", target)
    assert call(signed_in, "getAgentContext", athlete_id="other")["isError"]
    assert call(signed_in, "getAgentContext", extra=True)["isError"]
    assert call(signed_in, "getAgentContext", athlete_id="")["isError"]
    target.assert_not_called()
    assert call(signed_in, "getAgentContext")["structuredContent"] == {"ok": True}
    req = target.call_args.args[0]
    assert req.params["athlete_id"] == "rob" and not req.headers.get("Authorization")


def test_body_and_route_binding(signed_in, monkeypatch):
    target = Mock(return_value=func.HttpResponse('{"ok":true}'))
    monkeypatch.setattr(function_app, "update_agent_observation", target)
    args = dict(observation_id="id-1", status="resolved")
    assert call(signed_in, "updateAgentObservation", **args, athlete_id="other")["isError"]
    target.assert_not_called()
    assert not call(signed_in, "updateAgentObservation", **args)["isError"]
    req = target.call_args.args[0]
    assert req.route_params == {"observation_id": "id-1"}
    assert req.get_json() == {"athlete_id": "rob", "status": "resolved"}


def test_one_athlete_per_deployment(monkeypatch):
    monkeypatch.setenv("HEALTH_MCP_USERS", USER + "," + CLIENT)
    assert request().status_code == 404


def test_bindings_and_catalog():
    import yaml
    app = function_app.app
    bindings = {}
    for f in app.get_functions():
        t = f.get_trigger()
        if hasattr(t, "route"):
            for method in t.methods:
                bindings[method.name, "/" + t.route] = (f.get_function_name(), str(t.auth_level))
    for name, (_, method, path, _) in mcp._catalog().items():
        assert bindings[method, path] == (mcp._HANDLERS[name], "FUNCTION")
    assert bindings["POST", "/api/mcp"] == ("health_mcp", "ANONYMOUS")
    assert bindings["GET", "/api/health"][1] == "ANONYMOUS"
    assert json.loads(Path("host.json").read_text())["extensions"]["http"]["routePrefix"] == ""
    specs = [yaml.safe_load(p.read_text()) for p in Path("api_docs").glob("openapi*.yaml")]
    rest = {(method.upper(), path) for spec in specs for path, ops in spec["paths"].items() for method in ops}
    assert set(bindings) - rest == {
        ("GET", "/.well-known/oauth-protected-resource"),
        ("GET", "/.well-known/oauth-protected-resource/api/mcp"),
        *((verb, "/api/mcp") for verb in ["GET", "POST", "DELETE"])}
    assert not rest - set(bindings)


def test_shared_throttle(monkeypatch):
    table = Mock()
    monkeypatch.setattr(auth, "_table", lambda: table)
    monkeypatch.setattr(auth, "time", Mock(time=lambda: 125))
    row = TableEntity(PartitionKey="health", RowKey=USER, Minute=2, Calls=59)
    row._metadata["etag"] = "version"
    table.get_entity.side_effect = [ResourceNotFoundError(), row]
    table.create_entity.side_effect = ResourceExistsError()
    assert auth._take(USER)
    table.update_entity.assert_called_once_with(row, etag="version", match_condition=MatchConditions.IfNotModified)
    table.get_entity.side_effect = None
    table.get_entity.return_value = row
    res = request(bearer=token())
    assert res.status_code == 429 and res.headers["Retry-After"] == "55"
    stale = TableEntity(PartitionKey="health", RowKey=USER, Minute=1, Calls=60)
    stale._metadata["etag"] = "old"
    table.get_entity.side_effect = [stale, row]
    table.update_entity.side_effect = ResourceModifiedError()
    assert not auth._take(USER)


def test_sdk_client_round_trip(monkeypatch, signed_in):
    """Run the official MCP client over an in-process Function HTTP adapter."""
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    monkeypatch.setattr(function_app, "get_agent_context", lambda req: func.HttpResponse('{"ok":true}'))

    async def http(request):
        assert str(request.url) == URL
        req = func.HttpRequest(request.method, URL, headers=dict(request.headers), body=await request.aread())
        response = await function_app.health_mcp(req)
        return httpx.Response(response.status_code, headers=dict(response.headers), content=response.get_body())

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(http),
                                     headers={"Authorization": "Bearer " + signed_in}) as client:
            async with streamable_http_client(URL, http_client=client) as (rx, tx, _):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    assert len((await session.list_tools()).tools) == 18
                    found = await session.call_tool("getAgentContext", {})
                    assert not found.isError and found.structuredContent == {"ok": True}
    asyncio.run(asyncio.wait_for(run(), timeout=20))
