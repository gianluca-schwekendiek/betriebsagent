"""Public interface of the contacts module: levels per address or domain (decision 0063).

Only the API and the privacy module use it. The workflows get the level of a sender as a
function from the API, so they do not import this module.
"""

from app.contacts.service import ContactService
from app.contacts.types import (
    CONTACT_LEVELS,
    Change,
    Contact,
    ContactConflictError,
    ContactError,
    ContactExistsError,
    ContactLevel,
    ContactNotFoundError,
    InvalidContactError,
    SenderAccess,
    normalize_pattern,
)

__all__ = [
    "CONTACT_LEVELS",
    "Change",
    "Contact",
    "ContactConflictError",
    "ContactError",
    "ContactExistsError",
    "ContactLevel",
    "ContactNotFoundError",
    "ContactService",
    "InvalidContactError",
    "SenderAccess",
    "normalize_pattern",
]
