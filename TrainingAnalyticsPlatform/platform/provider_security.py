"""Single-athlete provider consent and bounded, untrusted Withings notifications."""
import hashlib
import hmac
import os
import re
import time

from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError
from azure.storage.queue import QueueClient, TextBase64EncodePolicy

from .health_auth import _table, _take


def athlete():
    return os.environ.get("DEFAULT_ATHLETE_ID", "rob")


def remember(provider, state):
    # One pending consent per provider. A new attempt revokes the previous URL.
    _table().upsert_entity({
        "PartitionKey": "consent", "RowKey": provider, "Athlete": athlete(),
        "Digest": hashlib.sha256(state.encode()).hexdigest(),
        "Expires": int(time.time()) + 600,
    })


def consume(provider, state):
    if not state or len(state) > 256:
        return False
    table = _table()
    try:
        row = table.get_entity("consent", provider)
        if (row["Expires"] <= time.time() or row["Athlete"] != athlete()
                or not hmac.compare_digest(row["Digest"], hashlib.sha256(state.encode()).hexdigest())):
            return False
        row["Expires"] = 0
        row["Digest"] = ""
        table.update_entity(row, etag=row.metadata["etag"],
                            match_condition=MatchConditions.IfNotModified)
        return True
    except (ResourceNotFoundError, ResourceModifiedError):
        return False


def linked(storage, user):
    if not re.fullmatch(r"[0-9]{1,20}", user):
        return False
    record = storage.oauth_tokens.get_withings_tokens(athlete()) or {}
    return str(record.get("withings_userid") or record.get("userid")) == user


def notify(storage, user, start, end):
    if (not all(re.fullmatch(r"[0-9]{1,12}", field) for field in (start, end))
            or int(start) > int(end) or not re.fullmatch(r"[0-9]{1,20}", user)):
        return "Invalid notification", 400
    # A notification can only wake the existing authenticated sync. Never use its
    # dates as a checkpoint, its user as an athlete, or its payload as measurements.
    if linked(storage, user):
        if not _take("withings", limit=6):
            return "Retry later", 503
        with QueueClient.from_connection_string(
                os.environ["AzureWebJobsStorage"], os.environ["WITHINGS_QUEUE"],
                message_encode_policy=TextBase64EncodePolicy()) as queue:
            queue.send_message(user)
    return "OK", 200
