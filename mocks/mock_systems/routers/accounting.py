"""Mock accounting: posted documents (read only until milestone 6)."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import AccountingDocument
from mock_systems.schemas import DocumentOut, Page

router = APIRouter(prefix="/accounting", tags=["accounting"])


@router.get("/documents")
async def find_documents(
    sessions: SessionsDep, number: Annotated[str, Query(min_length=1, max_length=50)]
) -> Page[DocumentOut]:
    stmt = (
        select(AccountingDocument)
        .where(AccountingDocument.doc_number == number)
        .options(selectinload(AccountingDocument.lines))
        .order_by(AccountingDocument.doc_id)
    )
    async with sessions.begin() as session:
        rows = (await session.scalars(stmt)).all()
        return Page(items=[DocumentOut.model_validate(row) for row in rows])


@router.get("/documents/{doc_id}")
async def get_document(doc_id: str, sessions: SessionsDep) -> DocumentOut:
    async with sessions.begin() as session:
        row = found(
            await session.get(
                AccountingDocument, doc_id, options=[selectinload(AccountingDocument.lines)]
            ),
            "document",
        )
        return DocumentOut.model_validate(row)
