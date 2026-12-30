"""Fetch GitHub tags with pagination (stdlib only)."""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from .http import FetchError, fetch

def next_link(link_header: str) -> str | None:
    for part in link_header.split(","):
        match = re.match(r"\s*<([^>]+)>(.*)", part)
        if match:
            for param in match.group(2).split(";"):
                rel = re.match(r'\s*rel\s*=\s*(?:"([^"]*)"|([^;\s]+))', param, re.I)
                if rel and "next" in (rel.group(1) or rel.group(2)).lower().split():
                    return match.group(1)
    return None


def fetch_github_tags(owner: str, repo: str, get=fetch) -> set[str]:
    """Return the set of tag names for a GitHub repo. Follows pagination.

    Raises FetchError when the repo does not exist or the fetch fails.
    """
    tags: set[str] = set()
    url: str | None = f"https://api.github.com/repos/{quote(owner, safe="")}/{quote(repo, safe="")}/tags?per_page=100"
    seen = set()
    while url:
        if url in seen or len(seen) >= 1000:
            raise FetchError("GitHub pagination cycle or page limit exceeded")
        seen.add(url)
        try:
            body, headers = get(url)
        except FetchError as exc:
            if "HTTP 404" in str(exc):
                raise FetchError(
                    f"repo {owner}/{repo} not found on GitHub"
                ) from exc
            raise
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise FetchError(f"GET {url}: invalid JSON: {exc}") from exc
        if not isinstance(payload, list):
            raise FetchError(f"GET {url}: unexpected GitHub API response")
        for entry in payload:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]:
                tags.add(entry["name"])
        url = next_link(headers.get("Link", "") or headers.get("link", ""))
    return tags
