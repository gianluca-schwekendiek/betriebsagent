"""Mock accounting: posted documents; booking an incoming invoice files its original with it."""

import hashlib
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import (
    AccountingDocument,
    AccountingDocumentFile,
    AccountingDocumentLine,
    document_no_seq,
)
from mock_systems.schemas import DocumentIn, DocumentOut, Page

_LOAD = (selectinload(AccountingDocument.lines), selectinload(AccountingDocument.file))

router = APIRouter(prefix="/accounting", tags=["accounting"])


@router.get("/documents")
async def find_documents(
    sessions: SessionsDep, number: Annotated[str, Query(min_length=1, max_length=50)]
) -> Page[DocumentOut]:
    stmt = (
        select(AccountingDocument)
        .where(AccountingDocument.doc_number == number)
        .options(*_LOAD)
        .order_by(AccountingDocument.doc_id)
    )
    async with sessions.begin() as session:
        rows = (await session.scalars(stmt)).all()
        return Page(items=[DocumentOut.model_validate(row) for row in rows])


@router.get("/documents/{doc_id}")
async def get_document(doc_id: str, sessions: SessionsDep) -> DocumentOut:
    async with sessions.begin() as session:
        row = found(
            await session.get(AccountingDocument, doc_id, options=list(_LOAD)),
            "document",
        )
        return DocumentOut.model_validate(row)


@router.post("/documents", status_code=status.HTTP_201_CREATED)
async def book_document(data: DocumentIn, sessions: SessionsDep) -> DocumentOut:
    """Book an incoming invoice and file its original, both in one transaction."""
    async with sessions.begin() as session:
        number = await session.scalar(select(document_no_seq.next_value()))
        doc_id = f"D-{number}"
        content = data.file.content
        document = AccountingDocument(
            doc_id=doc_id,
            doc_type="incoming_invoice",
            posting_state="posted",
            **data.model_dump(exclude={"lines", "file"}),
            lines=[
                AccountingDocumentLine(line_no=index, **line.model_dump())
                for index, line in enumerate(data.lines, start=1)
            ],
            file=AccountingDocumentFile(
                file_name=data.file.file_name,
                media_type=data.file.media_type,
                size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                content=content,
            ),
        )
        session.add(document)
        await session.flush()
        return DocumentOut.model_validate(document)
