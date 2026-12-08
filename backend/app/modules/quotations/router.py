import unicodedata
import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization import AuthContext, require
from app.core.db import get_session
from app.modules.quotations import service
from app.modules.quotations.schemas import (
    QuotationAcceptIn,
    QuotationCancelIn,
    QuotationIn,
    QuotationOut,
    QuotationPreviewOut,
    SettingsIn,
    SettingsOut,
    SignerIn,
    SignerOut,
)

router = APIRouter(tags=["quotations"])
Session = Annotated[AsyncSession, Depends(get_session)]
Read = Depends(require(service.READ))
Write = Depends(require(service.WRITE))
ManageSettings = Depends(require(service.SETTINGS))


@router.get("/editions/{edition_id}/quotation-settings", response_model=SettingsOut)
async def get_settings(
    edition_id: uuid.UUID, session: Session, ctx: AuthContext = Read
) -> SettingsOut:
    return await service.get_settings(session, ctx, edition_id)


@router.put("/editions/{edition_id}/quotation-settings", response_model=SettingsOut)
async def save_settings(
    edition_id: uuid.UUID, data: SettingsIn, session: Session, ctx: AuthContext = ManageSettings
) -> SettingsOut:
    return await service.save_settings(session, ctx, edition_id, data)


@router.get("/exhibitor-leads/{lead_id}/quotations", response_model=list[QuotationOut])
async def list_quotations(
    lead_id: uuid.UUID, session: Session, ctx: AuthContext = Read
) -> list[QuotationOut]:
    return await service.list_for_lead(session, ctx, lead_id)


@router.post("/exhibitor-leads/{lead_id}/quotations/preview", response_model=QuotationPreviewOut)
async def preview_quotation(
    lead_id: uuid.UUID, data: QuotationIn, session: Session, ctx: AuthContext = Write
) -> QuotationPreviewOut:
    return await service.preview(session, ctx, lead_id, data)


@router.post(
    "/exhibitor-leads/{lead_id}/quotations",
    response_model=QuotationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_quotation(
    lead_id: uuid.UUID, data: QuotationIn, session: Session, ctx: AuthContext = Write
) -> QuotationOut:
    return await service.create(session, ctx, lead_id, data)


@router.get("/quotations/{quotation_id}", response_model=QuotationOut)
async def get_quotation(
    quotation_id: uuid.UUID, session: Session, ctx: AuthContext = Read
) -> QuotationOut:
    return await service.get(session, ctx, quotation_id)


@router.post("/quotations/{quotation_id}/cancel", response_model=QuotationOut)
async def cancel_quotation(
    quotation_id: uuid.UUID, data: QuotationCancelIn, session: Session, ctx: AuthContext = Write
) -> QuotationOut:
    return await service.cancel(session, ctx, quotation_id, data)


@router.post("/editions/{edition_id}/quotation-settings/signature", response_model=SettingsOut)
async def set_signature(
    edition_id: uuid.UUID,
    session: Session,
    file: Annotated[UploadFile, File()],
    version: Annotated[int, Form()],
    ctx: AuthContext = ManageSettings,
) -> SettingsOut:
    data = await file.read(service.SIGNATURE_MAX_BYTES + 1)
    return await service.set_signature(
        session, ctx, edition_id, content_type=file.content_type, data=data, version=version
    )


@router.get("/quotation-signer", response_model=SignerOut)
async def my_signer(session: Session, ctx: AuthContext = Write) -> SignerOut:
    return await service.my_signer(session, ctx)


@router.put("/quotation-signer", response_model=SignerOut)
async def save_my_signer(data: SignerIn, session: Session, ctx: AuthContext = Write) -> SignerOut:
    return await service.save_my_signer(session, ctx, data)


@router.post("/quotation-signer/signature", response_model=SignerOut)
async def set_my_signature(
    session: Session, file: Annotated[UploadFile, File()], ctx: AuthContext = Write
) -> SignerOut:
    data = await file.read(service.SIGNATURE_MAX_BYTES + 1)
    return await service.set_my_signature(session, ctx, content_type=file.content_type, data=data)


@router.get("/quotation-signer/signature")
async def my_signature(session: Session, ctx: AuthContext = Write) -> Response:
    data = await service.my_signature(session, ctx)
    media = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return Response(data, media_type=media, headers={"Cache-Control": "private, no-store"})


@router.get("/editions/{edition_id}/quotation-settings/signature")
async def get_signature(
    edition_id: uuid.UUID, session: Session, ctx: AuthContext = Read
) -> Response:
    data = await service.signature(session, ctx, edition_id)
    media = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return Response(data, media_type=media, headers={"Cache-Control": "private, no-store"})


def _attachment(name: str) -> str:
    """An ASCII name for older clients, and the full name (a company may be 株式会社...)."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


@router.get("/quotations/{quotation_id}/pdf")
async def quotation_pdf(
    quotation_id: uuid.UUID, session: Session, ctx: AuthContext = Read
) -> Response:
    data, name = await service.quotation_pdf(session, ctx, quotation_id)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": _attachment(name),
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/quotations/{quotation_id}/accept", response_model=QuotationOut)
async def accept_quotation(
    quotation_id: uuid.UUID, data: QuotationAcceptIn, session: Session, ctx: AuthContext = Write
) -> QuotationOut:
    return await service.accept(session, ctx, quotation_id, data)
