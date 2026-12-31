"""Tests for Railway backup service."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_PG_MOUNT = "/var/lib/postgresql/data"

_ENV = {"RAILWAY_API_TOKEN": "tok", "RAILWAY_ENVIRONMENT_ID": "env-1"}


def _instances(*pairs):
    """Build an environment.volumeInstances payload from (id, mountPath) pairs."""
    return {
        "environment": {
            "volumeInstances": {
                "edges": [
                    {"node": {"id": i, "mountPath": m, "state": "READY"}}
                    for i, m in pairs
                ]
            }
        }
    }


def _mock_session(
    list_responses: list,
    create_response: dict,
    delete_response: dict | None = None,
    instances: dict | None = None,
):
    """Build a mock aiohttp.ClientSession that returns preset responses.

    list_responses: list of dicts to return from successive volumeInstanceBackupList calls.
    create_response: dict to return from volumeInstanceBackupCreate.
    delete_response: dict to return from volumeInstanceBackupDelete (optional).
    instances: environment volumeInstances payload (defaults to one Postgres volume).
    """
    list_call_count = 0
    if instances is None:
        instances = _instances(("vi-live", _PG_MOUNT))
    session_calls: list[dict] = []

    def _post(url, **kwargs):
        nonlocal list_call_count
        body = kwargs.get("json", {})
        query = body.get("query", "")
        session_calls.append(body)

        resp = AsyncMock()
        resp.status = 200
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=None)

        if "volumeInstances" in query:
            resp.json = AsyncMock(return_value={"data": instances})
        elif "volumeInstanceBackupList" in query:
            idx = min(list_call_count, len(list_responses) - 1)
            resp.json = AsyncMock(
                return_value={"data": {"volumeInstanceBackupList": list_responses[idx]}}
            )
            list_call_count += 1
        elif "volumeInstanceBackupCreate" in query:
            resp.json = AsyncMock(
                return_value={"data": {"volumeInstanceBackupCreate": create_response}}
            )
        elif "volumeInstanceBackupDelete" in query:
            resp.json = AsyncMock(
                return_value={
                    "data": {
                        "volumeInstanceBackupDelete": delete_response
                        or {"workflowId": "wf-del"}
                    }
                }
            )
        else:
            resp.json = AsyncMock(return_value={"data": {}})

        return resp

    session = AsyncMock()
    session.post = _post
    session.calls = session_calls
    return session


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_create_backup_success_no_existing():
    """Creates backup when there are no existing backups; polls until new one appears."""
    from bot.services.railway_backup import create_backup

    existing = [
        {
            "id": "b1",
            "createdAt": "2026-01-01T00:00:00Z",
            "expiresAt": None,
            "externalId": "ext1",
            "name": "old",
        }
    ]
    # First list call: 1 backup. Second list call (after create): 2 backups (new one added).
    new_backup = {
        "id": "b2",
        "createdAt": "2026-06-11T19:05:00Z",
        "expiresAt": None,
        "externalId": "ext2",
        "name": "auto-resolve",
    }
    session = _mock_session(
        list_responses=[existing, existing + [new_backup]],
        create_response={"workflowId": "wf-123"},
    )

    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    assert result["id"] == "b2"


async def test_create_backup_deletes_oldest_when_10_exist():
    """Deletes the oldest backup when 10 already exist before creating new one."""
    from bot.services.railway_backup import create_backup

    existing_10 = [
        {
            "id": f"b{i}",
            "createdAt": f"2026-0{(i % 9) + 1}-01T00:00:00Z",
            "expiresAt": None,
            "externalId": f"ext{i}",
            "name": "Manual",
        }
        for i in range(10)
    ]
    new_backup = {
        "id": "b10",
        "createdAt": "2026-06-11T19:05:00Z",
        "expiresAt": None,
        "externalId": "ext10",
        "name": "auto-resolve",
    }
    session = _mock_session(
        list_responses=[existing_10, existing_10[1:] + [new_backup]],
        create_response={"workflowId": "wf-456"},
        delete_response={"workflowId": "wf-del"},
    )

    deleted_ids = []
    original_post = session.post

    def tracking_post(url, **kwargs):
        body = kwargs.get("json", {})
        if "volumeInstanceBackupDelete" in body.get("query", ""):
            variables = body.get("variables", {})
            deleted_ids.append(variables.get("volumeInstanceBackupId"))
        return original_post(url, **kwargs)

    session.post = tracking_post

    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    assert "b0" in deleted_ids  # oldest deleted
    assert result["id"] == "b10"


async def test_create_backup_raises_on_missing_env():
    """Raises RuntimeError immediately if env vars are missing."""
    from bot.services.railway_backup import create_backup

    session = AsyncMock()

    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(RuntimeError, match="RAILWAY_API_TOKEN"):
            await create_backup(session)


async def test_create_backup_raises_on_graphql_error():
    """Raises RuntimeError if the API returns a GraphQL error."""
    from bot.services.railway_backup import create_backup

    def _post(url, **kwargs):
        resp = AsyncMock()
        resp.status = 200
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=None)
        resp.json = AsyncMock(return_value={"errors": [{"message": "Unauthorized"}]})
        return resp

    session = AsyncMock()
    session.post = _post

    with patch.dict(os.environ, _ENV, clear=True):
        with pytest.raises(RuntimeError, match="Unauthorized"):
            await create_backup(session)


async def test_create_backup_raises_on_timeout():
    """Raises RuntimeError if backup doesn't appear within timeout."""
    from bot.services.railway_backup import create_backup

    # Always returns same 1 backup (count never increases)
    existing = [
        {
            "id": "b1",
            "createdAt": "2026-01-01T00:00:00Z",
            "expiresAt": None,
            "externalId": "ext1",
            "name": "",
        }
    ]
    session = _mock_session(
        list_responses=[existing, existing, existing, existing, existing],
        create_response={"workflowId": "wf-789"},
    )

    with patch.dict(os.environ, _ENV, clear=True):
        with pytest.raises(RuntimeError, match="timed out"):
            await create_backup(session, poll_interval=0, timeout=0.01)


async def test_create_backup_raises_on_missing_environment_id():
    """RAILWAY_ENVIRONMENT_ID is required to resolve the volume."""
    from bot.services.railway_backup import create_backup

    with patch.dict(os.environ, {"RAILWAY_API_TOKEN": "tok"}, clear=True):
        with pytest.raises(RuntimeError, match="RAILWAY_ENVIRONMENT_ID"):
            await create_backup(AsyncMock())


async def test_create_backup_uses_instance_resolved_by_mount_path():
    """All backup calls target the instance mounted at the Postgres path."""
    from bot.services.railway_backup import create_backup

    new_backup = {"id": "b2", "createdAt": "2026-06-11T19:05:00Z"}
    session = _mock_session(
        list_responses=[[], [new_backup]],
        create_response={"workflowId": "wf"},
        instances=_instances(("vi-other", "/data"), ("vi-pg", _PG_MOUNT)),
    )

    with patch.dict(os.environ, _ENV, clear=True):
        await create_backup(session, poll_interval=0, settle_seconds=0)

    env_call = session.calls[0]
    assert env_call["variables"] == {"environmentId": "env-1"}
    backup_calls = [c for c in session.calls if "volumeInstanceBackup" in c["query"]]
    assert backup_calls
    assert all(c["variables"]["volumeInstanceId"] == "vi-pg" for c in backup_calls)


async def test_create_backup_honours_mount_path_override():
    """RAILWAY_BACKUP_MOUNT_PATH selects a different volume."""
    from bot.services.railway_backup import create_backup

    new_backup = {"id": "b2", "createdAt": "2026-06-11T19:05:00Z"}
    session = _mock_session(
        list_responses=[[], [new_backup]],
        create_response={"workflowId": "wf"},
        instances=_instances(("vi-other", "/data"), ("vi-pg", _PG_MOUNT)),
    )

    with patch.dict(
        os.environ, {**_ENV, "RAILWAY_BACKUP_MOUNT_PATH": "/data"}, clear=True
    ):
        await create_backup(session, poll_interval=0, settle_seconds=0)

    backup_calls = [c for c in session.calls if "volumeInstanceBackup" in c["query"]]
    assert all(c["variables"]["volumeInstanceId"] == "vi-other" for c in backup_calls)


async def test_create_backup_raises_when_no_volume_at_mount_path():
    """No matching volume -> clear error, no backup calls made."""
    from bot.services.railway_backup import create_backup

    session = _mock_session(
        list_responses=[[]],
        create_response={"workflowId": "wf"},
        instances=_instances(("vi-other", "/data")),
    )

    with patch.dict(os.environ, _ENV, clear=True):
        with pytest.raises(RuntimeError, match="No Railway volume mounted"):
            await create_backup(session, poll_interval=0, settle_seconds=0)

    assert not [c for c in session.calls if "volumeInstanceBackup" in c["query"]]


async def test_create_backup_raises_when_multiple_volumes_at_mount_path():
    """Ambiguous match -> refuse rather than guess."""
    from bot.services.railway_backup import create_backup

    session = _mock_session(
        list_responses=[[]],
        create_response={"workflowId": "wf"},
        instances=_instances(("vi-a", _PG_MOUNT), ("vi-b", _PG_MOUNT)),
    )

    with patch.dict(os.environ, _ENV, clear=True):
        with pytest.raises(RuntimeError, match="Multiple Railway volumes"):
            await create_backup(session, poll_interval=0, settle_seconds=0)


async def test_create_backup_waits_settle_seconds_after_backup_appears():
    """After the new backup is listed, sleeps settle_seconds before returning."""
    from bot.services import railway_backup

    session = _mock_session(
        list_responses=[[], [{"id": "b-new", "createdAt": "2026-01-01T00:00:00Z"}]],
        create_response={"workflowId": "wf-1"},
    )
    with (
        patch.dict(os.environ, _ENV, clear=True),
        patch.object(railway_backup.asyncio, "sleep", AsyncMock()) as mock_sleep,
    ):
        result = await railway_backup.create_backup(
            session, poll_interval=0, settle_seconds=30
        )

    assert result["id"] == "b-new"
    mock_sleep.assert_awaited_once_with(30)


def test_default_settle_is_30_seconds():
    from bot.services.railway_backup import BACKUP_SETTLE_SECONDS

    assert BACKUP_SETTLE_SECONDS == 30.0


# ---------------------------------------------------------------------------
# Delete-then-create race (Railway drops a create sent mid-delete)
# ---------------------------------------------------------------------------


def _stateful_session(
    backups: list[dict], *, deletes_visible_for: int = 0, drop_creates: int = 0
):
    """Mock session backed by a mutable backup list.

    deletes_visible_for: number of list calls a deleted backup stays listed.
    drop_creates: number of create calls silently ignored (Railway race).
    """
    state = {"backups": list(backups), "pending_deletes": {}, "creates": 0}
    calls: list[str] = []

    def _post(url, **kwargs):
        body = kwargs.get("json", {})
        query = body.get("query", "")
        variables = body.get("variables", {})
        resp = AsyncMock()
        resp.status = 200
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=None)

        if "volumeInstances" in query:
            calls.append("env")
            data = _instances(("vi-live", _PG_MOUNT))
        elif "volumeInstanceBackupList" in query:
            calls.append("list")
            for bid in list(state["pending_deletes"]):
                state["pending_deletes"][bid] -= 1
                if state["pending_deletes"][bid] < 0:
                    del state["pending_deletes"][bid]
                    state["backups"] = [b for b in state["backups"] if b["id"] != bid]
            data = {"volumeInstanceBackupList": list(state["backups"])}
        elif "volumeInstanceBackupCreate" in query:
            calls.append("create")
            state["creates"] += 1
            if state["creates"] > drop_creates:
                state["backups"].append(
                    {
                        "id": f"new{state['creates']}",
                        "createdAt": "2027-01-01T00:00:00Z",
                        "name": "Manual",
                    }
                )
            data = {"volumeInstanceBackupCreate": {"workflowId": "wf"}}
        elif "volumeInstanceBackupDelete" in query:
            bid = variables["volumeInstanceBackupId"]
            calls.append(f"delete:{bid}")
            if state["pending_deletes"]:
                resp.json = AsyncMock(
                    return_value={
                        "errors": [{"message": "Backup deletion already in progress"}]
                    }
                )
                return resp
            state["pending_deletes"][bid] = deletes_visible_for
            data = {"volumeInstanceBackupDelete": {"workflowId": "wf-del"}}
        else:
            data = {}
        resp.json = AsyncMock(return_value={"data": data})
        return resp

    session = AsyncMock()
    session.post = _post
    session.calls = calls
    session.state = state
    return session


def _backups(n: int) -> list[dict]:
    return [
        {"id": f"b{i}", "createdAt": f"2026-01-{i + 1:02d}T00:00:00Z", "name": "Manual"}
        for i in range(n)
    ]


async def test_create_waits_for_delete_to_finish_before_creating():
    """No create is sent until the deleted backup has left the list."""
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(10), deletes_visible_for=2)
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    assert result["id"] == "new1"
    first_create = session.calls.index("create")
    lists_before = [c for c in session.calls[:first_create] if c == "list"]
    # initial list + 2 still-showing polls + 1 poll where it's gone
    assert len(lists_before) == 4
    assert session.calls.count("create") == 1


async def test_create_is_resent_when_first_create_is_dropped():
    """A create Railway silently ignores is retried after retry_after."""
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(3), drop_creates=1)
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, retry_after=0.02, timeout=5
        )

    assert result["id"] == "new2"
    assert session.calls.count("create") == 2


async def test_timeout_reports_attempt_count():
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(1), drop_creates=99)
    with patch.dict(os.environ, _ENV, clear=True):
        with pytest.raises(RuntimeError, match=r"timed out.*create attempt"):
            await create_backup(
                session,
                poll_interval=0,
                settle_seconds=0,
                retry_after=0.01,
                timeout=0.05,
            )
    assert session.calls.count("create") >= 2


async def test_trims_down_to_room_for_one_when_over_limit():
    """11 backups (e.g. after a retried create) -> the two oldest are deleted."""
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(11))
    with patch.dict(os.environ, _ENV, clear=True):
        await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    deletes = [c for c in session.calls if c.startswith("delete:")]
    assert deletes == ["delete:b0", "delete:b1"]
    assert len(session.state["backups"]) == 10


async def test_creates_anyway_if_delete_never_leaves_list():
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(10), deletes_visible_for=10_000)
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session,
            poll_interval=0,
            settle_seconds=0,
            delete_timeout=0.01,
            delete_settle_seconds=0,
        )

    assert result["id"] == "new1"


async def test_no_delete_wait_when_nothing_deleted():
    """Under the limit: no delete, no delete-settle sleep."""
    from bot.services import railway_backup

    session = _stateful_session(_backups(5))
    with (
        patch.dict(os.environ, _ENV, clear=True),
        patch.object(railway_backup.asyncio, "sleep", AsyncMock()) as mock_sleep,
    ):
        await railway_backup.create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=10
        )

    assert not [c for c in session.calls if c.startswith("delete:")]
    mock_sleep.assert_not_awaited()


async def test_multiple_deletes_wait_for_each_other():
    """Regression (2026-12-14): two deletes sent back-to-back made Railway
    reject the second with "Backup deletion already in progress"."""
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(11), deletes_visible_for=2)
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    assert result["id"] == "new1"
    deletes = [c for c in session.calls if c.startswith("delete:")]
    assert deletes == ["delete:b0", "delete:b1"]
    # at least one list poll between the two deletes
    i0, i1 = session.calls.index("delete:b0"), session.calls.index("delete:b1")
    assert "list" in session.calls[i0:i1]


async def test_railway_made_backups_are_ignored():
    """Backups Railway makes itself don't count toward the limit and are
    never deleted, even when they are the oldest."""
    from bot.services.railway_backup import create_backup

    railway_made = {
        "id": "patch",
        "createdAt": "2025-12-31T00:00:00Z",
        "name": "Pre-Security-Patch Backup",
    }
    session = _stateful_session([railway_made] + _backups(10))
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session, poll_interval=0, settle_seconds=0, delete_settle_seconds=0
        )

    assert result["id"] == "new1"
    deletes = [c for c in session.calls if c.startswith("delete:")]
    assert deletes == ["delete:b0"]
    assert "patch" in {b["id"] for b in session.state["backups"]}


async def test_stops_deleting_if_a_delete_never_finishes():
    """If one delete hangs, don't send another (Railway would reject it)."""
    from bot.services.railway_backup import create_backup

    session = _stateful_session(_backups(12), deletes_visible_for=10_000)
    with patch.dict(os.environ, _ENV, clear=True):
        result = await create_backup(
            session,
            poll_interval=0,
            settle_seconds=0,
            delete_timeout=0.01,
            delete_settle_seconds=0,
        )

    assert result["id"] == "new1"
    deletes = [c for c in session.calls if c.startswith("delete:")]
    assert deletes == ["delete:b0"]
