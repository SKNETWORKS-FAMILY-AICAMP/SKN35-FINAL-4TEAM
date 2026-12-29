"""Security policy and actual TLS transport tests; no real network target or credential."""

import ipaddress
import json
import socket
import ssl
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from slotagent.api import external_diagnostics, external_https, external_probe
from slotagent.api.eng_app import create_app
from slotagent.api.external_https import HttpsDiagnosticError, HttpsTarget, resolve_public, validate_https_endpoint

KEY = "local-fixture-secret-key"
TARGET = "https://diagnostic.example/v1/agent"
ROUTE = "/api/diagnostics/external/compare"


@pytest.mark.parametrize("endpoint", [
    "http://diagnostic.example/agent", "https://127.0.0.1/agent", "https://[::1]/agent",
    "https://user:pass@diagnostic.example/agent", "https://diagnostic.example:444/agent",
    "https://diagnostic.example/agent?token=secret", "https://diagnostic.example/#a",
    "https://localhost/agent", "https://diagnostic.example//other", "https://diagnostic.example/\n",
    "https://diagnostic.example/agent\\ignored", "https://diagnostic.example.:443/agent",
])
def test_endpoint_rejects_unsafe_forms(endpoint):
    with pytest.raises(HttpsDiagnosticError, match="invalid_endpoint"):
        validate_https_endpoint(endpoint)


def test_https_endpoint_canonical():
    assert validate_https_endpoint("https://Diagnostic.Example:443/v1/agent") == HttpsTarget(
        "diagnostic.example", "/v1/agent",
    )


def answers(address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 443)


@pytest.mark.parametrize("blocked", [
    "127.0.0.1", "10.0.0.1", "172.16.1.1", "192.168.0.1", "169.254.169.254", "100.64.0.1",
    "0.0.0.0", "224.0.0.1", "192.0.2.1", "::1", "fc00::1", "fe80::1", "ff02::1",
    "::ffff:8.8.8.8", "64:ff9b::a00:1", "2002:0a00:0001::1",
])
def test_entire_dns_set_must_be_public(monkeypatch, blocked):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [answers("8.8.8.8"), answers(blocked)])
    with pytest.raises(HttpsDiagnosticError, match="blocked_address"):
        resolve_public(validate_https_endpoint(TARGET))


def test_dns_public_dedup_and_failure(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        answers("8.8.8.8"), answers("8.8.8.8"), answers("2606:4700::1111"),
    ])
    assert [str(ip) for ip in resolve_public(validate_https_endpoint(TARGET))] == ["8.8.8.8", "2606:4700::1111"]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])
    with pytest.raises(HttpsDiagnosticError, match="dns_failed"):
        resolve_public(validate_https_endpoint(TARGET))


@pytest.fixture
def local_tls(monkeypatch, tmp_path):
    # Test-only resolver and CA: production DNS policy never permits loopback.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "diagnostic.example")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("diagnostic.example")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    certfile, keyfile = tmp_path / "cert.pem", tmp_path / "key.pem"
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["Authorization"], self.headers["Host"], body))
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9/secret")
                self.end_headers()
                return
            if self.path == "/unauthorized":
                self.send_response(401)
                self.end_headers()
                return
            if self.path == "/large":
                value = b" " * (external_https.MAX_RESPONSE_BYTES + 1)
            else:
                output = {"nested": [KEY]} if self.path == "/echo-key" else body["input"]
                value = json.dumps({"trial_id": body["trial_id"], "output": output, "agent_version": "v1"}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(value)))
            self.end_headers()
            self.wfile.write(value)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certfile, keyfile)
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original = external_https.PinnedHTTPSConnection
    client_context = ssl.create_default_context(cafile=str(certfile))

    def test_connection(hostname, address, **kwargs):
        conn = original(hostname, address, **kwargs)
        conn.port = server.server_port
        return conn

    def no_dns(*args, **kwargs):
        raise AssertionError("Pinned TLS connection must not resolve DNS again")

    monkeypatch.setattr(external_https, "resolve_public", lambda target: [ipaddress.ip_address("127.0.0.1")])
    monkeypatch.setattr(external_https, "PinnedHTTPSConnection", test_connection)
    monkeypatch.setattr(ssl, "create_default_context", lambda: client_context)
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    try:
        yield seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def diagnose(url):
    return external_probe.diagnose_agent_v1(
        url, KEY, external_probe.TrialRequest(trial_id=1, input="hello"), external_https=True,
    )


def test_actual_tls_pinned_ip_and_hostname(local_tls):
    report = diagnose(TARGET)
    assert report["status"] == "ok" and report["output"] == "hello"
    assert local_tls[0][1] == f"Bearer {KEY}"
    assert local_tls[0][2].startswith("diagnostic.example")
    assert KEY not in json.dumps(report)
    wrong = diagnose("https://wrong.example/v1/agent")
    assert wrong["error_code"] == "tls_failed"
    assert len(local_tls) == 1  # certificate mismatch stopped before the request


@pytest.mark.parametrize(("path", "error"), [
    ("/redirect", "redirect_blocked"),
    ("/unauthorized", "authentication_failed"),
    ("/large", "response_too_large"),
    ("/echo-key", "invalid_response"),
])
def test_actual_tls_rejects_redirect_size_and_secret(local_tls, path, error):
    report = diagnose("https://diagnostic.example" + path)
    assert report["error_code"] == error
    assert len(local_tls) == 1 and KEY not in json.dumps(report)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_MODE", "external_https")
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT", TARGET)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_KEY", KEY)
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_MODE", "external_https")
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_ENDPOINT", TARGET + "/variant")
    monkeypatch.setenv("SLOTAGENT_BASIC_DIAGNOSTIC_B_KEY", KEY)
    monkeypatch.setattr(external_diagnostics, "_external_attempts", external_diagnostics.deque())
    with TestClient(create_app(lambda: pytest.fail("Must not use DB"))) as http:
        yield http


def test_external_report_and_rate_limit(client, local_tls):
    questions = {"questions": ["q1", "q2", "q3", "q4", "q5"], "read_only_confirmed": True}
    response = client.post(ROUTE, json=questions)
    assert response.status_code == 200
    report = response.json()
    assert report["scope"] == {"A": "external_https", "B": "external_https"}
    assert all(row[label]["status"] == "ok" for row in report["results"] for label in ("A", "B"))
    assert KEY not in response.text
    assert client.post(ROUTE, json=questions).status_code == 429
    assert len(local_tls) == 10


def test_external_blocked_dns_stops_before_send(client, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [answers("8.8.8.8"), answers("127.0.0.1")])
    response = client.post(ROUTE, json={"questions": ["one", "two"], "read_only_confirmed": True})
    report = response.json()
    for label in ("A", "B"):
        assert report["results"][0][label]["error_code"] == "blocked_address"
        assert report["results"][1][label]["status"] == "not_run"


def test_external_disabled_without_mode_and_key_not_accepted(client, monkeypatch):
    assert client.post(ROUTE, json={"questions": ["one"], "api_key": "client-secret", "read_only_confirmed": True}).status_code == 422
    monkeypatch.delenv("SLOTAGENT_BASIC_DIAGNOSTIC_MODE")
    assert client.post(ROUTE, json={"questions": ["one"], "read_only_confirmed": True}).status_code == 503

def test_untrusted_tls_ca_stops_before_request(local_tls, monkeypatch):
    monkeypatch.setattr(ssl, "create_default_context", lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    assert diagnose(TARGET)["error_code"] == "tls_failed"
    assert local_tls == []


def test_only_one_external_batch_at_a_time(client):
    assert external_diagnostics._external_lock.acquire(blocking=False)
    try:
        assert client.post(ROUTE, json={"questions": ["busy"], "read_only_confirmed": True}).status_code == 429
        assert not external_diagnostics._external_attempts
    finally:
        external_diagnostics._external_lock.release()
