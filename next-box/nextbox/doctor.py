"""`nextbox doctor`: check the setup one step at a time and say exactly what to fix.

Never prints secrets: it only says whether each one is set. `nextbox doctor --json` gives the same checks
as JSON for the top-bar status icon. Neither one calls Anthropic or a linked app, or prints a label. With
NEXTBOX_AI=local it asks the local AI which models it has (GET /api/tags), which reads no photo.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

from . import printer
from .auth import Accounts
from .config import HOSTED_FORWARDED_ALLOW_IPS, Settings, app_version
from .printers import EXAMPLE_PRINTER_IP, Printers

OK, BAD, NOTE = "✓", "✗", "•"
MOVED_AWAY = "Next Box was moved to another"  # the first line on a PC Next Box moved away from (nothing to fix)
MARKS = {OK: "ok", BAD: "bad", NOTE: "note"}  # in `nextbox doctor --json`
# How to find a printer's address: Mike's QL-1110NWB has no info button (the Cutter button prints its settings).
SETTINGS_PAGE = ("its settings page shows it: on a Brother QL-1110NWB hold the Cutter button for 2 seconds, on other "
                 "printers the info (i) button")
TUNNEL_STILL_ON = ("the internet tunnel (cloudflared) is still on here, so Cloudflare sends some visitors to this PC, "
                   "where Next Box is off")


def _service_state() -> str:
    if not shutil.which("systemctl"):
        return "no-systemd"
    r = subprocess.run(["systemctl", "--user", "is-active", "nextbox.service"], capture_output=True, text=True)
    state = r.stdout.strip()
    return state if state in ("active", "inactive", "failed", "activating", "deactivating") else "no-systemd"


BACKUP_ON = "systemctl --user enable --now nextbox-backup.timer"  # the one command that turns nightly backups on


def _timer_state() -> str:
    """nextbox-backup.timer (scripts/install.sh writes it, off): enabled, disabled, not-found, or no-systemd."""
    if not shutil.which("systemctl"):
        return "no-systemd"
    r = subprocess.run(["systemctl", "--user", "is-enabled", "nextbox-backup.timer"], capture_output=True, text=True)
    out, err = r.stdout.strip(), r.stderr.strip()
    if out.startswith("enabled"):  # enabled, or enabled-runtime
        return "enabled"
    if out in ("disabled", "not-found"):
        return out
    return "not-found" if "unit file state" in err or "No such file" in err else "no-systemd"


def _days_ago(days: float) -> str:
    return "today" if days < 1 else "yesterday" if days < 2 else f"{int(days)} days ago"


def _backup_checks(settings: Settings, say) -> None:
    """Backups (SPEC §16): when the last checked copy was made, and whether the nightly timer is on. install.sh
    writes the timer off; only the person turns it on (BACKUP_ON). Not when hosted: the host keeps that database."""
    from .dbtools import BACKUP_KEEP, list_backups
    where = settings.data_dir / "backups"
    copies = list_backups(where)
    age = (time.time() - copies[0].stat().st_mtime) / 86400 if copies else None
    if not copies:
        say(NOTE, "no backup copy of the database yet", f"make one now: .venv/bin/nextbox db backup (it goes in {where})")
    else:
        say(OK, f"last backup copy: {_days_ago(age)} ({copies[0].name}, in {where})")
    state = _timer_state()
    if settings.backup_to:
        _second_folder_checks(settings, state, say)
    if state == "no-systemd":
        return  # no background service here either, so there's no timer to turn on
    if state == "enabled":
        if age is None or age > 2:
            say(BAD, "daily backups are on, but no copy was made in the last two days",
                "see why: journalctl --user -u nextbox-backup -n 20 --no-pager; make one now: .venv/bin/nextbox db backup")
        else:
            say(OK, f"daily backups are on (a checked copy every night at 3:30, the newest {BACKUP_KEEP} kept)")
    elif state == "disabled":
        say(NOTE, "daily backups are off", f"turn them on with: {BACKUP_ON}")
    else:
        say(NOTE, "daily backups aren't set up yet",
            f"run ~/.local/share/nextbox/app/scripts/install.sh again (it adds them, off), then: {BACKUP_ON}")


def _backup_unit():
    """The nightly backup's service file, as scripts/install.sh writes it."""
    from pathlib import Path
    return Path.home() / ".config" / "systemd" / "user" / "nextbox-backup.service"


def _second_folder_checks(settings: Settings, timer: str, say) -> None:
    """NEXTBOX_BACKUP_TO (a folder on another disk): is it there, when did a copy last land there, and may the
    nightly backup write there (install.sh allows it by name; a later .env change needs install.sh again)."""
    from pathlib import Path
    from .dbtools import backup_unit_line, list_backups
    folder = Path(settings.backup_to).expanduser()
    fix_now = "make one now: .venv/bin/nextbox db backup (it puts a copy in both folders)"
    if not folder.is_dir():
        say(NOTE, f"the second backup folder isn't there: {folder} (NEXTBOX_BACKUP_TO in .env)",
            f"plug in the disk or USB stick it's on, then {fix_now}")
        return
    copies = list_backups(folder)
    if copies:
        age = (time.time() - copies[0].stat().st_mtime) / 86400
        say(OK, f"last copy in the second backup folder: {_days_ago(age)} ({copies[0].name}, in {folder})")
    else:
        say(NOTE, f"no copy in the second backup folder yet ({folder})", fix_now)
    if timer in ("enabled", "disabled"):
        unit = _backup_unit()
        with contextlib.suppress(OSError):
            if backup_unit_line(settings.backup_to) not in unit.read_text():
                say(NOTE, "the nightly backup isn't allowed to write in the second backup folder yet",
                    "run ~/.local/share/nextbox/app/scripts/install.sh again (it reads NEXTBOX_BACKUP_TO from .env)")


def _last_error() -> str:
    if not shutil.which("journalctl"):
        return ""
    r = subprocess.run(["journalctl", "--user", "-u", "nextbox", "-n", "30", "--no-pager", "-o", "cat"],
                       capture_output=True, text=True)
    lines = [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith(("Started", "Stopped"))]
    return lines[-1][:200] if lines else ""


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # no packet is sent; this just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return "<this computer's IP>"


def lan_addresses() -> tuple[list[tuple[str, str]], str]:
    """Every IPv4 address this PC has, as [(address, interface)], and the default route's interface."""
    from .movecheck import lan_addresses as _addresses
    return _addresses()


def addresses_note(addresses: list[tuple[str, str]], route: str) -> str:
    """A PC with a cable and Wi-Fi (Mike's server) has two addresses: the one to give phones and Home Assistant."""
    from .movecheck import interface_kind
    parts = []
    for ip, dev in addresses:
        kind = interface_kind(dev)
        parts.append(f"{ip} ({dev}{', ' + kind if kind else ''}{', the default route' if dev == route else ''})")
    return (f"this PC has more than one address: {', '.join(parts)}. Give phones and Home Assistant the cable's, "
            "with a DHCP reservation in your router (or turn Wi-Fi off on this PC), or the address can change")


def _cloudflared_on() -> bool:
    """Is the tunnel service running, or set to start with the PC? (False where systemd can't be asked.)"""
    if not shutil.which("systemctl"):
        return False
    for check in ("is-active", "is-enabled"):
        r = subprocess.run(["systemctl", check, "cloudflared"], capture_output=True, text=True)
        if r.stdout.strip() in ("active", "activating", "enabled"):
            return True
    return False


def _firewall(port: int, conf: str = "/etc/ufw/ufw.conf") -> tuple[str, bool]:
    """(the firewall's state: active, inactive or unknown-rules, does it allow the port). `ufw status` needs root;
    without it ufw's config file (readable by everyone) says whether ufw is on at all."""
    r = subprocess.run(["ufw", "status"], capture_output=True, text=True)
    if "Status: active" in r.stdout:
        return "active", str(port) in r.stdout
    if "Status: inactive" in r.stdout:
        return "inactive", True
    try:
        with open(conf) as fh:
            enabled = any(line.strip() == "ENABLED=yes" for line in fh)
    except OSError:
        enabled = False
    return ("unknown-rules", False) if enabled else ("inactive", True)


def _networks() -> list:
    """This PC's own IPv4 networks (e.g. 192.168.68.0/22), from `ip -4 -o addr`. Empty when that can't be read."""
    import ipaddress
    import re
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True,
                             timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [ipaddress.ip_interface(m[1]).network for m in re.finditer(r"\binet (\d+\.\d+\.\d+\.\d+/\d+)", out)]


def printer_hint(address: str, networks: list | None = None) -> str:
    """What to check when a network printer doesn't answer, by whether this PC is on the printer's network.
    Shared by doctor and the move summary, so both say the same."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(printer._host_port(address)[0])
    except ValueError:
        ip = None
    nets = [n for n in (_networks() if networks is None else networks) if n.version == ip.version] if ip else []
    if ip and any(ip in net for net in nets):
        return (f"this PC is on the printer's network, so check the printer is switched on and awake, and still at "
                f"{ip} ({SETTINGS_PAGE}). If its address changed, open Admin → "
                "Printers → Edit in the web app, which finds it again")
    if ip and nets:
        return (f"this PC isn't on the printer's network ({ip} isn't in {', '.join(map(str, nets))}): connect it to "
                "the same router or Wi-Fi as the printer, and check the printer is on")
    return ("check the printer is switched on and awake, on the same network as this PC, and still at that address "
            f"({SETTINGS_PAGE})")


def _page_answers(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def run_doctor(settings: Settings, accounts: Accounts | None, as_json: bool = False) -> int:
    """Plain: each line as it's checked, then a summary. `as_json` (`nextbox doctor --json`, read by the
    top-bar status icon, tray/nextbox_tray.py): the same checks as one JSON object, and nothing else.
    `accounts` None: opened here once the database answers. `nextbox doctor --json` does that, so a database
    that's down is a ✗ with its fix in the JSON, not a traceback."""
    checks: list[tuple[str, str, str]] = []

    def say(mark: str, text: str, fix: str = "") -> None:
        checks.append((mark, text, fix))
        if not as_json:
            print(f"{mark} {text}")
            if fix:
                print(f"    → {fix}")

    if as_json:
        with contextlib.redirect_stdout(sys.stderr):  # a stray print can't break the JSON
            try:
                _checks(settings, accounts, say)
            except Exception as exc:  # still one answer; the error's kind only, since its words could hold anything
                say(BAD, f"doctor stopped with an error ({type(exc).__name__})",
                    "run .venv/bin/nextbox doctor to see it")
        print(json.dumps(json_report(settings, checks)))
        return 1 if any(mark == BAD for mark, _, _ in checks) else 0
    if not _checks(settings, accounts, say):
        return 1
    problems = sum(mark == BAD for mark, _, _ in checks)
    print()
    if any(text.startswith(MOVED_AWAY) for _, text, _ in checks) and not problems:
        print("Nothing to fix here: Next Box runs on the new PC now.")
        return 0
    print("All good." if not problems else f"{problems} thing(s) to fix above.")
    return 1 if problems else 0


def json_report(settings: Settings, checks: list[tuple[str, str, str]]) -> dict:
    """What `nextbox doctor --json` prints. Like the plain lines it says only whether a secret is set."""
    from .providers import oauth
    return {"version": app_version(), "port": settings.port, "public_url": oauth.public_url() or None,
            "checks": [{"mark": MARKS[mark], "text": text, "fix": fix} for mark, text, fix in checks],
            "problems": sum(mark == BAD for mark, _, _ in checks)}


def _database_check(settings: Settings, say) -> bool:
    """Can the database be opened? Says which kind and where; False (with the fix) when it can't."""
    from . import db as _db
    from .dbtools import describe_location, is_postgres
    url = _db.url_for(settings.data_dir)
    kind = "PostgreSQL" if is_postgres(url) else "SQLite"
    try:
        with _db.database(settings.data_dir).connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        say(OK, f"database: {kind} at {describe_location(settings.data_dir)}")
        return True
    except Exception as exc:
        fix = "sudo systemctl start postgresql" if kind == "PostgreSQL" else "check the data folder's permissions"
        if settings.hosted:
            fix = "check DATABASE_URL in the host's environment settings, and that its database is running"
        say(BAD, f"can't open the {kind} database: {str(getattr(exc, 'orig', exc)).splitlines()[0][:160]}", fix)
        return False


def snap_ai_check(settings: Settings, say, transport=None) -> None:
    """One line: which AI Snap reads photos with (NEXTBOX_AI). For the local AI: is it set up for this Next Box,
    does it answer, and does it have the model (GET /api/tags, nothing read). Never a secret, never a photo."""
    from . import local_ai
    which = local_ai.chosen(settings)
    if which == local_ai.CLOUD:
        say(NOTE, f"Snap reads photos with Anthropic's AI in the cloud ({settings.vision_model})")
        return
    problem = local_ai.setup_problem(settings)
    if problem:  # each says what to change, and where
        say(BAD, "Snap can't read photos: NEXTBOX_AI isn't set up right" if which != local_ai.LOCAL
            else "Snap is set to use a local AI and can't", problem)
        return
    model = settings.local_vision_model.strip()
    where = local_ai.shown_url(settings.local_ai_url)
    try:
        names = local_ai.list_models(settings, transport=transport)
    except Exception:  # down, refused, or not Ollama: its own words aren't needed
        say(BAD, f"Snap uses the local AI at {where}, and nothing answers there",
            "start Ollama on that computer (ollama serve, or: sudo systemctl start ollama)")
        return
    if not local_ai.has_model(names, model):
        say(BAD, f"Snap uses the local AI at {where}, which doesn't have the model {model}",
            f"on that computer: ollama pull {model}")
        return
    say(OK, f"Snap reads photos with the local AI at {where} ({model}): photos are read on your home network, never sent to Anthropic")


HOSTED_SKIPPED = ("hosted on {host}: visitors come from the internet, and there's no printer, home network or "
                  "background service here, so those checks are skipped")
HOSTED_SETTINGS = "the host's environment settings"  # where .env lines live on a hosted Next Box


def _hosted_checks(settings: Settings, accounts: Accounts | None, say) -> bool:
    """`nextbox doctor` on a hosted Next Box (SPEC §35): the database, accounts and keys, and nothing that only
    a home PC has (systemd, the firewall, a LAN address, printers). Never knocks on a network."""
    host = os.environ.get("NEXTBOX_HOSTING", "").strip() or "a hosting company"
    say(NOTE, HOSTED_SKIPPED.format(host=host))
    if not _database_check(settings, say):
        return False
    if accounts is None:
        accounts = Accounts(settings.data_dir)
    users = accounts.list_users() if accounts.has_users() else []
    say(OK if users else BAD, f"{len(users)} sign-in account(s)" if users else "no sign-in accounts yet",
        "" if users else f"set NEXTBOX_FIRST_ADMIN=username:password once in {HOSTED_SETTINGS}, redeploy, sign in, "
                         "then delete it")
    say(NOTE, "the shared Next Box key is off here: Home Assistant and scripts can't reach a hosted Next Box")
    if settings.anthropic_api_key:
        say(OK, "ANTHROPIC_API_KEY is set")
    else:
        say(BAD, "ANTHROPIC_API_KEY is missing: Snap (marks and handwriting) and the AI helpers won't work",
            f"add it in {HOSTED_SETTINGS} (console.anthropic.com → API keys), then redeploy")
    snap_ai_check(settings, say)
    from .scan import heic_supported
    if not heic_supported():
        say(NOTE, "iPhone HEIC photos can't be opened (people are asked to send a JPEG)",
            "to open them, install the heic extra in the Dockerfile (pip install -c constraints.txt -e '.[heic]')")
    from .movecheck import UTC_NAMES, local_zone
    if local_zone() in UTC_NAMES:  # a server's usual setting: "today" would turn over at the wrong hour
        say(NOTE, "this server's clock is set to UTC, so \"today\" and due dates change day at midnight UTC",
            f"set TZ=America/New_York (your own zone) in {HOSTED_SETTINGS}, then redeploy")
    if not os.environ.get("NEXTBOX_HOSTING", "").strip():
        say(NOTE, "NEXTBOX_HOSTING isn't set, so the Privacy and About pages can't name the hosting company",
            f"add NEXTBOX_HOSTING=Render (or your host's name) in {HOSTED_SETTINGS}, then redeploy")
    from .providers import oauth
    if not oauth.public_url():
        say(NOTE, "NEXTBOX_PUBLIC_URL isn't set, so friend links use whatever address each visitor typed",
            f"add NEXTBOX_PUBLIC_URL=https://your.address in {HOSTED_SETTINGS}, then redeploy")
    for app, st in oauth.setup_status().items():
        name = oauth.APPS[app]["name"]
        if st["ready"]:
            say(OK, f"Sign in with {name} is on (sign-in comes back to {st['redirect_uri']})")
        else:
            say(NOTE, f"Sign in with {name} is off (needs {', '.join(st['missing'])} in {HOSTED_SETTINGS})")
    if os.environ.get("NEXTBOX_ALLOW_PRIVATE_URLS", "").strip():
        say(NOTE, "NEXTBOX_ALLOW_PRIVATE_URLS is ignored here: a hosted Next Box only fetches public https "
                  "addresses (the private network is the hosting company's)",
            f"delete it from {HOSTED_SETTINGS}")
    if settings.forwarded_allow_ips.replace(" ", "") == "*":
        say(NOTE, "NEXTBOX_FORWARDED_ALLOW_IPS is \"*\": anyone can make up the address sign-in limits count",
            f"set it to {HOSTED_FORWARDED_ALLOW_IPS} (or delete it) in {HOSTED_SETTINGS} (the host's own proxies only)")
    say(NOTE, "no printer here: everyone prints from their own device (Print on paper, or Save label image)")
    return True


def _checks(settings: Settings, accounts: Accounts | None, say) -> bool:
    """Every check, in order, through `say(mark, text, fix)`. False when it had to stop early."""
    say(NOTE, f"Next Box {app_version()}")
    if settings.hosted:
        return _hosted_checks(settings, accounts, say)
    from .move import UNDO_HINT, moved_on, read_marker
    marker = read_marker(settings.data_dir)
    if marker is not None:  # scripts/move-out.sh: everything else is off here on purpose, so that's all to say
        say(NOTE, f"{MOVED_AWAY} PC{moved_on(marker)}, so it stays off on this one",
            f"use Next Box on the new PC. {UNDO_HINT}")
        if _cloudflared_on():  # ...except a tunnel move-out.sh couldn't turn off (two PCs on it split the visitors)
            say(BAD, TUNNEL_STILL_ON, "sudo systemctl disable --now cloudflared")
        return True
    if not _database_check(settings, say):
        return False
    if accounts is None:
        accounts = Accounts(settings.data_dir)
    say(OK if settings.server_key else BAD, "NEXTBOX_KEY is set" if settings.server_key else "NEXTBOX_KEY is missing",
        "" if settings.server_key else "run ~/.local/share/nextbox/app/scripts/install.sh again; it makes one for you")
    from .local_ai import uses_local
    if settings.anthropic_api_key:
        say(OK, "ANTHROPIC_API_KEY is set")
    elif uses_local(settings):  # Snap doesn't need it; the AI helpers still do
        say(NOTE, "ANTHROPIC_API_KEY is missing: the AI helpers (Break it down, Look back on my week) won't work",
            "if you want them: put it in .env (console.anthropic.com → API keys), then: systemctl --user restart nextbox")
    else:
        say(BAD, "ANTHROPIC_API_KEY is missing: Snap (marks and handwriting) and the AI helpers won't work",
            "put it in .env (console.anthropic.com → API keys), then: systemctl --user restart nextbox")
    snap_ai_check(settings, say)
    from .scan import heic_supported
    if not heic_supported():
        say(NOTE, "iPhone HEIC photos can't be opened (people are asked to send a JPEG)",
            "to open them, in the Next Box folder: .venv/bin/pip install -c constraints.txt -e '.[heic]', "
            "then: systemctl --user restart nextbox")
    users = accounts.list_users() if accounts.has_users() else []
    say(OK if users else BAD, f"{len(users)} sign-in account(s)" if users else "no sign-in accounts yet",
        "" if users else ".venv/bin/nextbox user add <your name>")

    state = _service_state()
    if state == "no-systemd":
        say(NOTE, "no background service here (that's fine if you start it with .venv/bin/nextbox serve)")
    elif state == "active":
        say(OK, "the background service is running")
    else:
        err = _last_error()
        say(BAD, f"the background service is {state}" + (f": {err}" if err else ""),
            "fix the line above, then: systemctl --user restart nextbox")
    _backup_checks(settings, say)
    from .movecheck import UTC_NAMES, local_zone
    if local_zone() in UTC_NAMES:  # a server's usual setting: "today" would turn over at the wrong hour
        say(NOTE, "this PC's clock is set to UTC, so \"today\", due dates and Home Assistant's once-a-day print "
                  "change day at midnight UTC",
            "if you live somewhere else: sudo timedatectl set-timezone America/New_York (your own zone: "
            "timedatectl list-timezones), then: systemctl --user restart nextbox")

    if _page_answers(settings.port):
        say(OK, f"the web app answers on this computer: http://localhost:{settings.port}/app")
        say(NOTE, f"on your phone (same Wi-Fi): http://{_lan_ip()}:{settings.port}/app")
        addresses, route = lan_addresses()
        if len(addresses) > 1:
            say(NOTE, addresses_note(addresses, route))
        if settings.host not in ("0.0.0.0", "::", ""):
            say(BAD, f"NEXTBOX_HOST is {settings.host}, so phones can't reach it", "set NEXTBOX_HOST=0.0.0.0 in .env")
        if shutil.which("ufw"):
            state, allowed = _firewall(settings.port)
            if state == "active" and not allowed:
                say(BAD, "the firewall is on and doesn't allow port 8787, so phones can't connect",
                    f"sudo ufw allow from 192.168.0.0/16 to any port {settings.port} proto tcp")
            elif state == "unknown-rules":
                say(NOTE, "the firewall (ufw) is on, and its rules can't be read without sudo",
                    f"if phones can't connect: sudo ufw allow from 192.168.0.0/16 to any port {settings.port} proto tcp")
    else:
        say(BAD, f"nothing answers at http://localhost:{settings.port}", "see the service line above")

    from .providers import oauth
    for app, st in oauth.setup_status().items():
        name = oauth.APPS[app]["name"]
        if st["ready"]:
            say(OK, f"Sign in with {name} is on (sign-in comes back to {st['redirect_uri']})")
        else:
            say(NOTE, f"Sign in with {name} is off (needs {', '.join(st['missing'])} in .env)")
    if oauth.public_url() and not os.environ.get("NEXTBOX_HOSTING", "").strip():
        say(NOTE, "NEXTBOX_PUBLIC_URL is set but NEXTBOX_HOSTING isn't, so the Privacy and About pages "
                  "may not name the service that carries traffic",
            "using a Cloudflare Tunnel? Add NEXTBOX_HOSTING=Cloudflare to .env, then: systemctl --user restart nextbox")
    _printer_checks(settings, say)
    return True


def system_print_checks(system_printers: list, say, needed: bool | None = None) -> None:
    """One line about the system print service (CUPS: is it running, how many printers it has), and a problem
    line, with its fix, for each system printer whose queue is gone or isn't taking jobs. Only asks CUPS
    (lpstat): nothing is printed. A hosted Next Box never gets here. `needed`: some printer here prints through
    CUPS (default: any system printer); with none, CUPS being stopped or missing is no problem."""
    from . import sysprint
    level = {"ok": OK, "bad": BAD, "note": NOTE}
    for kind, line, fix in sysprint.check(system_printers, needed=needed):
        say(level[kind], line, fix)


def _printer_checks(settings: Settings, say) -> None:
    """Preview-only, the example address, and each printer address knocked on once (nothing is printed)."""
    printers = Printers(settings.data_dir, settings).all()
    if settings.dry_run:
        say(NOTE, "preview only (NEXTBOX_DRY_RUN=1): nothing is sent to a printer")
    # The example address isn't a hardware fault: nobody has typed the printer's address yet.
    added = [p for p in printers if p.address != EXAMPLE_PRINTER_IP]
    if settings.printer_ip == EXAMPLE_PRINTER_IP and not added:
        say(BAD, "PRINTER_IP is still the example address",
            f"put your printer's IP in .env ({SETTINGS_PAGE}) or add it in Admin → Printers, "
            "delete NEXTBOX_DRY_RUN=1, then: systemctl --user restart nextbox. "
            "No label printer? Delete the PRINTER_IP line instead")
    elif settings.printer_ip == EXAMPLE_PRINTER_IP:  # printers were added in the web app: the line is left over
        say(NOTE, "PRINTER_IP in .env is still the example address, so it isn't used",
            "delete that line, or put your printer's IP there")
    elif not printers:
        say(NOTE, "no printer added yet: add one in the web app under Admin → Printers")
    system_print_checks([p for p in printers if p.driver == "system"], say,
                        needed=any(p.driver in ("system", "cups") for p in printers))
    same: dict[str, list] = {}  # one check per address (the .env printer and an added one are often the same)
    for p in printers:
        if p.driver == "system":  # a queue on this computer: the system print service lines above cover it
            continue
        same.setdefault(p.address, []).append(p)
    for address, group in same.items():
        names = " / ".join(dict.fromkeys(p.name for p in group))
        if address == EXAMPLE_PRINTER_IP:  # knocking on it would only time out
            if settings.printer_ip != EXAMPLE_PRINTER_IP:
                say(BAD, f"printer {names} still has the example address ({address})",
                    "change it to your printer's address, or remove it, in Admin → Printers")
            continue
        up = printer.is_reachable(group[0])
        say(OK if up else BAD, f"printer {names} ({address}) {'answers' if up else 'does not answer'}",
            "" if up else printer_hint(address))
