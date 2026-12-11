"""Tiles of the start page (decision 0051): catalogue, rights per role and the grid."""

import pytest

from app.dashboard.interface import InvalidLayoutError, Tile
from app.dashboard.tiles import (
    built_in_layout,
    checked_allowed,
    checked_layout,
    permitted,
    role_of,
)


def test_costs_stay_with_management() -> None:
    assert "costs" in permitted("management")
    assert {"costs", "costs_chart"}.isdisjoint(permitted("employee"))
    assert {"costs", "costs_chart"}.isdisjoint(t.id for t in built_in_layout("accounting"))
    assert {"costs", "costs_chart"} <= {t.id for t in built_in_layout("management")}


def test_the_strongest_role_decides_and_admin_alone_has_no_start_page() -> None:
    assert role_of(("employee", "management")) == "management"
    assert role_of(("accounting",)) == "accounting"
    assert role_of(("admin",)) is None


def test_allowed_tiles_are_known_permitted_and_ordered() -> None:
    assert checked_allowed("employee", ["actions", "waiting"]) == ("waiting", "actions")
    with pytest.raises(InvalidLayoutError, match="nur für die Leitung"):
        checked_allowed("employee", ["costs"])
    with pytest.raises(InvalidLayoutError, match="Unbekannte"):
        checked_allowed("management", ["weather"])


@pytest.mark.parametrize(
    "tile",
    [
        Tile(id="waiting", x=10, y=0, w=4, h=4),
        Tile(id="waiting", x=-1, y=0, w=4, h=4),
        Tile(id="waiting", x=0, y=0, w=0, h=4),
        Tile(id="waiting", x=0, y=-1, w=4, h=4),
        Tile(id="waiting", x=0, y=0, w=4, h=1),
        Tile(id="waiting", x=0, y=0, w=4, h=13),
    ],
)
def test_a_tile_outside_the_grid_is_refused(tile: Tile) -> None:
    with pytest.raises(InvalidLayoutError, match="Raster"):
        checked_layout([tile], {"waiting"})


def test_each_tile_once_and_only_allowed_ones() -> None:
    tile = Tile(id="waiting", x=0, y=0, w=6, h=4)
    assert checked_layout([tile], {"waiting"}) == (tile,)
    with pytest.raises(InvalidLayoutError, match="nur einmal"):
        checked_layout([tile, tile], {"waiting"})
    with pytest.raises(InvalidLayoutError, match="nicht erlaubt"):
        checked_layout([Tile(id="costs", x=0, y=0, w=3, h=3)], {"waiting"})


def test_the_tiles_of_all_systems_and_costs_stay_with_management() -> None:
    """The tiles of 11.12.2026: costs and the state of all systems concern every area."""
    for tile in ("model_usage", "system_health", "task_costs"):
        assert tile in permitted("management")
        assert tile not in permitted("employee")
        assert tile not in permitted("accounting")
    assert "approval_balance" in permitted("employee")
