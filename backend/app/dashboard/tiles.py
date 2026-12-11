"""The tiles of the start page, their rights and the built-in layout (decision 0051).

A layout is a list of tiles on a grid of 12 columns. Rights decide which tiles a person may add:
management sets that per role; the cost tiles stay management's in any case, like the costs in
the overview (decision 0040).
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final

from app.auth.interface import ROLE_ACCOUNTING, ROLE_EMPLOYEE, ROLE_MANAGEMENT

COLUMNS: Final = 12
MAX_ROW: Final = 200
MIN_HEIGHT: Final = 2
MAX_HEIGHT: Final = 12

TILES: Final = (
    "open_approvals",
    "errors",
    "case_status",
    "costs",
    "waiting",
    "recent",
    "cases_chart",
    "approvals_chart",
    "errors_chart",
    "costs_chart",
    "actions",
    # Added on 11.12.2026: the models with calls, tokens and costs; pipelines and knowledge sync;
    # how approvals were decided; the model costs per task.
    "model_usage",
    "system_health",
    "approval_balance",
    "task_costs",
)
# Costs, and the state of all systems, which concerns every area (decision 0040).
MANAGEMENT_ONLY: Final = frozenset(
    {"costs", "costs_chart", "model_usage", "system_health", "task_costs"}
)
# Roles with a start page of their own, strongest first: a person with several gets the first.
DASHBOARD_ROLES: Final = (ROLE_MANAGEMENT, ROLE_ACCOUNTING, ROLE_EMPLOYEE)


class InvalidLayoutError(ValueError):
    """The layout breaks the grid or names unknown or forbidden tiles. The message is for people."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Tile:
    id: str
    x: int
    y: int
    w: int
    h: int


# The first row is four rows high: with three, the workflows and the costs needed a scroll bar.
_BUILT_IN: Final = (
    Tile(id="open_approvals", x=0, y=0, w=3, h=4),
    Tile(id="errors", x=3, y=0, w=3, h=4),
    Tile(id="case_status", x=6, y=0, w=3, h=4),
    Tile(id="costs", x=9, y=0, w=3, h=4),
    Tile(id="waiting", x=0, y=4, w=6, h=6),
    Tile(id="recent", x=6, y=4, w=6, h=6),
    Tile(id="cases_chart", x=0, y=10, w=6, h=6),
    Tile(id="costs_chart", x=6, y=10, w=3, h=6),
    Tile(id="actions", x=9, y=10, w=3, h=6),
)


def role_of(roles: Collection[str]) -> str | None:
    """The role whose start page applies, or None for a person without one (such as only admin)."""
    return next((role for role in DASHBOARD_ROLES if role in roles), None)


def permitted(role: str) -> tuple[str, ...]:
    """Tiles a role may have at most; management may restrict them further."""
    return tuple(t for t in TILES if role == ROLE_MANAGEMENT or t not in MANAGEMENT_ONLY)


def built_in_allowed(role: str) -> tuple[str, ...]:
    return permitted(role)


def built_in_layout(role: str) -> tuple[Tile, ...]:
    allowed = set(permitted(role))
    return tuple(tile for tile in _BUILT_IN if tile.id in allowed)


def checked_allowed(role: str, allowed: Sequence[str]) -> tuple[str, ...]:
    """Known tiles within what the role may have at most, in catalogue order."""
    wanted = set(allowed)
    if wanted - set(TILES):
        msg = "Unbekannte Kachel."
        raise InvalidLayoutError(msg)
    if wanted - set(permitted(role)):
        msg = "Kosten-Kacheln gibt es nur für die Leitung."
        raise InvalidLayoutError(msg)
    return tuple(t for t in TILES if t in wanted)


def checked_layout(tiles: Sequence[Tile], allowed: Collection[str]) -> tuple[Tile, ...]:
    """Each tile once, inside the grid, and allowed for the person or role."""
    ids = [tile.id for tile in tiles]
    if len(ids) != len(set(ids)):
        msg = "Jede Kachel nur einmal."
        raise InvalidLayoutError(msg)
    for tile in tiles:
        if tile.id not in allowed:
            msg = f"Die Kachel {tile.id} ist hier nicht erlaubt."
            raise InvalidLayoutError(msg)
        inside = tile.x >= 0 and tile.w >= 1 and tile.x + tile.w <= COLUMNS
        if not inside or not 0 <= tile.y <= MAX_ROW or not MIN_HEIGHT <= tile.h <= MAX_HEIGHT:
            msg = "Die Kachel liegt außerhalb des Rasters."
            raise InvalidLayoutError(msg)
    return tuple(tiles)
