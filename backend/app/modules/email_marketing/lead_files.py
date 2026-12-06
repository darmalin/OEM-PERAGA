import csv
import io
import uuid
import zipfile
from collections.abc import Iterator
from xml.etree.ElementTree import ParseError

from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, excel
from app.core.errors import ValidationFailed
from app.modules.email_marketing.blocked import manual_block_exists
from app.modules.email_marketing.campaigns import scoped_record
from app.modules.email_marketing.models import MarketingGroup, MarketingGroupMember, MarketingLead
from app.modules.email_marketing.schemas import LeadCreate, LeadImportIssue, LeadImportResult

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000


def file_rows(content: bytes, filename: str) -> Iterator[tuple[int, tuple[object, ...]]]:
    if filename.lower().endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 20 * 1024 * 1024:
                raise ValidationFailed("The expanded Excel workbook is too large.")
        yield from excel.iter_rows(content)
    elif filename.lower().endswith(".csv"):
        text = content.decode("utf-8-sig")
        first_line = text.split("\n", 1)[0]
        delimiter = ";" if ";" in first_line and "," not in first_line else ","
        yield from (
            (i, tuple(row))
            for i, row in enumerate(
                csv.reader(io.StringIO(text), delimiter=delimiter, strict=True), 1
            )
        )
    else:
        raise ValidationFailed("Upload a CSV or XLSX file.")


def parse_leads(
    content: bytes, filename: str, opted_in: bool
) -> tuple[list[LeadCreate], LeadImportResult]:
    if len(content) > MAX_BYTES:
        raise ValidationFailed("The import file must be 2 MB or smaller.")
    result = LeadImportResult()
    contacts: dict[str, LeadCreate] = {}
    try:
        rows = file_rows(content, filename)
        header = next(rows, (1, ()))[1]
        fields = [str(value or "").strip().lower() for value in header]
        if fields.count("email") != 1 or fields.count("name") > 1:
            raise ValidationFailed("Use one email column and an optional name column.")
        email_index = fields.index("email")
        name_index = fields.index("name") if "name" in fields else None
        for number, row in rows:
            if number > MAX_ROWS + 1:
                raise ValidationFailed(f"Import at most {MAX_ROWS:,} rows per file.")
            if not any(value is not None and str(value).strip() for value in row):
                continue
            raw_email = str(row[email_index] or "").strip() if email_index < len(row) else ""
            raw_name = (
                str(row[name_index] or "").strip()
                if name_index is not None and name_index < len(row)
                else ""
            )
            try:
                contact = LeadCreate(
                    email=raw_email, name=raw_name or raw_email[:160], opted_in=opted_in
                )
            except ValidationError:
                result.invalid += 1
                if len(result.issues) < 20:
                    result.issues.append(
                        LeadImportIssue(
                            row=number,
                            message="Enter a valid email and a name up to 160 characters.",
                        )
                    )
                continue
            email = contact.email.lower()
            if email in contacts:
                result.duplicates += 1
            else:
                contacts[email] = contact
    except (
        UnicodeError,
        csv.Error,
        zipfile.BadZipFile,
        InvalidFileException,
        ParseError,
        KeyError,
        ValueError,
        IndexError,
        OSError,
    ) as exc:
        raise ValidationFailed(
            "Could not read the file. Use UTF-8 CSV or a valid XLSX workbook."
        ) from exc
    return list(contacts.values()), result


async def import_leads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID | None,
    contacts: list[LeadCreate],
    result: LeadImportResult,
) -> LeadImportResult:
    if group_id:
        await scoped_record(session, MarketingGroup, workspace_id, group_id)
    existing = {
        lead.email: lead
        for lead in await session.scalars(
            select(MarketingLead).where(
                MarketingLead.workspace_id == workspace_id,
                MarketingLead.email.in_([contact.email.lower() for contact in contacts]),
            )
        )
    }
    leads = []
    for contact in contacts:
        email = contact.email.lower()
        if email in existing:
            lead = existing[email]
            result.existing += 1
        else:
            lead = MarketingLead(
                workspace_id=workspace_id, email=email, name=contact.name, opted_in=contact.opted_in
            )
            session.add(lead)
            result.created += 1
        leads.append(lead)
    await session.flush()
    if group_id and leads:
        linked = set(
            await session.scalars(
                select(MarketingGroupMember.lead_id).where(
                    MarketingGroupMember.group_id == group_id,
                    MarketingGroupMember.lead_id.in_([lead.id for lead in leads]),
                )
            )
        )
        new_members = [
            MarketingGroupMember(group_id=group_id, lead_id=lead.id)
            for lead in leads
            if lead.id not in linked
        ]
        session.add_all(new_members)
        result.added_to_group = len(new_members)
    await audit.record(
        session,
        entity_type="email_marketing_workspace",
        entity_id=workspace_id,
        action="leads_imported",
        after={"group_id": group_id, **result.model_dump(exclude={"issues"})},
    )
    return result


async def export_csv(
    session: AsyncSession, workspace_id: uuid.UUID, group_id: uuid.UUID | None
) -> bytes:
    stmt = (
        select(
            MarketingLead.email,
            MarketingLead.name,
            MarketingLead.opted_in,
            MarketingLead.unsubscribed,
            MarketingLead.bounced_at,
            manual_block_exists().label("manual_block"),
        )
        .where(MarketingLead.workspace_id == workspace_id)
        .order_by(MarketingLead.email)
    )
    if group_id:
        await scoped_record(session, MarketingGroup, workspace_id, group_id)
        stmt = stmt.join(MarketingGroupMember).where(MarketingGroupMember.group_id == group_id)
    file = io.StringIO(newline="")
    writer = csv.writer(file)
    writer.writerow(["email", "name", "status"])
    rows = await session.stream(stmt.execution_options(yield_per=1000))
    try:
        async for email, name, opted_in, unsubscribed, bounced_at, manual_block in rows:
            status = (
                "Blocked"
                if bounced_at or manual_block
                else "Unsubscribed"
                if unsubscribed
                else "Subscribed"
                if opted_in
                else "No consent"
            )
            writer.writerow([excel.safe_cell(email), excel.safe_cell(name), status])
    finally:
        await rows.close()
    return file.getvalue().encode("utf-8-sig")
