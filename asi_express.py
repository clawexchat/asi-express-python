"""asi-express: a tiny read-only client for the ASI.EXPRESS search API (v0.1.2).

Standard library only. Three lines to a first result:

    from asi_express import Client
    print(Client().search("weather")["results"][0]["name"])

Rules kept by this client: no telemetry, no analytics call, no key logging, no key in URLs, no environment variables read,
no automatic retry (one polite wait on a 429 only when the caller passes retry_on_429=True), redirects are refused so a key is
never sent to another host. Results are returned exactly as the server sent them, with its third_party_notice field kept:
the entries are third-party listings, not checked or endorsed by us.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

__version__ = "0.1.2"
__all__ = ["Client", "AsiExpressError", "BadRequest", "RateLimited", "SearchPaused", "ServerError", "NotFound"]

DEFAULT_BASE_URL = "https://asi.express"
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_PAGES = 200
MAX_Q = 200
MAX_LIMIT = 10


class AsiExpressError(Exception):
    """Base class of every error this client raises on purpose."""


class BadRequest(AsiExpressError):
    """HTTP 400 (or a client-side check that the server would refuse)."""


class RateLimited(AsiExpressError):
    """HTTP 429. retry_after is the wait in seconds the server asked for (None if it did not say)."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class SearchPaused(AsiExpressError):
    """HTTP 503 with the code search_paused: searching is paused for today."""


class NotFound(AsiExpressError):
    """HTTP 404."""


class ServerError(AsiExpressError):
    """Any other failure: 5xx, a redirect, a network error or an answer that is not JSON."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _int_or_none(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class Client:
    def __init__(self, base_url=DEFAULT_BASE_URL, key=None, timeout=15.0, sleep=time.sleep):
        u = urllib.parse.urlsplit(base_url) if isinstance(base_url, str) else None
        if u is None or not u.hostname or u.username or u.password or not (
                u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"))):
            raise ValueError("base_url must be https:// (plain http only for 127.0.0.1 / localhost tests)")
        self.base_url = base_url.rstrip("/")
        self._key = key
        self.timeout = timeout
        self._sleep = sleep
        self._opener = urllib.request.build_opener(_NoRedirect)

    def __repr__(self):
        return "Client(base_url=%r, key=%s)" % (self.base_url, "set" if self._key else "None")

    def _get(self, path, params=None):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"accept": "application/json", "user-agent": "asi-express-python/" + __version__}
        if self._key:
            headers["authorization"] = "Bearer " + self._key
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            resp = self._opener.open(req, timeout=self.timeout)
            status, hdrs, raw = resp.status, resp.headers, resp.read(MAX_BODY_BYTES + 1)
        except urllib.error.HTTPError as e:
            status, hdrs, raw = e.code, e.headers, e.read(MAX_BODY_BYTES + 1)
        except (urllib.error.URLError, OSError) as e:
            raise ServerError("network error: %s" % type(e).__name__)
        if len(raw) > MAX_BODY_BYTES:
            raise ServerError("answer larger than %d bytes refused" % MAX_BODY_BYTES)
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            body = None
        rate = {"limit": _int_or_none(hdrs.get("x-ratelimit-limit")), "remaining": _int_or_none(hdrs.get("x-ratelimit-remaining"))}
        if status == 200 and isinstance(body, dict):
            return body, rate
        err = body.get("error") if isinstance(body, dict) and isinstance(body.get("error"), dict) else {}
        hint = str(err.get("hint") or "")
        code = str(err.get("code") or "")
        if status == 400:
            raise BadRequest(hint or "bad request")
        if status == 404:
            raise NotFound(hint or "not found")
        if status == 429:
            ra = _int_or_none(hdrs.get("retry-after"))
            if ra is None:
                ra = _int_or_none(err.get("retry_after_seconds"))
            raise RateLimited(hint or "rate limited", ra)
        if status == 503 and code == "search_paused":
            raise SearchPaused(hint or "searching is paused for today")
        if 300 <= status < 400:
            raise ServerError("refused a redirect (HTTP %d)" % status)
        raise ServerError("HTTP %d%s" % (status, (": " + hint) if hint else ""))

    def search(self, q, limit=10, cursor=None, retry_on_429=False):
        """One page of results: the server's JSON plus a 'rate' dict {limit, remaining}. cursor is the previous next_cursor, unchanged."""
        if not isinstance(q, str) or not (1 <= len(q) <= MAX_Q):
            raise BadRequest("q must be 1 to %d characters" % MAX_Q)
        if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= MAX_LIMIT):
            raise BadRequest("limit must be 1 to %d" % MAX_LIMIT)
        params = {"q": q, "limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        tries = 2 if retry_on_429 else 1
        for i in range(tries):
            try:
                body, rate = self._get("/search", params)
                break
            except RateLimited as e:
                if i + 1 >= tries:
                    raise
                self._sleep(min(max(e.retry_after or 1, 0), 30))
        out = dict(body)
        out["rate"] = rate
        return out

    def search_all(self, q, max_results=50, page_size=10):
        """Iterate results over pages, following next_cursor, and stop at max_results (never without a cap)."""
        if not isinstance(max_results, int) or isinstance(max_results, bool) or not (1 <= max_results <= 1000):
            raise BadRequest("max_results must be 1 to 1000")
        got = 0
        cursor = None
        for _ in range(MAX_PAGES):
            if got >= max_results:
                return
            page = self.search(q, limit=min(page_size, MAX_LIMIT), cursor=cursor)
            if not page.get("results"):
                return
            for r in page.get("results", []):
                yield r
                got += 1
                if got >= max_results:
                    return
            cursor = page.get("next_cursor")
            if not cursor:
                return

    def stats(self):
        """Catalog size and the like (the server caches it for up to an hour)."""
        body, rate = self._get("/api/v1/stats")
        out = dict(body)
        out["rate"] = rate
        return out
