"""Assignment options come only from a scoped projection or an explicit site binding."""

import os
import stat
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select

from .baseline_contracts import Contract
from .baseline_store import StoreError
from .investigation_war_room_contracts import AssigneeOption
from .owner_directory import (
    USERS,
    OwnerDirectoryQuery,
    OwnerDirectoryScope,
    read_owner_directory,
)


class MappedAssignee(Contract):
    tenant_id: UUID
    user_id: UUID


def _site_binding(path, tenant_id, actor_id):
    try:
        source = Path(path)
        if not source.is_absolute() or source.is_symlink():
            raise ValueError
        with source.open("rb") as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_mode & 0o077:
                raise ValueError
            bound = MappedAssignee.model_validate_json(stream.read())
    except (OSError, ValueError):
        raise StoreError("war_room_assignee_profile_invalid", 503) from None
    if (bound.tenant_id, bound.user_id) != (tenant_id, actor_id):
        raise StoreError("war_room_assignee_binding_mismatch", 403)
    return bound


async def assignees(store, actor_id, *, selected=None):
    # Directory projections are non-login identities. The separately mapped
    # site user must instead be the active principal of this very request.
    options = {}
    if "SOCAI2_OWNER_DIRECTORY_PROFILE_FILE" in os.environ:
        scope = OwnerDirectoryScope.load()
        if scope.tenant_id != store.tenant_id:
            raise StoreError("owner_directory_profile_invalid", 503)
        cursor = 0
        while cursor is not None:
            page = await read_owner_directory(
                store,
                scope,
                OwnerDirectoryQuery(user_id=selected, offset=cursor, limit=200),
            )
            for row in page.items:
                if row.display_name.strip():
                    options[row.id] = AssigneeOption(
                        user_id=row.id, display_name=row.display_name
                    )
            cursor = page.next_offset

    path = os.environ.get("SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE")
    if path is not None:
        bound = _site_binding(path, store.tenant_id, actor_id)
        if bound.user_id not in options and selected in (None, bound.user_id):
            user = await store.one(
                select(USERS.c.username).where(
                    *store.where(
                        USERS, USERS.c.id == bound.user_id, USERS.c.is_active.is_(True)
                    )
                )
            )
            if user is None:
                raise StoreError("war_room_assignee_binding_mismatch", 403)
            try:
                options[bound.user_id] = AssigneeOption(
                    user_id=bound.user_id, display_name=user["username"]
                )
            except ValidationError:
                raise StoreError("war_room_assignee_profile_invalid", 503) from None
    return list(options.values())
