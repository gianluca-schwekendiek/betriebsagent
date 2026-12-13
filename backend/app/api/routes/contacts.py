"""Contacts with levels (decision 0063): what the agent may use when it answers a mail.

Only management in the area support sees and changes them, like the rule of `send_mail`.
"""

import uuid
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.routes.work import _names
from app.api.schemas import (
    ContactChangeResponse,
    ContactCreateRequest,
    ContactResponse,
    ContactsResponse,
    ContactUpdateRequest,
    CustomerOptionResponse,
)
from app.api.security import StateDep, WritingUser, current_user
from app.api.state import AppState
from app.auth.interface import ROLE_MANAGEMENT, UserInfo
from app.contacts.interface import (
    Contact,
    ContactConflictError,
    ContactExistsError,
    ContactLevel,
    ContactNotFoundError,
    InvalidContactError,
)
from app.workflows.interface import (
    CrmNotAvailableError,
    CustomerDirectory,
    CustomerNotFoundError,
)

router = APIRouter(tags=["contacts"])

AREA: Final = "support"
_HISTORY_LENGTH: Final = 50
_CUSTOMER_OPTIONS: Final = 10
_FORBIDDEN: Final = "Kontakte pflegt die Leitung im Support."
_CONFLICT: Final = "Der Eintrag wurde inzwischen geändert. Bitte die Seite neu laden."
_GONE: Final = "Diesen Eintrag gibt es nicht mehr."
_EXISTS: Final = "Für diese Adresse oder Domain gibt es schon einen Eintrag."
_NO_CUSTOMER: Final = "Diesen Kunden gibt es im CRM nicht."
_CRM_DOWN: Final = "Das CRM ist gerade nicht erreichbar. Bitte später noch einmal versuchen."


def _check(user: UserInfo) -> UserInfo:
    if ROLE_MANAGEMENT not in user.roles or AREA not in user.areas:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _FORBIDDEN)
    return user


async def _manager(user: Annotated[UserInfo, Depends(current_user)]) -> UserInfo:
    return _check(user)


Manager = Annotated[UserInfo, Depends(_manager)]


def _entry(contact: Contact, names: dict[uuid.UUID, str]) -> ContactResponse:
    return ContactResponse(
        id=contact.id,
        pattern=contact.pattern,
        level=contact.level,
        customer_id=contact.customer_id,
        customer_name=contact.customer_name,
        version=contact.version,
        changed_at=contact.changed_at,
        changed_by_name=None if contact.changed_by is None else names.get(contact.changed_by),
    )


async def _response(state: AppState) -> ContactsResponse:
    entries = await state.contacts.entries()
    changes = await state.contacts.history(_HISTORY_LENGTH)
    names = await _names(
        state, [*(e.changed_by for e in entries), *(c.changed_by for c in changes)]
    )
    return ContactsResponse(
        entries=[_entry(entry, names) for entry in entries],
        history=[
            ContactChangeResponse(
                id=change.id,
                pattern=change.pattern,
                action=change.action,
                old_level=change.old_level,
                new_level=change.new_level,
                old_customer_id=change.old_customer_id,
                new_customer_id=change.new_customer_id,
                changed_at=change.changed_at,
                changed_by_name=None if change.changed_by is None else names.get(change.changed_by),
            )
            for change in changes
        ],
    )


async def _customer_name(
    state: AppState, level: ContactLevel, customer_id: str | None
) -> str | None:
    """The name of the chosen customer from the current CRM; only for the level `own`."""
    if level != "own" or not customer_id:
        return None
    try:
        customer = await _directory(state).get(customer_id.strip())
    except CustomerNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NO_CUSTOMER) from None
    except CrmNotAvailableError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _CRM_DOWN) from None
    return customer.name


def _directory(state: AppState) -> CustomerDirectory:
    return CustomerDirectory(state.settings, state.current_settings)


def _invalid(exc: InvalidContactError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.get("/contacts")
async def list_contacts(state: StateDep, _: Manager) -> ContactsResponse:
    return await _response(state)


@router.get("/contacts/customers")
async def search_customers(
    state: StateDep, _: Manager, q: Annotated[str, Query(min_length=2, max_length=100)]
) -> list[CustomerOptionResponse]:
    """Customers of the current CRM whose name contains the text."""
    try:
        found = await _directory(state).search(q.strip(), _CUSTOMER_OPTIONS)
    except CrmNotAvailableError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _CRM_DOWN) from None
    return [CustomerOptionResponse(id=item.id, name=item.name) for item in found]


@router.post("/contacts", status_code=status.HTTP_201_CREATED)
async def create_contact(
    body: ContactCreateRequest, state: StateDep, user: WritingUser
) -> ContactsResponse:
    _check(user)
    name = await _customer_name(state, body.level, body.customer_id)
    try:
        await state.contacts.create(
            pattern=body.pattern,
            level=body.level,
            customer_id=body.customer_id,
            customer_name=name,
            changed_by=user.id,
        )
    except InvalidContactError as exc:
        raise _invalid(exc) from None
    except ContactExistsError:
        raise HTTPException(status.HTTP_409_CONFLICT, _EXISTS) from None
    return await _response(state)


@router.put("/contacts/{contact_id}")
async def update_contact(
    contact_id: uuid.UUID, body: ContactUpdateRequest, state: StateDep, user: WritingUser
) -> ContactsResponse:
    _check(user)
    name = await _customer_name(state, body.level, body.customer_id)
    try:
        await state.contacts.update(
            contact_id,
            level=body.level,
            customer_id=body.customer_id,
            customer_name=name,
            expected_version=body.version,
            changed_by=user.id,
        )
    except InvalidContactError as exc:
        raise _invalid(exc) from None
    except ContactNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    except ContactConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    return await _response(state)


@router.delete("/contacts/{contact_id}")
async def delete_contact(
    contact_id: uuid.UUID,
    state: StateDep,
    user: WritingUser,
    version: Annotated[int, Query(ge=1)],
) -> ContactsResponse:
    _check(user)
    try:
        await state.contacts.delete(contact_id, expected_version=version, changed_by=user.id)
    except ContactNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    except ContactConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    return await _response(state)
