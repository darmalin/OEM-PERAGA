import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core import audit, sessions
from app.core.authorization import AuthContext, Scope
from app.core.config import get_settings
from app.core.context import current_actor_id
from app.core.crypto import new_token, sha256_hex
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed, check_version
from app.core.pagination import Page
from app.core.storage import get_storage, new_object_key
from app.modules.audit import service as audit_service
from app.modules.audit.schemas import AuditLogOut
from app.modules.exhibitions import service as exhibitions_service
from app.modules.exhibitions.models import Venue
from app.modules.exhibitors import contacts
from app.modules.exhibitors import contract_form as contract_form_pdf
from app.modules.exhibitors import repository as repo
from app.modules.exhibitors.models import (
    Booth,
    ExhibitorAccount,
    ExhibitorContract,
    ExhibitorLead,
    ExhibitorPayment,
)
from app.modules.exhibitors.rules import (
    BOOTH_STAGES,
    EXHIBITOR_STAGES,
    PROOF_MAX_FILES,
    ContractStatus,
    PaymentState,
    PaymentStatus,
    SalesStage,
    can_move,
    payment_state,
    proof_name,
    tax_id_problem,
)
from app.modules.exhibitors.schemas import (
    BoothAssignIn,
    BoothCreateIn,
    BoothListParams,
    BoothOut,
    BoothUpdateIn,
    ContractFormOut,
    ContractOut,
    ContractReopenIn,
    ContractUpdateIn,
    ConvertIn,
    ConvertOut,
    ExhibitorLeadCreateIn,
    ExhibitorLeadListParams,
    ExhibitorLeadOut,
    ExhibitorLeadUpdateIn,
    FormDiscountOut,
    InvitationOut,
    LeadCopyIn,
    LeadCopyOut,
    LeadCopySkippedOut,
    LeadOwnerOut,
    LeadOwnersOut,
    PaymentCreateIn,
    PaymentOut,
    PaymentReviewIn,
    PaymentsOut,
    PaymentTotals,
    PipelineMoney,
    PipelineOut,
    PortalAccountOut,
    PortalAccountUpdateIn,
    PortalPaymentOut,
    PortalPaymentsOut,
    StageChangeIn,
    StageCount,
)
from app.modules.identity import service as identity_service
from app.modules.quotations.models import ExhibitorQuotation
from app.modules.quotations.rules import QuotationStatus, StandType, money, stand_label
from app.modules.visitors.rules import (
    NormalizationError,
    clean_text,
    normalize_email,
    normalize_phone,
)

ENTITY = "exhibitor_lead"
# Who may own an exhibitor lead: someone who can work it in that edition.
OWNER_PERMISSION = "exhibitor_lead.update"
AUDIT_FIELDS = (
    "company_name", "salutation", "contact_name", "email", "phone", "product_categories",
    "booth_preference", "budget_estimate", "notes", "exhibitor_code", "address", "city",
    "post_code", "country", "fax", "notification_email", "job_title", "website",
    "intended_exhibits", "stage", "lost_reason", "booth_id", "booth_price",
    "booth_price_currency", "lead_owner_id",
)  # fmt: skip
_TEXT_FIELDS = (
    "company_name", "contact_name", "product_categories", "booth_preference", "notes",
    "exhibitor_code", "address", "city", "post_code", "fax", "job_title", "intended_exhibits",
)  # fmt: skip
_REQUIRED = ("company_name", "contact_name", "email")
# What a copy to another edition carries: the company and the contact, not the sale. Not the
# exhibitor code, which is unique per edition and given again there.
_COPY_FIELDS = (
    "company_name", "salutation", "contact_name", "email", "email_normalized", "phone",
    "phone_normalized", "product_categories", "booth_preference", "budget_estimate", "notes",
    "address", "city", "post_code", "country", "fax", "notification_email", "job_title",
    "website", "intended_exhibits",
)  # fmt: skip


class BoothTaken(Conflict):
    code = "BOOTH_TAKEN"
    default_message = "This booth is already held by another exhibitor lead."


class DuplicateExhibitorLead(Conflict):
    code = "DUPLICATE_EXHIBITOR_LEAD"
    default_message = "Email already used by another exhibitor lead in this edition."


def _normalize(values: dict[str, Any]) -> dict[str, Any]:
    """Trim text, empty to NULL (spec 5.2), normalize email and phone."""
    out: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for key, value in values.items():
        if key in _TEXT_FIELDS:
            out[key] = clean_text(value)
        elif key == "email":
            try:
                normalized = normalize_email(value)
            except NormalizationError as e:
                errors["email"] = str(e)
                continue
            out["email"] = clean_text(value)
            out["email_normalized"] = normalized
        elif key == "notification_email":
            # Where OEM notifications go, when not the lead's own email.
            if value is not None and clean_text(value) is not None:
                try:
                    normalize_email(value)
                except NormalizationError as e:
                    errors[key] = str(e)
                    continue
            out[key] = clean_text(value)
        elif key == "phone":
            try:
                out["phone_normalized"] = normalize_phone(value, None)
            except NormalizationError as e:
                errors["phone"] = str(e)
                continue
            out["phone"] = clean_text(value)
        else:
            out[key] = value
    for key in _REQUIRED:
        if key in out and out[key] is None and key not in errors:
            errors[key] = "Required."
    if errors:
        raise ValidationFailed(fields=errors)
    return out


def _integrity_error(e: IntegrityError) -> Exception:
    msg = str(e.orig)
    if "uq_exhibitor_leads_edition_email" in msg:
        return DuplicateExhibitorLead(fields={"email": "Already used in this edition."})
    if "uq_exhibitor_leads_edition_code" in msg:
        return Conflict(
            "Exhibitor code already used in this edition.",
            code="DUPLICATE_EXHIBITOR_CODE",
            fields={"exhibitor_code": "Already used in this edition."},
        )
    if "uq_exhibitor_leads_booth" in msg:
        return BoothTaken()
    if "uq_booths_edition_id_code" in msg:
        return Conflict(
            "Booth code already used in this edition.",
            code="DUPLICATE_BOOTH_CODE",
            fields={"code": "Already used in this edition."},
        )
    if "fk_exhibitor_leads_lead_owner_id_users" in msg:
        return ValidationFailed(fields={"lead_owner_id": "Unknown user."})
    return e


async def _flush(session: AsyncSession, row: ExhibitorLead | Booth) -> None:
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError as e:
        raise _integrity_error(e) from e
    await session.refresh(row)


async def _raise_if_duplicate(
    session: AsyncSession, edition_id: uuid.UUID, email_n: str, exclude_id: uuid.UUID | None
) -> None:
    if await repo.email_taken(session, edition_id, email_n, exclude_id):
        raise DuplicateExhibitorLead(fields={"email": "Already used in this edition."})


async def _out(session: AsyncSession, lead: ExhibitorLead) -> ExhibitorLeadOut:
    out = ExhibitorLeadOut.model_validate(lead)
    out.lead_owner_name = await repo.owner_name(session, lead.lead_owner_id)
    booth = await repo.get_booth(session, lead.booth_id) if lead.booth_id else None
    if booth is not None:
        out.booth_code, out.booth_list_price, out.booth_currency = (
            booth.code,
            booth.price,
            booth.currency,
        )
        if out.booth_price is None:  # no agreed price yet: the list price applies
            out.booth_price, out.booth_price_currency = booth.price, booth.currency
        out.booth_price_currency = out.booth_price_currency or booth.currency
    return out


async def _scope_for_lead(session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID) -> Scope:
    edition_id = await repo.edition_of(session, lead_id)
    if edition_id is None:
        raise NotFound("Exhibitor lead not found.")
    try:
        return ctx.scope_for(edition_id)
    except NotFound as e:
        raise NotFound("Exhibitor lead not found.") from e


async def _get(
    session: AsyncSession, scope: Scope, lead_id: uuid.UUID, *, for_update: bool = False
) -> ExhibitorLead:
    lead = await repo.get_lead(session, scope, lead_id, for_update=for_update)
    if lead is None:
        raise NotFound("Exhibitor lead not found.")
    return lead


async def _save(
    session: AsyncSession, lead: ExhibitorLead, changes: dict[str, Any], action: str
) -> ExhibitorLead:
    before = audit.snapshot(lead, AUDIT_FIELDS)
    for key, value in changes.items():
        setattr(lead, key, value)
    lead.updated_by = current_actor_id()
    await _flush(session, lead)
    await audit.record(
        session,
        entity_type=ENTITY,
        entity_id=lead.id,
        action=action,
        before=before,
        after=audit.snapshot(lead, AUDIT_FIELDS),
        edition_id=lead.edition_id,
    )
    return lead


async def _check_owner(
    session: AsyncSession, edition_id: uuid.UUID, owner_id: uuid.UUID | None
) -> None:
    if owner_id is None:
        return
    eligible = await identity_service.eligible_users(session, edition_id, OWNER_PERMISSION)
    if owner_id not in {u.id for u, _ in eligible}:
        raise ValidationFailed(
            fields={"lead_owner_id": "Not an active user who can work exhibitor leads here."}
        )


async def lead_owners(
    session: AsyncSession, ctx: AuthContext, edition_id: uuid.UUID
) -> LeadOwnersOut:
    scope = ctx.scope_for(edition_id)
    eligible = await identity_service.eligible_users(session, edition_id, OWNER_PERMISSION)
    return LeadOwnersOut(
        owners=[LeadOwnerOut(id=u.id, full_name=u.full_name, email=u.email) for u, _ in eligible],
        can_assign=scope.full_access,
    )


async def create_lead(
    session: AsyncSession, ctx: AuthContext, data: ExhibitorLeadCreateIn
) -> ExhibitorLeadOut:
    """Create an exhibitor lead in stage LEAD; callers without edition-wide access own it."""
    scope = ctx.scope_for(data.edition_id)
    await exhibitions_service.ensure_writable(session, data.edition_id)
    values = _normalize(data.model_dump(exclude={"edition_id"}))
    if not scope.full_access:
        # Otherwise the creator could not see the lead they just made.
        if values["lead_owner_id"] not in (None, ctx.user.id):
            raise PermissionDenied("Only edition-wide access may assign another owner.")
        values["lead_owner_id"] = ctx.user.id
    else:
        await _check_owner(session, data.edition_id, values["lead_owner_id"])
    await _raise_if_duplicate(session, data.edition_id, values["email_normalized"], None)
    actor = current_actor_id()
    lead = ExhibitorLead(
        edition_id=data.edition_id,
        stage=SalesStage.LEAD,
        created_by=actor,
        updated_by=actor,
        **values,
    )
    await _flush(session, lead)
    await audit.record(
        session,
        entity_type=ENTITY,
        entity_id=lead.id,
        action="create",
        after=audit.snapshot(lead, AUDIT_FIELDS),
        edition_id=lead.edition_id,
    )
    return await _out(session, lead)


async def copy_leads(session: AsyncSession, ctx: AuthContext, data: LeadCopyIn) -> LeadCopyOut:
    """Copy leads of another edition into this one as new leads in stage LEAD, whatever their
    stage there, e.g. to invite last year's companies again (owner request 2026-11-26). No
    lead_ids copies every lead of that edition the caller can see. Only the company and contact
    go across: the booth, quotations, contract, payments, and orders stay with the old edition.
    The lead owner stays when they can still own leads here. An email already in this edition
    is skipped."""
    target = ctx.scope_for(data.edition_id)
    source = ctx.scope_for(data.source_edition_id, "exhibitor_lead.read")
    await exhibitions_service.ensure_writable(session, data.edition_id)
    leads = await repo.leads_by_ids(session, source, data.lead_ids)
    if data.lead_ids is not None and len(leads) != len(set(data.lead_ids)):
        raise NotFound("Exhibitor lead not found.")
    eligible = {
        u.id
        for u, _ in await identity_service.eligible_users(
            session, data.edition_id, OWNER_PERMISSION
        )
    }
    actor = current_actor_id()
    copied, skipped, taken = 0, [], set()
    for old in leads:
        if old.email_normalized in taken or await repo.email_taken(
            session, data.edition_id, old.email_normalized, None
        ):
            skipped.append(
                LeadCopySkippedOut(
                    lead_id=old.id,
                    company_name=old.company_name,
                    email=old.email,
                    reason="Email already used in this edition.",
                )
            )
            continue
        taken.add(old.email_normalized)
        owner = old.lead_owner_id if old.lead_owner_id in eligible else None
        if not target.full_access:
            owner = ctx.user.id  # as in create_lead: the copier must see what they made
        lead = ExhibitorLead(
            edition_id=data.edition_id,
            stage=SalesStage.LEAD,
            lead_owner_id=owner,
            created_by=actor,
            updated_by=actor,
            **{field: getattr(old, field) for field in _COPY_FIELDS},
        )
        await _flush(session, lead)
        await contacts.copy_contacts(session, old, lead)
        await audit.record(
            session,
            entity_type=ENTITY,
            entity_id=lead.id,
            action="copy",
            after=audit.snapshot(lead, AUDIT_FIELDS) | {"copied_from": str(old.id)},
            edition_id=lead.edition_id,
        )
        copied += 1
    return LeadCopyOut(copied=copied, skipped=skipped)


async def list_leads(
    session: AsyncSession, ctx: AuthContext, params: ExhibitorLeadListParams
) -> Page[ExhibitorLeadOut]:
    """Exhibitor leads of one edition inside the caller's scope, filtered and paginated."""
    scope = ctx.scope_for(params.edition_id)
    rows, total = await repo.list_leads(session, scope, params)
    items = []
    for lead, owner, booth_code in rows:
        item = ExhibitorLeadOut.model_validate(lead)
        item.lead_owner_name = owner
        item.booth_code = booth_code
        items.append(item)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


async def get_lead(session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID) -> ExhibitorLeadOut:
    """One exhibitor lead inside the caller's scope."""
    scope = await _scope_for_lead(session, ctx, lead_id)
    return await _out(session, await _get(session, scope, lead_id))


async def update_lead(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: ExhibitorLeadUpdateIn
) -> ExhibitorLeadOut:
    """Edit lead fields (not the stage) with optimistic locking."""
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id, for_update=True)
    check_version(lead.version, data.version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    changes = _normalize(data.model_dump(exclude_unset=True, exclude={"version"}))
    if (
        "lead_owner_id" in changes
        and changes["lead_owner_id"] != lead.lead_owner_id
        and not scope.full_access
    ):
        raise PermissionDenied("Only edition-wide access may change the owner.")
    if "lead_owner_id" in changes and changes["lead_owner_id"] != lead.lead_owner_id:
        await _check_owner(session, lead.edition_id, changes["lead_owner_id"])
    if "email_normalized" in changes:
        await _raise_if_duplicate(session, lead.edition_id, changes["email_normalized"], lead.id)
    return await _out(session, await _save(session, lead, changes, "update"))


def _stage_changes(lead: ExhibitorLead, data: StageChangeIn) -> dict[str, Any]:
    target = SalesStage(data.stage)
    if not can_move(SalesStage(lead.stage), target):
        raise ValidationFailed(
            f"Cannot move from {lead.stage} to {target}.", code="INVALID_STAGE_TRANSITION"
        )
    if target is SalesStage.EXHIBITOR and lead.stage != SalesStage.WON:
        # Only reopening a WON lead; becoming an exhibitor is the convert step.
        raise ValidationFailed("Convert the lead instead.", code="INVALID_STAGE_TRANSITION")
    changes: dict[str, Any] = {"stage": target, "lost_reason": None}
    if target is SalesStage.OPPORTUNITY:
        changes["qualified_at"] = lead.qualified_at or datetime.now(UTC)
    elif target not in BOOTH_STAGES:
        # A booth is held only by an opportunity or an exhibitor; leaving them releases it.
        changes |= {
            "booth_id": None,
            "booth_assigned_at": None,
            "booth_price": None,
            "booth_price_currency": None,
        }
    if target is SalesStage.LOST:
        reason = clean_text(data.lost_reason)
        if reason is None:
            raise ValidationFailed(fields={"lost_reason": "Required when the lead is lost."})
        changes["lost_reason"] = reason
    return changes


async def change_stage(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: StageChangeIn
) -> ExhibitorLeadOut:
    """Move a lead between LEAD, OPPORTUNITY and LOST, or an exhibitor to WON and back
    (rules.STAGE_TRANSITIONS)."""
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id, for_update=True)
    check_version(lead.version, data.version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    lead = await _save(session, lead, _stage_changes(lead, data), "stage_change")
    return await _out(session, lead)


async def activity(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> list[AuditLogOut]:
    """Audit timeline of a lead, for anyone who can read the lead."""
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id)
    return await audit_service.entity_timeline(session, lead.edition_id, ENTITY, lead.id)


async def assign_booth(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: BoothAssignIn
) -> ExhibitorLeadOut:
    """Hold, move, reprice, or release the booth of an opportunity (an exhibitor moves only).

    A booth typed in (new_booth) is added to the booth list first, so it is still sold once.
    The agreed price starts at the booth's list price; staff may set another one.
    """
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id, for_update=True)
    check_version(lead.version, data.version)
    edition = await exhibitions_service.ensure_writable(session, lead.edition_id)
    target = data.booth_id
    unchanged_price = data.price is None or data.price == lead.booth_price
    if data.new_booth is None and target == lead.booth_id and (target is None or unchanged_price):
        return await _out(session, lead)
    if SalesStage(lead.stage) not in BOOTH_STAGES:
        raise ValidationFailed(
            "Only an opportunity can hold a booth.", code="BOOTH_NEEDS_OPPORTUNITY"
        )
    if target is None and data.new_booth is None and lead.stage in EXHIBITOR_STAGES:
        raise ValidationFailed("An exhibitor keeps a booth; move it instead.")
    contract = await repo.get_contract(session, lead.id, for_update=True)
    if contract is not None and contract.status == ContractStatus.SIGNED:
        raise Conflict("The contract is signed; the booth cannot change.", code="CONTRACT_SIGNED")
    booth: Booth | None = None
    if data.new_booth is not None:
        try:
            _require_booth_manager(ctx, lead.edition_id)
        except NotFound as e:  # the lead is visible; only adding booths is not allowed
            raise PermissionDenied() from e
        actor = current_actor_id()
        booth = Booth(
            edition_id=lead.edition_id,
            currency=edition.default_currency,
            is_active=True,
            created_by=actor,
            updated_by=actor,
            **_clean_booth(data.new_booth.model_dump()),
        )
        await _save_booth(session, booth, None)
        target = booth.id
    elif target is not None:
        # Locking the booth row makes two assignments of one booth wait for each other.
        booth = await repo.get_booth(session, target, for_update=True)
        if booth is None or booth.edition_id != lead.edition_id:
            raise NotFound("Booth not found.")
        if not booth.is_active:
            raise ValidationFailed("This booth is inactive.", code="BOOTH_INACTIVE")
        holder = await repo.booth_holder(session, booth.id)
        if holder is not None and holder[0] != lead.id:
            raise BoothTaken()
    # A price typed in is in the currency the form shows: the agreed one for the same booth
    # (an accepted quotation's may differ from the booth's), else the booth's own.
    price: Decimal | None = None
    currency: str | None = None
    if booth is None:
        pass
    elif booth.id == lead.booth_id and lead.booth_price is not None:
        price = data.price if data.price is not None else lead.booth_price
        currency = lead.booth_price_currency or booth.currency
    elif data.price is not None:
        price, currency = data.price, booth.currency
    else:
        # An accepted quotation for this booth (or for no booth in particular) sets the price.
        accepted = await accepted_quotation(session, lead.id)
        if accepted is not None and accepted.booth_id in (None, booth.id):
            price, currency = accepted.gross_amount, accepted.currency
        else:
            price, currency = booth.price, booth.currency
    changes: dict[str, Any] = {
        "booth_id": target,
        "booth_price": price,
        "booth_price_currency": currency,
    }
    if target != lead.booth_id:
        changes["booth_assigned_at"] = datetime.now(UTC) if target else None
    lead = await _save(session, lead, changes, "booth_change")
    if contract is not None and price is not None and currency is not None:
        await _reprice_contract(session, contract, price, currency)
    return await _out(session, lead)


def _retotal(contract: ExhibitorContract) -> None:
    """Total = price - discount + VAT - PPh, the VAT (if any) on the quotation's tax base and
    the PPh (if any) on the price less the discount."""
    cost = contract.booth_price - contract.discount_amount
    contract.vat_amount = money(
        cost
        * Decimal(contract.vat_base_num)
        / Decimal(contract.vat_base_den)
        * contract.vat_rate
        / Decimal(100)
    )
    contract.pph_amount = money(cost * contract.pph_rate / Decimal(100))
    contract.total_amount = cost + contract.vat_amount - contract.pph_amount


async def accepted_quotation(
    session: AsyncSession, lead_id: uuid.UUID
) -> ExhibitorQuotation | None:
    return await session.scalar(
        select(ExhibitorQuotation).where(
            ExhibitorQuotation.exhibitor_lead_id == lead_id,
            ExhibitorQuotation.status == QuotationStatus.ACCEPTED,
        )
    )


def _take_quotation(contract: ExhibitorContract, q: ExhibitorQuotation) -> None:
    # A rounded total's change goes into the price; the VAT and the total are the quotation's
    # own, since staff may have typed them in (owner request 2026-12-06).
    contract.booth_price = q.gross_amount + q.rounding_amount
    contract.discount_amount = q.discount_amount
    contract.vat_rate = q.vat_rate
    contract.vat_base_num = q.vat_base_num
    contract.vat_base_den = q.vat_base_den
    contract.currency = q.currency
    contract.payment_terms = list(q.terms)
    contract.quotation_id = q.id
    contract.vat_amount = q.vat_amount
    contract.pph_rate = q.pph_rate
    contract.pph_amount = q.pph_amount
    contract.total_amount = q.total_amount


async def apply_accepted_quotation(
    session: AsyncSession, lead: ExhibitorLead, q: ExhibitorQuotation
) -> None:
    """After a quotation is accepted: the lead holds its booth (when it can hold one) at the
    quotation's price, and a DRAFT contract takes the quotation's amounts and terms."""
    contract = await repo.get_contract(session, lead.id, for_update=True)
    if contract is not None and contract.status == ContractStatus.SIGNED:
        raise Conflict("The contract is signed; reopen it first.", code="CONTRACT_SIGNED")
    changes: dict[str, Any] = {}
    if (
        q.booth_id is not None
        and q.booth_id != lead.booth_id
        and SalesStage(lead.stage) in BOOTH_STAGES
    ):
        booth = await repo.get_booth(session, q.booth_id, for_update=True)
        if booth is None or not booth.is_active:
            raise ValidationFailed(
                "The quotation's booth is no longer available.", code="BOOTH_INACTIVE"
            )
        holder = await repo.booth_holder(session, booth.id)
        if holder is not None and holder[0] != lead.id:
            raise BoothTaken()
        changes |= {"booth_id": booth.id, "booth_assigned_at": datetime.now(UTC)}
    if changes.get("booth_id") or lead.booth_id is not None:
        changes |= {"booth_price": q.gross_amount, "booth_price_currency": q.currency}
    if changes:
        await _save(session, lead, changes, "quotation_accepted")
    if contract is not None:
        before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
        _take_quotation(contract, q)
        contract.updated_by = current_actor_id()
        await session.flush()
        await audit.record(
            session,
            entity_type=CONTRACT_ENTITY,
            entity_id=contract.id,
            action="quotation",
            before=before,
            after=audit.snapshot(contract, CONTRACT_AUDIT_FIELDS),
            edition_id=contract.edition_id,
        )


async def _reprice_contract(
    session: AsyncSession, contract: ExhibitorContract, price: Decimal, currency: str
) -> None:
    """A DRAFT contract follows its exhibitor's booth price; the discount is kept where it fits."""
    before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    contract.booth_price = price
    contract.discount_amount = min(contract.discount_amount, price)
    contract.currency = currency
    _retotal(contract)
    contract.updated_by = current_actor_id()
    await session.flush()
    after = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    if after == before:
        return
    await audit.record(
        session,
        entity_type=CONTRACT_ENTITY,
        entity_id=contract.id,
        action="reprice",
        before=before,
        after=after,
        edition_id=contract.edition_id,
    )


# --- booths ------------------------------------------------------------------------------

BOOTH_ENTITY = "booth"
BOOTH_AUDIT_FIELDS = ("code", "hall", "area_sqm", "price", "currency", "is_active", "notes")
_BOOTH_REQUIRED = ("code", "area_sqm", "price", "currency", "is_active")


def _booth_out(booth: Booth, holder: tuple[uuid.UUID, str] | None, show_holder: bool) -> BoothOut:
    out = BoothOut.model_validate(booth)
    out.is_available = holder is None
    if holder is not None and show_holder:
        out.exhibitor_lead_id, out.exhibitor_company_name = holder
    return out


def _require_booth_manager(ctx: AuthContext, edition_id: uuid.UUID) -> None:
    if not ctx.scope_for(edition_id, "booth.manage").full_access:
        raise PermissionDenied()


def _clean_booth(values: dict[str, Any]) -> dict[str, Any]:
    out = {k: clean_text(v) if k in ("code", "hall", "notes") else v for k, v in values.items()}
    missing = {k: "Required." for k in _BOOTH_REQUIRED if k in out and out[k] is None}
    if missing:
        raise ValidationFailed(fields=missing)
    return out


async def _save_booth(session: AsyncSession, booth: Booth, before: dict[str, Any] | None) -> None:
    await _flush(session, booth)
    await audit.record(
        session,
        entity_type=BOOTH_ENTITY,
        entity_id=booth.id,
        action="create" if before is None else "update",
        before=before,
        after=audit.snapshot(booth, BOOTH_AUDIT_FIELDS),
        edition_id=booth.edition_id,
    )


async def list_booths(
    session: AsyncSession, ctx: AuthContext, params: BoothListParams
) -> Page[BoothOut]:
    """Booths of an edition with availability; holders only for edition-wide access."""
    scopes = []
    for permission in ("booth.manage", "exhibitor_lead.read"):
        try:
            scopes.append(ctx.scope_for(params.edition_id, permission))
        except NotFound:
            continue
    if not scopes:
        raise NotFound("Edition not found.", code="EDITION_NOT_FOUND")
    show_holder = any(s.full_access for s in scopes)
    rows, total = await repo.list_booths(session, params.edition_id, params)
    items = [
        _booth_out(booth, (lead_id, company) if lead_id and company else None, show_holder)
        for booth, lead_id, company in rows
    ]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


async def create_booth(session: AsyncSession, ctx: AuthContext, data: BoothCreateIn) -> BoothOut:
    """Add a booth to an edition; currency defaults to the edition's."""
    _require_booth_manager(ctx, data.edition_id)
    edition = await exhibitions_service.ensure_writable(session, data.edition_id)
    values = data.model_dump(exclude={"edition_id"})
    values["currency"] = values["currency"] or edition.default_currency
    values["is_active"] = True if values["is_active"] is None else values["is_active"]
    actor = current_actor_id()
    booth = Booth(
        edition_id=data.edition_id, created_by=actor, updated_by=actor, **_clean_booth(values)
    )
    await _save_booth(session, booth, None)
    return _booth_out(booth, None, True)


async def update_booth(
    session: AsyncSession, ctx: AuthContext, booth_id: uuid.UUID, data: BoothUpdateIn
) -> BoothOut:
    """Edit a booth; a booth held by a lead cannot be deactivated."""
    booth = await repo.get_booth(session, booth_id, for_update=True)
    if booth is None:
        raise NotFound("Booth not found.")
    try:
        _require_booth_manager(ctx, booth.edition_id)
    except NotFound as e:
        raise NotFound("Booth not found.") from e
    check_version(booth.version, data.version)
    await exhibitions_service.ensure_writable(session, booth.edition_id)
    changes = _clean_booth(data.model_dump(exclude_unset=True, exclude={"version"}))
    holder = await repo.booth_holder(session, booth.id)
    if changes.get("is_active") is False and holder is not None:
        raise Conflict("Release the booth before deactivating it.", code="BOOTH_IN_USE")
    before = audit.snapshot(booth, BOOTH_AUDIT_FIELDS)
    for key, value in changes.items():
        setattr(booth, key, value)
    booth.updated_by = current_actor_id()
    await _save_booth(session, booth, before)
    return _booth_out(booth, holder, True)


# --- convert and portal invitations ----------------------------------------------------

CONTRACT_ENTITY = "exhibitor_contract"
CONTRACT_AUDIT_FIELDS = (
    "contract_number", "pic_salutation", "pic_name", "pic_job_title", "pic_phone",
    "company_address", "tax_id_type", "tax_id",
    "tax_id_file_name", "booth_price",
    "discount_amount", "vat_amount", "pph_amount", "total_amount", "currency", "status",
    "signed_at", "signed_file_name", "quotation_id",
)  # fmt: skip
ACCOUNT_ENTITY = "exhibitor_account"
ACCOUNT_AUDIT_FIELDS = ("email", "is_active", "activated_at")


def portal_url(path: str) -> str:
    """Portal on its own host in production, under /exhibitor on the desk host otherwise."""
    s = get_settings()
    base = s.portal_base_url.rstrip("/") or f"{s.public_base_url.rstrip('/')}/exhibitor"
    return f"{base}/{path.lstrip('/')}"


def _issue_invitation(account: ExhibitorAccount) -> InvitationOut:
    """New single-use link; any earlier link of the account stops working. On an account with a
    password the link resets it (known-gaps F6: no email needed, staff send it)."""
    s = get_settings()
    reset = account.password_hash is not None
    token = new_token()
    ttl = s.portal_reset_ttl_seconds if reset else s.portal_invite_ttl_seconds
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    account.invite_token_hash = sha256_hex(token)
    account.invite_expires_at = expires_at
    return InvitationOut(
        url=portal_url(f"accept-invite?token={token}"),
        expires_at=expires_at,
        purpose="PASSWORD_RESET" if reset else "INVITATION",
    )


async def _account_for(
    session: AsyncSession, lead: ExhibitorLead
) -> tuple[ExhibitorAccount, InvitationOut]:
    """The lead's portal account by email: reused across editions, created on first convert.
    Always with a new link: an account that already has a password gets a password reset link,
    so a returning exhibitor who forgot it can get back in (owner request 2026-11-26)."""
    account = await repo.account_by_email(session, lead.email_normalized, for_update=True)
    if account is not None and not account.is_active:
        raise Conflict("The portal account of this email is deactivated.", code="ACCOUNT_INACTIVE")
    created = account is None
    if account is None:
        actor = current_actor_id()
        account = ExhibitorAccount(
            email=lead.email,
            email_normalized=lead.email_normalized,
            is_active=True,
            created_by=actor,
            updated_by=actor,
        )
    invitation = _issue_invitation(account)
    try:
        async with session.begin_nested():
            session.add(account)
            await session.flush()
    except IntegrityError as e:
        # Two editions converting the same email at once; the retry finds the account.
        raise Conflict("Try again.", code="ACCOUNT_CREATED_CONCURRENTLY") from e
    await audit.record(
        session,
        entity_type=ACCOUNT_ENTITY,
        entity_id=account.id,
        action="create"
        if created
        else "invite"
        if invitation.purpose == "INVITATION"
        else "password_link",
        after=audit.snapshot(account, ACCOUNT_AUDIT_FIELDS)
        | {"invite_expires_at": invitation.expires_at},
    )
    return account, invitation


async def convert(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: ConvertIn
) -> ConvertOut:
    """Opportunity with a booth becomes an exhibitor: portal account, DRAFT contract."""
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id, for_update=True)
    check_version(lead.version, data.version)
    edition = await exhibitions_service.ensure_writable(session, lead.edition_id)
    if not can_move(SalesStage(lead.stage), SalesStage.EXHIBITOR):
        raise ValidationFailed(
            f"Cannot convert a lead in stage {lead.stage}.", code="INVALID_STAGE_TRANSITION"
        )
    if lead.booth_id is None:
        raise ValidationFailed("Assign a booth before converting.", code="BOOTH_REQUIRED")
    booth = await repo.get_booth(session, lead.booth_id)
    assert booth is not None  # noqa: S101 - FK
    # The agreed price; the list price only for a lead held before migration 0035 filled it.
    if lead.booth_price is not None:
        price, currency = lead.booth_price, lead.booth_price_currency or booth.currency
    else:
        price, currency = booth.price, booth.currency
    account, invitation = await _account_for(session, lead)
    now = datetime.now(UTC)
    lead = await _save(
        session,
        lead,
        {"stage": SalesStage.EXHIBITOR, "converted_at": now, "exhibitor_account_id": account.id},
        "convert",
    )
    number = await repo.next_contract_number(session, lead.edition_id)
    actor = current_actor_id()
    contract = ExhibitorContract(
        edition_id=lead.edition_id,
        exhibitor_lead_id=lead.id,
        contract_number=f"{edition.code}-C-{number:04d}",
        # The exhibitor checks these in the portal's Application and Contract Form.
        company_address=lead.address,
        pic_salutation=lead.salutation,
        pic_name=lead.contact_name,
        pic_job_title=lead.job_title,
        pic_phone=lead.phone,
        booth_price=price,
        discount_amount=0,
        total_amount=price,
        currency=currency,
        status=ContractStatus.DRAFT,
        created_by=actor,
        updated_by=actor,
    )
    # An accepted quotation sets the price, discount, VAT, and terms (decision Q9).
    accepted = await accepted_quotation(session, lead.id)
    if accepted is not None:
        _take_quotation(contract, accepted)
    session.add(contract)
    await session.flush()
    await audit.record(
        session,
        entity_type=CONTRACT_ENTITY,
        entity_id=contract.id,
        action="create",
        after=audit.snapshot(contract, CONTRACT_AUDIT_FIELDS),
        edition_id=contract.edition_id,
    )
    assert contract.contract_number is not None  # noqa: S101 - set above
    return ConvertOut(
        lead=await _out(session, lead),
        contract_number=contract.contract_number,
        invitation=invitation,
    )


async def _lead_account(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, *, for_update: bool = False
) -> tuple[ExhibitorLead, ExhibitorAccount]:
    scope = await _scope_for_lead(session, ctx, lead_id)
    lead = await _get(session, scope, lead_id)
    if lead.exhibitor_account_id is None:
        raise ValidationFailed("Convert the lead first.", code="NOT_AN_EXHIBITOR")
    account = await repo.get_account(session, lead.exhibitor_account_id, for_update=for_update)
    assert account is not None  # noqa: S101 - FK
    return lead, account


def _account_out(account: ExhibitorAccount) -> PortalAccountOut:
    return PortalAccountOut(
        email=account.email,
        is_active=account.is_active,
        has_password=account.password_hash is not None,
        activated_at=account.activated_at,
        last_login_at=account.last_login_at,
        link_expires_at=account.invite_expires_at,
    )


async def reissue_invitation(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> InvitationOut:
    """New link: an invitation while the account has no password, a password reset after."""
    lead, account = await _lead_account(session, ctx, lead_id, for_update=True)
    if not account.is_active:
        raise Conflict("The portal account is deactivated.", code="ACCOUNT_INACTIVE")
    invitation = _issue_invitation(account)
    account.updated_by = current_actor_id()
    await session.flush()
    await audit.record(
        session,
        entity_type=ACCOUNT_ENTITY,
        entity_id=account.id,
        action="invite" if invitation.purpose == "INVITATION" else "password_link",
        after={"invite_expires_at": invitation.expires_at},
        edition_id=lead.edition_id,
    )
    return invitation


async def get_portal_account(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> PortalAccountOut:
    return _account_out((await _lead_account(session, ctx, lead_id))[1])


async def set_portal_account_active(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: PortalAccountUpdateIn
) -> PortalAccountOut:
    """Disable or enable the account (known-gaps F7). It is shared by every edition of the
    exhibitor, so disabling closes the portal for all of them and ends its sessions at once."""
    lead, account = await _lead_account(session, ctx, lead_id, for_update=True)
    if account.is_active == data.is_active:
        return _account_out(account)
    before = audit.snapshot(account, ACCOUNT_AUDIT_FIELDS)
    account.is_active = data.is_active
    if not data.is_active:
        # An open link must not bring a disabled account back.
        account.invite_token_hash = None
        account.invite_expires_at = None
    account.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(account)
    await audit.record(
        session,
        entity_type=ACCOUNT_ENTITY,
        entity_id=account.id,
        action="activate_account" if data.is_active else "deactivate_account",
        before=before,
        after=audit.snapshot(account, ACCOUNT_AUDIT_FIELDS),
        edition_id=lead.edition_id,
    )
    if not data.is_active:
        await sessions.destroy_all_for_user(account.id, sessions.PORTAL)
    return _account_out(account)


# --- contract ------------------------------------------------------------------------------
# Shared by the staff routes and the portal; callers pass a lead they are allowed to see.

PDF_MIME = "application/pdf"
_CONTRACT_TEXT_FIELDS = ("pic_name", "pic_job_title", "pic_phone", "company_address", "tax_id")
# Company details of the Application and Contract Form that live on the lead.
_FORM_LEAD_FIELDS = (
    "country", "city", "post_code", "notification_email", "website", "intended_exhibits",
)  # fmt: skip
_REQUIRED_TO_SIGN = ("pic_name", "company_address")
# The exhibitor signs only with an ID on file; staff uploading a copy they got by email may not
# have it yet (owner request 2026-11-18).
_REQUIRED_TO_SIGN_IN_PORTAL = ("tax_id_type", "tax_id", "tax_id_file_key")
_TAX_ID_KINDS = (".pdf", ".jpg", ".jpeg", ".png")


async def _contract_of(
    session: AsyncSession, lead: ExhibitorLead, *, for_update: bool = False
) -> ExhibitorContract:
    contract = await repo.get_contract(session, lead.id, for_update=for_update)
    if contract is None:
        raise NotFound("This exhibitor lead has no contract.")
    return contract


async def _contract_out(
    session: AsyncSession, lead: ExhibitorLead, contract: ExhibitorContract
) -> ContractOut:
    out = ContractOut.model_validate(contract)
    out.has_tax_id_file = contract.tax_id_file_key is not None
    out.company_name = lead.company_name
    out.booth_code = await repo.booth_code(session, lead.booth_id)
    q = (
        await session.get(ExhibitorQuotation, contract.quotation_id)
        if contract.quotation_id is not None
        else None
    )
    if q is not None:
        out.quotation_number = q.number
    out.form = await _form_out(session, lead, q)
    return out


async def _form_out(
    session: AsyncSession, lead: ExhibitorLead, q: ExhibitorQuotation | None
) -> ContractFormOut:
    form = ContractFormOut(
        email=lead.email,
        notification_email=lead.notification_email,
        website=lead.website,
        intended_exhibits=lead.intended_exhibits,
        country=lead.country,
        city=lead.city,
        post_code=lead.post_code,
    )
    if q is not None:
        form.stand_type = q.stand_type
        form.stand_label = stand_label(StandType(q.stand_type))
        form.width_m, form.length_m, form.area_sqm = q.width_m, q.length_m, q.area_sqm
        form.stand_rate, form.raw_rate, form.includes = q.stand_rate, q.raw_rate, q.includes
        form.discounts = [
            FormDiscountOut(
                label=str(d.get("label") or "Discount"),
                percent=d.get("percent"),
                amount=d["amount"],
            )
            for d in q.discounts or []
        ]
    elif lead.booth_id is not None:
        booth = await repo.get_booth(session, lead.booth_id)
        if booth is not None:
            form.area_sqm = booth.area_sqm
    return form


async def _writable_draft(
    session: AsyncSession, lead: ExhibitorLead, version: int
) -> ExhibitorContract:
    contract = await _contract_of(session, lead, for_update=True)
    check_version(contract.version, version)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    if contract.status == ContractStatus.SIGNED:
        raise Conflict("The contract is signed and can no longer change.", code="CONTRACT_SIGNED")
    return contract


async def _record_contract(
    session: AsyncSession,
    contract: ExhibitorContract,
    action: str,
    before: dict[str, Any],
    portal_account_id: uuid.UUID | None,
) -> None:
    after = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    if after == before:
        return
    # Portal actors are not users; the account goes into the entry instead.
    extra = {"portal_account_id": portal_account_id} if portal_account_id else {}
    await audit.record(
        session,
        entity_type=CONTRACT_ENTITY,
        entity_id=contract.id,
        action=action,
        before=before,
        after=after | extra,
        edition_id=contract.edition_id,
    )


async def view_contract(session: AsyncSession, lead: ExhibitorLead) -> ContractOut:
    return await _contract_out(session, lead, await _contract_of(session, lead))


async def fill_contract(
    session: AsyncSession,
    lead: ExhibitorLead,
    changes: dict[str, Any],
    version: int,
    portal_account_id: uuid.UUID | None = None,
) -> ContractOut:
    """Edit a DRAFT contract. A booth price or discount recomputes the total."""
    contract = await _writable_draft(session, lead, version)
    before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    for key in _CONTRACT_TEXT_FIELDS:
        if key in changes:
            setattr(contract, key, clean_text(changes[key]))
    if "pic_salutation" in changes:
        contract.pic_salutation = changes["pic_salutation"]
    if "pic_phone" in changes and contract.pic_phone is not None:
        try:
            normalize_phone(contract.pic_phone, None)
        except NormalizationError as e:
            raise ValidationFailed(fields={"pic_phone": str(e)}) from e
    lead_changes = {k: changes[k] for k in _FORM_LEAD_FIELDS if k in changes}
    if "company_address" in changes:
        lead_changes["address"] = changes["company_address"]
    lead_changes = {k: v for k, v in _normalize(lead_changes).items() if getattr(lead, k) != v}
    if lead_changes:
        await _save(session, lead, lead_changes, "contract_form")
    if "tax_id_type" in changes:
        contract.tax_id_type = changes["tax_id_type"]
    if contract.tax_id and contract.tax_id_type:
        problem = tax_id_problem(contract.tax_id_type, contract.tax_id)
        if problem and ("tax_id" in changes or "tax_id_type" in changes):
            raise ValidationFailed(fields={"tax_id": problem})
    if changes.get("booth_price") is not None:
        # Staff only (ContractUpdateIn); the lead keeps the same agreed price.
        contract.booth_price = changes["booth_price"]
        lead.booth_price = contract.booth_price
        lead.booth_price_currency = contract.currency
    if "discount_amount" in changes or changes.get("booth_price") is not None:
        discount = changes.get("discount_amount", contract.discount_amount) or Decimal(0)
        if discount > contract.booth_price:
            raise ValidationFailed(fields={"discount_amount": "Cannot exceed the booth price."})
        contract.discount_amount = discount
        _retotal(contract)
    contract.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(contract)
    await _record_contract(session, contract, "update", before, portal_account_id)
    return await _contract_out(session, lead, contract)


# Extension -> (MIME, leading magic bytes).
_FILE_KINDS = {
    ".pdf": (PDF_MIME, b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}


def _check_upload(
    file_name: str, content_type: str | None, data: bytes, allowed: tuple[str, ...]
) -> str:
    """Extension, MIME, magic bytes, size (BACKEND_RULES/security-permissions.md "Uploads").
    Returns the extension, which is all that is kept of the uploader's name in the object key.
    """
    ext = PurePosixPath(file_name.lower()).suffix
    kind = _FILE_KINDS.get(ext) if ext in allowed else None
    if kind is None or (content_type and content_type != kind[0]):
        names = "/".join(sorted({e.lstrip(".").upper() for e in allowed} - {"JPEG"}))
        raise ValidationFailed(fields={"file": f"Only {names} files are accepted."})
    if len(data) > get_settings().contract_file_max_bytes:
        raise ValidationFailed(fields={"file": "File is too large."}, code="FILE_TOO_LARGE")
    if not data.startswith(kind[1]):
        raise ValidationFailed(fields={"file": "File content does not match its type."})
    return ext


def _display_name(file_name: str) -> str:
    """The uploader's file name, for display only; never used as a key or a header."""
    name = PurePosixPath(file_name.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable())[-255:] or "signed.pdf"


async def sign_contract(
    session: AsyncSession,
    lead: ExhibitorLead,
    *,
    file_name: str,
    content_type: str | None,
    data: bytes,
    version: int,
    portal_account_id: uuid.UUID | None = None,
) -> ContractOut:
    """Store the signed PDF and mark the contract SIGNED. It is read-only afterwards."""
    contract = await _writable_draft(session, lead, version)
    required = _REQUIRED_TO_SIGN + (_REQUIRED_TO_SIGN_IN_PORTAL if portal_account_id else ())
    missing = {
        ("tax_id_file" if f == "tax_id_file_key" else f): "Required before signing."
        for f in required
        if not getattr(contract, f)
    }
    if missing:
        raise ValidationFailed(
            "Fill in the contract before uploading the signed copy.",
            code="CONTRACT_INCOMPLETE",
            fields=missing,
        )
    _check_upload(file_name, content_type, data, (".pdf",))
    key = new_object_key(".pdf")
    await run_in_threadpool(
        get_storage().put, get_settings().s3_bucket_contracts, key, data, PDF_MIME
    )
    before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    contract.status = ContractStatus.SIGNED
    contract.signed_at = datetime.now(UTC)
    contract.signed_file_key = key
    contract.signed_file_name = _display_name(file_name)
    contract.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(contract)
    await _record_contract(session, contract, "sign", before, portal_account_id)
    return await _contract_out(session, lead, contract)


async def attach_tax_id_file(
    session: AsyncSession,
    lead: ExhibitorLead,
    *,
    file_name: str,
    content_type: str | None,
    data: bytes,
    version: int,
    portal_account_id: uuid.UUID | None = None,
) -> ContractOut:
    """Photo or scan of the NPWP or KTP card (PDF, JPG, PNG); replaces an earlier one."""
    contract = await _writable_draft(session, lead, version)
    ext = _check_upload(file_name, content_type, data, _TAX_ID_KINDS)
    key = new_object_key(ext)
    await run_in_threadpool(
        get_storage().put, get_settings().s3_bucket_contracts, key, data, _FILE_KINDS[ext][0]
    )
    before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    contract.tax_id_file_key = key
    contract.tax_id_file_name = _display_name(file_name)
    contract.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(contract)
    await _record_contract(session, contract, "attach_tax_id", before, portal_account_id)
    return await _contract_out(session, lead, contract)


async def tax_id_file(
    session: AsyncSession, lead: ExhibitorLead
) -> tuple[Iterator[bytes], str, str]:
    """(chunks, download name, MIME) of the ID card. Private: the owner and staff only."""
    contract = await _contract_of(session, lead)
    if contract.tax_id_file_key is None:
        raise NotFound("No NPWP or KTP card is attached.")
    try:
        chunks = await run_in_threadpool(
            get_storage().stream, get_settings().s3_bucket_contracts, contract.tax_id_file_key
        )
    except FileNotFoundError as e:
        raise NotFound("The card file is no longer available.") from e
    ext = PurePosixPath(contract.tax_id_file_key).suffix
    kind = (contract.tax_id_type or "tax-id").lower()
    return chunks, f"{kind}-{lead.id}{ext}", _FILE_KINDS[ext][0]


async def staff_tax_id_file(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> tuple[Iterator[bytes], str, str]:
    return await tax_id_file(session, await _staff_lead(session, ctx, lead_id))


async def signed_copy(session: AsyncSession, lead: ExhibitorLead) -> tuple[Iterator[bytes], str]:
    """(chunks, download name) of the signed PDF, streamed through the API."""
    contract = await _contract_of(session, lead)
    if contract.signed_file_key is None:
        raise NotFound("The contract has no signed copy yet.")
    try:
        chunks = await run_in_threadpool(
            get_storage().stream, get_settings().s3_bucket_contracts, contract.signed_file_key
        )
    except FileNotFoundError as e:
        raise NotFound("The signed copy is no longer available.") from e
    number = re.sub(r"[^A-Za-z0-9._-]", "_", contract.contract_number or str(contract.id))
    return chunks, f"{number}-signed.pdf"


async def _staff_lead(session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID) -> ExhibitorLead:
    scope = await _scope_for_lead(session, ctx, lead_id)
    return await _get(session, scope, lead_id)


async def get_contract(session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID) -> ContractOut:
    return await view_contract(session, await _staff_lead(session, ctx, lead_id))


async def contract_form(session: AsyncSession, lead: ExhibitorLead) -> tuple[bytes, str]:
    """(PDF bytes, download name) of the Application and Contract Form, as the contract is now."""
    contract = await _contract_of(session, lead)
    edition = await exhibitions_service.get_edition_by_id(session, lead.edition_id)
    assert edition is not None  # noqa: S101 - FK
    venue = await session.get(Venue, edition.venue_id) if edition.venue_id else None
    booth = await repo.get_booth(session, lead.booth_id) if lead.booth_id else None
    q = (
        await session.get(ExhibitorQuotation, contract.quotation_id)
        if contract.quotation_id is not None
        else None
    )
    data = contract_form_pdf.FormData(
        edition_name=edition.name,
        start_date=edition.start_date,
        end_date=edition.end_date,
        venue=venue.name if venue else None,
        company=lead.company_name,
        contract=contract,
        lead=lead,
        quotation=q,
        booth_code=booth.code if booth else None,
        booth_area=booth.area_sqm if booth else None,
    )
    pdf = await run_in_threadpool(contract_form_pdf.render, data)
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", lead.company_name)
    safe = re.sub(r"\s+", " ", safe).strip()[:100]
    name = f"Application and Contract Form {contract.contract_number or ''}".strip() + ".pdf"
    return pdf, f"{safe} - {name}" if safe else name


async def staff_contract_form(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> tuple[bytes, str]:
    return await contract_form(session, await _staff_lead(session, ctx, lead_id))


async def update_contract(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: ContractUpdateIn
) -> ContractOut:
    changes = data.model_dump(exclude_unset=True, exclude={"version"})
    return await fill_contract(
        session, await _staff_lead(session, ctx, lead_id), changes, data.version
    )


async def upload_signed_contract(
    session: AsyncSession,
    ctx: AuthContext,
    lead_id: uuid.UUID,
    *,
    file_name: str,
    content_type: str | None,
    data: bytes,
    version: int,
) -> ContractOut:
    """Staff upload for an exhibitor who sent the signed copy outside the portal."""
    return await sign_contract(
        session,
        await _staff_lead(session, ctx, lead_id),
        file_name=file_name,
        content_type=content_type,
        data=data,
        version=version,
    )


async def reopen_contract(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: ContractReopenIn
) -> ContractOut:
    """Back to DRAFT after a wrong signed PDF (known-gaps F8). Not while payments are pending or
    verified: they were recorded against the signed total. The old file stays in storage and its
    key in the audit entry."""
    lead = await _staff_lead(session, ctx, lead_id)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    contract = await _contract_of(session, lead, for_update=True)
    check_version(contract.version, data.version)
    if contract.status != ContractStatus.SIGNED:
        raise Conflict("Only a signed contract can be reopened.", code="CONTRACT_NOT_SIGNED")
    reason = clean_text(data.reason)
    if reason is None:
        raise ValidationFailed(fields={"reason": "Say why the contract is reopened."})
    sums = await repo.payment_sums(session, contract.id)
    if sums.get(PaymentStatus.VERIFIED):
        raise Conflict(
            "A contract with verified payments cannot be reopened.",
            code="CONTRACT_HAS_PAYMENTS",
        )
    if sums.get(PaymentStatus.PENDING):
        raise Conflict(
            "Reject the pending payments first: they were recorded against the signed total.",
            code="CONTRACT_HAS_PAYMENTS",
        )
    before = audit.snapshot(contract, CONTRACT_AUDIT_FIELDS)
    old_file = contract.signed_file_key
    contract.status = ContractStatus.DRAFT
    contract.signed_at = None
    contract.signed_file_key = None
    contract.signed_file_name = None
    contract.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(contract)
    await audit.record(
        session,
        entity_type=CONTRACT_ENTITY,
        entity_id=contract.id,
        action="reopen",
        before=before | {"signed_file_key": old_file},
        after=audit.snapshot(contract, CONTRACT_AUDIT_FIELDS) | {"reason": reason},
        edition_id=contract.edition_id,
    )
    return await _contract_out(session, lead, contract)


async def contract_file(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID
) -> tuple[Iterator[bytes], str]:
    return await signed_copy(session, await _staff_lead(session, ctx, lead_id))


# --- payments ------------------------------------------------------------------------------
# Tagging only: staff record what the exhibitor paid and verify it by hand.

PAYMENT_ENTITY = "exhibitor_payment"
PAYMENT_AUDIT_FIELDS = (
    "amount", "paid_on", "method", "reference", "status", "reviewed_by", "reviewed_at",
    "notes", "proof_files",
)  # fmt: skip
_PROOF_KINDS = (".pdf", ".jpg", ".jpeg", ".png")
ZERO = Decimal("0.00")


async def _totals(session: AsyncSession, contract: ExhibitorContract) -> PaymentTotals:
    sums = await repo.payment_sums(session, contract.id)
    total = contract.total_amount if contract.total_amount is not None else ZERO
    verified = sums.get(PaymentStatus.VERIFIED, ZERO)
    return PaymentTotals(
        total_amount=total,
        currency=contract.currency,
        verified_amount=verified,
        pending_amount=sums.get(PaymentStatus.PENDING, ZERO),
        outstanding_amount=max(total - verified, ZERO),
        payment_state=payment_state(total, verified),
    )


async def contract_payment_state(
    session: AsyncSession, contract: ExhibitorContract
) -> PaymentState | None:
    """None until the contract is signed: nothing is owed before that."""
    if contract.status != ContractStatus.SIGNED:
        return None
    return (await _totals(session, contract)).payment_state


def _payment_out(payment: ExhibitorPayment) -> PaymentOut:
    out = PaymentOut.model_validate(payment)
    out.has_proof = bool(payment.proof_files)
    out.proof_names = [f["name"] for f in payment.proof_files]
    return out


async def _payment(
    session: AsyncSession,
    contract: ExhibitorContract,
    payment_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> ExhibitorPayment:
    payment = await repo.get_payment(session, contract.id, payment_id, for_update=for_update)
    if payment is None:
        raise NotFound("Payment not found.")
    return payment


async def _record_payment(
    session: AsyncSession, payment: ExhibitorPayment, action: str, before: dict[str, Any] | None
) -> None:
    await audit.record(
        session,
        entity_type=PAYMENT_ENTITY,
        entity_id=payment.id,
        action=action,
        before=before,
        after=audit.snapshot(payment, PAYMENT_AUDIT_FIELDS),
        edition_id=payment.edition_id,
    )


async def list_payments(session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID) -> PaymentsOut:
    contract = await _contract_of(session, await _staff_lead(session, ctx, lead_id))
    items = [_payment_out(p) for p in await repo.list_payments(session, contract.id)]
    return PaymentsOut(**(await _totals(session, contract)).model_dump(), items=items)


async def portal_payments(session: AsyncSession, lead: ExhibitorLead) -> PortalPaymentsOut:
    contract = await _contract_of(session, lead)
    items = [
        PortalPaymentOut.model_validate(p) for p in await repo.list_payments(session, contract.id)
    ]
    return PortalPaymentsOut(**(await _totals(session, contract)).model_dump(), items=items)


async def record_payment(
    session: AsyncSession, ctx: AuthContext, lead_id: uuid.UUID, data: PaymentCreateIn
) -> PaymentOut:
    """A PENDING installment. Pending and verified together never exceed the contract total."""
    lead = await _staff_lead(session, ctx, lead_id)
    edition = await exhibitions_service.ensure_writable(session, lead.edition_id)
    # The contract row lock serializes payment changes of one contract.
    contract = await _contract_of(session, lead, for_update=True)
    if contract.status != ContractStatus.SIGNED or contract.total_amount is None:
        raise ValidationFailed(
            "Payments are recorded against a signed contract.", code="CONTRACT_NOT_SIGNED"
        )
    if data.paid_on > datetime.now(ZoneInfo(edition.timezone)).date():
        raise ValidationFailed(fields={"paid_on": "Cannot be in the future."})
    sums = await repo.payment_sums(session, contract.id)
    open_amount = contract.total_amount - sums.get(PaymentStatus.VERIFIED, ZERO)
    open_amount -= sums.get(PaymentStatus.PENDING, ZERO)
    if data.amount > open_amount:
        raise ValidationFailed(
            "The payment is more than what is still owed.",
            code="PAYMENT_EXCEEDS_TOTAL",
            fields={"amount": f"At most {max(open_amount, ZERO)} {contract.currency}."},
        )
    actor = current_actor_id()
    payment = ExhibitorPayment(
        edition_id=contract.edition_id,
        contract_id=contract.id,
        amount=data.amount,
        paid_on=data.paid_on,
        method=data.method,
        reference=clean_text(data.reference),
        notes=clean_text(data.notes),
        status=PaymentStatus.PENDING,
        created_by=actor,
        updated_by=actor,
    )
    session.add(payment)
    await session.flush()
    await session.refresh(payment)
    await _record_payment(session, payment, "record", None)
    return _payment_out(payment)


async def attach_payment_proof(
    session: AsyncSession,
    ctx: AuthContext,
    lead_id: uuid.UUID,
    payment_id: uuid.UUID,
    *,
    file_name: str,
    content_type: str | None,
    data: bytes,
    version: int,
) -> PaymentOut:
    """Adds a transfer slip or receipt (PDF, JPG, PNG) to a PENDING payment, up to
    PROOF_MAX_FILES."""
    lead = await _staff_lead(session, ctx, lead_id)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    payment = await _payment(
        session, await _contract_of(session, lead), payment_id, for_update=True
    )
    check_version(payment.version, version)
    if payment.status != PaymentStatus.PENDING:
        raise Conflict("The payment is already reviewed.", code="PAYMENT_REVIEWED")
    if len(payment.proof_files) >= PROOF_MAX_FILES:
        raise Conflict(f"A payment holds up to {PROOF_MAX_FILES} proof files.", code="PROOF_LIMIT")
    ext = _check_upload(file_name, content_type, data, _PROOF_KINDS)
    key = new_object_key(ext)
    await run_in_threadpool(
        get_storage().put, get_settings().s3_bucket_contracts, key, data, _FILE_KINDS[ext][0]
    )
    before = audit.snapshot(payment, PAYMENT_AUDIT_FIELDS)
    # A new list: SQLAlchemy does not see changes made inside a JSONB value.
    payment.proof_files = [*payment.proof_files, {"key": key, "name": proof_name(file_name)}]
    payment.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(payment)
    await _record_payment(session, payment, "attach_proof", before)
    return _payment_out(payment)


async def review_payment(
    session: AsyncSession,
    ctx: AuthContext,
    lead_id: uuid.UUID,
    payment_id: uuid.UUID,
    data: PaymentReviewIn,
) -> PaymentOut:
    """Verify or reject a PENDING payment. A rejection needs a reason in notes."""
    lead = await _staff_lead(session, ctx, lead_id)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    contract = await _contract_of(session, lead, for_update=True)
    payment = await _payment(session, contract, payment_id, for_update=True)
    check_version(payment.version, data.version)
    if payment.status != PaymentStatus.PENDING:
        raise Conflict("The payment is already reviewed.", code="PAYMENT_REVIEWED")
    notes = clean_text(data.notes)
    if data.decision == PaymentStatus.REJECTED and notes is None:
        raise ValidationFailed(fields={"notes": "Required when rejecting."})
    if data.decision == PaymentStatus.VERIFIED:
        verified = (await repo.payment_sums(session, contract.id)).get(PaymentStatus.VERIFIED, ZERO)
        if verified + payment.amount > (contract.total_amount or ZERO):
            raise ValidationFailed(
                "Verifying this payment would exceed the contract total.",
                code="PAYMENT_EXCEEDS_TOTAL",
            )
    before = audit.snapshot(payment, PAYMENT_AUDIT_FIELDS)
    payment.status = data.decision
    payment.reviewed_by = ctx.user.id
    payment.reviewed_at = datetime.now(UTC)
    if notes is not None:
        payment.notes = notes
    payment.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(payment)
    action = "verify" if data.decision == PaymentStatus.VERIFIED else "reject"
    await _record_payment(session, payment, action, before)
    return _payment_out(payment)


async def remove_payment_proof(
    session: AsyncSession,
    ctx: AuthContext,
    lead_id: uuid.UUID,
    payment_id: uuid.UUID,
    number: int,
    version: int,
) -> PaymentOut:
    """Takes a wrong file off a PENDING payment; the stored object stays (audit trail)."""
    lead = await _staff_lead(session, ctx, lead_id)
    await exhibitions_service.ensure_writable(session, lead.edition_id)
    payment = await _payment(
        session, await _contract_of(session, lead), payment_id, for_update=True
    )
    check_version(payment.version, version)
    if payment.status != PaymentStatus.PENDING:
        raise Conflict("The payment is already reviewed.", code="PAYMENT_REVIEWED")
    _proof_at(payment, number)
    before = audit.snapshot(payment, PAYMENT_AUDIT_FIELDS)
    payment.proof_files = [f for n, f in enumerate(payment.proof_files, 1) if n != number]
    payment.updated_by = current_actor_id()
    await session.flush()
    await session.refresh(payment)
    await _record_payment(session, payment, "remove_proof", before)
    return _payment_out(payment)


def _proof_at(payment: ExhibitorPayment, number: int) -> dict[str, str]:
    """The proof file by its 1-based number in the list."""
    if not 1 <= number <= len(payment.proof_files):
        raise NotFound("The payment has no such proof file.")
    return payment.proof_files[number - 1]


async def payment_proof(
    session: AsyncSession,
    ctx: AuthContext,
    lead_id: uuid.UUID,
    payment_id: uuid.UUID,
    number: int,
) -> tuple[Iterator[bytes], str, str]:
    """(chunks, download name, MIME) of one proof file, streamed through the API."""
    contract = await _contract_of(session, await _staff_lead(session, ctx, lead_id))
    payment = await _payment(session, contract, payment_id)
    proof = _proof_at(payment, number)
    try:
        chunks = await run_in_threadpool(
            get_storage().stream, get_settings().s3_bucket_contracts, proof["key"]
        )
    except FileNotFoundError as e:
        raise NotFound("The proof is no longer available.") from e
    ext = PurePosixPath(proof["key"]).suffix
    return chunks, f"payment-{payment.id}-{number}{ext}", _FILE_KINDS[ext][0]


# --- pipeline summary ----------------------------------------------------------------------


async def pipeline(session: AsyncSession, ctx: AuthContext, edition_id: uuid.UUID) -> PipelineOut:
    """Leads per stage and contract money of one edition, inside the caller's scope.
    Booth counts are edition-wide: the booth list is not lead data."""
    scope = ctx.scope_for(edition_id)
    stages = await repo.stage_counts(session, scope)
    for_sale, held = await repo.booth_counts(session, edition_id)
    pending = await repo.pending_by_contract(session, scope)
    money: dict[str, PipelineMoney] = {}
    drafts = 0
    for contract, verified in await repo.contract_rows(session, scope):
        if contract.status != ContractStatus.SIGNED:
            drafts += 1
            continue
        total = contract.total_amount if contract.total_amount is not None else ZERO
        m = money.setdefault(
            contract.currency,
            PipelineMoney(
                currency=contract.currency,
                signed_contracts=0,
                signed_value=ZERO,
                verified_amount=ZERO,
                pending_amount=ZERO,
                outstanding_amount=ZERO,
                paid_contracts=0,
            ),
        )
        m.signed_contracts += 1
        m.signed_value += total
        m.verified_amount += verified
        m.pending_amount += pending.get(contract.id, ZERO)
        m.outstanding_amount += max(total - verified, ZERO)
        m.paid_contracts += payment_state(total, verified) == PaymentState.PAID
    return PipelineOut(
        stages=[StageCount(stage=s, count=stages.get(s, 0)) for s in SalesStage],
        draft_contracts=drafts,
        booths_for_sale=for_sale,
        booths_held=held,
        money=sorted(money.values(), key=lambda m: m.currency),
    )
