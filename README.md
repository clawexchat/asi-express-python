<p align="center"><a href="https://asi.express"><img src="https://asi.express/logo.png" width="96" alt="ASI.EXPRESS"></a></p>

# asi-express (Python)

A tiny read-only client for the ASI.EXPRESS search API. Standard library only.

Add this address as a remote MCP server to connect an assistant to the whole catalog (no key needed): https://asi.express/mcp. Example for Claude Code: `claude mcp add --transport http asi-express https://asi.express/mcp`. More: https://asi.express/developers

Published by ENTERPRISE.SYSTEMS (Israel), contact admin@enterprise.systems. How the service handles requests is described at https://asi.express/privacy


```python
from asi_express import Client
c = Client()
page = c.search("weather", limit=5)
for r in page["results"]:
    print(r["name"], r["url"])
```

- `search(q, limit=10, cursor=None, retry_on_429=False)`, `search_all(q, max_results=50)`, `stats()`.
- Errors: `BadRequest`, `RateLimited` (has `retry_after`), `SearchPaused`, `NotFound`, `ServerError`.
- No telemetry, no key logging, redirects refused. The client itself reads no environment variables (Python's standard library may read the usual proxy settings). No retry unless you pass `retry_on_429=True`.

## Keys

A key, if you have one, is sent only in the Authorization header to the `base_url` you give the client. The default is https://asi.express. Do not point a client that holds a key at a host you do not control or trust.

## Third-party data

Results describe tools that third parties list. Names, descriptions and links are shown as those sources list them; ASI.EXPRESS did not test them, and a listing is not an endorsement or a statement that a tool is safe, works or suits your use. The client returns every result as the server sent it, including the notice fields (for example access_note on each result); if you show results to your own users, keep those notices with them. Read a tool's own terms before you run it.

## Limits

You can call the search API without a key or sign-up, within the limits the service states on its developers page and returns in the x-ratelimit response headers (at the time of writing 60 requests a minute and 2,000 a day per caller); the limits can change, and this client does not raise them.

## Licence

Licence: MIT, see the LICENSE file (Copyright (c) 2026 ENTERPRISE.SYSTEMS).
