"""Railway volume backup API client, for games hosted there. Optional: see configured().

Required env vars:
    RAILWAY_API_TOKEN          - Bearer token for Railway GraphQL API v2
    RAILWAY_ENVIRONMENT_ID     - Injected automatically by Railway on every service

Optional env vars:
    RAILWAY_BACKUP_MOUNT_PATH  - Mount path of the volume to back up
                                 (default: /var/lib/postgresql/data)

The volume instance ID is looked up on every backup rather than configured,
because restoring a Railway backup replaces the volume and changes its IDs.

Railway GraphQL API: https://backboard.railway.com/graphql/v2
"""

from __future__ import annotations

import asyncio
import logging
import os
import time

import aiohttp

logger = logging.getLogger(__name__)

_API_URL = "https://backboard.railway.com/graphql/v2"

# Where the Railway Postgres template mounts its data volume.
DEFAULT_MOUNT_PATH = "/var/lib/postgresql/data"

# Our own retention cap (not a Railway limit): oldest backup is deleted
# before creating a new one once this many exist.
MAX_BACKUPS = 10

# Name Railway gives backups made through volumeInstanceBackupCreate. Only
# these count toward MAX_BACKUPS or are ever deleted.
OWN_BACKUP_NAME = "Manual"


def configured() -> bool:
    """Whether this game wants Railway backups. Every other host does without."""
    return bool(os.environ.get("RAILWAY_API_TOKEN"))


# Extra wait after a new backup first appears in the list, before returning.
BACKUP_SETTLE_SECONDS = 30.0

# Railway silently drops a create sent while a delete workflow is still
# running on the volume. After deleting, wait up to DELETE_WAIT_SECONDS for the
# deleted backup to leave the list, then DELETE_SETTLE_SECONDS more.
DELETE_WAIT_SECONDS = 60.0
DELETE_SETTLE_SECONDS = 10.0

# Re-send the create if no new backup is listed within this long. A healthy
# create shows up in ~10s.
CREATE_RETRY_SECONDS = 45.0

_QUERY_LIST = """
query ListBackups($volumeInstanceId: String!) {
  volumeInstanceBackupList(volumeInstanceId: $volumeInstanceId) {
    id
    name
    createdAt
    expiresAt
    usedMB
    referencedMB
  }
}
"""

_MUTATION_CREATE = """
mutation CreateBackup($volumeInstanceId: String!) {
  volumeInstanceBackupCreate(volumeInstanceId: $volumeInstanceId) {
    workflowId
  }
}
"""

_MUTATION_DELETE = """
mutation DeleteBackup($volumeInstanceId: String!, $volumeInstanceBackupId: String!) {
  volumeInstanceBackupDelete(
    volumeInstanceId: $volumeInstanceId
    volumeInstanceBackupId: $volumeInstanceBackupId
  ) {
    workflowId
  }
}
"""

_QUERY_ENV_VOLUME_INSTANCES = """
query GetEnvironmentVolumeInstances($environmentId: String!) {
  environment(id: $environmentId) {
    volumeInstances {
      edges {
        node {
          id
          mountPath
          state
          volumeId
        }
      }
    }
  }
}
"""


async def _gql(
    session: aiohttp.ClientSession,
    token: str,
    query: str,
    variables: dict,
) -> dict:
    """Execute a GraphQL request. Raises RuntimeError on HTTP or GraphQL error."""
    async with session.post(
        _API_URL,
        json={"query": query, "variables": variables},
        headers={"Authorization": f"Bearer {token}"},
    ) as resp:
        if resp.status >= 400:
            text = await resp.text()
            raise RuntimeError(f"Railway API HTTP {resp.status}: {text[:200]}")
        body = await resp.json()

    if "errors" in body:
        msgs = "; ".join(e.get("message", str(e)) for e in body["errors"])
        raise RuntimeError(f"Railway API error: {msgs}")
    return body.get("data", {})


async def _resolve_volume_instance_id(
    session: aiohttp.ClientSession,
    token: str,
    environment_id: str,
    mount_path: str,
) -> str:
    """Find the volume instance mounted at mount_path in the given environment.

    Resolved fresh on every call: restoring a Railway backup creates a new
    volume (new volume ID *and* volume instance ID), but the mount path stays
    the same. Raises RuntimeError if zero or multiple instances match.
    """
    data = await _gql(
        session, token, _QUERY_ENV_VOLUME_INSTANCES, {"environmentId": environment_id}
    )
    edges = ((data.get("environment") or {}).get("volumeInstances") or {}).get(
        "edges"
    ) or []
    instances = [e.get("node") or {} for e in edges]
    matches = [i for i in instances if i.get("mountPath") == mount_path]

    if not matches:
        found = (
            ", ".join(sorted({str(i.get("mountPath")) for i in instances})) or "none"
        )
        raise RuntimeError(
            f"No Railway volume mounted at {mount_path!r} in environment "
            f"{environment_id!r} (mount paths found: {found})"
        )
    if len(matches) > 1:
        ids = ", ".join(i.get("id", "?") for i in matches)
        raise RuntimeError(
            f"Multiple Railway volumes mounted at {mount_path!r} ({ids}); "
            f"set RAILWAY_BACKUP_MOUNT_PATH to disambiguate"
        )
    return matches[0]["id"]


async def _list_backups(
    session: aiohttp.ClientSession, token: str, volume_instance_id: str
) -> list[dict]:
    data = await _gql(
        session, token, _QUERY_LIST, {"volumeInstanceId": volume_instance_id}
    )
    return data.get("volumeInstanceBackupList") or []


def _is_own_backup(backup: dict) -> bool:
    """True for backups made via volumeInstanceBackupCreate (Railway names them
    "Manual"), as opposed to ones Railway makes itself."""
    return backup.get("name") == OWN_BACKUP_NAME


async def _wait_for_delete(
    session: aiohttp.ClientSession,
    token: str,
    volume_instance_id: str,
    backup_id: str,
    timeout: float,
    poll_interval: float,
) -> bool:
    """Poll until backup_id leaves the list. Returns False on timeout."""
    deadline = time.monotonic() + timeout
    while True:
        current = await _list_backups(session, token, volume_instance_id)
        if backup_id not in {b["id"] for b in current}:
            return True
        if time.monotonic() >= deadline:
            return False
        if poll_interval > 0:
            await asyncio.sleep(poll_interval)


async def create_backup(
    session: aiohttp.ClientSession,
    *,
    poll_interval: float = 10.0,
    timeout: float = 180.0,
    settle_seconds: float = BACKUP_SETTLE_SECONDS,
    delete_timeout: float = DELETE_WAIT_SECONDS,
    delete_settle_seconds: float = DELETE_SETTLE_SECONDS,
    retry_after: float = CREATE_RETRY_SECONDS,
) -> dict:
    """Create a Railway volume backup and wait for it to appear.

    Resolves the Postgres volume instance by mount path, deletes our oldest
    backups (one at a time) until fewer than MAX_BACKUPS of ours remain, then
    creates a new one. Backups Railway made itself are left alone.

    Railway runs deletes as background workflows and silently drops a create
    sent while a delete is still running on the same volume (the create call
    succeeds but no backup is ever made), and rejects a second delete outright.
    So after each delete we wait until that backup leaves the list, then wait
    ``delete_settle_seconds`` once all deletes are done, and if no
    new backup shows up within ``retry_after`` we send the create again.

    Once the backup appears in the list, waits a further ``settle_seconds``
    before returning: appearing in the list isn't proof the snapshot has
    finished, and callers (auto-resolve) start writing to the DB right after.
    Returns the new backup dict on success. Raises RuntimeError on any failure.

    The timing parameters are exposed for testing.
    """
    token = os.environ.get("RAILWAY_API_TOKEN")
    environment_id = os.environ.get("RAILWAY_ENVIRONMENT_ID")
    mount_path = os.environ.get("RAILWAY_BACKUP_MOUNT_PATH") or DEFAULT_MOUNT_PATH

    missing = [
        name
        for name, val in [
            ("RAILWAY_API_TOKEN", token),
            ("RAILWAY_ENVIRONMENT_ID", environment_id),
        ]
        if not val
    ]
    if missing:
        raise RuntimeError(f"Missing required env vars: {', '.join(missing)}")

    volume_instance_id = await _resolve_volume_instance_id(
        session, token, environment_id, mount_path
    )

    # 1. List existing backups. Anything not in this snapshot is new later on
    #    (deletes only remove entries).
    existing = await _list_backups(session, token, volume_instance_id)
    existing_ids = {b["id"] for b in existing}

    # 2. Delete our oldest backups until there's room for one more. Only our
    #    own backups count: Railway makes its own (e.g. "Pre-Security-Patch
    #    Backup") which expire by themselves and must not be deleted.
    #    Railway rejects a delete while another is still running on the volume
    #    ("Backup deletion already in progress"), so each delete waits for the
    #    previous one to leave the list.
    own = [b for b in existing if _is_own_backup(b)]
    excess = len(own) - MAX_BACKUPS + 1
    to_delete = sorted(own, key=lambda b: b["createdAt"])[: max(excess, 0)]
    for old in to_delete:
        logger.info("railway_backup: deleting oldest backup %r", old["id"])
        await _gql(
            session,
            token,
            _MUTATION_DELETE,
            {
                "volumeInstanceId": volume_instance_id,
                "volumeInstanceBackupId": old["id"],
            },
        )
        # 3. Wait for this delete workflow to finish before the next step
        if not await _wait_for_delete(
            session, token, volume_instance_id, old["id"], delete_timeout, poll_interval
        ):
            logger.warning(
                "railway_backup: deleted backup %r still listed after %ss; "
                "skipping further deletes and creating anyway",
                old["id"],
                delete_timeout,
            )
            break
    if to_delete and delete_settle_seconds > 0:
        await asyncio.sleep(delete_settle_seconds)

    # 4. Create, re-sending if nothing appears within retry_after
    deadline = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        logger.info(
            "railway_backup: creating backup for volume instance %r (attempt %d)",
            volume_instance_id,
            attempt,
        )
        await _gql(
            session,
            token,
            _MUTATION_CREATE,
            {"volumeInstanceId": volume_instance_id},
        )

        # 5. Poll until the new backup appears
        retry_at = min(time.monotonic() + retry_after, deadline)
        while time.monotonic() < retry_at:
            if poll_interval > 0:
                await asyncio.sleep(poll_interval)
            current = await _list_backups(session, token, volume_instance_id)
            new_backups = [b for b in current if b["id"] not in existing_ids]
            if new_backups:
                new_backup = max(new_backups, key=lambda b: b["createdAt"])
                if settle_seconds > 0:
                    logger.info(
                        "railway_backup: backup %r listed — waiting %ss to settle",
                        new_backup["id"],
                        settle_seconds,
                    )
                    await asyncio.sleep(settle_seconds)
                logger.info("railway_backup: backup %r complete", new_backup["id"])
                return new_backup
        if time.monotonic() < deadline:
            logger.warning(
                "railway_backup: no new backup after %ss — re-sending create",
                retry_after,
            )

    raise RuntimeError(
        f"railway_backup: backup timed out after {timeout} seconds "
        f"({attempt} create attempt(s))"
    )
