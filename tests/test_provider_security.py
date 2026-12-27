"""Security properties of public provider callbacks and asynchronous notifications."""
from unittest.mock import Mock
import azure.functions as func
from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError
from azure.data.tables import TableEntity
import pytest

import function_app
from TrainingAnalyticsPlatform.platform import provider_security as security


@pytest.fixture
def table(monkeypatch):
    mock = Mock()
    monkeypatch.setattr(security, "_table", lambda: mock)
    monkeypatch.setenv("DEFAULT_ATHLETE_ID", "rob")
    security.remember("onedrive", "opaque")
    row = TableEntity(**mock.upsert_entity.call_args.args[0])
    row._metadata["etag"] = "original"
    mock.get_entity.return_value = row
    return mock


def test_single_use(table):
    row = table.get_entity.return_value
    assert "opaque" not in row.values()
    assert not security.consume("onedrive", "rob|1715000000")
    assert not security.consume("onedrive", "wrong")
    table.update_entity.assert_not_called()
    assert security.consume("onedrive", "opaque")
    table.update_entity.assert_called_once_with(
        row, etag="original", match_condition=MatchConditions.IfNotModified)
    assert not security.consume("onedrive", "opaque")


def test_concurrent_replay_and_expiry(table):
    table.update_entity.side_effect = ResourceModifiedError()
    assert not security.consume("onedrive", "opaque")
    table.update_entity.reset_mock()
    table.get_entity.return_value["Expires"] = 1
    assert not security.consume("onedrive", "opaque")
    table.update_entity.assert_not_called()


def test_public_callback_cannot_choose_athlete(table):
    req = func.HttpRequest("GET", "https://host/api/onedrive/callback", body=b"",
                           params={"code": "code", "state": "opaque", "athlete_id": "other"})
    assert function_app.onedrive_callback(req).status_code == 400
    table.update_entity.assert_not_called()


def test_subscription_probe():
    req = func.HttpRequest("HEAD", "https://host/api/withings/webhook", body=b"")
    assert function_app.withings_webhook(req).status_code == 200


def test_untrusted_fields_do_not_control_sync(monkeypatch):
    storage = Mock()
    storage.oauth_tokens.get_withings_tokens.return_value = {"withings_userid": "123"}
    monkeypatch.setenv("AzureWebJobsStorage", "fixture")
    monkeypatch.setenv("WITHINGS_QUEUE", "withings-webhooks")
    queue = Mock()
    client = Mock()
    client.from_connection_string.return_value = Mock(__enter__=Mock(return_value=queue), __exit__=Mock(return_value=False))
    monkeypatch.setattr(security, "QueueClient", client)
    monkeypatch.setattr(security, "_take", Mock(return_value=True))
    assert security.notify(storage, "123", "5", "3")[1] == 400
    assert security.notify(storage, "111", "1", "2")[1] == 200
    queue.send_message.assert_not_called()
    assert security.notify(storage, "123", "1", "2")[1] == 200
    queue.send_message.assert_called_once_with("123")
    security._take.return_value = False
    assert security.notify(storage, "123", "1", "2")[1] == 503
    queue.send_message.assert_called_once()


def test_worker_rechecks_link_and_retries(monkeypatch):
    deps = Mock()
    monkeypatch.setattr(function_app, "dependencies", deps)
    service = Mock()
    monkeypatch.setattr(function_app, "WithingsHandler", Mock(return_value=service))
    msg = Mock()
    msg.get_body.return_value = b"123"
    deps.storage.oauth_tokens.get_withings_tokens.return_value = None
    function_app.sync_withings_notification(msg)
    service.sync_metrics.assert_not_called()
    deps.storage.oauth_tokens.get_withings_tokens.return_value = {"withings_userid": "123"}
    service.sync_metrics.return_value = ({}, 500)
    with pytest.raises(RuntimeError):
        function_app.sync_withings_notification(msg)
    service.sync_metrics.assert_called_once_with("rob", 30)
