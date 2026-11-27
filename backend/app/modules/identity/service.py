import contextlib
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, ratelimit, sessions
from app.core.authorization import AuthContext, CurrentUser, Grant
from app.core.config import get_settings
from app.core.context import current_actor_id
from app.core.crypto import encrypt, new_token, sha256_hex
from app.core.errors import (
    Conflict,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    RateLimited,
    ValidationFailed,
    check_version,
)
from app.core.logging import mask_email
from app.core.pagination import Page
from app.modules.checkin import service as checkin_service
from app.modules.exhibitions import service as exhibitions_service
from app.modules.identity import repository as repo
from app.modules.identity.models import (
    PasswordResetToken,
    Role,
    Team,
    User,
    UserRoleAssignment,
    UserTeamMembership,
)
from app.modules.identity.rules import (
    PERMISSIONS,
    ScopeType,
    disabled_permissions,
    normalize_email,
    password_problems,
)
from app.modules.identity.schemas import (
    EditionBrief,
    EditionTeamOut,
    GrantOut,
    MeOut,
    RoleAssignmentIn,
    RoleAssignmentOut,
    RoleCreateIn,
    RoleOut,
    RoleUpdateIn,
    TeamOut,
    TeamUpdateIn,
    UserBrief,
    UserCreateIn,
    UserDetailOut,
    UserListParams,
    UserOut,
    UserUpdateIn,
)
from app.modules.mail import service as mail_service
from app.modules.mail.rules import EmailKind

USER_AUDIT_FIELDS = ("email", "full_name", "is_active")

_hasher = PasswordHash.recommended()
# Verified against when the email is unknown, so timing does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    problems = password_problems(password, get_settings().password_min_length)
    if problems:
        raise ValidationFailed(fields={"password": " ".join(problems)})
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-work check: an unknown account still costs one hash verification."""
    return _hasher.verify(password, password_hash or _DUMMY_HASH) and password_hash is not None


# --- principal ---------------------------------------------------------------------------


async def load_principal(
    session: AsyncSession, user_id: uuid.UUID
) -> tuple[CurrentUser | None, list[Grant]]:
    """Load an active user and their grants; (None, []) when missing or deactivated."""
    user = await repo.get_user(session, user_id)
    if user is None or not user.is_active:
        return None, []
    perms: dict[uuid.UUID, set[str]] = defaultdict(set)
    assignments: dict[uuid.UUID, UserRoleAssignment] = {}
    role_codes: dict[uuid.UUID, str] = {}
    off = disabled_permissions(get_settings().disabled_modules)
    for assignment, role_code, perm_code in await repo.grant_rows(session, user_id):
        if perm_code not in off:
            perms[assignment.id].add(perm_code)
        assignments[assignment.id] = assignment
        role_codes[assignment.id] = role_code
    grants = [
        Grant(
            permissions=frozenset(perms[a.id]),
            scope_type=ScopeType(a.scope_type),
            edition_id=a.edition_id,
            team_id=a.team_id,
            gate_id=a.gate_id,
            role_code=role_codes[a.id],
        )
        for a in assignments.values()
    ]
    return CurrentUser(user.id, user.email, user.full_name), grants


async def me(session: AsyncSession, ctx: AuthContext) -> MeOut:
    """Current user, effective permissions, and grants."""
    rows = await repo.list_assignments(session, ctx.user.id)
    assert ctx.session is not None  # noqa: S101 - set by load_auth
    editions = await exhibitions_service.edition_summaries(session, ctx.edition_ids("edition.read"))
    return MeOut(
        editions=[EditionBrief.model_validate(e.model_dump()) for e in editions],
        user=UserBrief(id=ctx.user.id, email=ctx.user.email, full_name=ctx.user.full_name),
        permissions=sorted({p for g in ctx.grants for p in g.permissions}),
        global_permissions=sorted(_own_permissions(ctx, None)),
        grants=[
            GrantOut(
                role_code=code,
                scope_type=ScopeType(a.scope_type),
                edition_id=a.edition_id,
                team_id=a.team_id,
                gate_id=a.gate_id,
            )
            for a, code in rows
        ],
        csrf_token=ctx.session.csrf_token,
    )


# --- login / logout ------------------------------------------------------------------------


async def login(
    session: AsyncSession, email: str, password: str, client_ip: str
) -> tuple[User, sessions.SessionData]:
    """Verify credentials with per-IP and per-account limits, then open a new session."""
    s = get_settings()
    email = normalize_email(email)
    account_key = f"login:acct:{sha256_hex(email)}"
    await ratelimit.hit(
        f"login:ip:{client_ip}", s.login_max_attempts_per_ip, s.login_window_seconds
    )
    if await ratelimit.count(account_key) >= s.login_max_failures_per_account:
        raise RateLimited("Account temporarily locked. Try again later.", code="ACCOUNT_LOCKED")

    user = await repo.get_user_by_email(session, email)
    valid = _hasher.verify(
        password, user.password_hash if user and user.password_hash else _DUMMY_HASH
    )
    if not (user and user.is_active and user.password_hash and valid):
        # The lockout itself is enforced above on the next attempt.
        with contextlib.suppress(RateLimited):
            await ratelimit.hit(
                account_key, s.login_max_failures_per_account, s.login_window_seconds
            )
        # The request rolls back, so the failure is committed on its own.
        await audit.record_independent(
            entity_type="user",
            entity_id=user.id if user else None,
            action="login_failed",
            after={"email": mask_email(email), "ip": client_ip},
        )
        raise NotAuthenticated("Invalid email or password.", code="INVALID_CREDENTIALS")

    await ratelimit.reset(account_key)
    await repo.touch_last_login(session, user.id, datetime.now(UTC))
    await audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="login",
        after={"ip": client_ip},
        actor_id=user.id,
    )
    # A fresh session ID on every login prevents session fixation.
    return user, await sessions.create(user.id)


async def logout(ctx: AuthContext) -> None:
    if ctx.session:
        await sessions.destroy(ctx.session.session_id)


# --- password reset ------------------------------------------------------------------------

RESET_SUBJECT = "Reset your EMS password"


async def request_password_reset(session: AsyncSession, email: str, client_ip: str) -> None:
    """Always succeeds from the caller's view; never reveals whether the email exists."""
    await ratelimit.hit(f"pwreset:ip:{client_ip}", 10, 3600)
    email = normalize_email(email)
    await ratelimit.hit(f"pwreset:acct:{sha256_hex(email)}", 3, 3600)
    user = await repo.get_user_by_email(session, email)
    if user is None or not user.is_active:
        return
    token = new_token()
    record = PasswordResetToken(
        user_id=user.id,
        token_hash=sha256_hex(token),
        expires_at=datetime.now(UTC) + timedelta(seconds=get_settings().password_reset_ttl_seconds),
    )
    session.add(record)
    await session.flush()
    # Through the shared email queue so it shows in the email log; the token stays encrypted
    # in the outbox payload and never reaches the log.
    await mail_service.queue_email(
        session,
        kind=EmailKind.PASSWORD_RESET,
        recipient=user.email,
        task="identity.send_password_reset",
        payload={"reset_id": str(record.id), "token_enc": encrypt(token)},
        user_id=user.id,
        subject=RESET_SUBJECT,
    )


async def confirm_password_reset(session: AsyncSession, token: str, new_password: str) -> None:
    """Single-use, short-lived token; all existing sessions are dropped."""
    record = await repo.get_reset_token(session, sha256_hex(token))
    now = datetime.now(UTC)
    if record is None or record.used_at is not None or record.expires_at < now:
        raise ValidationFailed("Reset link is invalid or expired.", code="RESET_TOKEN_INVALID")
    user = await repo.get_user(session, record.user_id)
    if user is None or not user.is_active:
        raise ValidationFailed("Reset link is invalid or expired.", code="RESET_TOKEN_INVALID")
    user.password_hash = hash_password(new_password)
    record.used_at = now
    await session.flush()
    await audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="password_reset",
        after={"password": "changed"},
        actor_id=user.id,
    )
    await sessions.destroy_all_for_user(user.id)


# --- users ---------------------------------------------------------------------------------


async def _user_detail(
    session: AsyncSession, user: User, editions: set[uuid.UUID] | None = None
) -> UserDetailOut:
    """editions: only show assignments inside them (an edition admin's view); None = all."""
    rows = await repo.list_assignments(session, user.id)
    return UserDetailOut(
        **UserOut.model_validate(user).model_dump(),
        role_assignments=[
            _assignment_out(a, code)
            for a, code in rows
            if editions is None or a.edition_id in editions
        ],
        team_ids=await repo.user_team_ids(session, user.id),
    )


def _assignment_out(a: UserRoleAssignment, role_code: str) -> RoleAssignmentOut:
    return RoleAssignmentOut(
        id=a.id,
        role_id=a.role_id,
        role_code=role_code,
        scope_type=ScopeType(a.scope_type),
        edition_id=a.edition_id,
        team_id=a.team_id,
        gate_id=a.gate_id,
        created_at=a.created_at,
    )


# --- admin boundaries ----------------------------------------------------------------------
# An Exhibition Admin holds user.manage in some editions only. They see users who have a role
# in those editions (or none yet), change only users who live entirely inside them, and never
# grant or revoke a role carrying more than their own access. Roles themselves are global.


def managed_editions(ctx: AuthContext) -> set[uuid.UUID] | None:
    """Editions where the caller manages users with full scope; None = every edition."""
    if ctx.has_global("user.manage"):
        return None
    ids = ctx.edition_ids("user.manage") or set()
    return {e for e in ids if ctx.scope_for(e, "user.manage").full_access}


def _own_permissions(ctx: AuthContext, edition_id: uuid.UUID | None) -> set[str]:
    """Permissions the caller holds with full scope in an edition (None: globally)."""
    perms: set[str] = set()
    for g in ctx.grants:
        if g.scope_type != ScopeType.EDITION:
            continue
        if g.edition_id is None or (edition_id is not None and g.edition_id == edition_id):
            perms |= g.permissions
    return perms


async def _check_role_within_reach(
    session: AsyncSession, ctx: AuthContext, role_id: uuid.UUID, edition_id: uuid.UUID | None
) -> None:
    extra = await repo.role_permission_codes(session, role_id) - _own_permissions(ctx, edition_id)
    if extra:
        raise PermissionDenied(
            "You cannot grant or remove a role with more access than your own.",
            code="ROLE_ABOVE_YOURS",
        )


async def _visible_user(
    session: AsyncSession, ctx: AuthContext, user_id: uuid.UUID, *, write: bool
) -> tuple[User, set[uuid.UUID] | None]:
    """The user if the caller may see them (404 otherwise); with write, 403 unless every role
    the user has sits inside the caller's editions and within the caller's own access."""
    user = await repo.get_user(session, user_id)
    if user is None:
        raise NotFound("User not found.")
    editions = managed_editions(ctx)
    if editions is None:
        return user, None
    rows = await repo.list_assignments(session, user.id)
    if rows and not any(a.edition_id in editions for a, _ in rows):
        raise NotFound("User not found.")
    if write:
        for a, _ in rows:
            outside = a.edition_id not in editions
            if outside or await repo.role_permission_codes(session, a.role_id) - _own_permissions(
                ctx, a.edition_id
            ):
                raise PermissionDenied(
                    "This user has access outside your editions or above yours.",
                    code="USER_OUTSIDE_SCOPE",
                )
    return user, editions


def require_global_role_manage(ctx: AuthContext) -> None:
    """Roles are shared by every edition: only a global role manager may change them."""
    if not ctx.has_global("role.manage"):
        raise PermissionDenied("Only global administrators can change roles.")


async def list_users(
    session: AsyncSession,
    params: UserListParams,
    ctx: AuthContext,
    *,
    team_agents_only: bool = False,
) -> Page[UserOut]:
    """Paginated user list with search, limited to the caller's editions."""
    rows, total = await repo.list_users(
        session,
        params.q,
        params.is_active,
        params.offset,
        params.page_size,
        managed_editions(ctx),
        team_agents_only=team_agents_only,
    )
    return Page(
        items=[UserOut.model_validate(u) for u in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


async def user_email(session: AsyncSession, user_id: uuid.UUID) -> str:
    """System use (reminders): a user's email address."""
    user = await repo.get_user(session, user_id)
    if user is None:
        raise NotFound("User not found.")
    return user.email


async def get_user(session: AsyncSession, user_id: uuid.UUID, ctx: AuthContext) -> UserDetailOut:
    user, editions = await _visible_user(session, ctx, user_id, write=False)
    return await _user_detail(session, user, editions)


async def create_user(session: AsyncSession, data: UserCreateIn) -> UserDetailOut:
    """Create a user with a password that passes the policy."""
    email = normalize_email(data.email)
    if await repo.get_user_by_email(session, email):
        raise Conflict(
            "Email already in use.", code="DUPLICATE_USER", fields={"email": "Already in use."}
        )
    actor = current_actor_id()
    user = User(
        email=email,
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        is_active=True,
        created_by=actor,
        updated_by=actor,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as e:
        raise Conflict(
            "Email already in use.", code="DUPLICATE_USER", fields={"email": "Already in use."}
        ) from e
    await session.refresh(user)
    await audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="create",
        after=audit.snapshot(user, USER_AUDIT_FIELDS),
    )
    return await _user_detail(session, user)


async def update_user(
    session: AsyncSession, user_id: uuid.UUID, data: UserUpdateIn, ctx: AuthContext
) -> UserDetailOut:
    """Edit profile, access, or password; access/password changes end existing sessions."""
    user, editions = await _visible_user(session, ctx, user_id, write=True)
    check_version(user.version, data.version)
    if data.is_active is False and user.id == ctx.user.id:
        raise ValidationFailed(fields={"is_active": "You cannot deactivate yourself."})
    # Validate before applying any changes; passwords never enter snapshots or responses.
    password_hash = hash_password(data.password) if data.password is not None else None
    before = audit.snapshot(user, USER_AUDIT_FIELDS)
    if password_hash is not None:
        user.password_hash = password_hash
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.is_active is not None:
        user.is_active = data.is_active
    user.updated_by = ctx.user.id
    await session.flush()
    await session.refresh(user)
    await audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="update",
        before=before,
        after=audit.snapshot(user, USER_AUDIT_FIELDS),
    )
    if password_hash is not None:
        await audit.record(
            session,
            entity_type="user",
            entity_id=user.id,
            action="password_change",
            after={"changed": True},
        )
    if not user.is_active or password_hash is not None:
        await sessions.destroy_all_for_user(user.id)
    return await _user_detail(session, user, editions)


def _assignment_audit(a: UserRoleAssignment) -> dict[str, Any]:
    return audit.snapshot(a, ("id", "role_id", "scope_type", "edition_id", "team_id", "gate_id"))


def _check_can_grant(ctx: AuthContext, edition_id: uuid.UUID | None) -> None:
    """Edition admins may only grant within editions where they hold user.manage fully."""
    if edition_id is None:
        if not ctx.has_global("user.manage"):
            raise PermissionDenied("Only global administrators can grant cross-edition roles.")
        return
    if not ctx.scope_for(edition_id, "user.manage").full_access:
        raise PermissionDenied()


async def add_role_assignment(
    session: AsyncSession, user_id: uuid.UUID, data: RoleAssignmentIn, ctx: AuthContext
) -> RoleAssignmentOut:
    """Grant a role with a scope."""
    user = await repo.get_user(session, user_id)
    if user is None:
        raise NotFound("User not found.")
    role = await repo.get_role(session, data.role_id)
    if role is None:
        raise ValidationFailed(fields={"role_id": "Unknown role."})
    if data.team_id is not None and not await repo.team_exists(session, data.team_id):
        raise ValidationFailed(fields={"team_id": "Choose an active team."})
    if (
        data.gate_id is not None
        and await checkin_service.gate_edition(session, data.gate_id) != data.edition_id
    ):
        raise ValidationFailed(fields={"gate_id": "Unknown gate in this edition."})
    _check_can_grant(ctx, data.edition_id)
    await _check_role_within_reach(session, ctx, role.id, data.edition_id)
    assignment = UserRoleAssignment(
        user_id=user.id,
        role_id=role.id,
        scope_type=data.scope_type,
        edition_id=data.edition_id,
        team_id=data.team_id,
        gate_id=data.gate_id,
        created_by=ctx.user.id,
    )
    session.add(assignment)
    try:
        await session.flush()
    except IntegrityError as e:
        raise ValidationFailed(fields={"edition_id": "Unknown edition."}) from e
    await session.refresh(assignment)
    await audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="role_assigned",
        after={**_assignment_audit(assignment), "role_code": role.code},
        edition_id=assignment.edition_id,
    )
    return _assignment_out(assignment, role.code)


async def remove_role_assignment(
    session: AsyncSession, user_id: uuid.UUID, assignment_id: uuid.UUID, ctx: AuthContext
) -> None:
    """Revoke one role assignment."""
    assignment = await repo.get_assignment(session, user_id, assignment_id)
    if assignment is None:
        raise NotFound("Role assignment not found.")
    _check_can_grant(ctx, assignment.edition_id)
    await _check_role_within_reach(session, ctx, assignment.role_id, assignment.edition_id)
    snap = _assignment_audit(assignment)
    await session.delete(assignment)
    await session.flush()
    await audit.record(
        session,
        entity_type="user",
        entity_id=user_id,
        action="role_unassigned",
        before=snap,
        edition_id=snap["edition_id"],
    )


# --- roles ---------------------------------------------------------------------------------


def _role_out(role: Role, perms: list[str]) -> RoleOut:
    return RoleOut(
        id=role.id,
        code=role.code,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        sort_order=role.sort_order,
        permissions=perms,
    )


async def list_roles(session: AsyncSession) -> list[RoleOut]:
    """Roles with their permission codes (the permission matrix)."""
    return [_role_out(r, p) for r, p in await repo.list_roles_with_permissions(session)]


async def list_permissions(session: AsyncSession) -> list[tuple[str, str]]:
    return [(p.code, p.description) for p in await repo.list_permissions(session)]


async def _permission_ids(session: AsyncSession, codes: list[str]) -> list[uuid.UUID]:
    unknown = sorted(set(codes) - set(PERMISSIONS))
    if unknown:
        raise ValidationFailed(fields={"permissions": f"Unknown: {', '.join(unknown)}"})
    ids = await repo.permission_ids(session, sorted(set(codes)))
    return list(ids.values())


async def create_role(session: AsyncSession, data: RoleCreateIn, ctx: AuthContext) -> RoleOut:
    """Create a custom role (bundle of permissions)."""
    require_global_role_manage(ctx)
    if await repo.get_role_by_code(session, data.code):
        raise Conflict("Role code already exists.", fields={"code": "Already exists."})
    role = Role(
        code=data.code,
        name=data.name,
        description=data.description,
        sort_order=data.sort_order,
        is_system=False,
    )
    session.add(role)
    await session.flush()
    await repo.replace_role_permissions(
        session, role.id, await _permission_ids(session, data.permissions)
    )
    await session.refresh(role)
    await audit.record(
        session,
        entity_type="role",
        entity_id=role.id,
        action="create",
        after={"code": role.code, "name": role.name, "permissions": sorted(set(data.permissions))},
    )
    return _role_out(role, sorted(set(data.permissions)))


async def update_role(
    session: AsyncSession, role_id: uuid.UUID, data: RoleUpdateIn, ctx: AuthContext
) -> RoleOut:
    """Rename a role, edit its description, or move it in the lists."""
    require_global_role_manage(ctx)
    role = await repo.get_role(session, role_id)
    if role is None:
        raise NotFound("Role not found.")
    fields = ("name", "description", "sort_order")
    before = audit.snapshot(role, fields)
    for key, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(role, key, value.strip() if isinstance(value, str) else value)
    await session.flush()
    after = audit.snapshot(role, fields)
    if after != before:
        await audit.record(
            session,
            entity_type="role",
            entity_id=role.id,
            action="update",
            before=before,
            after=after,
        )
    perms = next(p for r, p in await repo.list_roles_with_permissions(session) if r.id == role.id)
    return _role_out(role, perms)


async def set_role_permissions(
    session: AsyncSession, role_id: uuid.UUID, codes: list[str], ctx: AuthContext
) -> RoleOut:
    """Replace a role's permissions. SUPER_ADMIN always keeps every permission."""
    require_global_role_manage(ctx)
    role = await repo.get_role(session, role_id)
    if role is None:
        raise NotFound("Role not found.")
    if role.code == "SUPER_ADMIN":
        raise ValidationFailed("SUPER_ADMIN permissions cannot be changed.", code="ROLE_LOCKED")
    before = next(
        (p for r, p in await repo.list_roles_with_permissions(session) if r.id == role.id), []
    )
    await repo.replace_role_permissions(session, role.id, await _permission_ids(session, codes))
    await audit.record(
        session,
        entity_type="role",
        entity_id=role.id,
        action="permissions_changed",
        before={"permissions": before},
        after={"permissions": sorted(set(codes))},
    )
    return _role_out(role, sorted(set(codes)))


# --- teams ---------------------------------------------------------------------------------


async def _team_out(session: AsyncSession, team: Team) -> TeamOut:
    return TeamOut(
        id=team.id,
        name=team.name,
        member_ids=await repo.team_member_ids(session, team.id),
        is_active=team.is_active,
        version=team.version,
    )


async def list_teams(session: AsyncSession) -> list[TeamOut]:
    return [
        TeamOut(id=t.id, name=t.name, member_ids=m, is_active=t.is_active, version=t.version)
        for t, m in await repo.list_teams(session)
    ]


async def get_team(session: AsyncSession, team_id: uuid.UUID) -> TeamOut:
    team = await repo.get_team(session, team_id)
    if team is None:
        raise NotFound("Team not found.")
    return await _team_out(session, team)


def _clean_team_name(name: str) -> str:
    value = name.strip()
    if not value:
        raise ValidationFailed(fields={"name": "Enter a team name."})
    return value


async def create_team(session: AsyncSession, name: str) -> TeamOut:
    team = Team(
        name=_clean_team_name(name), created_by=current_actor_id(), updated_by=current_actor_id()
    )
    session.add(team)
    try:
        await session.flush()
    except IntegrityError as e:
        raise Conflict("Team name already exists.", fields={"name": "Already exists."}) from e
    await audit.record(
        session,
        entity_type="team",
        entity_id=team.id,
        action="create",
        after={"name": team.name, "is_active": team.is_active},
    )
    return await _team_out(session, team)


async def _manageable_team(session: AsyncSession, team_id: uuid.UUID, ctx: AuthContext) -> Team:
    team = await repo.get_team(session, team_id, lock=True)
    if team is None:
        raise NotFound("Team not found.")
    if not ctx.has_global("user.manage"):
        editions, grantees = await repo.team_links(session, team_id)
        managed = managed_editions(ctx) or set()
        if any(edition not in managed for edition in editions):
            raise PermissionDenied("This team is assigned outside your editions.")
        for user_id in set(await repo.team_member_ids(session, team_id)) | set(grantees):
            await _visible_user(session, ctx, user_id, write=True)
    return team


async def update_team(
    session: AsyncSession, team_id: uuid.UUID, data: TeamUpdateIn, ctx: AuthContext
) -> TeamOut:
    team = await _manageable_team(session, team_id, ctx)
    check_version(team.version, data.version)
    before = audit.snapshot(team, ("name", "is_active"))
    if data.name is not None:
        team.name = _clean_team_name(data.name)
    if data.is_active is not None:
        team.is_active = data.is_active
    team.updated_by = ctx.user.id
    try:
        await session.flush()
    except IntegrityError as e:
        raise Conflict("Team name already exists.", fields={"name": "Already exists."}) from e
    await audit.record(
        session,
        entity_type="team",
        entity_id=team.id,
        action="update",
        before=before,
        after=audit.snapshot(team, ("name", "is_active")),
    )
    return await _team_out(session, team)


async def delete_team(
    session: AsyncSession, team_id: uuid.UUID, version: int, ctx: AuthContext
) -> None:
    team = await _manageable_team(session, team_id, ctx)
    check_version(team.version, version)
    editions, grantees = await repo.team_links(session, team_id)
    if editions or grantees:
        raise Conflict(
            "This team is still assigned to an exhibition or role. "
            "Remove those assignments before deleting it.",
            code="TEAM_IN_USE",
        )
    await audit.record(
        session,
        entity_type="team",
        entity_id=team.id,
        action="delete",
        before={
            "name": team.name,
            "is_active": team.is_active,
            "member_ids": await repo.team_member_ids(session, team_id),
        },
    )
    await session.delete(team)
    try:
        await session.flush()
    except IntegrityError as e:
        raise Conflict(
            "This team is still in use. Remove its assignments before deleting it.",
            code="TEAM_IN_USE",
        ) from e


async def add_team_members(
    session: AsyncSession, team_id: uuid.UUID, user_ids: list[uuid.UUID], ctx: AuthContext
) -> TeamOut:
    team = await _manageable_team(session, team_id, ctx)
    if not team.is_active:
        raise ValidationFailed(
            "Enable this team before adding members.", fields={"user_ids": "Team is disabled."}
        )
    members = set(await repo.team_member_ids(session, team_id))
    additions = set(user_ids) - members
    for user_id in additions:
        try:
            user, _ = await _visible_user(session, ctx, user_id, write=True)
        except NotFound as error:
            raise ValidationFailed(fields={"user_ids": "Unknown user."}) from error
        if not user.is_active or not await repo.is_team_agent(session, user_id):
            raise ValidationFailed(
                fields={
                    "user_ids": (
                        "Only active Telemarketing Agents without another role level "
                        "can join a team."
                    )
                }
            )
    for user_id in sorted(additions):
        session.add(UserTeamMembership(team_id=team_id, user_id=user_id))
        await audit.record(
            session,
            entity_type="team",
            entity_id=team_id,
            action="member_added",
            after={"user_id": user_id},
        )
    if additions:
        team.version += 1
        team.updated_by = ctx.user.id
    await session.flush()
    return await _team_out(session, team)


async def add_team_member(
    session: AsyncSession, team_id: uuid.UUID, user_id: uuid.UUID, ctx: AuthContext
) -> TeamOut:
    return await add_team_members(session, team_id, [user_id], ctx)


async def remove_team_member(
    session: AsyncSession, team_id: uuid.UUID, user_id: uuid.UUID, ctx: AuthContext
) -> None:
    team = await _manageable_team(session, team_id, ctx)
    membership = await repo.get_membership(session, team_id, user_id)
    if membership is None:
        raise NotFound("Membership not found.")
    await _visible_user(session, ctx, user_id, write=True)
    await session.delete(membership)
    team.version += 1
    team.updated_by = ctx.user.id
    await session.flush()
    await audit.record(
        session,
        entity_type="team",
        entity_id=team_id,
        action="member_removed",
        before={"user_id": user_id},
    )


# --- edition team ----------------------------------------------------------------------------


async def edition_team_id(session: AsyncSession, edition_id: uuid.UUID) -> uuid.UUID | None:
    """The team that works this edition's leads, if any."""
    return await repo.edition_team_id(session, edition_id, active_only=True)


async def get_edition_team(
    session: AsyncSession, ctx: AuthContext, edition_id: uuid.UUID
) -> EditionTeamOut:
    ctx.scope_for(edition_id)  # 404 outside the caller's editions
    return EditionTeamOut(
        edition_id=edition_id, team_id=await repo.edition_team_id(session, edition_id)
    )


async def set_edition_team(
    session: AsyncSession, ctx: AuthContext, edition_id: uuid.UUID, team_id: uuid.UUID | None
) -> EditionTeamOut:
    ctx.scope_for(edition_id)
    if team_id is not None and not await repo.team_exists(session, team_id):
        raise ValidationFailed(fields={"team_id": "Choose an active team."})
    before = await repo.edition_team_id(session, edition_id)
    if before != team_id:
        await repo.set_edition_team(session, edition_id, team_id, current_actor_id())
        await audit.record(
            session,
            entity_type="edition",
            entity_id=edition_id,
            action="team",
            before={"team_id": before},
            after={"team_id": team_id},
            edition_id=edition_id,
        )
    return EditionTeamOut(edition_id=edition_id, team_id=team_id)


async def eligible_users(
    session: AsyncSession,
    edition_id: uuid.UUID,
    permission: str,
    team_ids: set[uuid.UUID] | None = None,
) -> list[tuple[User, list[uuid.UUID]]]:
    """Active users holding a permission in an edition, with their team IDs."""
    users = await repo.users_with_permission(session, edition_id, permission, team_ids)
    teams = await repo.team_ids_by_user(session, [u.id for u in users])
    return [(u, teams.get(u.id, [])) for u in users]


async def user_exists_active(session: AsyncSession, user_id: uuid.UUID) -> bool:
    user = await repo.get_user(session, user_id)
    return bool(user and user.is_active)


async def create_superuser(
    session: AsyncSession, email: str, full_name: str, password: str
) -> User:
    """Bootstrap: user with SUPER_ADMIN on every edition."""
    role = await repo.get_role_by_code(session, "SUPER_ADMIN")
    if role is None:
        raise RuntimeError("roles are not seeded; run migrations first")
    email = normalize_email(email)
    user = await repo.get_user_by_email(session, email)
    if user is None:
        user = User(email=email, full_name=full_name, password_hash=hash_password(password))
        session.add(user)
        await session.flush()
    session.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type=ScopeType.EDITION))
    await session.flush()
    return user


async def active_user_ids_by_email(session: AsyncSession, emails: list[str]) -> set[uuid.UUID]:
    normalized = {normalize_email(email) for email in emails}
    if not normalized:
        return set()
    matches = await repo.active_user_ids_by_email(session, normalized)
    if normalized - matches.keys():
        raise ValidationFailed(
            fields={"member_emails": "Every member must have an active EMS account."}
        )
    return set(matches.values())


async def user_emails(session: AsyncSession, user_ids: set[uuid.UUID]) -> list[str]:
    return await repo.user_emails(session, user_ids) if user_ids else []
