"""Hard rule 8: nothing leaves the machine. Every model address goes through here."""

from __future__ import annotations

from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class NotLocal(RuntimeError):
    """A model address is not on this machine."""


def require_local(url: str) -> str:
    if urlparse(url).hostname not in LOCAL_HOSTS:
        raise NotLocal(f"{url} is not on this machine; hosted model APIs are not allowed")
    return url
