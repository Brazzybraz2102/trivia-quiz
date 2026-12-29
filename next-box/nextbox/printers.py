"""The printers this Next Box can use (admin-managed), and which one a ticket goes to.

Thermal printers print black; label *color* comes from the roll loaded in each printer. So
"overdue tasks on red labels" means: send overdue tickets to the printer loaded with red labels.
A Brother QL with a black+red roll can also print the overdue tags in red ink.
"""
from __future__ import annotations

import ipaddress
import re
import secrets
import socket
from dataclasses import asdict, fields

from sqlalchemy import and_, delete, func, insert, select, update

from . import db
from .config import Settings
from .printer import (BROTHER_LABELS, BROTHER_MODELS, COLORS, DRIVERS, ORIENTATIONS, STYLES, WIDE_MODELS,
                      PrinterConfig, _host_port, legacy_config)

# Why a ticket is being printed. People map each reason to a label color in Settings.
REASONS = {
    "overdue": "Overdue (expired) tasks",
    "urgent": "Urgent tasks",
    "today": "Daily list",
    "list": "Lists",
    "task": "Single task",
    "note": "Notes",
    "new_task": "New task from the hotkey or web",
    "focus": "Just one thing",
    "strips": "Tear-off strips",
    "friend": "Notes from friends",
}
DEFAULT_RULES = {"overdue": "red"}


class PrinterError(ValueError):
    pass


# The PRINTER_IP in .env.example. Still there means no printer was set up yet (install.sh makes it
# preview only), so it's never added as a printer.
EXAMPLE_PRINTER_IP = "192.168.1.50"

# Hosted mode (Settings.hosted, SPEC §35): no printer can be added or changed. The server answers 403 with
# jobs.NO_PRINTER_HERE_HOSTED before it gets here, so this only guards direct callers.
HOSTED_NO_PRINTERS = "a hosted Next Box has no printers: everyone prints from their own device"


PRINTER_PORTS = (9100, 515, 631)  # raw printing, LPD, IPP: all a household outside Home may use
_HOSTNAME = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*")
_BAD_ADDRESS = ("address: an IP or host (optionally :port), a printer device like /dev/usb/lp0, "
                "usb://0x04f9:0x20a7 for Brother USB, or the CUPS printer name")


def _check_host_port(address: str) -> tuple[str, int]:
    """192.168.1.50 or printer.lan, optionally :port. Not '...', '-' or port 99999."""
    host, port = _host_port(address)
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        if not (_HOSTNAME.fullmatch(host) and re.search(r"[A-Za-z]", host)):
            raise PrinterError(f"'{host or address}' isn't a printer address. It looks like 192.168.1.50 "
                               "or printer.lan") from None
    if not 1 <= port <= 65535:
        raise PrinterError("the port is a number from 1 to 65535 (most label printers use 9100)")
    return host, port


def _own_addresses() -> set[str]:
    """This computer's own addresses, so a printer address can't point back at Next Box."""
    out: set[str] = set()
    try:
        out |= {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None)}
    except (OSError, UnicodeError):
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # a documentation address: connecting a UDP socket sends nothing
            out.add(s.getsockname()[0])
    except OSError:
        pass
    return out


def _check_reachable_by_others(host: str, port: int) -> None:
    """Households other than Home (and not staff) may only point Next Box at a network printer:
    not at this computer, its local services, or odd ports."""
    if port not in PRINTER_PORTS:
        raise PrinterError("use the printer's own port: 9100 (most label printers), 515 or 631")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise PrinterError(f"can't find {host}. Check the printer's address") from None
    own = _own_addresses()
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or str(ip) in own:
            raise PrinterError("that address isn't a printer Next Box can use")


def _clean(data: dict) -> dict:
    allowed = {f.name for f in fields(PrinterConfig)}
    return {k: v for k, v in data.items() if k in allowed}


SYSTEM_DPI = (150, 152, 180, 200, 203, 300, 360, 600)
SYSTEM_RESTRICTED = "this household can add network printers (an IP address) only"


def _validate_system(data: dict, name: str, restricted: bool, check_queue: bool) -> PrinterConfig:
    """A system printer (a CUPS queue on this computer, SPEC §14): its queue's name, the media picked from what
    the printer says it has, the picture style and which way up. `check_queue`: the queue (or its media) is new
    here, so it must be one this computer has (sysprint.list_queues), and the media one its printer lists."""
    from . import sysprint
    from .printer import drawing_width, media_layout
    if restricted:  # a queue lives on the Next Box computer itself: Home's
        raise PrinterError(SYSTEM_RESTRICTED)
    queue = str(data.get("queue") or data.get("address") or "").strip()
    if not sysprint.valid_queue_name(queue):
        raise PrinterError(sysprint.BAD_QUEUE)
    media = str(data.get("media") or "").strip()
    if media and not sysprint.MEDIA_NAME.fullmatch(media):
        raise PrinterError("pick the media size from the list the printer gives")
    try:
        w_mm = float(data.get("media_w_mm") or 0)
        h_mm = float(data.get("media_h_mm") or 0)
        dpi = int(data.get("dpi") or 300)
    except (TypeError, ValueError) as exc:
        raise PrinterError("the media size and dpi must be numbers") from exc
    roll = bool(data.get("media_roll"))
    margins = data.get("margins_mm") or []
    try:
        margins = [round(float(x), 2) for x in margins] if isinstance(margins, list) and len(margins) == 4 else []
    except (TypeError, ValueError):
        margins = []
    if any(not 0 <= x <= 25.4 for x in margins):
        margins = []
    caps = None
    if check_queue:
        try:
            queues = sysprint.list_queues()
        except sysprint.SysPrintError as exc:
            raise PrinterError(str(exc)) from None
        if queue not in {q.name for q in queues}:
            raise PrinterError(f"this computer has no printer named {queue}: add it once in Ubuntu Settings → "
                               "Printers (`nextbox printers system` lists the names), then pick it here")
        try:
            caps = sysprint.capabilities(queue, refresh=True)
        except sysprint.SysPrintError as exc:
            raise PrinterError(str(exc)) from None
        picked = caps.find(media or caps.default_media)
        if picked is None:
            raise PrinterError(f"{queue} doesn't list that media size: pick one of the sizes it gives")
        media, w_mm, h_mm, roll = picked.name, picked.width_mm, picked.height_mm, picked.roll
        margins = sysprint.margins_for(caps, media)
        if not data.get("dpi") and caps.default_resolution in SYSTEM_DPI:
            dpi = caps.default_resolution  # the printer's own: CUPS would resample any other (smeared dots)
    if not media:
        raise PrinterError("pick the media size from the list the printer gives")
    if not 10 <= w_mm <= 330 or not (roll or 10 <= h_mm <= 1200):
        raise PrinterError("the media is 10 to 330 mm wide, and a sheet or label 10 to 1200 mm long")
    if roll:
        h_mm = 0.0
    if dpi not in SYSTEM_DPI:
        raise PrinterError(f"the resolution is one of {', '.join(map(str, SYSTEM_DPI))} dpi")
    cfg = PrinterConfig(id=data.get("id") or secrets.token_hex(3), name=name, driver="system", address=queue,
                        width_px=0, dpi=dpi, queue=queue, media=media, media_w_mm=round(w_mm, 2),
                        media_h_mm=round(h_mm, 2), media_roll=roll, margins_mm=margins)
    if margins and (w_mm - margins[0] - margins[2] < 10 or (not roll and h_mm - margins[1] - margins[3] < 10)):
        cfg.margins_mm = []  # margins that leave (next to) nothing: not believed
    style = str(data.get("style") or "").strip()
    if not style:  # a printer with only black that takes labels is a thermal printer; one with ink keeps its grays
        color = bool(caps and caps.color)
        style = "color" if color else "thermal" if media_layout(cfg) != "paper" else "gray"
    if style not in STYLES:
        raise PrinterError(f"style is one of {', '.join(STYLES)}")
    orientation = str(data.get("orientation") or "portrait")
    if orientation not in ORIENTATIONS:
        raise PrinterError("orientation is portrait or landscape")
    if orientation == "landscape" and media_layout(cfg) == "roll":
        raise PrinterError("a continuous roll prints along the roll: landscape is for sheets and one-size labels")
    color = data.get("stock_color", "white")
    if color not in COLORS:
        raise PrinterError(f"label color must be one of {', '.join(COLORS)}")
    if data.get("ink", "black") != "black":
        raise PrinterError("black+red ink is only for Brother QL printers with a black+red roll")
    cfg.style, cfg.orientation, cfg.stock_color = style, orientation, color
    cfg.cut = bool(data.get("cut", True))
    cfg.width_px = drawing_width(cfg)
    return cfg


def validate(data: dict, restricted: bool = False, check_queue: bool = False) -> PrinterConfig:
    """`restricted`: the household isn't Home and the person isn't staff, so only a network
    printer on a printer port is allowed (see _check_reachable_by_others). `check_queue`: a system printer
    being added (or given another queue or media), so its queue must exist on this computer."""
    data = _clean(data)
    driver = data.get("driver")
    if driver not in DRIVERS:
        raise PrinterError(f"driver must be one of {', '.join(DRIVERS)}")
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 40:
        raise PrinterError("give the printer a name (up to 40 characters)")
    if driver == "system":
        return _validate_system(data, name, restricted, check_queue)
    address = str(data.get("address", "")).strip()
    forms = {
        "network": r"[A-Za-z0-9.-]{1,100}(:\d{1,5})?",                              # 192.168.1.50[:9100]
        "device": r"/dev/(usb/lp\d+|lp\d+|ttyUSB\d+|ttyACM\d+|rfcomm\d+)",         # /dev/usb/lp0
        "usb": r"usb://0x[0-9a-fA-F]{4}:0x[0-9a-fA-F]{4}(/[\w.-]+)?",                # usb://0x04f9:0x20a7
        "cups": r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}",                                # CUPS queue name
    }
    allowed = ["cups"] if driver == "cups" else ["network", "device"] + (["usb"] if driver == "brother_ql" else [])
    if restricted:
        if "network" not in allowed:
            raise PrinterError("this household can add network printers (an IP address) only")
        allowed = ["network"]
    form = next((f for f in allowed if address and re.fullmatch(forms[f], address)), None)
    if form is None:
        raise PrinterError("an IP address like 192.168.1.50 (optionally :9100)" if restricted else _BAD_ADDRESS)
    if form == "network":
        host, port = _check_host_port(address)
        if restricted:
            _check_reachable_by_others(host, port)
    color = data.get("stock_color", "white")
    if color not in COLORS:
        raise PrinterError(f"label color must be one of {', '.join(COLORS)}")
    ink = data.get("ink", "black")
    if ink not in ("black", "black_red") or (ink == "black_red" and driver != "brother_ql"):
        raise PrinterError("black+red ink is only for Brother QL printers with a black+red roll")
    if driver == "brother_ql":
        # The model and label size go straight to the printer's raster commands, so only known ones.
        model = str(data.get("model") or "QL-1110NWB").strip().upper()
        if model not in BROTHER_MODELS:
            raise PrinterError("pick the Brother model from the list (it's on the front of the printer)")
        label = str(data.get("label") or "62").strip().lower()
        if label not in {i for i, _, _ in BROTHER_LABELS}:
            raise PrinterError("pick the label size from the list (it's on the roll's box)")
        if label.startswith("pt") != model.startswith("PT-"):
            raise PrinterError("P-touch tape fits P-touch (PT) printers only, and QL labels fit QL printers only")
        if label.startswith("102") and model not in WIDE_MODELS:
            raise PrinterError("102 mm labels fit the QL-1000 series only")
        data = {**data, "model": model, "label": label}
    if ink == "black_red" and not str(data.get("model") or "QL-1110NWB").upper().startswith("QL-8"):
        # Only the QL-800 series has the second (red) print head; a QL-1100/1110 prints black only.
        raise PrinterError("only the Brother QL-800, QL-810W and QL-820NWB print red. "
                           "Other Brother models print black only; use colored label rolls instead")
    if ink == "black_red" and data.get("label") != "62":
        raise PrinterError("the black + red roll (DK-22251) is 62 mm continuous: pick that label size")
    try:
        width = int(data.get("width_px") or DRIVERS[driver]["width"])
        dpi = int(data.get("dpi") or DRIVERS[driver]["dpi"])
        height = float(data.get("label_height_mm") or 0)
        gap = float(data.get("gap_mm") if data.get("gap_mm") is not None else 2)
    except (TypeError, ValueError) as exc:
        raise PrinterError("width, dpi and label sizes must be numbers") from exc
    if not 96 <= width <= 2400 or dpi not in (152, 180, 200, 203, 300, 600) or not 0 <= height <= 1000:
        raise PrinterError("check the width (96–2400 dots), dpi and label height")
    return PrinterConfig(**{**data, "name": name, "address": address, "stock_color": color, "ink": ink,
                            "width_px": width, "dpi": dpi, "label_height_mm": height, "gap_mm": gap,
                            "id": data.get("id") or secrets.token_hex(3)})


class Printers:
    """Each household's printers, in the database."""

    def __init__(self, root, settings: Settings):
        self.db = db.database(root)
        self.settings = settings

    def all(self, household: str = "home") -> list[PrinterConfig]:
        if self.settings.hosted:
            # A hosted Next Box has no printer. Rows copied from a home install stay in the table for the day a
            # home print helper reads them, but nothing lists, knocks on or prints to them from the host, and
            # the .env printer is never seeded.
            return []
        with self.db.connect() as conn:
            rows = [r[0] for r in conn.execute(select(db.printers.c.config).where(
                db.printers.c.household_id == household).order_by(db.printers.c.position, db.printers.c.id))]
        env_ip = self.settings.printer_ip if self.settings.printer_ip != EXAMPLE_PRINTER_IP else ""
        if not rows and household == "home" and env_ip and not self._seeded():
            # First run after upgrading: the .env printer becomes the household's first printer
            # (once; if it's removed later it stays removed).
            legacy = legacy_config(self.settings)
            self._insert(legacy, household)
            return [legacy]
        if (household == "home" and env_ip and len(rows) == 1 and rows[0].get("id") == "default"
                and rows[0].get("address") == EXAMPLE_PRINTER_IP):
            # Seeded from the example address by an older version, and PRINTER_IP has been set since:
            # that printer gets the real address (once: then it's no longer the example).
            rows = [{**rows[0], "address": env_ip}]
            with self.db.begin() as conn:
                conn.execute(update(db.printers).where(and_(db.printers.c.id == "default",
                                                            db.printers.c.household_id == household))
                             .values(config=rows[0]))
        return [PrinterConfig(**_clean(r)) for r in rows]

    def _seeded(self) -> bool:
        with self.db.connect() as conn:
            return bool(conn.execute(select(db.server_settings.c.key).where(
                db.server_settings.c.key == "_printers_seeded")).first())

    def _insert(self, cfg: PrinterConfig, household: str) -> None:
        with self.db.begin() as conn:
            pos = conn.execute(select(func.count()).select_from(db.printers).where(
                db.printers.c.household_id == household)).scalar()
            conn.execute(insert(db.printers).values(id=cfg.id, household_id=household, position=pos,
                                                    config=asdict(cfg)))
            if not conn.execute(select(db.server_settings.c.key).where(
                    db.server_settings.c.key == "_printers_seeded")).first():
                conn.execute(insert(db.server_settings).values(key="_printers_seeded", value=True))

    def get(self, pid: str, household: str = "home") -> PrinterConfig | None:
        return next((p for p in self.all(household) if p.id == pid), None)

    def add(self, data: dict, household: str = "home", restricted: bool = False) -> PrinterConfig:
        if self.settings.hosted:
            raise PrinterError(HOSTED_NO_PRINTERS)
        self.all(household)  # make sure a legacy .env printer is saved first
        cfg = validate({**data, "id": None}, restricted=restricted, check_queue=data.get("driver") == "system")
        self._insert(cfg, household)
        return cfg

    def update(self, pid: str, data: dict, household: str = "home", restricted: bool = False) -> PrinterConfig:
        if self.settings.hosted:
            raise PrinterError(HOSTED_NO_PRINTERS)
        current = self.get(pid, household)
        if current is None:
            raise KeyError(pid)
        merged = {**asdict(current), **data, "id": pid}
        if merged.get("driver") == "system" and "queue" not in data and "address" in data:
            merged["queue"] = data["address"]  # the Advanced form types the queue's name as the address
        changed = any(merged.get(k) != getattr(current, k) for k in ("driver", "queue", "media"))
        if merged.get("driver") == "system" and changed and not data.get("dpi"):
            merged.pop("dpi", None)  # another printer or media: its own resolution, not the old one's
        cfg = validate(merged, restricted=restricted, check_queue=merged.get("driver") == "system" and changed)
        with self.db.begin() as conn:
            conn.execute(update(db.printers).where(and_(db.printers.c.id == pid,
                                                        db.printers.c.household_id == household)).values(config=asdict(cfg)))
        return cfg

    def remove(self, pid: str, household: str = "home") -> None:
        self.all(household)
        with self.db.begin() as conn:
            conn.execute(delete(db.printers).where(and_(db.printers.c.id == pid,
                                                        db.printers.c.household_id == household)))

    def delete_for_household(self, household: str) -> None:
        with self.db.begin() as conn:
            conn.execute(delete(db.printers).where(db.printers.c.household_id == household))


def choose(printers: list[PrinterConfig], prefs: dict, reason: str) -> tuple[PrinterConfig | None, str]:
    """Pick the printer for this ticket. Returns (printer, note for the person or "")."""
    rules = {**DEFAULT_RULES, **(prefs.get("color_rules") or {})}
    return choose_color(printers, prefs, rules.get(reason, "any"))


def choose_color(printers: list[PrinterConfig], prefs: dict, want: str | None) -> tuple[PrinterConfig | None, str]:
    """The printer loaded with `want` labels, else the person's default printer (with a note)."""
    if not printers:
        return None, ""
    default = next((p for p in printers if p.id == prefs.get("default_printer")), printers[0])
    if want in ("any", "", None):
        return default, ""
    matches = [p for p in printers if p.stock_color == want]
    if matches:
        return (default if default in matches else matches[0]), ""
    if want == "white":
        return default, ""  # plain labels: the pattern shows the tag
    return default, f"No printer has {want} labels loaded, so this went to {default.name}."
