"""Settings come from nextbox/.env (or the process environment). Secrets live nowhere else.

Hosted mode (NEXTBOX_HOSTED=1): this Next Box runs at a hosting company (Render, see render.yaml). Every
request comes from the internet, there is no printer here, no home network and no systemd. The host hands
over its port as PORT, and the data folder is scratch space (the database is PostgreSQL: DATABASE_URL).
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
# The one release channel: RELEASE (one line, next to the code) names the git branch this copy follows. The
# server's update check reads the published version there, and scripts/update.sh and move-out.sh fetch it.
# A name is letters, digits and . _ / - only (and never starts with "-" or holds ".."), so it can't smuggle an
# option or a path into a git or curl command; the scripts apply the same rule.
RELEASE_FILE = PROJECT_DIR / "RELEASE"
RELEASE_NAME = re.compile(r"^[A-Za-z0-9._/-]+\Z")

DEFAULT_FORWARDED_ALLOW_IPS = "127.0.0.1,::1"  # uvicorn: whose X-Forwarded-* headers to believe (cli.py serve)
# Hosted, the host's own proxies hand each request over from its private network. Trusting only those
# addresses, uvicorn reads X-Forwarded-For from the right and takes the first address that isn't one of them:
# the one the host's front door added. Never "*": then it takes the leftmost entry, which the visitor
# writes, and anyone could make up a new address for every guess past the per-address sign-in limits.
HOSTED_FORWARDED_ALLOW_IPS = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.1,::1"


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    todoist_token: str = ""
    printer_ip: str = ""
    server_key: str = ""
    anthropic_api_key: str = ""
    dry_run: bool = False
    data_dir: Path = Path.home() / ".local" / "share" / "nextbox"
    label: str = "62"
    printer_model: str = "QL-1110NWB"
    vision_model: str = "claude-sonnet-5-5"
    coach_model: str = "claude-opus-5-5"  # "Break it down" and the weekly look-back (nextbox/coach.py)
    # NEXTBOX_AI: which AI reads Snap's photos. "anthropic" (Claude, in the cloud) or "local": a local AI (Ollama)
    # on this computer or the home network (nextbox/local_ai.py, SPEC §8), so photos are read at home, not by Anthropic.
    # Home only: refused when hosted. The AI helpers (coach.py) stay on Anthropic either way.
    ai: str = "anthropic"
    local_ai_url: str = "http://127.0.0.1:11434"  # NEXTBOX_LOCAL_AI_URL: loopback or a private home-network address
    local_vision_model: str = ""  # NEXTBOX_LOCAL_VISION_MODEL: no default; .env.example names an example
    # NEXTBOX_LOCAL_READ: how the local AI reads a photo (local_ai.STRATEGIES): two-step (the default), direct, rows
    # or think. Anthropic's read-back is the same whatever this says.
    local_read: str = "two-step"
    # NEXTBOX_LOCAL_AUTO_APPLY=1: let a local AI's sure marks apply by themselves, like the cloud's. Off: every mark
    # the local AI reads waits for the person's Confirm (scan._match), however sure it says it is.
    local_auto_apply: bool = False
    host: str = "0.0.0.0"
    port: int = 8787
    retention_days: int = 90  # tickets and scans older than this are deleted at startup
    credit: str = "Created by Mike"  # the small mark at the bottom of every page
    # NEXTBOX_HOSTED=1: this Next Box runs at a hosting company. Every request comes from the internet, and
    # there's no printer, home network or systemd there (SPEC §35).
    hosted: bool = False
    # NEXTBOX_FORWARDED_ALLOW_IPS; hosted, HOSTED_FORWARDED_ALLOW_IPS when it isn't set
    forwarded_allow_ips: str = DEFAULT_FORWARDED_ALLOW_IPS
    # NEXTBOX_BACKUP_TO: a folder on another disk (or a synced folder) where `nextbox db backup` and the nightly
    # backup also put each copy, as if --to were given (SPEC §16). A place, never a secret.
    backup_to: str = ""

    def redacted(self) -> dict:
        """Safe to print: never includes secret values."""
        return {
            "todoist_token": "set" if self.todoist_token else "MISSING",
            "printer_ip": self.printer_ip or "MISSING",
            "server_key": "set" if self.server_key else "MISSING",
            "anthropic_api_key": "set" if self.anthropic_api_key else "MISSING",
            "dry_run": self.dry_run,
            "data_dir": str(self.data_dir),
            "label": self.label,
            "vision_model": self.vision_model,
            "coach_model": self.coach_model,
            "ai": self.ai,
            "local_ai_url": shown_url(self.local_ai_url) if self.ai == "local" else None,
            "local_vision_model": (self.local_vision_model or None) if self.ai == "local" else None,
            "local_read": self.local_read if self.ai == "local" else None,
            "local_auto_apply": self.local_auto_apply if self.ai == "local" else None,
            "hosted": self.hosted,
        }


def shown_url(url: str) -> str:
    """The address as safe to show (doctor, `nextbox status`, diagnostics): scheme, host and port only."""
    import httpx
    try:
        u = httpx.URL((url or "").strip())
        if u.scheme and u.host:
            host = f"[{u.host}]" if ":" in u.host else u.host
            return f"{u.scheme}://{host}" + (f":{u.port}" if u.port else "")
    except Exception:
        pass
    return "(not a web address)"


def release_branch(path: Path | None = None) -> str:
    """The branch this copy follows for updates: the first line of RELEASE. A missing file or a name that isn't
    plainly a branch name is a ValueError with one sentence (callers decide what that means for them)."""
    path = path or RELEASE_FILE
    # The first line exactly as the scripts read it (head -n1: up to a newline, and only a newline), trimmed of
    # the same blanks their sed trims ([[:space:]]), so both sides always agree on whether RELEASE is usable.
    try:
        first = path.read_bytes().decode("utf-8").split("\n")[0]  # bytes: read_text would turn a lone CR into a newline
    except (OSError, UnicodeDecodeError):
        first = ""
    name = first.strip(" \t\r\n\v\f")
    if not name or not RELEASE_NAME.match(name) or name.startswith("-") or ".." in name:
        raise ValueError(f"{path} should hold one branch name (letters, digits, . _ / -), and it doesn't.")
    return name


def app_version() -> str:
    """This copy's version, for `nextbox --version` and doctor. pyproject.toml first: the installed
    metadata can lag behind an update."""
    try:
        import tomllib
        with open(PROJECT_DIR / "pyproject.toml", "rb") as fh:
            return tomllib.load(fh)["project"]["version"]
    except Exception:
        try:
            from importlib.metadata import version
            return version("nextbox")
        except Exception:
            return "dev"


def _writable(folder: Path) -> bool:
    """Can Next Box make this folder (if needed) and write in it?"""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        return os.access(folder, os.W_OK)
    except OSError:
        return False


def _data_dir(explicit: str | None, hosted: bool) -> Path:
    """NEXTBOX_DATA_DIR when set. Otherwise ~/.local/share/nextbox; at a hosting company, where the home
    folder may be missing or read-only, a folder under the temp dir instead (the data folder only caches
    ticket images there: everything that matters is in the PostgreSQL database)."""
    if explicit:
        return Path(explicit).expanduser()
    try:
        default = Path.home() / ".local" / "share" / "nextbox"
    except RuntimeError:  # no home folder at all (a container running as a bare user id)
        default = None
    if default is not None and (not hosted or _writable(default)):
        return default
    return Path(tempfile.gettempdir()) / "nextbox"


def load_settings(env_file: Path | None = None) -> Settings:
    env_file = env_file or Path(os.environ.get("NEXTBOX_ENV_FILE", PROJECT_DIR / ".env"))
    load_dotenv(env_file, override=False)
    e = os.environ.get
    hosted = _truthy(e("NEXTBOX_HOSTED"))
    return Settings(
        todoist_token=e("TODOIST_TOKEN", ""),
        printer_ip=e("PRINTER_IP", ""),
        server_key=e("NEXTBOX_KEY", ""),
        anthropic_api_key=e("ANTHROPIC_API_KEY", ""),
        dry_run=_truthy(e("NEXTBOX_DRY_RUN")),
        data_dir=_data_dir(e("NEXTBOX_DATA_DIR"), hosted),
        label=e("NEXTBOX_LABEL", "62"),
        vision_model=e("NEXTBOX_VISION_MODEL", "claude-sonnet-5-5"),
        coach_model=e("NEXTBOX_COACH_MODEL", "claude-opus-5-5"),
        ai=(e("NEXTBOX_AI") or "").strip().lower() or "anthropic",
        local_ai_url=(e("NEXTBOX_LOCAL_AI_URL") or "").strip() or "http://127.0.0.1:11434",
        local_vision_model=(e("NEXTBOX_LOCAL_VISION_MODEL") or "").strip(),
        local_read=(e("NEXTBOX_LOCAL_READ") or "").strip().lower() or "two-step",
        local_auto_apply=_truthy(e("NEXTBOX_LOCAL_AUTO_APPLY")),
        host=e("NEXTBOX_HOST", "0.0.0.0"),
        # PORT is how a hosting company says which port to listen on (Render: 10000). NEXTBOX_PORT wins.
        port=int(e("NEXTBOX_PORT") or e("PORT") or "8787"),
        retention_days=int(e("NEXTBOX_RETENTION_DAYS", "90")),
        credit=e("NEXTBOX_CREDIT", "Created by Mike")[:80],
        hosted=hosted,
        forwarded_allow_ips=((e("NEXTBOX_FORWARDED_ALLOW_IPS") or "").strip()
                             or (HOSTED_FORWARDED_ALLOW_IPS if hosted else DEFAULT_FORWARDED_ALLOW_IPS)),
        backup_to=(e("NEXTBOX_BACKUP_TO") or "").strip(),
    )
