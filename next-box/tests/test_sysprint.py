"""The "system" printer kind (SPEC §14, System printers): a CUPS queue on this computer, sent one PDF at exactly its
media's size. Nothing here runs a real lp, lpstat, lpoptions, lpadmin or driverless: CUPS's answers are stand-ins
(real-looking output from Ubuntu with a Brother QL-1110NWB over AirPrint, an office printer and a receipt printer),
and conftest's no_real_print_commands fails any test that starts the real ones."""
import ast
import dataclasses
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from nextbox import cli, doctor, jobs, paper, printer, printers, render, sysprint
from nextbox.auth import Accounts
from nextbox.config import Settings
from nextbox.printer import PrinterConfig
from nextbox.printers import PrinterError, Printers, validate
from nextbox.server import create_app

ROOT = Path(__file__).resolve().parent.parent
REAL_RUN = sysprint._run              # before conftest's no_real_cups puts its stand-in in
REAL_SEND = printer._send_raster      # before conftest's no_real_printer does

LPSTAT_E = "Brother_QL_1110NWB\nHP_OfficeJet_Pro_9010\nEpson_TM_T20III\n"
LPSTAT_PVA = """\
printer Brother_QL_1110NWB is idle.  enabled since Tue 29 Dec 2026 08:01:12 PM UTC
printer HP_OfficeJet_Pro_9010 is idle.  enabled since Tue 29 Dec 2026 07:55:40 PM UTC
printer Epson_TM_T20III disabled since Mon 28 Dec 2026 06:12:03 PM UTC -
\tPaused
device for Brother_QL_1110NWB: dnssd://Brother%20QL-1110NWB._ipp._tcp.local/?uuid=e3248000-80ce-11db-8000-3c2af4a5c1f2
device for HP_OfficeJet_Pro_9010: ipps://officeadmin:hunter2@192.168.1.40:631/ipp/print?token=abc
device for Epson_TM_T20III: usb://EPSON/TM-T20III?serial=X5PH001234
Brother_QL_1110NWB accepting requests since Tue 29 Dec 2026 08:01:12 PM UTC
HP_OfficeJet_Pro_9010 accepting requests since Tue 29 Dec 2026 07:55:40 PM UTC
Epson_TM_T20III not accepting requests since Mon 28 Dec 2026 06:12:03 PM UTC -
\tRejecting Jobs
"""
# The PPD CUPS makes for an AirPrint (IPP Everywhere) Brother QL: its die-cut sizes, the 62 mm roll, gray only.
BROTHER_CAPS = """\
PageSize/Media Size: *oe_62x100mm oe_29x90mm oe_62x29mm roll_max_62x1000mm roll_min_12x25.4mm Custom.WIDTHxHEIGHT
MediaType/Media Type: *labels continuous
ColorModel/Output Mode: *Gray
print-color-mode/Print Color Mode: *monochrome
cupsPrintQuality/Print Quality: Draft *Normal High
Resolution/Resolution: *300dpi 300x600dpi
"""
OFFICE_CAPS = """\
PageSize/Media Size: *Letter Legal Executive A4 A5 Env10 EnvDL w288h432 na_index-4x6_4x6in Custom.WIDTHxHEIGHT
ColorModel/Color Mode: *RGB Gray
Resolution/Resolution: 300dpi *600dpi
MediaType/Media Type: *Plain Photo
Duplex/2-Sided Printing: *None DuplexNoTumble DuplexTumble
"""
RECEIPT_CAPS = """\
PageSize/Media Size: RP58x297 *RP80x297 80x200mm 58mm X72MMY200MM
Resolution/Resolution: *203dpi
TmxPaperReduction/Paper Reduction: Off *Bottom
"""
DRIVERLESS = """\
ipp://Brother%20QL-1110NWB._ipp._tcp.local/
ipps://Canon%20TS6300%20series._ipps._tcp.local/
ipp://Bad%20one._ipp._tcp.local/'; rm -rf ~;'
"""
CAPS = {"Brother_QL_1110NWB": BROTHER_CAPS, "HP_OfficeJet_Pro_9010": OFFICE_CAPS, "Epson_TM_T20III": RECEIPT_CAPS}


class FakeCups:
    """sysprint's stand-in for the CUPS commands: what Ubuntu's lpstat/lpoptions/driverless print. Keeps every
    argv it was given (and what came on stdin), and refuses anything that isn't a list (no shell)."""

    def __init__(self, running=True, lp_error=b""):
        self.calls: list[list[str]] = []
        self.sent: list[bytes] = []
        self.running, self.lp_error = running, lp_error

    def __call__(self, argv, timeout, data=None):
        assert isinstance(argv, list) and all(isinstance(a, str) for a in argv), "argv only, never a shell line"
        assert timeout and timeout <= 60
        self.calls.append(argv)

        def ok(out="", code=0, err=b""):
            return subprocess.CompletedProcess(argv, code, out.encode(), err)
        cmd = argv[0]
        if cmd == "lpstat":
            flags = argv[1:]
            if flags == ["-e"]:
                return ok(LPSTAT_E)
            if flags == ["-p", "-v", "-a"]:
                return ok(LPSTAT_PVA)
            if flags == ["-d"]:
                return ok("system default destination: HP_OfficeJet_Pro_9010\n")
            if flags == ["-r"]:
                return ok("scheduler is running\n" if self.running else "scheduler is not running\n")
        if cmd == "lpoptions" and argv[1] == "-p":
            text = CAPS.get(argv[2])
            return ok(text) if text else ok(code=1, err=b"lpoptions: Unknown printer or class.")
        if cmd == "driverless":
            return ok(DRIVERLESS)
        if cmd == "lp":
            self.sent.append(data)
            if self.lp_error:
                return ok(code=1, err=self.lp_error)
            return ok(f"request id is {argv[2]}-42 (0 file(s))\n")
        raise AssertionError(f"unexpected command {argv}")


@pytest.fixture
def cups(monkeypatch):
    fake = FakeCups()
    monkeypatch.setattr(sysprint, "_run", fake)
    return fake


def media_box(pdf: bytes) -> list[tuple[float, float]]:
    return [(float(w), float(h)) for w, h in re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)]


def placed(pdf: bytes) -> list[tuple[float, float]]:
    return [(float(w), float(h)) for w, h in re.findall(rb"q ([\d.]+) 0 0 ([\d.]+) 0 [\d.-]+ cm /P Do Q", pdf)]


def mm_pt(mm):
    return mm * 72 / 25.4


def system(media="roll_max_62x1000mm", **extra) -> PrinterConfig:
    """A Brother QL over AirPrint, as validate makes it from what CUPS says."""
    return validate({"driver": "system", "name": "Brother QL", "queue": "Brother_QL_1110NWB", "media": media,
                     **extra}, check_queue=True)


# --- reading CUPS -------------------------------------------------------------------------------
def test_queues_from_lpstat(cups):
    queues = {q.name: q for q in sysprint.list_queues()}
    assert list(queues) == ["Brother_QL_1110NWB", "HP_OfficeJet_Pro_9010", "Epson_TM_T20III"]
    brother, office, epson = queues.values()
    assert (brother.kind, brother.accepting, brother.enabled) == ("dnssd", True, True)
    assert brother.device == "dnssd://Brother QL-1110NWB._ipp._tcp.local/"
    assert office.kind == "ipps" and office.default and not brother.default
    assert office.device == "ipps://192.168.1.40:631"  # never the password or the token (with an @: the host only)
    assert "hunter2" not in str([q.public() for q in queues.values()]) and "token" not in office.device
    assert (epson.kind, epson.accepting, epson.enabled) == ("usb", False, False)


def test_no_queues_and_no_cups():
    def none(argv, timeout, data=None):
        return subprocess.CompletedProcess(argv, 1, b"", b"lpstat: No destinations added.")
    assert sysprint.list_queues(none) == []
    with pytest.raises(sysprint.NoCups):  # conftest's stand-in: a computer without CUPS
        sysprint.list_queues()


def test_printers_that_can_be_added(cups):
    found = sysprint.addable()
    # The Brother already has a queue (by its Bonjour name); the Canon doesn't; a line with a shell trick is dropped
    assert [a.model for a in found] == ["Canon TS6300 series"]
    canon = found[0]
    assert canon.name == "Canon_TS6300_series"
    assert canon.command == ("lpadmin -p Canon_TS6300_series -E -v ipps://Canon%20TS6300%20series._ipps._tcp.local/ "
                             "-m everywhere")
    assert not any(c[0] == "lpadmin" for c in cups.calls)  # listed for the person to run, never run here


def test_brother_label_printer_capabilities(cups):
    caps = sysprint.capabilities("Brother_QL_1110NWB")
    sizes = {m.name: (m.width_mm, m.height_mm, m.roll) for m in caps.media}
    assert sizes == {"oe_62x100mm": (62, 100, False), "oe_29x90mm": (29, 90, False), "oe_62x29mm": (62, 29, False),
                     "roll_max_62x1000mm": (62, 0, True)}
    assert caps.find("roll_max_62x1000mm").max_length_mm == 1000
    assert caps.default_media == "oe_62x100mm" and caps.find("oe_62x100mm").default
    assert caps.custom and not caps.color and caps.gray_choice == "Gray"
    assert caps.resolutions == [300] and caps.default_resolution == 300
    assert caps.media_types == ["labels", "continuous"]
    assert caps.find("roll_max_62x1000mm").label == "62 mm roll (each label as long as it needs)"
    sysprint.capabilities("Brother_QL_1110NWB")
    assert sum(c[0] == "lpoptions" for c in cups.calls) == 1  # kept for the life of the process


def test_office_and_receipt_printer_capabilities(cups):
    office = sysprint.capabilities("HP_OfficeJet_Pro_9010")
    sizes = {m.name: (m.width_mm, m.height_mm) for m in office.media}
    assert sizes["Letter"] == (215.9, 279.4) and sizes["A4"] == (210, 297) and sizes["A5"] == (148, 210)
    assert sizes["w288h432"] == (101.6, 152.4) and sizes["na_index-4x6_4x6in"] == (101.6, 152.4)
    assert office.color and office.gray_choice == "Gray" and office.default_resolution == 600
    assert office.find("Letter").label == "Letter (215.9 × 279.4 mm)"
    receipt = sysprint.capabilities("Epson_TM_T20III")
    sizes = {m.name: (m.width_mm, m.height_mm, m.roll) for m in receipt.media}
    assert sizes == {"80x200mm": (80, 200, False), "58mm": (58, 0, True)}
    assert receipt.other_media == ["RP58x297", "RP80x297", "X72MMY200MM"]  # sizes CUPS doesn't spell out
    assert receipt.default_resolution == 203 and not receipt.color
    with pytest.raises(sysprint.SysPrintError, match="no printer named Nope"):
        sysprint.capabilities("Nope")


@pytest.mark.parametrize("name, mm", [
    ("na_letter_8.5x11in", (215.9, 279.4, False, 0)), ("iso_a4_210x297mm", (210, 297, False, 0)),
    ("roll_max_62x1000mm", (62, 0, True, 1000)), ("roll_min_12x25.4mm", (12, 0, True, 0)),
    ("oe_62x100mm", (62, 100, False, 0)), ("om_small-photo_100x150mm", (100, 150, False, 0)),
    ("Custom.62x100mm", (62, 100, False, 0)), ("Custom.288x432", (101.6, 152.4, False, 0)),
    ("Custom.4x6in", (101.6, 152.4, False, 0)),
    ("62x100mm", (62, 100, False, 0)), ("62x29", (62, 29, False, 0)), ("4x6", (101.6, 152.4, False, 0)),
    ("w175h288", (61.74, 101.6, False, 0)), ("Letter", (215.9, 279.4, False, 0)), ("A4", (210, 297, False, 0)),
    ("A4.Borderless", (210, 297, False, 0)), ("62mm", (62, 0, True, 0)),
])
def test_size_names_to_mm(name, mm):
    assert sysprint.size_mm(name) == pytest.approx(mm, abs=0.01)


@pytest.mark.parametrize("name", ["custom_max_330x1000mm", "RP80x297", "Photo", "", "x", "62x"])
def test_sizes_that_cant_be_read(name):
    assert sysprint.size_mm(name) is None


# --- the profile --------------------------------------------------------------------------------
def test_validate_a_system_printer(cups):
    roll = system()
    assert (roll.driver, roll.queue, roll.address, roll.media) == ("system", "Brother_QL_1110NWB",
                                                                    "Brother_QL_1110NWB", "roll_max_62x1000mm")
    assert (roll.media_w_mm, roll.media_h_mm, roll.media_roll, roll.dpi) == (62, 0, True, 300)
    assert roll.width_px == round(62 * 300 / 25.4) == 732 and roll.style == "thermal"  # gray-only label printer
    die = system("oe_62x100mm")
    assert (die.media_w_mm, die.media_h_mm, die.media_roll, printer.media_layout(die)) == (62, 100, False, "label")
    sideways = system("oe_62x29mm", orientation="landscape")
    assert sideways.width_px == round(29 * 300 / 25.4) == 343 and printer.label_size(sideways) == (343, 732, False)
    default = system("")  # no media picked: the printer's own default
    assert default.media == "oe_62x100mm"
    office = validate({"driver": "system", "name": "Office", "queue": "HP_OfficeJet_Pro_9010", "media": "A4"},
                      check_queue=True)
    assert office.style == "color" and printer.media_layout(office) == "paper" and office.dpi == 600
    assert office.width_px == render.WIDTH  # paper: Print on paper's layout puts the ticket on the page
    assert "queue" not in office.public() and "media" not in office.public() and office.public(True)["queue"]


@pytest.mark.parametrize("queue", ["-hevil", "../x", "/dev/lp0", "a b", ".hidden", "x" * 128, "Brother;rm", ""])
def test_validate_refuses_bad_queue_names(cups, queue):
    with pytest.raises(PrinterError, match="letters, digits"):
        validate({"driver": "system", "name": "P", "queue": queue, "media": "oe_62x100mm"}, check_queue=True)
    assert not any(c[0] == "lpoptions" for c in cups.calls)


def test_validate_refuses_unknown_queues_sizes_and_styles(cups):
    with pytest.raises(PrinterError, match="no printer named Kitchen_Label"):
        validate({"driver": "system", "name": "P", "queue": "Kitchen_Label", "media": "oe_62x100mm"}, check_queue=True)
    with pytest.raises(PrinterError, match="doesn't list that media"):
        system("iso_a4_210x297mm")
    with pytest.raises(PrinterError, match="pick the media size"):
        system("oe_62x100mm; rm -rf ~")
    with pytest.raises(PrinterError, match="style"):
        system(style="rainbow")
    with pytest.raises(PrinterError, match="landscape"):
        system(orientation="landscape")  # a continuous roll prints along the roll
    with pytest.raises(PrinterError, match="network printers"):
        validate({"driver": "system", "name": "P", "queue": "Brother_QL_1110NWB"}, restricted=True, check_queue=True)
    with pytest.raises(PrinterError, match="black\\+red"):
        system(ink="black_red")


def test_adding_checks_the_queue_and_editing_keeps_it(ctx, cups):
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    cfg = reg.add({"driver": "system", "name": "Brother QL", "queue": "Brother_QL_1110NWB", "media": "oe_62x100mm"})
    assert reg.get(cfg.id).media_h_mm == 100
    lookups = sum(c[:2] == ["lpstat", "-e"] for c in cups.calls)
    assert reg.update(cfg.id, {"stock_color": "yellow"}).stock_color == "yellow"
    assert sum(c[:2] == ["lpstat", "-e"] for c in cups.calls) == lookups  # same queue and size: not asked again
    assert reg.update(cfg.id, {"media": "roll_max_62x1000mm"}).media_roll
    with pytest.raises(PrinterError, match="no printer named Gone"):
        reg.update(cfg.id, {"queue": "Gone"})
    # Rows saved before this version (no system fields at all) still load
    old = reg.add({"driver": "escpos", "name": "Kitchen", "address": "192.168.1.60:9100"})
    assert reg.get(old.id).queue == "" and reg.get(old.id).style == ""


# --- the exact-size PDF -------------------------------------------------------------------------
def ticket(width: int, height: int = 400) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, width - 1, 20), fill="black")
    for y in range(60, height - 40, 60):  # a line of words all the way down
        d.text((20, y), "Water the plants", fill="black")
    return img


def test_pdf_for_a_62mm_roll_is_62mm_by_the_tickets_length(cups):
    cfg = system()
    part = render.finalize(ticket(render.WIDTH, 500), cfg.width_px, style=printer.image_style(cfg))
    assert part.mode == "1" and part.width == 732
    pdf = printer.exact_pdf(part, cfg)
    ((w, h),) = media_box(pdf)
    assert w == pytest.approx(mm_pt(62), abs=0.01) and h == pytest.approx(part.height * 72 / 300, abs=0.01)
    assert placed(pdf) == [pytest.approx((part.width * 72 / 300, part.height * 72 / 300), abs=0.001)]  # not scaled
    assert b"/Width 732" in pdf and b"/BitsPerComponent 1" in pdf and b"/FlateDecode" in pdf


def test_pdf_for_62x100_die_cut_labels(cups):
    cfg = system("oe_62x100mm")
    long_one = render.finalize(ticket(render.WIDTH, 3000), cfg.width_px, style=printer.image_style(cfg))
    pages = printer.label_pages(long_one, cfg, code="AB12")
    assert len(pages) > 1 and all(p.size == (732, 1181) for p in pages)
    pdf = printer.exact_pdf(long_one, cfg)
    boxes = media_box(pdf)
    assert len(boxes) == len(pages)
    assert all(b == pytest.approx((mm_pt(62), mm_pt(100)), abs=0.01) for b in boxes)
    assert all(p == pytest.approx((732 * 72 / 300, 1181 * 72 / 300), abs=0.001) for p in placed(pdf))


@pytest.mark.parametrize("media, size_pt", [("Letter", (612, 792)), ("A4", (595.28, 841.89))])
def test_pdf_on_paper_is_print_on_papers_layout_at_the_sheets_size(cups, media, size_pt):
    cfg = validate({"driver": "system", "name": "Office", "queue": "HP_OfficeJet_Pro_9010", "media": media,
                    "style": "gray"}, check_queue=True)
    part = render.finalize(ticket(render.WIDTH), cfg.width_px, style="gray")
    pdf = printer.exact_pdf(part, cfg)
    ((w, h),) = media_box(pdf)
    assert (w, h) == pytest.approx(size_pt, abs=0.01)
    sheet = paper.single_pages(part, paper.sheet_size(cfg.media_w_mm, cfg.media_h_mm))[0]
    assert sheet.size == paper.PAGES[media.lower()]  # the same page Print on paper makes
    assert placed(pdf) == [pytest.approx((sheet.width * 72 / 300, sheet.height * 72 / 300), abs=0.001)]
    stickers = [render.finalize(ticket(render.WIDTH, 300), cfg.width_px, style="gray") for _ in range(3)]
    for s in stickers:
        s.info[printer.STICKER_INFO] = True
    assert len(media_box(printer.exact_pdf(stickers, cfg))) == 1  # stickers share one sheet, as on paper


def test_thermal_style_is_one_bit_with_crisp_text_and_dithered_pictures():
    img = Image.new("L", (400, 300), 255)
    d = ImageDraw.Draw(img)
    d.text((10, 10), "Call the dentist", fill=0)
    d.rectangle((10, 40, 390, 42), fill=0)
    for x in range(100, 300):  # a soft photo: a gray ramp
        for y in range(120, 280):
            img.putpixel((x, y), 60 + (x - 100) * 140 // 200)
    out = render.sharp_mono(img)
    hard = render.finalize(img, 400)
    assert out.mode == "1"
    text_box = (0, 0, 400, 60)
    assert out.crop(text_box).tobytes() == hard.crop(text_box).tobytes()  # text: the same crisp threshold
    photo = out.crop((140, 150, 260, 250)).convert("L")
    black = photo.tobytes().count(0) / (photo.width * photo.height)
    assert 0.2 < black < 0.8  # dots, where a plain threshold makes a hard edge
    plain = Image.new("L", (300, 100), 255)
    ImageDraw.Draw(plain).text((5, 5), "Only words here", fill=0)
    assert render.sharp_mono(plain).tobytes() == render.finalize(plain, 300).tobytes()
    assert render.finalize(img, 400, style="gray").mode == "L"
    assert render.finalize(img.convert("RGB"), 400, style="color").mode == "RGB"
    with pytest.raises(ValueError):
        render.finalize(img, 400, style="sepia")


# --- sending ------------------------------------------------------------------------------------
def test_print_pdf_builds_the_lp_command_and_sends_the_pdf(cups):
    pdf = printer.exact_pdf(render.finalize(ticket(render.WIDTH), 732, style="thermal"), system())
    job = sysprint.print_pdf("Brother_QL_1110NWB", pdf, "Custom.62x33.87mm")
    assert job == "Brother_QL_1110NWB-42"
    assert cups.calls[-1] == ["lp", "-d", "Brother_QL_1110NWB", "-n", "1", "-t", "Next Box",
                              "-o", "media=Custom.62x33.87mm", "-o", "print-scaling=none", "-o", "fit-to-page=false",
                              "-o", "job-cancel-after=600",
                              "-o", "print-color-mode=monochrome", "-o", "ColorModel=Gray", "--"]
    assert cups.sent == [pdf]
    sysprint.print_pdf("HP_OfficeJet_Pro_9010", pdf, "Letter", copies=2, color=True)
    assert cups.calls[-1][:5] == ["lp", "-d", "HP_OfficeJet_Pro_9010", "-n", "2"]
    assert "print-color-mode=monochrome" not in cups.calls[-1]
    for bad in (("-oops", "A4"), ("Brother_QL_1110NWB", "A4 -o x")):
        with pytest.raises(sysprint.SysPrintError):
            sysprint.print_pdf(*bad[:1], pdf, bad[1])
    with pytest.raises(sysprint.SysPrintError, match="only a PDF"):
        sysprint.print_pdf("Brother_QL_1110NWB", b"\x1b@raw", "A4")
    cups.lp_error = b"lp: Destination \"Brother_QL_1110NWB\" is not accepting jobs."
    with pytest.raises(sysprint.SysPrintError, match="cupsaccept Brother_QL_1110NWB"):
        sysprint.print_pdf("Brother_QL_1110NWB", pdf, "oe_62x100mm")


def test_the_real_runner_uses_an_argv_and_never_a_shell(monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen.update(argv=argv, **kw)
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(sysprint.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(sysprint.subprocess, "run", fake_run)
    REAL_RUN(["lp", "-d", "Q", "--"], 60, b"%PDF-")
    assert seen["argv"] == ["lp", "-d", "Q", "--"] and "shell" not in seen and seen["input"] == b"%PDF-"
    assert seen["timeout"] == 60 and seen["env"]["LC_ALL"] == "C"
    with pytest.raises(ValueError):
        REAL_RUN(["rm", "-rf", "/"], 5)
    monkeypatch.setattr(sysprint.shutil, "which", lambda name: None)
    with pytest.raises(sysprint.NoCups):
        REAL_RUN(["lpstat", "-e"], 5)


def test_a_real_send_goes_through_send_raster_only(cups):
    """print_pdf is called from one place, _send_system, which only _send_raster calls; and the send itself."""
    callers = {}
    for path in (ROOT / "nextbox").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for node in ast.walk(fn):
                    if isinstance(node, ast.Call):
                        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                        if name in ("print_pdf", "_send_system"):
                            callers.setdefault(name, set()).add(f"{path.name}:{fn.name}")
    assert callers == {"print_pdf": {"printer.py:_send_system"}, "_send_system": {"printer.py:_send_raster"}}
    cfg = system("oe_62x100mm")
    REAL_SEND(render.finalize(ticket(render.WIDTH), cfg.width_px, style="thermal"), cfg)
    assert cups.calls[-1][:2] == ["lp", "-d"] and "media=oe_62x100mm" in cups.calls[-1]
    assert cups.sent[-1].startswith(b"%PDF-") and media_box(cups.sent[-1]) == [pytest.approx((175.75, 283.46), abs=0.01)]
    roll = system()
    part = render.finalize(ticket(render.WIDTH, 400), roll.width_px, style="thermal")
    REAL_SEND(part, roll)
    length = part.height * 25.4 / 300  # off a roll: this label's own length
    assert cups.calls[-1][8] == f"media={sysprint.roll_media(62, length)}" and cups.calls[-1][8].startswith(
        "media=Custom.62x")


def test_a_ticket_on_a_system_printer_is_a_dry_run_and_never_runs_lp(ctx, cups):
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    reg.add({"driver": "system", "name": "Brother QL", "queue": "Brother_QL_1110NWB", "media": "oe_62x100mm"})
    c = dataclasses.replace(ctx, printers=reg)
    result = jobs.print_text(c, "Buy milk", "NOTE")  # ctx is NEXTBOX_DRY_RUN: a preview
    assert result["status"] == "dry_run" and result["printer"]["name"] == "Brother QL"
    assert not any(call[0] == "lp" for call in cups.calls)


def test_a_confirmed_print_reaches_the_choke_point(ctx, cups, monkeypatch):
    """With dry run off, the ticket goes to printer._send_raster (conftest's stand-in fails the test there: here
    a stand-in that records it). Paper gets every sticker in one job."""
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append((img, cfg)))
    ctx.settings.dry_run = False
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    office = reg.add({"driver": "system", "name": "Office", "queue": "HP_OfficeJet_Pro_9010", "media": "Letter"})
    c = dataclasses.replace(ctx, printers=reg, prefs={**ctx.prefs, "default_printer": office.id})
    result = jobs.print_stickers(c, query="today")
    assert result["status"] == "printed" and len(sent) == 1 and isinstance(sent[0][0], list)
    assert all(p.info.get(printer.STICKER_INFO) for p in sent[0][0]) and sent[0][1].driver == "system"
    assert all(p.mode == "RGB" for p in sent[0][0])  # a color printer keeps its colors


# --- the phone's own print dialog ---------------------------------------------------------------
def _app(ctx, hosted=False):
    ctx = dataclasses.replace(ctx, tasks_factory=None)
    ctx.settings.todoist_token = ""
    ctx.settings.hosted = hosted
    a = Accounts(ctx.settings.data_dir)
    a.set_password("sam", "sam password", create=True)
    c = TestClient(create_app(ctx), base_url="https://testserver")
    assert c.post("/auth/login", json={"username": "sam", "password": "sam password"}).status_code == 200
    return c


@pytest.mark.parametrize("hosted", [False, True])
def test_label_size_pdf_for_a_phone(ctx, hosted):
    sam = _app(ctx, hosted)
    sam.post("/list/dump", json={"text": "Pay bill today\nCall dentist today"})
    today = sam.post("/print/today", json={}).json()
    assert today["dry_run"]  # nothing printed, at home (dry run) or hosted
    r = sam.get(f"/printed/{today['id']}/pdf?fit=label")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-") and "label.pdf" in r.headers["content-disposition"]
    ((w, h),) = media_box(r.content)
    assert w == pytest.approx(mm_pt(62), abs=0.01) and h > 100  # 62 mm wide, as long as the ticket
    die = media_box(sam.get(f"/printed/{today['id']}/pdf?fit=label&width_mm=62&height_mm=100").content)
    assert die and all(b == pytest.approx((mm_pt(62), mm_pt(100)), abs=0.01) for b in die)
    assert sam.get(f"/printed/{today['id']}/pdf?fit=label&width_mm=5").status_code == 400
    assert sam.get(f"/printed/{today['id']}/pdf?fit=poster").status_code == 400
    assert sam.get(f"/printed/{today['id']}/pdf?paper=a4").status_code == 200  # paper unchanged


def test_hosted_has_no_system_printers(tmp_path, cups):
    settings = Settings(data_dir=tmp_path, hosted=True, dry_run=False)
    reg = Printers(tmp_path, settings)
    with pytest.raises(PrinterError, match="hosted"):
        reg.add({"driver": "system", "name": "Brother QL", "queue": "Brother_QL_1110NWB"})
    assert reg.all() == [] and not cups.calls


# --- doctor and the CLI -------------------------------------------------------------------------
def lines(printers_, run):
    out = []
    for kind, line, fix in sysprint.check(printers_, run):
        out.append((kind, line, fix))
    return out


def test_doctor_lines(cups):
    gone = dataclasses.replace(system(), name="Old label printer", queue="Gone_QL", address="Gone_QL")
    paused = dataclasses.replace(system(), name="Receipts", queue="Epson_TM_T20III", address="Epson_TM_T20III")
    out = lines([system(), gone, paused], cups)
    assert out[0] == ("ok", "the system print service (CUPS) is running, with 3 printer(s) on this computer", "")
    assert out[1][0] == "bad" and "Gone_QL, which this computer doesn't have" in out[1][1]
    assert "Settings → Printers" in out[1][2]
    assert out[2] == ("bad", "printer Receipts (Epson_TM_T20III) isn't taking jobs",
                      "sudo cupsenable Epson_TM_T20III && sudo cupsaccept Epson_TM_T20III")
    assert len(out) == 3  # the Brother is fine: no line of its own
    cups.running = False
    assert lines([system()], cups) == [("bad", "the system print service (CUPS) isn't running",
                                        "sudo systemctl start cups")]
    assert not any(c[0] in ("lp", "lpadmin", "cupsaccept", "cupsenable") for c in cups.calls)  # it only asks


def test_doctor_without_cups(ctx, capsys):
    say = []
    doctor.system_print_checks([], lambda *a: say.append(a))
    assert say == []  # no CUPS, and no printer that needs it: doctor's output stays as it was (test_tray's goldens)
    say.clear()
    doctor.system_print_checks([PrinterConfig("a", "Brother QL", "system", "Q", 732, queue="Q")],
                               lambda *a: say.append(a))
    assert say[0][0] == doctor.BAD and say[0][2] == "sudo apt install cups"


def test_doctor_on_a_hosted_next_box_skips_cups(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sysprint, "check", lambda *a, **k: pytest.fail("hosted never asks CUPS"))
    settings = Settings(data_dir=tmp_path, hosted=True)
    doctor.run_doctor(settings, None)
    assert "CUPS" not in capsys.readouterr().out


def test_cli_lists_queues_and_capabilities_read_only(cups, capsys):
    assert cli.main(["printers", "system"]) == 0
    out = capsys.readouterr().out
    assert "Brother_QL_1110NWB: dnssd, taking jobs" in out and "HP_OfficeJet_Pro_9010 (default): ipps" in out
    assert "Epson_TM_T20III: usb, NOT taking jobs" in out and "62 mm roll" in out
    assert "lpadmin -p Canon_TS6300_series -E -v" in out and "Nothing was printed or changed" in out
    assert "hunter2" not in out
    assert cli.main(["printers", "system", "--caps", "Brother_QL_1110NWB"]) == 0
    out = capsys.readouterr().out
    assert "* oe_62x100mm" in out and "color: no" in out and "300 dpi" in out
    assert cli.main(["--json", "printers", "system", "--caps", "HP_OfficeJet_Pro_9010"]) == 0
    assert '"color": true' in capsys.readouterr().out
    assert cli.main(["printers", "system", "--caps=-x"]) == 1
    assert not any(c[0] in ("lp", "lpadmin") for c in cups.calls)  # read only


def test_cli_without_cups(capsys):
    assert cli.main(["printers", "system"]) == 1
    assert "sudo apt install cups" in capsys.readouterr().err


def test_tests_cant_run_the_real_print_commands():
    for argv in (["lp", "-d", "Brother_QL_1110NWB", "-"], ["lpstat", "-e"], ["lpadmin", "-x", "Q"],
                 ["ipptool", "ipp://x/", "get.test"], ["driverless"], ["lpoptions", "-l"]):
        with pytest.raises(AssertionError, match="never run the real"):
            subprocess.run(argv, capture_output=True)
    with pytest.raises(AssertionError):
        subprocess.check_output("lpstat -p", shell=True)


def test_doctors_printer_checks_ask_cups_once_and_knock_on_nothing(ctx, cups, monkeypatch):
    monkeypatch.setattr(printer, "is_reachable", lambda *a, **k: pytest.fail("a system printer isn't knocked on"))
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    reg.add({"driver": "system", "name": "Receipts", "queue": "Epson_TM_T20III", "media": "80x200mm"})
    ctx.settings.printer_ip = ""
    say = []
    doctor._printer_checks(ctx.settings, lambda *a: say.append(a))
    texts = [s[1] for s in say]
    assert "the system print service (CUPS) is running, with 3 printer(s) on this computer" in texts
    assert ("printer Receipts (Epson_TM_T20III) isn't taking jobs" in texts
            and not any(c[0] == "lp" for c in cups.calls))


# --- review fixes -------------------------------------------------------------------------------
@pytest.mark.parametrize("uri, shown", [
    ("smb://WORKGROUP/user:pass@server/printer", "smb://server"),        # smbspool: before the LAST @ is secret
    ("beh:/1/3/5/socket://user:pw@host:9100", "beh://host:9100"),         # a wrapper backend's own address
    ("ipp://host/x%3Fpassword%3Dsecret", "ipp://host/x"),                 # an encoded ? is still a query
    ("ipp://u%3Ap%40host/x", "ipp://host"),                               # an encoded @ is still a password
    ("ipps://officeadmin:hunter2@192.168.1.40:631/ipp/print?token=abc", "ipps://192.168.1.40:631"),
    ("dnssd://Brother%20QL-1110NWB._ipp._tcp.local/?uuid=e3", "dnssd://Brother QL-1110NWB._ipp._tcp.local/"),
    ("usb://EPSON/TM-T20III?serial=X5PH001234", "usb://EPSON/TM-T20III"),
    ("socket://192.168.1.9:9100", "socket://192.168.1.9:9100"),
    ("", ""), ("no scheme", ""),
])
def test_safe_device_never_shows_a_password_or_query(uri, shown):
    out = sysprint.safe_device(uri)
    assert out == shown
    assert not any(secret in out for secret in ("pass", "pw", "secret", "hunter2", "token", "serial", "?", "@"))


def test_a_print_command_behind_a_wrapper_is_still_stopped(tmp_path):
    import os
    lpstat = ["lpstat", "-r"]
    starts = (
        lambda: subprocess.run(["env", *lpstat]), lambda: subprocess.run(["sh", "-c", "lpstat -r"]),
        lambda: subprocess.run(["nice", "-n", "5", *lpstat]), lambda: subprocess.run("env lpstat -r", shell=True),
        lambda: subprocess.run(["echo", "x"], executable="lpstat"), lambda: subprocess.run([b"lpstat", b"-r"]),
        lambda: subprocess.run(["bash", "-c", "true; lpoptions -l"]), lambda: os.system("lpstat -r"),
        lambda: os.posix_spawnp("lpstat", lpstat, os.environ), lambda: os.posix_spawn("/usr/bin/lp", ["lp"], {}),
    )
    for start in starts:
        with pytest.raises(AssertionError, match="never run the real"):
            start()
    assert subprocess.run(["env", "true"]).returncode == 0  # other programs behind env still run


def test_doctor_is_quiet_about_a_stopped_cups_nothing_needs(cups):
    cups.running = False
    assert lines([], cups) == []  # a household with only a Brother QL or ESC/POS printer: CUPS off is fine
    assert sysprint.check([], cups, needed=True)[0][0] == "bad"  # an older "cups" printer does need it

    def down(argv, timeout, data=None):
        return subprocess.CompletedProcess(argv, 1, b"", b"lpstat: Unable to connect to server")
    assert sysprint.check([], down) == []
    assert sysprint.check([system()], down)[0][0] == "bad"


def test_doctor_with_label_printers_only_and_cups_stopped_is_clean(ctx, cups):
    cups.running = False
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    reg.add({"driver": "escpos", "name": "Kitchen", "address": "192.168.1.60:9100"})
    ctx.settings.printer_ip = ""
    say = []
    import unittest.mock as mock
    with mock.patch.object(printer, "is_reachable", lambda *a, **k: True):
        doctor._printer_checks(ctx.settings, lambda *a: say.append(a))
    assert not any(level == doctor.BAD for level, *_ in say), say


ROLL_ONLY_CAPS = """\
PageSize/Media Size: *Custom.WIDTHxHEIGHT
ColorModel/Output Mode: *Gray
Resolution/Resolution: *300dpi
"""
FIXED_AND_CUSTOM_CAPS = """\
PageSize/Media Size: *62x100mm 29x90mm Custom.WIDTHxHEIGHT
ColorModel/Output Mode: *Gray
Resolution/Resolution: 203dpi *300dpi
"""
# What CUPS's ppdCreateFromIPP writes for a roll printer: the roll is only a custom size range, plus the margins
PPD = """\
*PPD-Adobe: "4.3"
*DefaultPageSize: 62x100mm
*PaperDimension 62x100mm/62 x 100mm: "175.75 283.46"
*ImageableArea 62x100mm/62 x 100mm: "4.25 4.25 171.5 279.21"
*PaperDimension DC03/DK-11202: "175.75 283.46"
*PaperDimension B5/JIS B5: "515.91 728.5"
*ParamCustomPageSize Width: 1 points 34.02 175.75
*ParamCustomPageSize Height: 2 points 36 2834.65
*HWMargins: 4.25 4.25 4.25 4.25
"""


def test_a_roll_cups_lists_only_as_a_custom_size_can_be_picked():
    roll_only = sysprint.parse_lpoptions("QL", ROLL_ONLY_CAPS, PPD)
    assert [(m.width_mm, m.roll) for m in roll_only.media] == [(62, True)]
    assert sysprint.suggest_media(roll_only) == roll_only.media[0].name
    assert roll_only.media[0].label == "62 mm roll (each label as long as it needs)"
    both = sysprint.parse_lpoptions("QL", FIXED_AND_CUSTOM_CAPS)  # no PPD: the label widths it takes
    assert {(m.width_mm, m.roll) for m in both.media} >= {(62, True), (29, True), (62, False)}
    assert both.default_media == "62x100mm"
    assert not any(m.roll for m in sysprint.parse_lpoptions("Q", "PageSize/Media Size: *Custom.WIDTHxHEIGHT").media)


def test_a_custom_range_roll_validates_and_sends_each_labels_length(monkeypatch):
    calls = []

    def fake(argv, timeout, data=None):
        calls.append(argv)
        if argv[:2] == ["lpstat", "-e"]:
            return subprocess.CompletedProcess(argv, 0, b"QL\n", b"")
        if argv[0] == "lpstat":
            return subprocess.CompletedProcess(argv, 0, b"printer QL is idle.  enabled since x\n"
                                               b"device for QL: dnssd://QL._ipp._tcp.local/\nQL accepting requests\n", b"")
        if argv[0] == "lpoptions":
            return subprocess.CompletedProcess(argv, 0, ROLL_ONLY_CAPS.encode(), b"")
        if argv[0] == "lp":
            return subprocess.CompletedProcess(argv, 0, b"request id is QL-7 (0 file(s))\n", b"")
        raise AssertionError(argv)
    monkeypatch.setattr(sysprint, "_run", fake)
    monkeypatch.setattr(sysprint, "read_ppd", lambda queue: PPD.replace("*HWMargins", "*NoMargins"))
    cfg = validate({"driver": "system", "name": "QL", "queue": "QL"}, check_queue=True)
    assert cfg.media_roll and cfg.media_w_mm == 62 and cfg.media.startswith("roll_custom_")
    part = render.finalize(ticket(render.WIDTH, 400), cfg.width_px, style="thermal")
    REAL_SEND(part, cfg)
    assert any(a.startswith("media=Custom.62x") for a in calls[-1])


def test_sizes_with_no_dimensions_in_their_names_come_from_the_ppd():
    caps = sysprint.parse_lpoptions("QL", "PageSize/Media Size: *DC03 62x100mm B5 RP80x297", PPD)
    assert caps.find("DC03") and (caps.find("DC03").width_mm, caps.find("DC03").height_mm) == (62, 100)
    assert caps.other_media == ["RP80x297"]  # not in the PPD: still can't be read
    assert sysprint.size_mm("B5")[:2] == (182, 257) and sysprint.size_mm("ISOB5")[:2] == (176, 250)  # JIS B5
    assert (caps.find("B5").width_mm, caps.find("B5").height_mm) == pytest.approx((182, 257), abs=0.1)


def test_the_printers_margins_are_kept_clear(monkeypatch, cups):
    monkeypatch.setitem(CAPS, "Brother_QL_1110NWB", "PageSize/Media Size: *62x100mm Custom.WIDTHxHEIGHT\n"
                        "Resolution/Resolution: *300dpi\n")
    monkeypatch.setattr(sysprint, "read_ppd", lambda queue: PPD)
    die = system("62x100mm")
    assert die.margins_mm == pytest.approx([1.5, 1.5, 1.5, 1.5], abs=0.01)
    assert die.width_px == round(59 * 300 / 25.4) == 697  # drawn inside the printable area, not the whole label
    roll = system(next(m.name for m in sysprint.capabilities("Brother_QL_1110NWB").media if m.roll))
    assert roll.width_px == 697
    part = render.finalize(ticket(render.WIDTH, 300), roll.width_px, style="thermal")
    pdf = printer.exact_pdf(part, roll)
    ((w, h),) = media_box(pdf)
    assert w == pytest.approx(mm_pt(62), abs=0.01)
    assert placed(pdf)[0][0] == pytest.approx(732 * 72 / 300, abs=0.01)  # the page's width, the ticket inset
    big = printer.exact_pdf(render.finalize(ticket(render.WIDTH, 3000), die.width_px, style="thermal"), die)
    assert all(b == pytest.approx((mm_pt(62), mm_pt(100)), abs=0.01) for b in media_box(big))


def test_moving_to_another_printer_takes_its_resolution(ctx, cups, monkeypatch):
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    cfg = reg.add({"driver": "system", "name": "Office", "queue": "HP_OfficeJet_Pro_9010", "media": "Letter"})
    assert cfg.dpi == 600
    moved = reg.update(cfg.id, {"queue": "Epson_TM_T20III", "media": "80x200mm"})
    assert moved.dpi == 203  # the receipt printer's own, not the office printer's 600
    kept = reg.update(cfg.id, {"queue": "HP_OfficeJet_Pro_9010", "media": "A4", "dpi": 300})
    assert kept.dpi == 300  # one the person picked stays
    pdf = printer.exact_pdf(render.finalize(ticket(render.WIDTH), kept.width_px, style="gray"), kept)
    sysprint.print_pdf("HP_OfficeJet_Pro_9010", pdf, "A4", dpi=300)
    assert "Resolution=300dpi" in cups.calls[-1]  # asked for, so CUPS doesn't resample the dots
    sysprint.print_pdf("HP_OfficeJet_Pro_9010", pdf, "A4", dpi=600)
    assert not any(a.startswith("Resolution=") for a in cups.calls[-1])  # its default: nothing to ask


def test_a_system_print_says_it_went_to_the_queue_and_a_timed_out_one_may_still_print(ctx, cups, monkeypatch):
    ctx.settings.dry_run = False
    reg = Printers(ctx.settings.data_dir, ctx.settings)
    reg.add({"driver": "system", "name": "Brother QL", "queue": "Brother_QL_1110NWB", "media": "oe_62x100mm"})
    c = dataclasses.replace(ctx, printers=reg)
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: None)
    result = jobs.print_text(c, "Buy milk", "NOTE")
    assert result["status"] == "printed" and "print queue for Brother QL" in result["note"]
    assert "10 minutes" in result["note"]

    def times_out(img, cfg):
        raise sysprint.MaybeSent("lp ran out of time")
    monkeypatch.setattr(printer, "_send_raster", times_out)
    result = jobs.print_text(c, "Buy milk", "NOTE")
    assert result["status"] == "failed" and "may still come out" in result["note"]

    def slow(argv, timeout, **kw):
        raise subprocess.TimeoutExpired(argv, timeout)
    monkeypatch.setattr(sysprint.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(sysprint.subprocess, "run", slow)
    with pytest.raises(sysprint.MaybeSent, match="before printing again"):
        REAL_RUN(["lp", "-d", "Q", "--"], 60, b"%PDF-")
    with pytest.raises(sysprint.SysPrintError) as exc:
        REAL_RUN(["lpstat", "-e"], 10)
    assert not isinstance(exc.value, sysprint.MaybeSent)


def test_thermal_style_dots_a_photos_light_and_dark_tones():
    ramp = Image.new("L", (512, 100))
    ramp.putdata([x // 2 for y in range(100) for x in range(512)])
    out = render.sharp_mono(ramp)

    def black_at(level):
        part = out.crop((level * 2 - 10, 20, level * 2 + 10, 80)).convert("L")
        return part.tobytes().count(0) / (part.width * part.height)
    assert black_at(230) == pytest.approx(0.10, abs=0.03)  # 10% gray: dotted, not pure white
    assert black_at(204) == pytest.approx(0.20, abs=0.03)
    assert black_at(26) == pytest.approx(0.90, abs=0.03)   # and the shadows: dotted, not solid black
    ticket_ = render.render_label("Tuesday", "December 29", [render.Row(1, "Water the plants"),
                                                             render.Row(2, "Pay the electric bill", "p1")], code="AB12")
    for width in (732, 576, 343):
        text = ticket_.resize((width, round(ticket_.height * width / ticket_.width)), Image.LANCZOS)
        assert render.sharp_mono(text).tobytes() == render.finalize(text, width).tobytes()  # text: unchanged
