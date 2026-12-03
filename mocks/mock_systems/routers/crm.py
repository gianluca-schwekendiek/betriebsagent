"""Mock CRM: customers and suppliers."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import or_, select

from mock_systems.deps import SessionsDep, found
from mock_systems.models import CrmContact
from mock_systems.schemas import ContactOut, Page

router = APIRouter(prefix="/crm", tags=["crm"])


@router.get("/contacts")
async def search_contacts(
    sessions: SessionsDep,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> Page[ContactOut]:
    stmt = select(CrmContact).order_by(CrmContact.contact_no).limit(limit)
    if q:
        stmt = stmt.where(
            or_(
                CrmContact.company_name.icontains(q, autoescape=True),
                CrmContact.contact_no.icontains(q, autoescape=True),
                CrmContact.tax_id == q,
            )
        )
    async with sessions.begin() as session:
        rows = (await session.scalars(stmt)).all()
        return Page(items=[ContactOut.model_validate(row) for row in rows])


@router.get("/contacts/{contact_no}")
async def get_contact(contact_no: str, sessions: SessionsDep) -> ContactOut:
    async with sessions.begin() as session:
        row = found(await session.get(CrmContact, contact_no), "contact")
        return ContactOut.model_validate(row)
