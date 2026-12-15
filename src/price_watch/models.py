from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class Product:
    """A catalog product as seen in a single scrape run."""

    id: str
    title: str
    url: str
    price_cents: int
    in_stock: bool


class ChangeKind(StrEnum):
    """Type of difference found between two runs."""

    NEW = "new"
    REMOVED = "removed"
    PRICE_UP = "price_up"
    PRICE_DOWN = "price_down"
    BACK_IN_STOCK = "back_in_stock"
    OUT_OF_STOCK = "out_of_stock"


@dataclass(frozen=True)
class Snapshot:
    """A product's price and stock as saved in one run."""

    product_id: str
    title: str
    price_cents: int
    in_stock: bool


@dataclass(frozen=True)
class Change:
    """One difference between two runs for one product."""

    product_id: str
    title: str
    kind: ChangeKind
    old_price_cents: int | None  # None when kind is NEW
    new_price_cents: int | None  # None when kind is REMOVED
