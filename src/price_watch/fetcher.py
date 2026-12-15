import time
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "price-watch/0.1 (+https://github.com/VitorRenner/price-watch)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    """The page could not be downloaded."""


class BlockedByRobots(FetchError):
    """robots.txt does not allow this URL."""


class Fetcher:
    """Polite HTTP client: respects robots.txt, waits between requests and retries failures."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        delay_seconds: float = 1.0,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client or httpx.Client(timeout=10.0, follow_redirects=True)
        self.client.headers["User-Agent"] = USER_AGENT
        self.delay_seconds = delay_seconds
        self.max_retries = max_retries
        self.sleep = sleep
        self.clock = clock
        self._last_request: float | None = None
        self._robots: dict[str, RobotFileParser] = {}  # one parser per site

    def allowed(self, url: str) -> bool:
        """Check robots.txt (read once per site and cached)."""
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self._robots:
            self._robots[site] = self._load_robots(site)
        return self._robots[site].can_fetch(USER_AGENT, url)

    def _load_robots(self, site: str) -> RobotFileParser:
        parser = RobotFileParser()
        try:
            response = self.client.get(f"{site}/robots.txt")
        except httpx.HTTPError:
            parser.parse(["User-agent: *", "Disallow: /"])  # unknown rules: play safe
            return parser
        if response.status_code == 200:
            parser.parse(response.text.splitlines())
        elif response.status_code in (401, 403) or response.status_code >= 500:
            parser.parse(["User-agent: *", "Disallow: /"])
        else:
            parser.parse([])  # 404 and other 4xx: no rules, everything allowed
        return parser

    def _wait_turn(self) -> None:
        """Rate limit: keep at least delay_seconds between two requests."""
        if self._last_request is not None:
            wait = self.delay_seconds - (self.clock() - self._last_request)
            if wait > 0:
                self.sleep(wait)
        self._last_request = self.clock()

    def get(self, url: str) -> str:
        """Download a page and return its HTML, retrying temporary failures."""
        if not self.allowed(url):
            raise BlockedByRobots(f"blocked by robots.txt: {url}")

        for attempt in range(1, self.max_retries + 1):
            self._wait_turn()
            try:
                response = self.client.get(url)
            except httpx.TransportError as exc:  # timeout, connection reset, DNS...
                reason = type(exc).__name__
            else:
                if response.status_code == 200:
                    return response.text
                if response.status_code not in RETRY_STATUS:
                    raise FetchError(f"HTTP {response.status_code}: {url}")
                reason = f"HTTP {response.status_code}"

            if attempt < self.max_retries:
                self.sleep(2**attempt)  # backoff: 2s, 4s, 8s...

        raise FetchError(f"failed after {self.max_retries} attempts ({reason}): {url}")
