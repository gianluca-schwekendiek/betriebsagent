"""Public interface of the dashboard module: start pages per person and per role (decision 0051).

Only the API (pages) and privacy (export and erasure per person) use it.
"""

from app.dashboard.service import (
    DEFAULT_CURRENCY,
    Currency,
    DashboardService,
    LayoutInfo,
    RoleDefaultInfo,
    Source,
)
from app.dashboard.tiles import (
    COLUMNS,
    DASHBOARD_ROLES,
    MANAGEMENT_ONLY,
    TILES,
    InvalidLayoutError,
    Tile,
    permitted,
)

__all__ = [
    "COLUMNS",
    "DASHBOARD_ROLES",
    "DEFAULT_CURRENCY",
    "MANAGEMENT_ONLY",
    "TILES",
    "Currency",
    "DashboardService",
    "InvalidLayoutError",
    "LayoutInfo",
    "RoleDefaultInfo",
    "Source",
    "Tile",
    "permitted",
]
