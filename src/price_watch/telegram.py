"""Send the changes of a run to a Telegram chat through a bot."""

import httpx

from price_watch.diff import format_price
from price_watch.models import Change

API_URL = "https://api.telegram.org/bot{token}/sendMessage"
MAX_LENGTH = 4096  # Telegram's limit for one message


class TelegramError(Exception):
    """The message was not sent. Never carries the URL, which contains the bot token."""


def build_message(changes: list[Change], currency: str = "GBP") -> str:
    """One line per change, cut with a "... and N more" line if it does not fit."""
    header = f"Price Watch: {len(changes)} change(s)"
    lines = [
        f"{c.kind}: {c.title} {format_price(c.old_price_cents, currency)} -> "
        f"{format_price(c.new_price_cents, currency)}"
        for c in changes
    ]
    message = "\n".join([header, *lines])
    shown = len(lines)
    while len(message) > MAX_LENGTH:
        shown -= 1
        message = "\n".join([header, *lines[:shown], f"... and {len(lines) - shown} more"])
    return message


def send_message(token: str, chat_id: str, text: str, client: httpx.Client | None = None) -> None:
    client = client or httpx.Client(timeout=10.0)
    try:
        response = client.post(API_URL.format(token=token), json={"chat_id": chat_id, "text": text})
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise TelegramError(type(exc).__name__) from None
    if response.status_code != 200:
        try:
            reason = response.json()["description"]
        except (ValueError, KeyError, TypeError):
            reason = "no description"
        raise TelegramError(f"HTTP {response.status_code}: {reason}")
