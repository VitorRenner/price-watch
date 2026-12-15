import httpx
import pytest

from price_watch.fetcher import BlockedByRobots, Fetcher, FetchError

PAGE = "https://shop.test/catalogue/page-1.html"
ROBOTS = "https://shop.test/robots.txt"


class FakeSite:
    """Fake website: answers from a script and records every request."""

    def __init__(self, page_responses, robots=None):
        self.page_responses = list(page_responses)  # used in order, one per page request
        self.robots = robots or httpx.Response(404)  # default: site has no robots.txt
        self.requested = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        if url == ROBOTS:
            return self.robots
        item = self.page_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_fetcher(site: FakeSite, sleeps: list) -> Fetcher:
    client = httpx.Client(transport=httpx.MockTransport(site.handler))
    return Fetcher(
        client=client,
        delay_seconds=1.0,
        max_retries=3,
        sleep=sleeps.append,  # record waits instead of really sleeping
        clock=lambda: 0.0,  # frozen clock: no time passes between requests
    )


def test_returns_html_on_200():
    site = FakeSite([httpx.Response(200, text="<html>ok</html>")])
    fetcher = make_fetcher(site, sleeps=[])
    assert fetcher.get(PAGE) == "<html>ok</html>"


def test_retries_on_503_then_succeeds():
    site = FakeSite(
        [httpx.Response(503), httpx.Response(503), httpx.Response(200, text="ok")]
    )
    sleeps = []
    fetcher = make_fetcher(site, sleeps)
    assert fetcher.get(PAGE) == "ok"
    assert site.requested.count(PAGE) == 3
    assert 2 in sleeps and 4 in sleeps  # exponential backoff: 2s, then 4s


def test_retries_on_timeout():
    site = FakeSite([httpx.ConnectTimeout("timeout"), httpx.Response(200, text="ok")])
    fetcher = make_fetcher(site, sleeps=[])
    assert fetcher.get(PAGE) == "ok"


def test_404_fails_without_retry():
    site = FakeSite([httpx.Response(404)])
    fetcher = make_fetcher(site, sleeps=[])
    with pytest.raises(FetchError):
        fetcher.get(PAGE)
    assert site.requested.count(PAGE) == 1


def test_gives_up_after_max_retries():
    site = FakeSite([httpx.Response(500)] * 3)
    fetcher = make_fetcher(site, sleeps=[])
    with pytest.raises(FetchError):
        fetcher.get(PAGE)
    assert site.requested.count(PAGE) == 3


def test_waits_between_requests():
    site = FakeSite([httpx.Response(200, text="a"), httpx.Response(200, text="b")])
    sleeps = []
    fetcher = make_fetcher(site, sleeps)
    fetcher.get(PAGE)
    fetcher.get(PAGE)
    assert sleeps == [1.0]  # no wait before the 1st request, 1s before the 2nd


def test_robots_disallow_blocks_without_request():
    robots = httpx.Response(200, text="User-agent: *\nDisallow: /catalogue/")
    site = FakeSite([], robots=robots)
    fetcher = make_fetcher(site, sleeps=[])
    with pytest.raises(BlockedByRobots):
        fetcher.get(PAGE)
    assert PAGE not in site.requested


def test_missing_robots_allows_everything():
    site = FakeSite([httpx.Response(200, text="ok")], robots=httpx.Response(404))
    fetcher = make_fetcher(site, sleeps=[])
    assert fetcher.get(PAGE) == "ok"


def test_robots_is_read_once_per_site():
    site = FakeSite([httpx.Response(200, text="a"), httpx.Response(200, text="b")])
    fetcher = make_fetcher(site, sleeps=[])
    fetcher.get(PAGE)
    fetcher.get(PAGE)
    assert site.requested.count(ROBOTS) == 1
