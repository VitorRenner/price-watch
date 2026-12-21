"""Which currency the reports are shown in. There is no exchange conversion."""

import os

SYMBOLS = {"GBP": "£", "BRL": "R$", "USD": "US$", "EUR": "€"}


def current_currency() -> str:
    """Read PRICEWATCH_CURRENCY (default GBP)."""
    currency = (os.getenv("PRICEWATCH_CURRENCY") or "GBP").strip().upper()
    if currency not in SYMBOLS:
        raise ValueError(f"PRICEWATCH_CURRENCY must be one of {', '.join(SYMBOLS)}: {currency!r}")
    return currency
