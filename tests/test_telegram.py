import json

import httpx
import pytest

from price_watch.models import Change, ChangeKind
from price_watch.telegram import MAX_LENGTH, TelegramError, build_message, send_message

PRICE_UP = Change("a", "Amber Kettle", ChangeKind.PRICE_UP, 1000, 1150)


def client_that_answers(status: int, body: dict, seen: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_message_has_the_total_and_one_line_per_change():
    message = build_message([PRICE_UP])

    assert message.splitlines() == ["Price Watch: 1 change(s)", "price_up: Amber Kettle £10.00 -> £11.50"]


def test_long_message_is_cut_to_the_telegram_limit():
    message = build_message([PRICE_UP] * 500)

    assert len(message) <= MAX_LENGTH
    assert message.startswith("Price Watch: 500 change(s)")
    shown = message.count("price_up:")
    assert message.endswith(f"... and {500 - shown} more")


def test_send_message_posts_the_chat_and_the_text():
    seen: list[httpx.Request] = []

    send_message("TOKEN", "42", "hello", client_that_answers(200, {"ok": True}, seen))

    assert str(seen[0].url) == "https://api.telegram.org/botTOKEN/sendMessage"
    assert json.loads(seen[0].content) == {"chat_id": "42", "text": "hello"}


def test_refused_message_explains_why_without_the_token():
    client = client_that_answers(400, {"ok": False, "description": "Bad Request: chat not found"})

    with pytest.raises(TelegramError, match="chat not found") as error:
        send_message("SECRET-TOKEN", "42", "hello", client)
    assert "SECRET-TOKEN" not in str(error.value)


def test_network_error_does_not_leak_the_token():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    with pytest.raises(TelegramError) as error:
        send_message("SECRET-TOKEN", "42", "hi", httpx.Client(transport=httpx.MockTransport(handler)))
    assert "SECRET-TOKEN" not in str(error.value)
    assert error.value.__suppress_context__  # so a traceback would not show the URL either
