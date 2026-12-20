"""Small HTTP client: no proxy, no redirect, a total deadline and an immediate cancellation.

`http.client` ignores the proxy variables and never follows a redirect. Both
matter: a request meant for this computer must not be sent elsewhere.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from engine.diagnostics.errors import AIProviderError

MAX_ANSWER = 4 * 1024 * 1024


def is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_endpoint(url: str, provider_id: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise AIProviderError(f"Adresse invalide : {url}", provider_id=provider_id, code="AI_NOT_CONFIGURED")
    if parts.scheme == "http" and not is_loopback(url):
        raise AIProviderError("Une adresse distante doit utiliser https.", provider_id=provider_id, code="AI_NOT_CONFIGURED")


@contextmanager
def request(
    provider_id: str, method: str, url: str, body: dict[str, Any] | None = None, *, headers: dict[str, str] | None = None,
    timeout: float, should_cancel: Callable[[], bool] = lambda: False,
) -> Iterator[http.client.HTTPResponse]:
    """Open a request. A watcher closes the connection on timeout or cancellation."""
    check_endpoint(url, provider_id)
    parts = urlsplit(url)
    host = "127.0.0.1" if parts.hostname == "localhost" else parts.hostname or ""
    connection: http.client.HTTPConnection
    if parts.scheme == "https":
        connection = http.client.HTTPSConnection(host, parts.port, timeout=min(timeout, 10), context=ssl.create_default_context())
    else:
        connection = http.client.HTTPConnection(host, parts.port, timeout=min(timeout, 10))
    stopped: list[str] = []
    done = threading.Event()
    deadline = time.monotonic() + timeout

    def watch() -> None:
        while not done.wait(0.1):
            reason = "cancelled" if should_cancel() else "timeout" if time.monotonic() > deadline else None
            if reason:
                stopped.append(reason)
                try:
                    kept.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return

    def failure(message: str) -> AIProviderError:
        if stopped == ["cancelled"]:
            return AIProviderError("Demande annulée.", provider_id=provider_id, code="AI_CANCELLED")
        if stopped == ["timeout"]:
            return AIProviderError(f"Aucune réponse complète en {timeout:g} s.", provider_id=provider_id, code="AI_TIMEOUT")
        return AIProviderError(message, provider_id=provider_id, code="AI_UNAVAILABLE")

    try:
        connection.connect()
        assert connection.sock is not None
        kept = connection.sock  # http.client forgets it when the server closes after the answer
        kept.settimeout(None)  # the watcher owns the deadline from here
        threading.Thread(target=watch, daemon=True).start()
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        connection.request(method, parts.path or "/", payload, {"Content-Type": "application/json", "Accept": "application/json", **(headers or {})})
        response = connection.getresponse()
        if response.status != 200:
            detail = response.read(2000).decode("utf-8", "replace")
            raise failure(f"Le service a répondu {response.status} : {detail[:300]}")
        yield response
        if stopped:
            raise failure("")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise failure(f"L'échange avec {parts.scheme}://{parts.netloc} a échoué : {exc}") from exc
    finally:
        done.set()
        connection.close()


def read_json(response: http.client.HTTPResponse) -> dict[str, Any]:
    data = response.read(MAX_ANSWER + 1)
    if len(data) > MAX_ANSWER:
        raise ValueError("réponse trop volumineuse")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("réponse inattendue")
    return value
