"""Customers of the current CRM for the page Contacts (decision 0063). Only reads."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import cast

from app.connectors.interface import (
    ConnectorError,
    NotFoundError,
    SourceSystem,
    SystemReader,
    open_reader,
)
from app.core.settings import CurrentSettings, Settings

OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]


@dataclass(frozen=True, slots=True, kw_only=True)
class Customer:
    id: str
    name: str


class CustomerNotFoundError(Exception):
    """The CRM has no customer with this number; a supplier is no customer either."""


class CrmNotAvailableError(Exception):
    """The CRM could not be read."""


class CustomerDirectory:
    def __init__(
        self,
        settings: Settings,
        current: CurrentSettings | None = None,
        reader: OpenReader | None = None,
    ) -> None:
        """`current`: the CRM an admin chose (decision 0055)."""
        self._settings = settings
        self._current = current
        self._reader = reader

    async def _system(self) -> tuple[Settings, SourceSystem]:
        settings = self._settings if self._current is None else await self._current()
        return settings, cast("SourceSystem", settings.crm_system)

    def _open(self, settings: Settings) -> AbstractAsyncContextManager[SystemReader]:
        return (self._reader or open_reader)(settings)

    async def search(self, text: str, limit: int) -> list[Customer]:
        """Customers whose name contains the text. Raises CrmNotAvailableError."""
        settings, system = await self._system()
        try:
            async with self._open(settings) as reader:
                found = await reader.search_contacts(system, text, limit)
        except ConnectorError:
            raise CrmNotAvailableError from None
        return [Customer(id=c.external_id, name=c.name) for c in found if c.type == "customer"]

    async def get(self, customer_id: str) -> Customer:
        """Raises CustomerNotFoundError or CrmNotAvailableError."""
        settings, system = await self._system()
        try:
            async with self._open(settings) as reader:
                found = await reader.get_contact(system, customer_id)
        except NotFoundError:
            raise CustomerNotFoundError(customer_id) from None
        except ConnectorError:
            raise CrmNotAvailableError from None
        if found.type != "customer":
            raise CustomerNotFoundError(customer_id)
        return Customer(id=found.external_id, name=found.name)
