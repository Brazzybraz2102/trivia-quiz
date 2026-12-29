"""A throwaway Next Box for the browser tests (tests/browser/*.spec.js).

Playwright starts this (playwright.config.js, `webServer`) and stops it when the tests end. It makes a fresh data
folder with the accounts in accounts.json, then serves the web app on 127.0.0.1 only. Nothing it does can leave this
computer or touch anything real:
- previews only (NEXTBOX_DRY_RUN=1), no printer address, no AI key, no to-do app token, no sign-in apps;
- Snap's read-back is a stand-in (`fake_vision` below, the same idea as the Python tests' `create_app(vision=...)`):
  it never calls Anthropic, it just says "row 1 is done" about any photo;
- its own SQLite file in a temporary folder (DATABASE_URL is ignored), deleted when it stops;
- the real .env is never read (NEXTBOX_ENV_FILE points at a file that doesn't exist);
- the superadmin's update check is pointed at a closed port on this computer, so it fails at once instead of
  asking GitHub;
- this computer's printers (CUPS) are stand-ins too (`FakeCups` below): Set up a printer lists a pretend Brother
  QL-1110NWB over AirPrint and an office printer, plus a Canon that can be added. Nothing asks the real CUPS: no
  lpstat, lpoptions, driverless, and never lp or lpadmin. printer._send_raster refuses as well, in case a print
  ever got past the dry run.
Two ways to run it (the suite runs both, see playwright.config.js):
  serve.py            a Next Box at home (the usual words: "Add a printer" for admins, previews until a printer is added)
  serve.py --hosted   a Next Box at a hosting company (NEXTBOX_HOSTED=1, SPEC §35: no printer anywhere, the hosted
                      words, /about names the test's pretend host, HOSTING)
Run by hand to click around: .venv/bin/python tests/browser/serve.py [--hosted] (then open the address it prints).
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))  # this checkout's nextbox, not another one installed in the venv

PORT = int(os.environ.get("NEXTBOX_BROWSER_PORT") or 8790)
# Only this process and the tests know it; it isn't a real key and never leaves this computer.
TEST_KEY = "browser-tests-only"
# The pretend hosting company of the hosted run: a test word (it shows on /about and the Privacy page).
HOSTING = "Testhost Hosting"
# What the stand-in read-back says about every photo: the first row is ticked done, and it's sure.
FAKE_ROWS = [{"row": 1, "mark": "done", "confidence": 0.97}]

# What the stand-in CUPS says (the same shapes as tests/test_sysprint.py's, from Ubuntu with a Brother QL-1110NWB
# over AirPrint): two printers this computer can print to, and one on the network it can't yet.
CUPS_QUEUES = "Brother_QL_1110NWB\nHP_OfficeJet_Pro_9010\n"
CUPS_STATUS = """\
printer Brother_QL_1110NWB is idle.  enabled since Tue 29 Dec 2026 08:01:12 PM UTC
printer HP_OfficeJet_Pro_9010 is idle.  enabled since Tue 29 Dec 2026 07:55:40 PM UTC
device for Brother_QL_1110NWB: dnssd://Brother%20QL-1110NWB._ipp._tcp.local/
device for HP_OfficeJet_Pro_9010: ipps://192.168.1.40:631/ipp/print
Brother_QL_1110NWB accepting requests since Tue 29 Dec 2026 08:01:12 PM UTC
HP_OfficeJet_Pro_9010 accepting requests since Tue 29 Dec 2026 07:55:40 PM UTC
"""
CUPS_CAPS = {
    "Brother_QL_1110NWB": ("PageSize/Media Size: *roll_max_62x1000mm oe_62x100mm oe_29x90mm roll_min_12x25.4mm "
                           "Custom.WIDTHxHEIGHT\nColorModel/Output Mode: *Gray\nResolution/Resolution: *300dpi\n"),
    "HP_OfficeJet_Pro_9010": ("PageSize/Media Size: *Letter Legal A4 A5 Custom.WIDTHxHEIGHT\n"
                              "ColorModel/Color Mode: *RGB Gray\nResolution/Resolution: 300dpi *600dpi\n"),
}
CUPS_FOUND = "ipps://Canon%20TS6300%20series._ipps._tcp.local/\n"
NEVER_RUN = ("lp", "lpr", "lpadmin", "cupsaccept", "cupsenable")  # sending, adding or changing a printer


def fake_cups(argv: list[str], timeout: float, data: bytes | None = None):
    """Stands in for sysprint._run: what lpstat, lpoptions and driverless would say. Anything that would print,
    add a printer or change one is refused (Set up a printer only ever asks)."""
    import subprocess
    from nextbox import sysprint
    if argv[0] in NEVER_RUN:
        raise sysprint.SysPrintError("the browser tests never print, add or change a printer")

    def say(out: str = "", code: int = 0, err: str = "") -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(argv, code, out.encode(), err.encode())
    flags = argv[1:]
    if argv[0] == "lpstat":
        return say({"-e": CUPS_QUEUES, "-p -v -a": CUPS_STATUS, "-d": "system default destination: Brother_QL_1110NWB\n",
                    "-r": "scheduler is running\n"}.get(" ".join(flags), ""))
    if argv[0] == "lpoptions" and flags[:1] == ["-p"] and flags[1:2] and flags[1] in CUPS_CAPS:
        return say(CUPS_CAPS[flags[1]])
    if argv[0] == "lpoptions":
        return say(code=1, err="lpoptions: Unknown printer or class.")
    if argv[0] == "driverless":
        return say(CUPS_FOUND)
    raise sysprint.NoCups(f"`{argv[0]}` isn't installed")


def refuse_to_print(img, target) -> None:
    raise RuntimeError("the browser tests never print")


def hosted_asked(argv: list[str] | None = None) -> bool:
    """`--hosted` on the command line, or NEXTBOX_BROWSER_HOSTED=1 (how playwright.config.js asks)."""
    argv = sys.argv[1:] if argv is None else argv
    return "--hosted" in argv or os.environ.get("NEXTBOX_BROWSER_HOSTED", "").strip() in ("1", "true", "yes")


def fake_vision(image: bytes, media_type: str, manifest: list[dict]):
    """Stands in for scan.claude_vision: no key, no network, the same answer every time. The ticket is the one
    typed on the Snap screen (the manifest is its rows), so the mark lands on that ticket's first task."""
    from nextbox.scan import ReadBack, RowMark
    return ReadBack(label_code=None, rows=[RowMark(**r) for r in FAKE_ROWS])


def prepare(data_dir: Path, hosted: bool = False) -> None:
    """The environment the server reads, then the accounts. Called before nextbox.server is imported."""
    # Nothing from the developer's or Mike's own setup gets in.
    for name in ("DATABASE_URL", "NEXTBOX_PUBLIC_URL", "NEXTBOX_HOSTED", "NEXTBOX_HOSTING", "NEXTBOX_ALLOW_PRIVATE_URLS",
                 "NEXTBOX_FORWARDED_ALLOW_IPS", "NEXTBOX_FIRST_ADMIN", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
                 "MICROSOFT_CLIENT_ID", "MICROSOFT_CLIENT_SECRET", "TICKTICK_CLIENT_ID", "TICKTICK_CLIENT_SECRET"):
        os.environ.pop(name, None)
    os.environ.update({
        "NEXTBOX_ENV_FILE": str(data_dir / "no-such.env"),  # the real .env is never read
        "NEXTBOX_DATA_DIR": str(data_dir),
        "NEXTBOX_DRY_RUN": "1",          # every print is a preview
        "PRINTER_IP": "",                # and there's no printer to find anyway
        "ANTHROPIC_API_KEY": "",         # the AI helpers say they're off; Snap uses fake_vision
        "TODOIST_TOKEN": "",
        "NEXTBOX_KEY": TEST_KEY,
        "NEXTBOX_HOST": "127.0.0.1",
        "NEXTBOX_PORT": str(PORT),
    })
    if hosted:  # SPEC §35: at a hosting company. The shared key works nowhere there (the server refuses it).
        os.environ["NEXTBOX_HOSTED"] = "1"
        os.environ["NEXTBOX_HOSTING"] = HOSTING
    # The server's clock keeps the browser's day (playwright.config.js timezoneId): "today" in Quick add and on
    # the daily label are the same day, whatever the computer's own clock says (late evening in New York is
    # already tomorrow in UTC).
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    from nextbox import printer, server, sysprint
    from nextbox.auth import Accounts
    server.UPDATE_URL = "http://127.0.0.1:9/never-asked"  # a closed port here, not GitHub
    sysprint._run = fake_cups               # this computer's printers are stand-ins (hosted never asks anyway)
    sysprint.read_ppd = lambda queue: ""    # and so are their PPDs: never this computer's own
    printer._send_raster = refuse_to_print  # and nothing reaches a printer, even past the dry run
    accounts = Accounts(data_dir)
    people = {k: v for k, v in json.loads((HERE / "accounts.json").read_text()).items() if not k.startswith("_")}
    for name, who in people.items():
        if who["role"] == "superadmin":  # the first account made is the superadmin
            accounts.set_password(name, who["password"], create=True)
        else:
            accounts.create(name, who["password"])
        if not who["fresh"]:  # has used Next Box before: no data notice, no setup questions
            accounts.record_consent(name, server.DATA_NOTICE_VERSION, server.TERMS_VERSION)
            accounts.set_prefs(name, {"setup_quiz_done": True})


def make_app():
    """What `nextbox serve` builds (server.build_default_app), with the stand-in read-back wired in."""
    from nextbox.config import load_settings
    from nextbox.printers import Printers
    from nextbox.server import Context, create_app
    from nextbox.store import Store
    os.umask(0o077)
    settings = load_settings()
    store = Store(settings.data_dir)
    return create_app(Context(settings=settings, store=store, printers=Printers(settings.data_dir, settings)),
                      vision=fake_vision)


def main() -> int:
    hosted = hosted_asked()
    data_dir = Path(tempfile.mkdtemp(prefix="nextbox-browser-hosted-" if hosted else "nextbox-browser-"))
    atexit.register(shutil.rmtree, data_dir, True)
    prepare(data_dir, hosted)
    import uvicorn

    app = make_app()
    where = f"hosted at {HOSTING} (pretend)" if hosted else "at home"
    print(f"Next Box for the browser tests, {where}: http://127.0.0.1:{PORT}/app  (previews only; data in "
          f"{data_dir}, deleted on exit)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
