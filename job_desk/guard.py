"""Runs before every browser step of `websites.py` and refuses an address that isn't on the list for this job.

Claude Code starts it with the step as JSON on standard input and the allowed sites as arguments. Any doubt means no.
"""

import json
import sys
from urllib.parse import urlsplit


def addresses(x):
    """Every value called "url", also inside a batch of steps."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "url":
                yield v
            yield from addresses(v)
    elif isinstance(x, list):
        for v in x:
            yield from addresses(v)


def allowed(url, sites) -> bool:
    if url in ("back", "forward", "about:blank"):
        return True
    url = str(url)
    try:
        parts = urlsplit(url if "://" in url else "https://" + url)
        host = (parts.hostname or "").lower()
        full = f"{host}:{parts.port}" if parts.port else host
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or "\\" in url or ".." in url:
        return False
    # a site with a path, like docs.google.com/forms, allows only that part of it
    return any((host + parts.path).startswith(s + "/") if "/" in s else full == s or host == s or host.endswith("." + s) for s in sites)


def main():
    try:
        step = json.loads(sys.stdin.buffer.read())
        if all(allowed(u, sys.argv[1:]) for u in addresses(step["tool_input"])):
            return 0
    except (ValueError, KeyError, TypeError):
        pass
    print("Job Desk only allows the advert's own site here. Reach the employer's form by clicking the links on the page.", file=sys.stderr)
    return 2  # tells Claude Code to refuse the step


if __name__ == "__main__":
    sys.exit(main())
