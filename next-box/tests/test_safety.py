"""Evolve, round 1, package A: safety fixes and one release channel.

1. CalDAV connects to the IP address `providers.http.resolve_public` checked (DNS rebinding), like .ics already did.
2. /health touches the database and answers 503 {"ok": false}, nothing more, when it can't.
3. The Content-Security-Policy also locks <base>, forms and plug-ins.
4. Sign-up always needs an invite code, in the library too.
5. One release channel: the RELEASE file names the branch; nothing in scripts/ or nextbox/ bakes it in.

Nothing here reaches the network: every socket connect is written down and refused, or sent to a server on this
computer instead, and DNS answers come from the test.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import itertools
import os
import re
import shutil
import socket
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from nextbox import calendars, server
from nextbox.auth import INVITE_REQUIRED, Accounts, AuthError
from nextbox.config import PROJECT_DIR, release_branch
from nextbox.providers import http as provider_http
from nextbox.providers.base import ProviderError
from nextbox.providers.caldav_tasks import CalDAVTasks
from nextbox.server import create_app

PUBLIC4, PUBLIC4_B = "93.184.216.34", "93.184.216.35"  # example.com's address, and its neighbour
PUBLIC6 = "2606:2800:220:1:248:1893:25c8:1946"          # example.com's IPv6 address
PRIVATE = "127.0.0.1"
ICS = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:Work\r\nEND:VCALENDAR\r\n"
BRANCH = (PROJECT_DIR / "RELEASE").read_text().strip()


# =============================================================== 1. CalDAV: connect to the address that was checked
@pytest.fixture
def outside(monkeypatch):
    """A home Next Box with the default rule (no private addresses), and no proxy in the way of niquests (which
    remembers the environment's proxies for the whole process once it has read them: niquests.utils.getproxies)."""
    from niquests import utils as niquests_utils
    monkeypatch.delenv("NEXTBOX_ALLOW_PRIVATE_URLS", raising=False)
    monkeypatch.delenv("NEXTBOX_HOSTED", raising=False)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    niquests_utils.getproxies.cache_clear()
    niquests_utils.getproxies_environment.cache_clear()
    yield
    niquests_utils.getproxies.cache_clear()
    niquests_utils.getproxies_environment.cache_clear()


class FakeDns:
    """socket.getaddrinfo answers from a list, then with `then` for ever, and remembers every lookup."""

    def __init__(self, monkeypatch, *first: str, then: str):
        self.calls: list[str] = []
        self.answers = itertools.chain(first, itertools.repeat(then))
        monkeypatch.setattr(socket, "getaddrinfo", self)

    def __call__(self, host, port, *args, **kwargs):
        self.calls.append(host)
        ip = next(self.answers)
        if ":" in ip:
            return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, port, 0, 0))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]


def record_connects(monkeypatch, redirect: dict | None = None) -> list:
    """Every socket connect is written down (the address it was for) and refused, or sent to a server on this
    computer instead (`redirect`: (ip, port) -> (127.0.0.1, port)). Nothing ever leaves this computer."""
    seen: list = []
    real = socket.socket.connect

    def connect(self, address):
        seen.append(tuple(address))
        target = (redirect or {}).get(tuple(address[:2]))
        if target is None:
            raise ConnectionRefusedError("the test refuses every real connection")
        return real(self, target)
    monkeypatch.setattr(socket.socket, "connect", connect)
    return seen


def pinned_table(session):
    """The name table guard_session gave a niquests session, or None when it left the session alone."""
    from niquests.packages.urllib3.contrib.resolver.in_memory import InMemoryResolver
    resolver = session.get_adapter("https://")._resolver
    return resolver if isinstance(resolver, InMemoryResolver) else None


@pytest.mark.parametrize("pinned", [True, False])
@pytest.mark.parametrize("source", ["tasks", "calendar"])
def test_caldav_connects_to_the_checked_address_never_to_a_second_lookup(monkeypatch, outside, pinned, source):
    """The name answers public to the two checks (the address typed, then the first request) and private to any
    lookup after that: a rebinding attack. Pinned, the session never looks the name up itself and connects to the
    public address on the typed port. Unpinned (the control: the pin switched off), its own third lookup gets the
    private answer and the connection would reach the home network."""
    dns = FakeDns(monkeypatch, PUBLIC4, PUBLIC4, then=PRIVATE)
    seen = record_connects(monkeypatch)
    if not pinned:
        monkeypatch.setattr(provider_http, "_pin_session", lambda session: None)
    url = "https://cal.example.com:8443/dav/"
    with pytest.raises(ProviderError, match="Couldn't reach"):
        if source == "tasks":
            CalDAVTasks(url, "sam", "app-password").check()
        else:
            calendars.CalDAVCalendars(url, "sam", "app-password").check()
    if pinned:
        assert seen == [(PUBLIC4, 8443)]
        assert dns.calls == ["cal.example.com", "cal.example.com"]  # the two checks; the session never asked
    else:
        assert seen == [(PRIVATE, 8443)]  # what the fix closes
        assert len(dns.calls) == 3


def test_caldav_pins_an_ipv6_address(monkeypatch, outside):
    """A name with only an IPv6 address: the table holds that address (as IPv6), and nothing else is ever connected
    to. (The connect itself needs IPv6 on the PC the tests run on, so what the table answers is what's checked.)"""
    import caldav
    dns = FakeDns(monkeypatch, PUBLIC6, PUBLIC6, then=PRIVATE)
    seen = record_connects(monkeypatch)
    url = provider_http.check_public_url("https://six.example.com/dav/")
    client = caldav.DAVClient(url=url, username="sam", password="pw", timeout=20, enable_rfc6764=False)
    provider_http.guard_session(client.session)
    with pytest.raises(ProviderError, match="Couldn't reach"):
        CalDAVTasks(url, "sam", "pw", client=client).check()
    table = pinned_table(client.session)
    assert table is not None
    records = table.getaddrinfo("six.example.com", 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
    assert [(r[0], r[4][:2]) for r in records] == [(socket.AF_INET6, (PUBLIC6, 443))]
    assert all(address[0] == PUBLIC6 for address in seen) and PRIVATE not in str(seen)
    assert dns.calls == ["six.example.com", "six.example.com"]


def test_a_private_answer_on_a_later_check_is_refused_before_anything_is_sent(monkeypatch, outside):
    dns = FakeDns(monkeypatch, PUBLIC4, then=PRIVATE)  # public when typed, private by the time the request goes
    seen = record_connects(monkeypatch)
    with pytest.raises(ProviderError, match="private network"):
        CalDAVTasks("https://cal.example.com/dav/", "sam", "pw").check()
    assert seen == [] and len(dns.calls) == 2


def test_hosted_pins_whatever_the_private_setting_says(monkeypatch, outside):
    monkeypatch.setenv("NEXTBOX_HOSTED", "1")
    monkeypatch.setenv("NEXTBOX_ALLOW_PRIVATE_URLS", "1")  # ignored at the host (SPEC §35)
    dns = FakeDns(monkeypatch, PUBLIC4, PUBLIC4, then=PRIVATE)
    seen = record_connects(monkeypatch)
    with pytest.raises(ProviderError, match="Couldn't reach"):
        CalDAVTasks("https://cal.example.com/dav/", "sam", "pw").check()
    assert seen == [(PUBLIC4, 443)] and len(dns.calls) == 2
    FakeDns(monkeypatch, PRIVATE, then=PRIVATE)
    with pytest.raises(ProviderError, match="private network"):
        CalDAVTasks("https://cal.example.com/dav/", "sam", "pw").check()


@contextlib.contextmanager
def plain_server(answer):
    """An http server on this computer; `answer(handler)` gives (status, headers, body). Yields (url, hits)."""
    hits: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def _any(self):
            hits.append({"method": self.command, "path": self.path, "host": self.headers.get("Host")})
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, headers, body = answer(self)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_PROPFIND = do_OPTIONS = do_REPORT = do_POST = do_PUT = _any

        def log_message(self, *args):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv, hits
    finally:
        srv.shutdown()
        srv.server_close()


def test_at_home_with_private_servers_allowed_the_session_stays_unpinned(monkeypatch):
    """NEXTBOX_ALLOW_PRIVATE_URLS=1 (conftest sets it): a CalDAV server on the home network works as before, with
    niquests' own name lookups and no table."""
    import caldav
    with plain_server(lambda h: (500, {}, b"")) as (srv, hits):
        url = f"http://127.0.0.1:{srv.server_port}/dav/"
        client = caldav.DAVClient(url=url, username="sam", password="pw", timeout=20, enable_rfc6764=False)
        provider_http.guard_session(client.session)
        assert pinned_table(client.session) is None
        with pytest.raises(ProviderError, match="Couldn't reach"):
            CalDAVTasks(url, "sam", "pw", client=client).check()
    assert hits and hits[0]["host"] == f"127.0.0.1:{srv.server_port}"


def _certificates(folder: Path) -> tuple[Path, Path, Path]:
    """A throwaway certificate authority and one server certificate for a.example.test and b.example.test."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def make(name, issuer_name, issuer_key, key, ca, sans=()):
        now = dt.datetime.now(dt.timezone.utc)
        b = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer_name).public_key(key.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
             .not_valid_after(now + dt.timedelta(days=1))
             .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
        if sans:
            b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), critical=False)
        return b.sign(issuer_key, hashes.SHA256())
    ca_key, leaf_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Next Box test CA")])
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "a.example.test")])
    ca = make(ca_name, ca_name, ca_key, ca_key, True)
    leaf = make(leaf_name, ca_name, ca_key, leaf_key, False, ("a.example.test", "b.example.test"))
    paths = folder / "ca.pem", folder / "cert.pem", folder / "key.pem"
    paths[0].write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths[2].write_bytes(leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()))
    return paths


@contextlib.contextmanager
def tls_server(answer, cert: Path, key: Path):
    """plain_server behind TLS; also writes down the server name each handshake asked for (SNI)."""
    names: list[str] = []
    with plain_server(answer) as (srv, hits):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        ctx.sni_callback = lambda sock, name, context: names.append(name)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        yield srv, hits, names


def test_every_hop_is_checked_pinned_and_still_verified_as_the_name(monkeypatch, outside, tmp_path):
    """The whole pinned path over TLS, on this computer: a.example.test answers with a redirect to b.example.test, and
    both are reached at the address the check returned (the connect is sent to the local servers from there), each
    asking for its name in the Host header and the TLS handshake (SNI), with the certificate checked against it."""
    import caldav
    ca, cert, key = _certificates(tmp_path)
    with tls_server(lambda h: (500, {}, b""), cert, key) as (b_srv, b_hits, b_names):
        b_url = f"https://b.example.test:{b_srv.server_port}/dav/"
        with tls_server(lambda h: (301, {"Location": b_url}, b""), cert, key) as (a_srv, a_hits, a_names):
            a_url = f"https://a.example.test:{a_srv.server_port}/dav/"
            dns = FakeDns(monkeypatch, PUBLIC4, PUBLIC4_B, then=PRIVATE)
            seen = record_connects(monkeypatch, redirect={(PUBLIC4, a_srv.server_port): ("127.0.0.1", a_srv.server_port),
                                                         (PUBLIC4_B, b_srv.server_port): ("127.0.0.1", b_srv.server_port)})
            client = caldav.DAVClient(url=a_url, username="sam", password="pw", timeout=20, enable_rfc6764=False,
                                      ssl_verify_cert=str(ca))
            provider_http.guard_session(client.session)
            with pytest.raises(ProviderError, match="Couldn't reach"):
                CalDAVTasks(a_url, "sam", "pw", client=client).check()
    assert dns.calls == ["a.example.test", "b.example.test"]
    assert seen == [(PUBLIC4, a_srv.server_port), (PUBLIC4_B, b_srv.server_port)]
    assert a_hits[0]["host"] == f"a.example.test:{a_srv.server_port}" and a_names == ["a.example.test"]
    assert b_hits[0]["host"] == f"b.example.test:{b_srv.server_port}" and b_names == ["b.example.test"]


def test_guard_session_wraps_every_adapter_the_session_has(monkeypatch, outside):
    import niquests
    session = niquests.Session()
    provider_http.guard_session(session)
    assert pinned_table(session) is not None
    for prefix in ("https://", "http://"):
        assert session.get_adapter(prefix).send.__name__ == "send"
    with pytest.raises(ProviderError, match="https://"):
        session.get("http://cal.example.com/")  # refused before any lookup: http isn't allowed outside
    FakeDns(monkeypatch, PRIVATE, then=PRIVATE)
    with pytest.raises(ProviderError, match="private network"):
        session.get("https://cal.example.com/")


def test_the_pinned_adapter_keeps_the_sessions_settings(outside):
    import niquests
    session = niquests.Session(retries=3, disable_http2=True)
    old = session.get_adapter("https://")
    provider_http.guard_session(session)
    new = session.get_adapter("https://")
    assert new is not old and pinned_table(session) is not None
    assert new.max_retries.total == old.max_retries.total == 3 and new._disable_http2 is True


def test_a_proxy_this_computer_uses_still_works_and_only_it_is_added(monkeypatch, outside):
    """HTTPS_PROXY is the owner's setting: its name is looked up and put in the table (even on the home network),
    so CalDAV still works behind it. The typed name still only ever gets the checked public address."""
    answers = {"cal.example.com": [PUBLIC4, PUBLIC4, PRIVATE], "proxy.lan": ["10.0.0.5"] * 3}
    lookups = []

    def getaddrinfo(host, port, *args, **kwargs):
        lookups.append(host)
        ip = answers[host].pop(0)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    import niquests
    session = niquests.Session()
    provider_http.guard_session(session)
    seen = record_connects(monkeypatch)
    with pytest.raises(niquests.exceptions.ConnectionError):
        session.get("https://cal.example.com/dav/", proxies={"https": "http://proxy.lan:3128"}, timeout=5)
    assert seen and all(address == ("10.0.0.5", 3128) for address in seen)
    assert lookups == ["cal.example.com", "proxy.lan"]
    table = pinned_table(session)
    assert [r[4][0] for r in table.getaddrinfo("cal.example.com", 443, socket.AF_UNSPEC, socket.SOCK_STREAM)] == [PUBLIC4]


# ------------------------------------------------------------------- the .ics pin (calendars._pinned), the same rule
def test_pinned_keeps_the_name_for_the_host_header_and_tls_and_keeps_the_port():
    p = calendars._pinned
    assert p("https://cal.example.com/x.ics", None) == ("https://cal.example.com/x.ics", {}, {})  # private allowed
    assert p("https://cal.example.com/x.ics", PUBLIC4) == (
        f"https://{PUBLIC4}/x.ics", {"Host": "cal.example.com"}, {"sni_hostname": "cal.example.com"})
    assert p("https://cal.example.com:8443/a.ics?k=1", PUBLIC4) == (
        f"https://{PUBLIC4}:8443/a.ics?k=1", {"Host": "cal.example.com:8443"}, {"sni_hostname": "cal.example.com"})
    assert p("https://cal.example.com/a.ics", PUBLIC6) == (
        f"https://[{PUBLIC6}]/a.ics", {"Host": "cal.example.com"}, {"sni_hostname": "cal.example.com"})
    assert p("http://cal.example.com/a.ics", PUBLIC4) == (f"http://{PUBLIC4}/a.ics", {"Host": "cal.example.com"}, {})


def test_ics_feeds_pin_ipv6_addresses_and_explicit_ports(monkeypatch, outside):
    answers = {"six.example.com": PUBLIC6, "port.example.com": PUBLIC4}
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET6 if ":" in answers[host] else socket.AF_INET, socket.SOCK_STREAM, 6, "",
         (answers[host], port, 0, 0) if ":" in answers[host] else (answers[host], port))])
    seen = []

    def handler(request):
        seen.append((request.url.host, request.url.port, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(200, content=ICS)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert calendars.IcsFeed("https://six.example.com/a.ics", client=client).check()["account"] == "Work"
    assert calendars.IcsFeed("https://port.example.com:8443/b.ics", client=client).check()["account"] == "Work"
    assert seen == [(PUBLIC6, None, "six.example.com", "six.example.com"),
                    (PUBLIC4, 8443, "port.example.com:8443", "port.example.com")]


def test_ics_feeds_stay_unpinned_when_private_servers_are_allowed(monkeypatch):
    monkeypatch.setenv("NEXTBOX_ALLOW_PRIVATE_URLS", "1")
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(200, content=ICS)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert calendars.IcsFeed("http://nas.local:8080/a.ics", client=client).check()["account"] == "Work"
    assert seen == [("nas.local", "nas.local:8080", None)]


# ===================================================================================== 2. /health asks the database
def test_health_touches_the_database_and_says_only_ok_or_not(ctx):
    a = Accounts(ctx.settings.data_dir)
    c = TestClient(create_app(ctx, accounts=a))
    r = c.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}
    good = a.db
    broken = create_engine("sqlite:////no-such-folder-for-this-test/nextbox.db")
    a.db = broken
    try:
        r = c.get("/health")
        assert r.status_code == 503 and r.json() == {"ok": False}
        assert "no-such-folder" not in r.text and "sqlite" not in r.text.lower()  # not a word about why
        assert r.headers["content-security-policy"] == server.CSP
    finally:
        a.db = good
        broken.dispose()
    assert c.get("/health").json() == {"ok": True}
    assert "SELECT 1" in Path(server.__file__).read_text()


# ========================================================================= 3. the Content-Security-Policy, pinned
def test_the_content_security_policy_locks_base_forms_and_plugins(ctx):
    c = TestClient(create_app(ctx))
    csp = c.get("/app/").headers["content-security-policy"]
    assert csp == server.CSP
    for must in ("default-src 'self'", "img-src 'self' data: blob:", "style-src 'self' 'unsafe-inline'",
                 "frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'", "object-src 'none'"):
        assert must in csp, must
    assert c.get("/health").headers["content-security-policy"] == csp
    # The pages keep to it: no <base>, <object> or <embed>, and every form posts to this server (none has an action;
    # "Sign in with Google" is a redirect from /connect/.../start, not a form).
    web = PROJECT_DIR / "web"
    for path in sorted(web.glob("*.html")) + [web / "app.js", web / "pages.js"]:
        text = path.read_text()
        assert not re.search(r"<(base|object|embed)\b", text, re.I), path.name
        assert "formaction" not in text.lower(), path.name
        for form in re.findall(r"<form\b[^>]*>", text, re.I):
            assert "action=" not in form.lower(), (path.name, form)
    assert 'location.href = `/connect/${encodeURIComponent(chosen.app)}/tasks/start`' in (web / "app.js").read_text()


# ======================================================================= 4. sign-up needs an invite, in the library
def test_sign_up_always_needs_an_invite(ctx):
    a = Accounts(ctx.settings.data_dir)
    for code in (None, "", "   "):
        with pytest.raises(AuthError, match=re.escape(INVITE_REQUIRED)):
            a.sign_up("newbie", "a long enough password", invite=code)
    assert a.get("newbie") is None and not a.has_users()
    source = (PROJECT_DIR / "nextbox" / "auth.py").read_text()
    assert "'s household\"" not in source  # the "start your own household without a code" branch is gone
    # The very first account on a fresh server is still staff, and it still comes in with a code (one made on the
    # computer: nextbox invite).
    code = a.create_invite(a.ensure_household("home"), by="cli")
    first = a.sign_up("first", "a long enough password", invite=code)
    assert first["role"] == "superadmin"
    code = a.create_invite(first["household_id"], by="first")
    assert a.sign_up("second", "a long enough password", invite=code)["role"] == "user"
    with pytest.raises(AuthError):  # a code works once
        a.sign_up("third", "a long enough password", invite=code)


def test_the_computer_still_adds_accounts_without_a_code(ctx, monkeypatch, capsys):
    from nextbox import cli
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(ctx.settings.data_dir))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(ctx.settings.data_dir / "none.env"))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "a long enough password")
    assert cli.main(["user", "add", "mike"]) == 0
    assert "created mike (superadmin)" in capsys.readouterr().out  # the first account -> superadmin
    assert cli.main(["user", "add", "sam"]) == 0
    assert "created sam (user)" in capsys.readouterr().out
    a = Accounts(ctx.settings.data_dir)
    assert a.get("mike")["role"] == "superadmin" and a.get("sam")["role"] == "user"


def test_signing_up_over_the_web_without_a_code_says_so(ctx):
    a = Accounts(ctx.settings.data_dir)
    a.set_password("boss", "boss password", create=True)
    c = TestClient(create_app(ctx, accounts=a), base_url="http://testserver")
    r = c.post("/auth/signup", json={"username": "newbie", "password": "a long enough password", "invite": "  ",
                                     "agree": True})
    assert r.status_code == 400 and r.json()["detail"] == INVITE_REQUIRED
    assert a.get("newbie") is None


# ======================================================================================= 5. one release channel
def test_release_names_one_branch_and_nothing_in_the_code_bakes_it_in():
    text = (PROJECT_DIR / "RELEASE").read_text()
    assert text == BRANCH + "\n" and release_branch() == BRANCH
    assert server.UPDATE_URL == f"https://raw.githubusercontent.com/brazzybraz2102/trivia-quiz/{BRANCH}/next-box/pyproject.toml"
    # The branch name appears in the code tree only in RELEASE. README's install lines (nothing is on the PC yet),
    # DEPLOY.md and render.yaml (Render's own setting) name it too, on purpose; tests may.
    hits = []
    for path in PROJECT_DIR.rglob("*"):
        rel = path.relative_to(PROJECT_DIR)
        if not path.is_file() or rel.parts[0] in (".venv", "node_modules", "out", ".git", "tests", "docs", "__pycache__"):
            continue
        if "__pycache__" in rel.parts or rel.name in ("README.md", "DEPLOY.md", "render.yaml"):
            continue
        text = path.read_text(errors="ignore")
        # The word "release" is common English, so look for the places the code would type the branch name.
        forms = (f"-b {BRANCH}", f"/{BRANCH}/", f"'{BRANCH}'", f'"{BRANCH}"', f"branch: {BRANCH}")
        if any(form in text for form in forms):
            hits.append(str(rel))
    assert hits == []  # RELEASE itself holds the bare name, which the forms above do not match


def test_every_copy_of_the_branch_typed_out_for_people_names_the_one_in_release():
    """README, DEPLOY.md and render.yaml write the branch out on purpose (a PC with nothing on it yet can't read
    RELEASE). When RELEASE changes, this fails until each of those copies says the same."""
    repo = "brazzybraz2102/trivia-quiz"
    readme = (PROJECT_DIR / "README.md").read_text()
    clones = re.findall(rf"git clone (?:--depth 1 )?-b (\S+) https://github\.com/{repo}\.git", readme)
    raw = re.findall(rf"raw\.githubusercontent\.com/{repo}/(\S+?)/next-box/", readme)
    assert len(clones) >= 2 and len(raw) >= 2  # the install and new-PC lines; the two movecheck.py lines
    deploy = re.findall(r"Set the \*\*branch\*\* to\s+`([^`]+)`", (PROJECT_DIR / "DEPLOY.md").read_text())
    render = (PROJECT_DIR / "render.yaml").read_text()
    blueprint = re.findall(r"the trivia-quiz repo, branch (\S+?)\)", render) + re.findall(r"^\s+branch: (\S+)", render, re.M)
    assert len(deploy) == 1 and len(blueprint) == 2
    assert set(clones + raw + deploy + blueprint) == {BRANCH}


@pytest.mark.parametrize("bad", ["", "\n", "   \n", "-q", "--upload-pack=evil", "a..b", "a b", "x;rm -rf ~", "café", "a\tb"])
def test_release_branch_refuses_anything_but_a_plain_name(tmp_path, bad):
    f = tmp_path / "RELEASE"
    f.write_text(bad)
    with pytest.raises(ValueError, match="one branch name"):
        release_branch(f)
    with pytest.raises(ValueError, match="one branch name"):
        release_branch(tmp_path / "missing")


def test_release_branch_reads_the_first_line(tmp_path):
    f = tmp_path / "RELEASE"
    f.write_text("release\n")
    assert release_branch(f) == "release"
    f.write_text("  feature/x.y_z-1  \n# a note\n")
    assert release_branch(f) == "feature/x.y_z-1"
    assert re.fullmatch(r"[A-Za-z0-9._/-]+", BRANCH)


def test_without_a_usable_release_file_the_update_check_asks_nobody(ctx, monkeypatch):
    import httpx as _httpx
    assert server._update_url() == server.UPDATE_URL
    monkeypatch.setattr("nextbox.config.RELEASE_FILE", ctx.settings.data_dir / "no-RELEASE")
    assert server._update_url() == ""
    monkeypatch.setattr(server, "UPDATE_URL", "")
    monkeypatch.setattr(server, "_update_cache", {}, raising=False)
    monkeypatch.setattr(_httpx, "get", lambda *a, **k: pytest.fail("the update check must not ask anyone"))
    a = Accounts(ctx.settings.data_dir)
    a.set_password("boss", "boss password", create=True)
    c = TestClient(create_app(ctx, accounts=a), base_url="http://testserver")
    assert c.post("/auth/login", json={"username": "boss", "password": "boss password"}).status_code == 200
    r = c.get("/super/update-check").json()
    assert r["latest"] is None and r["update_available"] is False and "update.sh" in r["how"]


def _staged_update(tmp_path: Path, release: str | None) -> tuple[Path, Path, dict]:
    """A copy of update.sh with stand-ins for git, rsync and install.sh that only write down what they were asked."""
    root, log, fake = tmp_path / "app", tmp_path / "log", tmp_path / "bin"
    (root / "scripts").mkdir(parents=True)
    fake.mkdir()
    shutil.copy2(PROJECT_DIR / "scripts" / "update.sh", root / "scripts" / "update.sh")
    (root / "scripts" / "install.sh").write_text(f'#!/usr/bin/env bash\necho "install.sh $*" >> "{log}"\n')
    (fake / "git").write_text(f'#!/usr/bin/env bash\necho "git $*" >> "{log}"\nmkdir -p "${{@: -1}}/next-box"\n')
    (fake / "rsync").write_text(f'#!/usr/bin/env bash\necho "rsync $*" >> "{log}"\n')
    (fake / "sudo").write_text(f'#!/usr/bin/env bash\necho "sudo $*" >> "{log}"\nexit 1\n')
    for f in (root / "scripts" / "install.sh", fake / "git", fake / "rsync", fake / "sudo"):
        f.chmod(0o755)
    if release is not None:
        (root / "RELEASE").write_text(release)
    env = {"PATH": f"{fake}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    return root, log, env


def test_update_sh_fetches_the_branch_release_names(tmp_path):
    root, log, env = _staged_update(tmp_path, "release\n")
    r = subprocess.run(["bash", str(root / "scripts" / "update.sh")], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = log.read_text().splitlines()
    assert lines[0].startswith("git clone -q --depth 1 -b release https://github.com/brazzybraz2102/trivia-quiz.git ")
    assert lines[1].startswith("rsync -a --delete") and lines[2] == "install.sh "
    assert BRANCH not in (root / "scripts" / "update.sh").read_text()


@pytest.mark.parametrize("release", [None, "", "-q\n", "--upload-pack=evil\n", "a..b\n", "x y\n", "a;b\n"])
def test_update_sh_refuses_a_bad_release_file_before_touching_anything(tmp_path, release):
    root, log, env = _staged_update(tmp_path, release)
    r = subprocess.run(["bash", str(root / "scripts" / "update.sh")], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1 and "RELEASE" in r.stdout and "nothing was downloaded or changed" in r.stdout
    assert not log.exists()  # no git, no rsync, no install.sh


def test_move_out_sh_refuses_a_bad_release_file_before_anything_changes(tmp_path):
    from test_move import _move_out_pc
    run, root, home, log, state = _move_out_pc(tmp_path)
    (root / "RELEASE").write_text("--upload-pack=evil\n")
    r = run()
    assert r.returncode == 1 and "RELEASE" in r.stdout and "nothing was changed" in r.stdout
    assert not log.exists()  # Next Box wasn't stopped and no move file was made
    (root / "RELEASE").write_text("release\n")
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "git clone -q --depth 1 -b release https://github.com/brazzybraz2102/trivia-quiz.git ~/nb-src" in r.stdout
    assert BRANCH not in (root / "scripts" / "move-out.sh").read_text()


def test_the_scripts_apply_the_same_rule_as_the_server():
    for name in ("update.sh", "move-out.sh"):
        text = (PROJECT_DIR / "scripts" / name).read_text()
        assert "head -n1 RELEASE" in text and "^[A-Za-z0-9._/-]+$" in text, name
        assert '"$BRANCH" == -*' in text and '"$BRANCH" == *..*' in text, name
    assert 'git clone -q --depth 1 -b "$BRANCH" "$REPO"' in (PROJECT_DIR / "scripts" / "update.sh").read_text()


def test_the_docs_name_the_release_branch_and_explain_the_file():
    readme = (PROJECT_DIR / "README.md").read_text()
    install = f"git clone -b {BRANCH} https://github.com/brazzybraz2102/trivia-quiz.git next-box-src"
    new_pc = f"git clone --depth 1 -b {BRANCH} https://github.com/brazzybraz2102/trivia-quiz.git ~/nb-src"
    assert install in readme and new_pc in readme  # the two copy-paste lines for a PC with nothing on it yet
    get_code = readme.split("### 1. Get the code")[1].split("\n### ")[0]
    for words in ("`RELEASE`", "scripts/update.sh", "`release`", "passed every check"):
        assert words in get_code, words
    assert "`RELEASE`" in readme.split("## Update to a new version")[1].split("\n## ")[0]
    render = (PROJECT_DIR / "render.yaml").read_text()
    line = next(l for l in render.splitlines() if l.strip().startswith("branch:"))
    assert f"branch: {BRANCH}" in line and "Blueprint" in line
    assert "RELEASE" in (PROJECT_DIR / "SPEC.md").read_text() and "RELEASE" in (PROJECT_DIR / "CLAUDE.md").read_text()
