"""The "system" printer kind: a printer that is a CUPS queue on this PC (SPEC §14, "System printers").

CUPS does the hard part. It speaks IPP Everywhere and AirPrint to network printers (a Brother QL-1110NWB on the
home network shows up by itself in Ubuntu's Settings → Printers), runs vendor drivers for the rest, and turns a
PDF into whatever the printer understands. Next Box only:

- reads which queues there are (`lpstat`) and what each says it can do (`lpoptions -p QUEUE -l`): the media sizes
  (rolls and sheets), color or gray only, resolutions;
- lists printers CUPS can see but has no queue for, with the one command that adds one. It never runs that
  command itself: adding a queue is a one-time step the person does (Settings → Printers, the CUPS web page, or
  the command);
- sends one PDF made at exactly the chosen media's size (`printer.exact_pdf`) with `lp`, no scaling.

`print_pdf` is only ever called from `printer._send_raster`, the one function that talks to printers. Every command
here is a plain argv (never a shell), with a time limit and `LC_ALL=C`, so the words parsed are always English.
Nothing here prints, retries or runs on its own.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from urllib.parse import unquote, urlsplit

COMMANDS = ("lp", "lpstat", "lpoptions", "lpadmin", "lpinfo", "driverless", "ipptool", "cupsaccept", "cupsenable")
LIST_TIMEOUT = 10    # lpstat and lpoptions answer at once; a stuck scheduler shouldn't hold a page up
FIND_TIMEOUT = 15    # driverless browses the network (mDNS) for a few seconds
SEND_TIMEOUT = 60    # lp only hands the PDF to the scheduler
QUEUE_NAME = re.compile(r"(?![-.])[A-Za-z0-9_.-]{1,127}")   # a CUPS name: no leading dash (an option) or slash
MEDIA_NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}")
BAD_QUEUE = ("a printer name on this computer is letters, digits, _ . and - (no spaces, not starting with - or .), "
             "up to 127 characters: the name `nextbox printers system` lists")
NO_CUPS = "this computer has no system print service (CUPS): sudo apt install cups"


class SysPrintError(RuntimeError):
    """A plain-words problem with the system print service or one of its printers."""


class MaybeSent(SysPrintError):
    """lp didn't answer in time, after the scheduler may already have taken the job: it may still print."""


class NoCups(SysPrintError):
    """CUPS (or the one command needed) isn't installed on this computer."""


def _run(argv: list[str], timeout: float, data: bytes | None = None) -> subprocess.CompletedProcess:
    """Run one CUPS command: a plain argv, never a shell, English output, a time limit. The only place this
    module starts a program (tests replace it, and a conftest fixture fails any real lp/lpstat/... call)."""
    if argv[0] not in COMMANDS:
        raise ValueError(f"{argv[0]} isn't a CUPS command")
    if not shutil.which(argv[0]):
        raise NoCups(NO_CUPS if argv[0] in ("lp", "lpstat", "lpoptions") else f"`{argv[0]}` isn't installed")
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    try:
        return subprocess.run(argv, input=data, capture_output=True, timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired:
        if argv[0] == "lp":  # the scheduler may have the job already: printing again could make a second label
            raise MaybeSent("the system print service didn't answer in time, and the label may still come out: "
                            "look at the printer's queue (Settings → Printers) before printing again") from None
        raise SysPrintError(f"the system print service didn't answer within {int(timeout)} s "
                            "(is CUPS running? sudo systemctl restart cups)") from None


def _text(r: subprocess.CompletedProcess) -> str:
    out = r.stdout
    return out.decode("utf-8", "replace") if isinstance(out, bytes) else (out or "")


def _err(r: subprocess.CompletedProcess) -> str:
    err = r.stderr
    return (err.decode("utf-8", "replace") if isinstance(err, bytes) else (err or "")).strip()


def valid_queue_name(name: str) -> bool:
    return bool(QUEUE_NAME.fullmatch(name or ""))


# --- queues ------------------------------------------------------------------------------------
@dataclass
class Queue:
    name: str
    kind: str                # how CUPS reaches it: ipp, ipps, dnssd, usb or other
    device: str = ""         # where, without any user:password or query in the address
    accepting: bool = True   # takes new jobs (cupsaccept / cupsreject)
    enabled: bool = True     # not paused (cupsenable / cupsdisable)
    default: bool = False    # the computer's default printer

    def public(self) -> dict:
        return asdict(self)


def uri_kind(uri: str) -> str:
    scheme = uri.split(":", 1)[0].lower() if ":" in uri else ""
    return scheme if scheme in ("ipp", "ipps", "dnssd", "usb") else "other"


def safe_device(uri: str) -> str:
    """A device URI without what could be secret: no user:password, no query or fragment. Never the raw URI.

    Unquoted first, so an encoded "?" or "@" counts too. An "@" anywhere after the scheme can mark a password,
    and not only in the host part: smbspool reads `smb://WORKGROUP/user:pass@server/printer` (the text before
    the last "@" of the whole address), and a wrapper backend holds another address (`beh:/1/3/5/socket://
    user:pw@host:9100`). So with an "@", only the scheme and the host after the last "@" are shown."""
    text = re.sub(r"[\x00-\x1f\x7f]", "", unquote(uri.strip()))
    text = re.split(r"[?#]", text, maxsplit=1)[0]
    m = re.match(r"([A-Za-z][A-Za-z0-9+.-]*):(.*)", text)
    if not m:
        return ""
    scheme, rest = m.group(1).lower(), m.group(2)
    if "@" in rest:
        return f"{scheme}://{rest.rsplit('@', 1)[1].split('/', 1)[0]}"
    return f"{scheme}://{rest[2:] if rest.startswith('//') else rest}"


def parse_lpstat(names: str, status: str, default: str = "") -> list[Queue]:
    """`lpstat -e` (one queue name per line) and `lpstat -p -v -a` (printer ... / device for ...: / ... accepting)."""
    order = [n.strip() for n in names.splitlines() if valid_queue_name(n.strip())]
    seen = {n: Queue(n, "other") for n in order}
    for line in status.splitlines():
        line = line.strip()
        m = re.match(r"printer (\S+) (.*)", line)
        if m and m.group(1) in seen:
            seen[m.group(1)].enabled = "disabled" not in m.group(2).split(".")[0]
            continue
        m = re.match(r"device for (\S+): (\S+)", line)
        if m and m.group(1) in seen:
            q = seen[m.group(1)]
            q.kind, q.device = uri_kind(m.group(2)), safe_device(m.group(2))
            continue
        m = re.match(r"(\S+) (not )?accepting requests", line)
        if m and m.group(1) in seen:
            seen[m.group(1)].accepting = not m.group(2)
    for q in seen.values():
        q.default = q.name == default
    return list(seen.values())


def _default_queue(run=None) -> str:
    r = (run or _run)(["lpstat", "-d"], LIST_TIMEOUT)
    m = re.search(r"system default destination: (\S+)", _text(r))
    return m.group(1) if m else ""


def list_queues(run=None) -> list[Queue]:
    """The CUPS queues on this computer. Raises NoCups when CUPS isn't installed, SysPrintError when it's down."""
    run = run or _run
    names = run(["lpstat", "-e"], LIST_TIMEOUT)
    if names.returncode != 0 and not _text(names).strip():
        if "no destinations" in _err(names).lower():
            return []
        if "scheduler" in _err(names).lower() or "connect" in _err(names).lower():
            raise SysPrintError("the system print service (CUPS) isn't running: sudo systemctl start cups")
        return []
    status = run(["lpstat", "-p", "-v", "-a"], LIST_TIMEOUT)
    try:
        default = _default_queue(run)
    except SysPrintError:
        default = ""
    return parse_lpstat(_text(names), _text(status), default)


def scheduler_running(run=None) -> bool:
    r = (run or _run)(["lpstat", "-r"], LIST_TIMEOUT)
    return "scheduler is running" in _text(r)


@dataclass
class Addable:
    """A printer CUPS can see on the network (IPP Everywhere / AirPrint) with no queue on this computer yet."""
    name: str          # a queue name to give it
    model: str         # what it calls itself
    uri: str
    command: str       # the one-time command that adds it (never run by Next Box)

    def public(self) -> dict:
        return asdict(self)


def _service_name(uri: str) -> str:
    """ "ipp://Brother%20QL-1110NWB._ipp._tcp.local/" → "Brother QL-1110NWB"."""
    host = unquote(urlsplit(uri).netloc or uri)
    return re.split(r"\._(?:ipps?|printer|pdl-datastream)\._tcp", host)[0].strip() or host


def queue_name_for(model: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", model).strip("_.-")[:60]
    return name or "printer"


SAFE_URI = re.compile(r"(ipps?|dnssd)://[A-Za-z0-9%._~:/?=&-]+")


def parse_driverless(text: str, queues: list[Queue]) -> list[Addable]:
    """`driverless` (one URI per line) or `lpinfo --include-schemes dnssd -v` ("network dnssd://..."): the
    printers that can be added. One already behind a queue (same device, or same name) is left out."""
    def plain(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())
    have_devices = {q.device.rstrip("/").lower() for q in queues if q.device}
    have_names = {plain(q.name) for q in queues} | {plain(_service_name(q.device)) for q in queues
                                                     if q.kind in ("ipp", "ipps", "dnssd")}
    out: list[Addable] = []
    for line in text.splitlines():
        parts = line.split()
        uri = next((p for p in parts if re.match(r"(ipps?|dnssd)://", p)), "")
        if not SAFE_URI.fullmatch(uri) or "@" in uri:  # odd characters (quotes, ;) or a password: left out
            continue
        model = _service_name(uri)
        name = queue_name_for(model)
        if (safe_device(uri).rstrip("/").lower() in have_devices or plain(model) in have_names
                or any(a.name == name for a in out)):
            continue
        out.append(Addable(name, model, uri, f"lpadmin -p {name} -E -v {shlex.quote(uri)} -m everywhere"))
    return out


def addable(queues: list[Queue] | None = None, run=None) -> list[Addable]:
    """Printers CUPS can reach that have no queue here. `driverless` first (any user may run it), else lpinfo."""
    run = run or _run
    queues = list_queues(run) if queues is None else queues
    for argv in (["driverless"], ["lpinfo", "--include-schemes", "dnssd", "-v"]):
        try:
            r = run(argv, FIND_TIMEOUT)
        except NoCups:
            continue
        if r.returncode == 0:
            return parse_driverless(_text(r), queues)
    return []


# --- what a printer can do ----------------------------------------------------------------------
NAMED_SIZES_MM = {  # the PPD and IPP names CUPS uses for common sheets
    "letter": (215.9, 279.4), "legal": (215.9, 355.6), "executive": (184.15, 266.7), "statement": (139.7, 215.9),
    "tabloid": (279.4, 431.8), "a3": (297, 420), "a4": (210, 297), "a5": (148, 210), "a6": (105, 148),
    "b5": (182, 257), "isob5": (176, 250),  # a PPD's (and CUPS's) "B5" is JIS B5; ISO B5 is "ISOB5"
    "envdl": (110, 220), "env10": (104.78, 241.3), "postcard": (100, 148),
}
UNIT_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72, "": None}


@dataclass
class Media:
    name: str            # exactly what CUPS calls it (goes to lp -o media=...)
    width_mm: float
    height_mm: float     # 0: a continuous roll (each label as long as it needs)
    roll: bool = False
    max_length_mm: float = 0.0   # a roll's longest label, when the printer says
    default: bool = False
    label: str = ""

    @property
    def sheet(self) -> bool:
        return not self.roll


@dataclass
class Capabilities:
    queue: str
    media: list[Media] = field(default_factory=list)
    other_media: list[str] = field(default_factory=list)   # sizes whose dimensions can't be read
    custom: bool = False          # takes any size (Custom.WIDTHxHEIGHT): how a roll gets each label's length
    color: bool = False           # can print color (else gray/black only)
    color_models: list[str] = field(default_factory=list)
    gray_choice: str = ""         # the ColorModel choice that prints gray, when the printer has one
    resolutions: list[int] = field(default_factory=list)
    default_resolution: int = 0
    resolution_option: str = ""   # the option's own name ("Resolution") and each dpi's choice ("300x600dpi"),
    resolution_choices: dict[str, str] = field(default_factory=dict)  # so lp can ask for the one picked
    custom_w_mm: list[float] = field(default_factory=list)  # [narrowest, widest] a custom size or roll may be
    margins_mm: dict[str, list[float]] = field(default_factory=dict)  # per size: [left, bottom, right, top]
    custom_margins_mm: list[float] = field(default_factory=list)      # the same, for custom sizes and rolls
    media_types: list[str] = field(default_factory=list)
    default_media: str = ""

    def public(self) -> dict:
        return asdict(self)

    def find(self, name: str) -> Media | None:
        return next((m for m in self.media if m.name == name), None)


def _num(s: str) -> float:
    return float(s)


def _mm(value: float, unit: str) -> float:
    return round(value * UNIT_MM[unit], 2)


def _label_for(w: float, h: float, roll: bool, named: str = "") -> str:
    def n(x: float) -> str:
        return f"{x:.1f}".rstrip("0").rstrip(".")
    if roll:
        return f"{n(w)} mm roll (each label as long as it needs)"
    if named:
        return f"{named} ({n(w)} × {n(h)} mm)"
    return f"{n(w)} × {n(h)} mm"


def size_mm(name: str) -> tuple[float, float, bool, float] | None:
    """A media name to (width mm, height mm, roll?, max roll length mm), or None when it can't be read.

    PWG names: na_letter_8.5x11in, iso_a4_210x297mm, oe_62x100mm, roll_max_62x1000mm (a roll: height 0, max 1000),
    om_small-photo_100x150mm. CUPS/PPD names: Letter, A4, 62x100mm, 62x29 (mm), 4x6 (inches), w175h288 (points),
    Custom.62x100mm. A ".Borderless"/".Fullbleed" suffix is the same size."""
    raw = name.strip()
    base = re.sub(r"\.(Borderless|Fullbleed|FullBleed|Transverse)$", "", raw)
    low = base.lower()
    if low in NAMED_SIZES_MM:
        w, h = NAMED_SIZES_MM[low]
        return float(w), float(h), False, 0.0
    m = re.fullmatch(r"w(\d+(?:\.\d+)?)h(\d+(?:\.\d+)?)", low)  # PPD sizes in points
    if m:
        return _mm(_num(m.group(1)), "pt"), _mm(_num(m.group(2)), "pt"), False, 0.0
    m = re.fullmatch(r"custom\.(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(mm|cm|in|pt)?", low)
    if m:
        unit = m.group(3) or "pt"
        return _mm(_num(m.group(1)), unit), _mm(_num(m.group(2)), unit), False, 0.0
    m = re.fullmatch(r"(?:([a-z0-9]+)_)?(?:([a-z0-9.-]+)_)?(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(mm|in)", low)
    if m:  # PWG self-describing names, and the plain "62x100mm"
        klass, what, unit = m.group(1) or "", m.group(2) or "", m.group(5)
        w, h = _mm(_num(m.group(3)), unit), _mm(_num(m.group(4)), unit)
        if klass == "roll":  # roll_max_62x1000mm: 62 mm wide, labels up to 1000 mm long
            return w, 0.0, True, 0.0 if what == "min" else h
        if klass == "custom":  # custom_min_/custom_max_: the range of sizes it takes, not one to pick
            return None
        if h == 0:
            return w, 0.0, True, 0.0
        return w, h, False, 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)", low)  # "62x29" (Brother's PPD: mm) or "4x6" (inches)
    if m:
        a, b = _num(m.group(1)), _num(m.group(2))
        unit = "in" if max(a, b) <= 14 else "mm"
        return _mm(a, unit), _mm(b, unit), False, 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)mm", low)  # "62mm": a continuous roll that wide
    if m:
        return _num(m.group(1)), 0.0, True, 0.0
    return None


def _choices(rest: str) -> tuple[list[str], str]:
    out, default = [], ""
    for c in rest.split():
        if c.startswith("*"):
            c = c[1:]
            default = c
        out.append(c)
    return out, default


GRAY_WORDS = ("gray", "grey", "grayscale", "mono", "monochrome", "black", "kgray", "kmono", "process-monochrome",
              "auto-monochrome", "bi-level", "fastgray")


def parse_lpoptions(queue: str, text: str, ppd: str = "") -> Capabilities:
    """`lpoptions -p QUEUE -l`: one option per line, "Name/Plain name: choice *default choice ...". `ppd`: the
    queue's PPD, when it could be read (read_ppd), for what lpoptions leaves out."""
    caps = Capabilities(queue)
    named = {"letter": "Letter", "legal": "Legal", "a4": "A4", "a5": "A5", "a6": "A6", "executive": "Executive",
             "statement": "Statement"}
    for line in text.splitlines():
        if ":" not in line:
            continue
        head, rest = line.split(":", 1)
        key = head.split("/", 1)[0].strip()
        choices, default = _choices(rest)
        low = key.lower()
        if low in ("pagesize", "media", "pageregion"):
            if low == "pageregion" and caps.media:
                continue
            for c in choices:
                if c.lower().startswith(("custom_min_", "custom_max_", "roll_min_")):
                    _custom_width(caps, c)
                if c.lower() in ("custom.widthxheight", "custom") or c.lower().startswith(("custom_min_",
                                                                                            "custom_max_")):
                    caps.custom = True
                    continue
                found = size_mm(c)
                if found is None:
                    caps.other_media.append(c)
                    continue
                w, h, roll, longest = found
                if roll and c.lower().startswith(("roll_min", "custom_min")):
                    caps.custom = True
                    continue  # the shortest a roll takes: not a size to pick
                if roll and c.lower().startswith("roll_"):
                    caps.custom = True  # IPP rolls take any length up to their max
                    _custom_width(caps, c)
                if any(m.name == c for m in caps.media):
                    continue
                base = re.sub(r"\.(Borderless|Fullbleed|FullBleed|Transverse)$", "", c).lower()
                pwg = re.match(r"(?:na|iso)_([a-z0-9]+)_", base)
                plain = named.get(base) or (named.get(pwg.group(1)) if pwg else "") or ""
                caps.media.append(Media(c, w, h, roll, longest, c == default, _label_for(w, h, roll, plain)))
            if default and caps.find(default):
                caps.default_media = default
        elif low in ("colormodel", "print-color-mode", "colormode"):
            caps.color_models += [c for c in choices if c not in caps.color_models]
            gray = [c for c in choices if c.lower() in GRAY_WORDS or "gray" in c.lower() or "mono" in c.lower()]
            caps.color = caps.color or any(c not in gray for c in choices)
            if gray and low == "colormodel":  # the PPD option to ask for gray (print-color-mode is IPP's own)
                caps.gray_choice = gray[0]
        elif low in ("resolution", "printer-resolution", "cupsresolution"):
            for c in choices:
                m = re.match(r"(\d+)(?:x\d+)?dpi", c)
                if m and int(m.group(1)) not in caps.resolutions:
                    caps.resolutions.append(int(m.group(1)))
                if m and MEDIA_NAME.fullmatch(c):
                    caps.resolution_choices.setdefault(m.group(1), c)
            if not caps.resolution_option and caps.resolution_choices and MEDIA_NAME.fullmatch(key):
                caps.resolution_option = key
            m = re.match(r"(\d+)", default or "")
            caps.default_resolution = int(m.group(1)) if m else (caps.resolutions[0] if caps.resolutions else 0)
        elif low in ("mediatype", "media-type"):
            caps.media_types = choices
    if ppd:
        _from_ppd(caps, ppd)
    _custom_rolls(caps)
    if not caps.default_media and caps.media:
        caps.default_media = caps.media[0].name
        caps.media[0].default = True
    return caps


def _custom_width(caps: Capabilities, name: str) -> None:
    """Widen [narrowest, widest] by a custom_min_/custom_max_/roll_min_/roll_max_ size's width."""
    m = re.search(r"_(\d+(?:\.\d+)?)x\d+(?:\.\d+)?(mm|in)$", name.lower())
    if not m:
        return
    w = _mm(_num(m.group(1)), m.group(2))
    caps.custom_w_mm = [min(caps.custom_w_mm[0], w), max(caps.custom_w_mm[1], w)] if caps.custom_w_mm else [w, w]


CUSTOM_ROLL = "roll_custom_{}mm"  # a roll offered from a custom size range: lp gets Custom.WxLmm, never this name


def _custom_rolls(caps: Capabilities) -> None:
    """A printer that takes any size but lists no roll (CUPS turns an IPP printer's roll_min_/roll_max_ into a
    custom size range, so `lpoptions -l` shows only Custom.WIDTHxHEIGHT): offer a continuous roll as wide as the
    widest custom size, and as wide as each one-size label it lists that fits the range (a 62 × 100 mm label
    printer takes 62 mm wide custom sizes). Each label is then cut to its own length (Custom.WxLmm)."""
    if not caps.custom or any(m.roll for m in caps.media):
        return
    low, high = caps.custom_w_mm or (0.0, 0.0)
    widths = [high] if high else []
    widths += [m.width_mm for m in caps.media
               if m.height_mm and m.width_mm < PAPER_MIN_MM and (not high or low <= m.width_mm <= high)]
    for w in dict.fromkeys(round(w, 2) for w in widths if 10 <= w <= 330):
        n = f"{w:.2f}".rstrip("0").rstrip(".")
        caps.media.append(Media(CUSTOM_ROLL.format(n), w, 0.0, True, 0.0, False, _label_for(w, 0, True)))


def parse_ppd(text: str) -> dict:
    """The parts of a queue's PPD that `lpoptions -l` leaves out: each size's dimensions (*PaperDimension, points)
    and printable area (*ImageableArea), the custom size range (*ParamCustomPageSize Width) and the hardware
    margins for custom sizes (*HWMargins)."""
    out: dict = {"sizes": {}, "areas": {}, "custom_w": None, "hw": None}
    for line in text.splitlines():
        m = re.match(r'\*(PaperDimension|ImageableArea)\s+([^/:\s]+)[^:]*:\s*"([^"]*)"', line)
        if m:
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m.group(3))]
            if m.group(1) == "PaperDimension" and len(nums) == 2:
                out["sizes"][m.group(2)] = nums
            elif m.group(1) == "ImageableArea" and len(nums) == 4:
                out["areas"][m.group(2)] = nums
            continue
        m = re.match(r"\*ParamCustomPageSize\s+Width:\s*\d+\s+points\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)", line)
        if m:
            out["custom_w"] = [float(m.group(1)), float(m.group(2))]
            continue
        m = re.match(r"\*HWMargins:\s*(.*)", line)
        if m:
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", m.group(1))]
            out["hw"] = nums if len(nums) == 4 else None
    return out


def _pt_mm(pt: float) -> float:
    return _mm(pt, "pt")


def _from_ppd(caps: Capabilities, text: str) -> None:
    """Sizes whose names carry no dimensions (DC03, DK-11201, EnvC5, RP80x297) get them from the PPD, and every
    size its printable area: the margins a printer can't print in (a Brother QL leaves about 1.5 mm each side)."""
    ppd = parse_ppd(text)
    for name in list(caps.other_media):
        dims = ppd["sizes"].get(name)
        if not dims or not MEDIA_NAME.fullmatch(name):
            continue
        w, h = _pt_mm(dims[0]), _pt_mm(dims[1])
        if not (w > 0 and h > 0):
            continue
        caps.other_media.remove(name)
        caps.media.append(Media(name, w, h, False, 0.0, False, _label_for(w, h, False)))
    for m in caps.media:
        dims, area = ppd["sizes"].get(m.name), ppd["areas"].get(m.name)
        if dims and area:
            left, bottom, right, top = area[0], area[1], dims[0] - area[2], dims[1] - area[3]
            if all(0 <= x < 72 for x in (left, bottom, right, top)):  # under an inch: a real margin, not a typo
                caps.margins_mm[m.name] = [_pt_mm(left), _pt_mm(bottom), _pt_mm(right), _pt_mm(top)]
    if ppd["custom_w"]:
        caps.custom = True
        caps.custom_w_mm = [_pt_mm(ppd["custom_w"][0]), _pt_mm(ppd["custom_w"][1])]
    if ppd["hw"] and all(0 <= x < 72 for x in ppd["hw"]):
        caps.custom_margins_mm = [_pt_mm(x) for x in ppd["hw"]]


def margins_for(caps: Capabilities, media: str) -> list[float]:
    """[left, bottom, right, top] mm a size can't be printed in, as the printer's PPD says ([] when it doesn't)."""
    m = caps.find(media)
    if m is None:
        return []
    if m.name in caps.margins_mm:
        return caps.margins_mm[m.name]
    return caps.custom_margins_mm if m.roll and caps.custom else []


PPD_DIR = "/etc/cups/ppd"


def read_ppd(queue: str) -> str:
    """The queue's PPD, read only: the file CUPS keeps, else the copy CUPS serves on this computer
    (http://localhost:631/printers/QUEUE.ppd, what cupsGetPPD reads). "" when neither can be read."""
    if not valid_queue_name(queue):
        return ""
    try:
        with open(os.path.join(PPD_DIR, f"{queue}.ppd"), "rb") as fh:
            return fh.read(2_000_000).decode("utf-8", "replace")
    except OSError:
        pass
    import http.client
    try:
        conn = http.client.HTTPConnection("localhost", 631, timeout=LIST_TIMEOUT)
        try:
            conn.request("GET", f"/printers/{queue}.ppd")
            r = conn.getresponse()
            return r.read(2_000_000).decode("utf-8", "replace") if r.status == 200 else ""
        finally:
            conn.close()
    except (OSError, http.client.HTTPException):
        return ""


_caps_cache: dict[str, Capabilities] = {}  # for this process only: a printer's sizes change when its roll does


def capabilities(queue: str, run=None, refresh: bool = False) -> Capabilities:
    """What this queue's printer says it can do, from CUPS. Cached per queue for the life of the process."""
    if not valid_queue_name(queue):
        raise SysPrintError(BAD_QUEUE)
    if not refresh and queue in _caps_cache:
        return _caps_cache[queue]
    r = (run or _run)(["lpoptions", "-p", queue, "-l"], LIST_TIMEOUT)
    if r.returncode != 0:
        raise SysPrintError(f"this computer has no printer named {queue} (Settings → Printers lists them)")
    caps = parse_lpoptions(queue, _text(r), read_ppd(queue))
    _caps_cache[queue] = caps
    return caps


def forget_capabilities() -> None:
    _caps_cache.clear()


# --- what the walkthrough shows (Admin → Printers → Set up a printer, GET /admin/printers/system) ---------------
PAPER_MIN_MM = 120.0  # = printer.PAPER_MIN_MM: a sheet at least this wide is paper (Letter, A4, A5)
SHEET_ORDER = ("letter", "a4")  # with no default and no roll or label: the sheets a ticket fits best on


def media_layout(m: Media) -> str:
    """A media size as the walkthrough groups it: "roll" (continuous), "label" (one size) or "paper"."""
    if m.roll or not m.height_mm:
        return "roll"
    return "paper" if min(m.width_mm, m.height_mm) >= PAPER_MIN_MM else "label"


def suggest_media(caps: Capabilities) -> str:
    """The paper the walkthrough picks first: the printer's own default (what it says is in it), else what fits the
    daily label best: a continuous roll, a one-size label, then Letter or A4."""
    if caps.default_media and caps.find(caps.default_media):
        return caps.default_media
    for layout in ("roll", "label"):
        m = next((m for m in caps.media if media_layout(m) == layout), None)
        if m is not None:
            return m.name
    for name in SHEET_ORDER:
        m = next((m for m in caps.media if m.name.lower() == name or m.name.lower().startswith(f"na_{name}_")
                  or m.name.lower().startswith(f"iso_{name}_")), None)
        if m is not None:
            return m.name
    return caps.media[0].name if caps.media else ""


def suggest_style(caps: Capabilities, media: str) -> str:
    """As printers.validate picks it when none is given: color for a color printer, else thermal (black dots) for
    labels and gray for paper."""
    if caps.color:
        return "color"
    m = caps.find(media)
    return "gray" if m is not None and media_layout(m) == "paper" else "thermal"


def summary(caps: Capabilities) -> dict:
    """What a printer said it has, for the walkthrough: its sizes (each with its plain label and how it's used),
    color or black only, and the paper and style to pick first. Only what CUPS said: nothing is printed or set."""
    media = suggest_media(caps)
    return {
        "media": [{"name": m.name, "label": m.label, "width_mm": m.width_mm, "height_mm": m.height_mm,
                   "roll": m.roll, "default": m.default, "layout": media_layout(m)} for m in caps.media],
        "color": caps.color,
        "default_media": caps.default_media,
        "resolution": caps.default_resolution,
        "suggested_media": media,
        "suggested_style": suggest_style(caps, media) if media else ("color" if caps.color else "thermal"),
    }


# --- sending --------------------------------------------------------------------------------------
def roll_media(width_mm: float, length_mm: float) -> str:
    """The size of one label off a continuous roll, as CUPS takes a custom size."""
    def n(x: float) -> str:
        return f"{x:.2f}".rstrip("0").rstrip(".")
    return f"Custom.{n(width_mm)}x{n(length_mm)}mm"


JOB_CANCEL_AFTER = 600  # s: CUPS cancels a job still not done by then, so a printer that's off doesn't print it
                        # hours later with nobody there (Next Box can't cancel it, and never sends it again)


def lp_argv(queue: str, media: str, copies: int = 1, color: bool = False, gray_choice: str = "",
            resolution: tuple[str, str] | None = None) -> list[str]:
    """The lp command for one exact-size PDF on stdin: no scaling, the chosen media, gray unless color, the
    picture's own resolution (`resolution`: the PPD option and its choice) when it isn't the printer's default,
    and a time limit on the job (JOB_CANCEL_AFTER)."""
    if not valid_queue_name(queue):
        raise SysPrintError(BAD_QUEUE)
    if not MEDIA_NAME.fullmatch(media or ""):
        raise SysPrintError("that media size name isn't one CUPS uses")
    if not 1 <= int(copies) <= 20:
        raise SysPrintError("copies is 1 to 20")
    argv = ["lp", "-d", queue, "-n", str(int(copies)), "-t", "Next Box",
            "-o", f"media={media}", "-o", "print-scaling=none", "-o", "fit-to-page=false",
            "-o", f"job-cancel-after={JOB_CANCEL_AFTER}"]
    if resolution and all(MEDIA_NAME.fullmatch(x or "") for x in resolution):
        argv += ["-o", f"{resolution[0]}={resolution[1]}"]
    if not color:
        argv += ["-o", "print-color-mode=monochrome"]
        if gray_choice and MEDIA_NAME.fullmatch(gray_choice):
            argv += ["-o", f"ColorModel={gray_choice}"]
    return argv + ["--"]  # the PDF comes on stdin


def print_pdf(queue: str, pdf_bytes: bytes, media: str, copies: int = 1, color: bool = False, run=None,
              dpi: int = 0) -> str:
    """Hand one PDF to CUPS. Returns the job id ("Brother_QL-42"), or raises SysPrintError in plain words.
    Only ever called from printer._send_raster: every real print goes through there. A job id means CUPS has
    the job, not that it's on paper yet: a printer that's off gets it when it answers (within JOB_CANCEL_AFTER).
    `dpi`: the picture's resolution, asked for when the printer's default is another one."""
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SysPrintError("only a PDF goes to a system printer")
    run = run or _run
    gray, resolution = "", None
    try:
        caps = capabilities(queue, run)
    except SysPrintError:
        caps = None  # print-color-mode=monochrome still asks for gray
    if caps is not None:
        gray = "" if color else caps.gray_choice
        choice = caps.resolution_choices.get(str(dpi))
        if dpi and choice and caps.resolution_option and dpi != caps.default_resolution:
            resolution = (caps.resolution_option, choice)
    r = run(lp_argv(queue, media, copies, color, gray, resolution), SEND_TIMEOUT, pdf_bytes)
    if r.returncode != 0:
        why = _err(r).lower()
        if "not accepting" in why:
            raise SysPrintError(f"{queue} isn't taking jobs right now (sudo cupsaccept {queue})")
        if "does not exist" in why or "unknown destination" in why or "not found" in why:
            raise SysPrintError(f"this computer has no printer named {queue} any more (Settings → Printers)")
        raise SysPrintError(f"the system print service refused the job for {queue}")
    m = re.search(r"request id is (\S+)", _text(r))
    return m.group(1) if m else ""


# --- doctor ----------------------------------------------------------------------------------------
def check(system_printers: list, run=None, needed: bool | None = None) -> list[tuple[str, str, str]]:
    """Doctor's lines about the system print service: [(level, line, fix)] with level ok/bad/note.
    `system_printers`: the configured printers of the "system" kind. `needed`: a printer here prints through CUPS
    (a system printer, or the older "cups" kind; default: any system printer). When none does, CUPS being missing,
    stopped or off isn't a problem, and nothing is said about it."""
    run = run or _run
    needed = bool(system_printers) if needed is None else needed
    try:
        queues = list_queues(run)
        running = scheduler_running(run)
    except NoCups:
        if needed:
            return [("bad", "the system print service (CUPS) isn't installed, and a printer here uses it",
                     "sudo apt install cups")]
        return []  # no CUPS and nothing that needs it: nothing to say (label printers print without it)
    except SysPrintError as exc:
        return [("bad", str(exc).split(":")[0], "sudo systemctl start cups")] if needed else []
    if not running:  # stopped or turned off on purpose is fine when nothing here prints through it
        return [("bad", "the system print service (CUPS) isn't running", "sudo systemctl start cups")] if needed else []
    out = [("ok", f"the system print service (CUPS) is running, with {len(queues)} printer(s) on this computer", "")]
    by_name = {q.name: q for q in queues}
    for p in system_printers:
        q = by_name.get(p.queue or p.address)
        if q is None:
            out.append(("bad", f"printer {p.name} uses {p.queue or p.address}, which this computer doesn't have",
                        "add it again in Ubuntu Settings → Printers (or `nextbox printers system` shows the command), "
                        "then pick it in Admin → Printers"))
        elif not q.accepting or not q.enabled:
            out.append(("bad", f"printer {p.name} ({q.name}) isn't taking jobs",
                        f"sudo cupsenable {q.name} && sudo cupsaccept {q.name}"))
    return out
