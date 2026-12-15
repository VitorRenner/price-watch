from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    """A catalog product as seen in a single scrape run."""

    id: str
    title: str
    url: str
    price_cents: int
    in_stock: bool
