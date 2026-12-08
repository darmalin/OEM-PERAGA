"""PICs of an exhibitor lead (owner request 2026-12-07). The main PIC is the lead's own contact
(name, email, phone, job title), which the portal, quotations, and emails already use; the
others are rows of exhibitor_lead_contacts. Making another one the main PIC swaps the two."""

import uuid
from typing import Any

from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.authorization import AuthContext
from app.core.context import current_actor_id
from app.core.errors import NotFound, ValidationFailed, check_version
from app.core.pagination import Page
from app.modules.exhibitions import service as exhibitions_service
from app.modules.exhibitors import repository as repo
from app.modules.exhibitors.models import ExhibitorLead, ExhibitorLeadContact
from app.modules.exhibitors.schemas import (
    ContactIn,
    ContactListParams,
    ContactOut,
    ContactRowOut,
    ContactUpdateIn,
)
from app.modules.visitors.rules import NormalizationError, clean_text, normalize_email

ENTITY = "exhibitor_lead_contact"
AUDIT_FIELDS = ("salutation", "name", "email", "phone", "job_title")


def _values(data: ContactIn) -> dict[str, Any]:
    email = clean_text(data.email)
    if email is not None:
        try:
            normalize_email(email)
        except NormalizationError as e:
            raise ValidationFailed(fields={"email": str(e)}) from e
    return {
        "salutation": data.salutation,
        "name": data.name.strip(),
        "email": email,
        "phone": clean_text(data.phone),
        "job_title": clean_text(data.job_title),
    }


def _primary(lead: ExhibitorLead) -> ContactOut:
    return ContactOut(
        id=None,
        exhibitor_lead_id=lead.id,
        is_primary=True,
        salutation=lead.salutation,
        name=lead.contact_name,
        email=lead.email,
        phone=lead.phone,
        job_title=lead.job_title,
        version=lead.version,
    )


def _other(c: ExhibitorLeadContact) -> ContactOut:
    return ContactOut(
        id=c.id,
        exhibitor_lead_id=c.exhibitor_lead_id,
        is_primary=False,
        salutation=c.salutation,
        name=c.name,
        email=c.email,
        phone=c.phone,
        job_title=c.job_title,
        version=c.version,
    )


async def _lead(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, *, for_update: bool = False
) -> ExhibitorLead:
    from app.modules.exhibitors import service as lead_service

    scope = await lead_service._scope_for_lead(session, ctx, lead_id)
    return await lead_service._get(session, scope, lead_id, for_update=for_update)


async def _contact(
    session: AsyncSession, ctx: AuthContext, contact_id: uuid.UUID
) -> tuple[ExhibitorLeadContact, ExhibitorLead]:
    row = await session.get(ExhibitorLeadContact, contact_id, with_for_update=True)
    if row is None:
        raise NotFound("PIC not found.")
    try:
        lead = await _lead(session, ctx, row.exhibitor_lead_id, for_update=True)
    except NotFound as e:
        raise NotFound("PIC not found.") from e
    return row, lead


async def list_for_lead(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> list[ContactOut]:
    lead = await _lead(session, ctx, lead_id)
    others = await session.scalars(
        select(ExhibitorLeadContact)
        .where(ExhibitorLeadContact.exhibitor_lead_id == lead.id)
        .order_by(ExhibitorLeadContact.created_at, ExhibitorLeadContact.id)
    )
    return [_primary(lead), *(_other(c) for c in others)]


async def _record(
    session: AsyncSession,
    row: ExhibitorLeadContact,
    action: str,
    before: dict[str, Any] | None,
) -> None:
    await audit.record(
        session,
        entity_type=ENTITY,
        entity_id=row.id,
        action=action,
        before=before,
        after=None if action == "delete" else audit.snapshot(row, AUDIT_FIELDS),
        edition_id=row.edition_id,
    )


async def add(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: ContactIn
) -> ContactOut:
    lead = await _lead(session, ctx, lead_id, for_update=True)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    actor = current_actor_id()
    row = ExhibitorLeadContact(
        edition_id=lead.edition_id,
        exhibitor_lead_id=lead.id,
        created_by=actor,
        updated_by=actor,
        **_values(data),
    )
    session.add(row)
    await session.flush()
    await _record(session, row, "create", None)
    return _other(row)


async def update(
    session: AsyncSession, ctx: AuthContext, contact_id: uuid.UUID, data: ContactUpdateIn
) -> ContactOut:
    row, lead = await _contact(session, ctx, contact_id)
    check_version(row.version, data.version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    before = audit.snapshot(row, AUDIT_FIELDS)
    for key, value in _values(data).items():
        setattr(row, key, value)
    row.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(row)
    await _record(session, row, "update", before)
    return _other(row)


async def delete(
    session: AsyncSession, ctx: AuthContext, contact_id: uuid.UUID, version: int
) -> None:
    row, lead = await _contact(session, ctx, contact_id)
    check_version(row.version, version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    before = audit.snapshot(row, AUDIT_FIELDS)
    await session.delete(row)
    await session.flush()
    await _record(session, row, "delete", before)


async def make_primary(
    session: AsyncSession, ctx: AuthContext, contact_id: uuid.UUID, version: int
) -> list[ContactOut]:
    """This PIC becomes the lead's main contact, and the main one becomes another PIC. The
    main PIC needs an email: the portal and quotations use it."""
    from app.modules.exhibitors import service as lead_service

    row, lead = await _contact(session, ctx, contact_id)
    check_version(row.version, version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    if row.email is None:
        raise ValidationFailed(fields={"email": "The main PIC needs an email."})
    email_n = normalize_email(row.email)
    assert email_n is not None  # noqa: S101 - email is set
    await lead_service._raise_if_duplicate(session, lead.edition_id, email_n, lead.id)
    old = {
        "salutation": lead.salutation,
        "name": lead.contact_name,
        "email": lead.email,
        "phone": lead.phone,
        "job_title": lead.job_title,
    }
    changes = lead_service._normalize(
        {
            "salutation": row.salutation,
            "contact_name": row.name,
            "email": row.email,
            "phone": row.phone,
            "job_title": row.job_title,
        }
    )
    before = audit.snapshot(row, AUDIT_FIELDS)
    for key, value in old.items():
        setattr(row, key, value)
    row.updated_by = current_actor_id()
    await session.flush()
    await _record(session, row, "swap", before)
    await lead_service._save(session, lead, changes, "main_pic")
    return await list_for_lead(session, ctx, lead.id)


async def copy_contacts(session: AsyncSession, old: ExhibitorLead, new: ExhibitorLead) -> None:
    """Copy Leads carries the other PICs too."""
    rows = await session.scalars(
        select(ExhibitorLeadContact).where(ExhibitorLeadContact.exhibitor_lead_id == old.id)
    )
    actor = current_actor_id()
    for c in rows:
        session.add(
            ExhibitorLeadContact(
                edition_id=new.edition_id,
                exhibitor_lead_id=new.id,
                salutation=c.salutation,
                name=c.name,
                email=c.email,
                phone=c.phone,
                job_title=c.job_title,
                created_by=actor,
                updated_by=actor,
            )
        )
    await session.flush()


async def list_edition(
    session: AsyncSession, ctx: AuthContext, params: ContactListParams
) -> Page[ContactRowOut]:
    """Every PIC of the edition's leads the caller can see, main ones first per company."""
    scope = ctx.scope_for(params.edition_id)
    L, C = ExhibitorLead, ExhibitorLeadContact  # noqa: N806
    main = select(
        literal(None, type_=C.id.type).label("id"),
        L.id.label("lead_id"),
        literal(True).label("is_primary"),
        L.salutation.label("salutation"),
        L.contact_name.label("name"),
        L.email.label("email"),
        L.phone.label("phone"),
        L.job_title.label("job_title"),
        L.version.label("version"),
        L.company_name.label("company_name"),
        L.stage.label("stage"),
    ).where(repo.scope_clause(scope))
    others = (
        select(
            C.id,
            L.id,
            literal(False),
            C.salutation,
            C.name,
            C.email,
            C.phone,
            C.job_title,
            C.version,
            L.company_name,
            L.stage,
        )
        .join(L, L.id == C.exhibitor_lead_id)
        .where(repo.scope_clause(scope))
    )
    rows = union_all(main, others).subquery()
    where = []
    if params.q and params.q.strip():
        like = f"%{params.q.strip().lower()}%"
        where.append(
            or_(
                func.lower(rows.c.name).like(like),
                func.lower(rows.c.company_name).like(like),
                func.lower(func.coalesce(rows.c.email, "")).like(like),
                func.coalesce(rows.c.phone, "").like(like),
            )
        )
    total = await session.scalar(select(func.count()).select_from(rows).where(*where)) or 0
    result = await session.execute(
        select(rows)
        .where(*where)
        .order_by(rows.c.company_name, rows.c.lead_id, rows.c.is_primary.desc(), rows.c.name)
        .offset(params.offset)
        .limit(params.page_size)
    )
    items = [
        ContactRowOut(
            id=r.id,
            exhibitor_lead_id=r.lead_id,
            is_primary=r.is_primary,
            salutation=r.salutation,
            name=r.name,
            email=r.email,
            phone=r.phone,
            job_title=r.job_title,
            version=r.version,
            company_name=r.company_name,
            stage=r.stage,
        )
        for r in result
    ]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)
