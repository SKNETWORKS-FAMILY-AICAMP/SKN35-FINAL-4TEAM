"""Operator-configured HTTPS transport for basic API diagnostics.

Resolve and validate all addresses, then connect only to the selected numeric IP.
The original DNS hostname is kept for TLS identity verification and the Host header.
"""

import http.client
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_RESPONSE_BYTES = 1024 * 1024
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
_BLOCKED_TRANSITION = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("2002::/16"),
    ipaddress.ip_network("2001::/32"),
)


class HttpsDiagnosticError(RuntimeError):
    def __init__(self, code: str, status_code: int | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class HttpsTarget:
    hostname: str
    path: str


def validate_https_endpoint(endpoint: str) -> HttpsTarget:
    if not endpoint or len(endpoint) > 2048 or not endpoint.isascii() or any(
        ord(c) <= 32 or ord(c) >= 127 or c == "\\" for c in endpoint
    ):
        raise HttpsDiagnosticError("invalid_endpoint")
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
        port = url.port
    except ValueError:
        raise HttpsDiagnosticError("invalid_endpoint") from None
    if (
        url.scheme != "https" or url.username is not None or url.password is not None
        or "?" in endpoint or "#" in endpoint or port not in (None, 443)
        or url.netloc.lower() not in (host, f"{host}:443")
        or len(host) > 253 or "." not in host or not all(_LABEL.fullmatch(label) for label in host.split("."))
        or not host.split(".")[-1].isalpha()
        or url.path.startswith("//")
    ):
        raise HttpsDiagnosticError("invalid_endpoint")
    return HttpsTarget(host, url.path or "/")


def _public_ip(address: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        raise HttpsDiagnosticError("blocked_address") from None
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback:
        raise HttpsDiagnosticError("blocked_address")
    if isinstance(ip, ipaddress.IPv6Address) and (
        ip.ipv4_mapped is not None or ip.is_site_local or ip.scope_id is not None
        or any(ip in net for net in _BLOCKED_TRANSITION)
    ):
        raise HttpsDiagnosticError("blocked_address")
    return ip


def resolve_public(target: HttpsTarget) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        answers = socket.getaddrinfo(target.hostname, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except OSError:
        raise HttpsDiagnosticError("dns_failed") from None
    if not answers:
        raise HttpsDiagnosticError("dns_failed")
    # Reject a mixed public/private answer, not merely the selected entry.
    return list(dict.fromkeys(_public_ip(answer[4][0]) for answer in answers))


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname: str, address, *, timeout: float, context: ssl.SSLContext):
        super().__init__(hostname, port=443, timeout=timeout, context=context)
        self._address = address
        self._tls_context = context

    def connect(self):
        # No second hostname resolution and no proxy/tunnel. Keep DNS name for certificate and SNI.
        family = socket.AF_INET6 if self._address.version == 6 else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect((str(self._address), self.port))
            self.sock = self._tls_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def post_https(endpoint: str, api_key: str, body: bytes, timeout_sec: float) -> tuple[int, bytes]:
    target = validate_https_endpoint(endpoint)
    addresses = resolve_public(target)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # Only one connection attempt: no hidden retries or resend of the POST.
    connection = PinnedHTTPSConnection(target.hostname, addresses[0], timeout=timeout_sec, context=context)
    try:
        connection.request("POST", target.path, body=body, headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Connection": "close",
        })
        with connection.getresponse() as response:
            status = response.status
            if 300 <= status < 400:
                raise HttpsDiagnosticError("redirect_blocked", status)
            if status == 401:
                raise HttpsDiagnosticError("authentication_failed", status)
            if not 200 <= status < 300:
                raise HttpsDiagnosticError("http_error", status)
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise HttpsDiagnosticError("invalid_response", status)
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise HttpsDiagnosticError("response_too_large", status)
            return status, raw
    except ssl.SSLError:
        raise HttpsDiagnosticError("tls_failed") from None
    except TimeoutError:
        raise HttpsDiagnosticError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise HttpsDiagnosticError("connection_error") from None
    finally:
        connection.close()
