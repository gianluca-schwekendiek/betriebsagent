"""A small HubSpot (decision 0055): the companies of the CRM API in its date version 2026-09.

Paths, the object shape (`id` as a string, `properties` as strings), the search body (filter groups
joined by OR, filters within a group by AND, EQ without regard to case, CONTAINS_TOKEN with `*`)
and the header `Authorization: Bearer <service key>` follow the HubSpot documentation (api-reference
crm/objects/companies, crm/search-the-crm). The names `address`, `zip`, `country`, `type` and the
value `VENDOR` are not confirmed by it. `ust_idnr` and `aufwandskonto` are the custom properties the
template expects. The data are those of the mock CRM; a company's ID is the number of its contact
(K-1001 is 1001). Only test data; the service key is the mocks' token.
"""

import secrets
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from mock_systems.deps import SessionsDep
from mock_systems.models import CrmContact

_PREFIX: Final = "Bearer "
_CREATED: Final = "2026-09-01T08:00:00.000Z"
_DEFAULT_PROPERTIES: Final = ("name", "domain", "createdate", "hs_lastmodifieddate", "hs_object_id")


def require_hubspot_key(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected: str = request.app.state.token
    given = (authorization or "").removeprefix(_PREFIX)
    if not (authorization or "").startswith(_PREFIX) or not secrets.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="authentication failed")


router = APIRouter(
    prefix="/hubspot/crm/objects/2026-09/companies",
    tags=["hubspot"],
    dependencies=[Depends(require_hubspot_key)],
)


def _company_id(contact: CrmContact) -> str:
    return str(int(contact.contact_no.split("-", 1)[1]))


def _all_properties(contact: CrmContact) -> dict[str, str | None]:
    return {
        "name": contact.company_name,
        "domain": None,
        "type": "VENDOR" if contact.record_type == "supplier" else "OTHER",
        "address": contact.street,
        "zip": contact.postal_code,
        "city": contact.city,
        "country": contact.country_code,
        "ust_idnr": contact.tax_id,
        "aufwandskonto": contact.default_account,
        "createdate": _CREATED,
        "hs_lastmodifieddate": _CREATED,
        "hs_object_id": _company_id(contact),
    }


def _company(contact: CrmContact, wanted: list[str]) -> dict[str, Any]:
    known = _all_properties(contact)
    names = [*_DEFAULT_PROPERTIES[2:], *wanted] if wanted else list(_DEFAULT_PROPERTIES)
    # Properties that do not exist are ignored; values are strings.
    return {
        "id": _company_id(contact),
        "properties": {name: known[name] for name in names if name in known},
        "createdAt": _CREATED,
        "updatedAt": _CREATED,
        "archived": False,
    }


def _not_found() -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={
            "status": "error",
            "message": "Object not found.",
            "category": "OBJECT_NOT_FOUND",
            "correlationId": "00000000-0000-4000-8000-000000000000",
        },
    )


async def _contacts(sessions: Any) -> list[CrmContact]:
    async with sessions.begin() as session:
        return list(await session.scalars(select(CrmContact).order_by(CrmContact.contact_no)))


@router.get("/{company_id}", response_model=None)
async def get_company(
    company_id: str, sessions: SessionsDep, properties: str = ""
) -> dict[str, Any] | JSONResponse:
    wanted = [name for name in properties.split(",") if name]
    for contact in await _contacts(sessions):
        if _company_id(contact) == company_id:
            return _company(contact, wanted)
    return _not_found()


class _Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    propertyName: str  # noqa: N815 (HubSpot's name)
    operator: str
    value: str


class _Group(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filters: list[_Filter] = Field(max_length=6)


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    filterGroups: list[_Group] = Field(default_factory=list, max_length=5)  # noqa: N815
    properties: list[str] = Field(default_factory=list)
    limit: int = Field(default=10, ge=1, le=200)


def _matches(properties: dict[str, str | None], rule: _Filter) -> bool:
    value = (properties.get(rule.propertyName) or "").casefold()
    match rule.operator:
        case "EQ":
            return value == rule.value.casefold()
        case "CONTAINS_TOKEN":
            return rule.value.strip("*").casefold() in value
    raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="unsupported operator")


@router.post("/search")
async def search_companies(body: SearchIn, sessions: SessionsDep) -> dict[str, Any]:
    if sum(len(group.filters) for group in body.filterGroups) > 18:  # noqa: PLR2004 (documented)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="VALIDATION_ERROR")
    found = [
        contact
        for contact in await _contacts(sessions)
        if not body.filterGroups
        or any(
            all(_matches(_all_properties(contact), rule) for rule in group.filters)
            for group in body.filterGroups
        )
    ]
    results = [_company(contact, body.properties) for contact in found[: body.limit]]
    return {"total": len(found), "results": results}
