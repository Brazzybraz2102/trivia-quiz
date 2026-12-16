"""Print Helper v1: `nextbox helper find` and `nextbox helper test` (run on the computer next to the label printer).

For a person, two steps:
- find: list the label printers found on this home network, one line each: model, address. It reuses the search
  Set up a printer uses (discover.find). It only listens.
- test: print ONE test label to an address, after the person types "print it" (or passes --yes-print-it). The label
  is drawn with render.render_label and sent by printer.print_image, which goes through printer._send_raster.

Nothing is printed without the phrase, nothing is printed in a dry run, and a hosted Next Box refuses both steps
(it has no printer and no home network). Every message is one short plain sentence; an expected problem gives one
sentence and exit code 1, never a traceback.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

from . import discover, printer, printers, render
from .config import Settings

PHRASE = "print it"
HOSTED = ("Print Helper runs on the computer next to the label printer. This Next Box is hosted, which has no "
          "printer and no home network, so there is nothing to find or print here.")
NONE_FOUND = ("No label printer was found on this network. Check that the printer is switched on and on the same "
              "Wi-Fi or network as this computer, then run this again.")
NOT_TYPED = ("Nothing was printed. To print the test label, run this again and type print it when asked, "
             "or add --yes-print-it.")
PREVIEW = "Preview only (a dry run): nothing was sent to the printer."


def _say(message: str, ok: bool = True) -> int:
    """One plain sentence. Failures go to stderr and exit with 1."""
    print(message, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def find(settings: Settings) -> int:
    """List the label printers found on this network: one line each, model then address."""
    if settings.hosted:
        return _say(HOSTED, ok=False)
    try:
        found, _how = discover.find()
    except discover.FindError as exc:  # already one plain sentence
        return _say(str(exc), ok=False)
    except Exception:  # a zeroconf or avahi error that wasn't wrapped as FindError: still no traceback
        return _say(discover.COULDNT, ok=False)
    labels = [f for f in found if f.driver]  # a regular printer (no label driver) isn't a label printer
    if not labels:
        return _say(NONE_FOUND, ok=False)
    for f in labels:
        print(f"{f.model or f.name or 'Label printer'}, address {f.address}")
    return 0


def _printer(model: str, address: str) -> printer.PrinterConfig:
    """The printer config for a model (a Brother model such as QL-1110NWB, or a driver such as brother_ql)."""
    word = model.strip()
    if word.upper() in printer.BROTHER_MODELS:
        data = {"driver": "brother_ql", "model": word.upper()}
    elif word.lower() in printer.DRIVERS:
        data = {"driver": word.lower()}
    else:
        raise printers.PrinterError(f"Next Box doesn't know the model '{word}'. Use a Brother model such as "
                                    "QL-1110NWB, or a driver such as brother_ql.")
    return printers.validate({**data, "name": "Test label printer", "address": address.strip()})


def _label(width: int) -> object:
    """One test label: its title, the date and time, and what it's for."""
    stamp = datetime.now().strftime("%a %b %-d %Y, %H:%M")
    img = render.render_label("Next Box test label", stamp, body="If you can read this, the printer works.")
    return render.finalize(img, width)


def _typed_phrase(address: str, ask=None) -> bool:
    """True only when the person types exactly the phrase at the prompt (no prompt at all: False)."""
    try:
        answer = (ask or input)(f"Type {PHRASE} to print one test label to {address} (anything else prints nothing): ")
    except EOFError:
        return False
    return answer.strip() == PHRASE


def test_label(settings: Settings, address: str, model: str, yes_print_it: bool = False,
               dry_run: bool = False, ask=None) -> int:
    """Print ONE test label to `address`, only after "print it" is typed (or --yes-print-it is given)."""
    if settings.hosted:
        return _say(HOSTED, ok=False)
    try:
        cfg = _printer(model, address)
    except printers.PrinterError as exc:
        return _say(str(exc), ok=False)
    if not (yes_print_it or _typed_phrase(cfg.address, ask)):
        return _say(NOT_TYPED, ok=False)
    will_print = not (dry_run or settings.dry_run)
    if will_print and not printer.is_reachable(cfg):
        return _say(f"Couldn't reach a printer at {cfg.address}. Check the address on the printer's settings page "
                    "and that it's switched on, then run this again.", ok=False)
    try:
        sent = printer.print_image(_label(cfg.width_px), settings, dry_run=dry_run, cfg=cfg)
    except Exception:  # any send or render failure (e.g. ImportError from brother_ql, a Pillow error): no traceback
        return _say(f"The printer at {cfg.address} didn't take the label. Check it's switched on and has a roll "
                    "loaded, then run this again.", ok=False)
    if not sent:
        return _say(PREVIEW)
    return _say(f"Sent one test label to {cfg.address}. If no label came out, check the roll and the printer's lights.")


# --- Print Helper v2: `nextbox helper run` (the home PC asks the hosted Next Box for confirmed labels) ---------
RUN_HOSTED = ("Print Helper runs on the home computer. This Next Box is hosted, so it has no printer to run it "
              "for; run the helper on the computer next to the label printer.")
BAD_SERVER = ("The Next Box address must start with https:// (or http://127.0.0.1 for a Next Box on this computer). "
              "Check the address and run this again.")
NO_TOKEN = ("Print Helper needs its token. Put it in the NEXTBOX_HELPER_TOKEN environment variable, or in a file "
            "given with --token-file. Get a token from Settings, Pair a home printer helper.")
TOKEN_OPEN = ("The token file can be read by other people on this computer. Make it private (chmod 600 on Linux), "
              "then run this again.")
TOKEN_MISSING = "The token file couldn't be read. Check the path given with --token-file and run this again."
REFUSED = ("The Next Box server didn't accept this helper's token. It may have been revoked: pair a new one in "
           "Settings, then run this again.")
UNREACHABLE = ("Couldn't reach the Next Box server just now. Check your internet connection. The helper keeps trying, "
               "more slowly each time, until you stop it with Ctrl-C (or run it with --once to try one time).")
DONE_LATER = ("Couldn't tell the Next Box server a label printed just now. The helper will tell it again, and won't "
              "print that label twice.")
TOKEN_FILE_WINDOWS = ("On Windows, --token-file can't be checked for who else can read it, so it's refused here. Put the "
                      "token in the NEXTBOX_HELPER_TOKEN environment variable instead, then run this again.")
PREVIEW_HELPER = ("Print Helper is set to preview only (NEXTBOX_DRY_RUN), so nothing would print. Turn that off and run "
                  "this again.")
POLL_SECONDS = 5.0
OFFLINE_MAX_SECONDS = 60.0  # while the server is unreachable the wait doubles from POLL_SECONDS up to this
SIZE_NOTE = "This label is a different width from the printer set here. Check --model matches the label printer."
FAIL_TEXT = {
    "no_printer": "The printer didn't answer. Check it's switched on and on this network.",
    "label_size": SIZE_NOTE,
    "print_error": "The printer didn't take the label. Check it's switched on and has a roll loaded.",
}


def _server_url(url: str) -> str | None:
    """https anywhere, or plain http only to this computer (127.0.0.1). Anything else is refused."""
    from urllib.parse import urlparse
    parts = urlparse(url.strip())
    if parts.scheme == "https" and parts.hostname:
        return url.strip().rstrip("/")
    if parts.scheme == "http" and parts.hostname == "127.0.0.1":
        return url.strip().rstrip("/")
    return None


def _token(token_file: str | None, environ) -> str | None:
    """The token from NEXTBOX_HELPER_TOKEN, or from a file that only its owner can read. Never printed.
    On Windows a file has no owner-only mode bits to check, so --token-file is refused and the variable is used."""
    if token_file:
        if os.name == "nt":
            raise PermissionError(TOKEN_FILE_WINDOWS)
        try:
            mode = os.stat(token_file).st_mode
            if mode & 0o077:
                raise PermissionError
            with open(token_file, encoding="utf-8") as fh:
                value = fh.read().strip()
        except PermissionError:
            raise PermissionError(TOKEN_OPEN) from None
        except OSError:
            raise OSError(TOKEN_MISSING) from None
        return value or None
    return (environ.get("NEXTBOX_HELPER_TOKEN") or "").strip() or None


def run(settings: Settings, server: str, address: str, model: str, token_file: str | None = None,
        once: bool = False, environ=None, client=None, sleep=None, log=print) -> int:
    """Claim, print, report, wait POLL_SECONDS, repeat. Stops on Ctrl-C, or after one pass with once.
    No timer, no service, no retry storm: a label that doesn't print is reported failed once and the loop moves on."""
    import base64
    import io
    import time

    import httpx
    from PIL import Image

    if settings.hosted:
        return _say(RUN_HOSTED, ok=False)
    base = _server_url(server or "")
    if base is None:
        return _say(BAD_SERVER, ok=False)
    try:
        token = _token(token_file, os.environ if environ is None else environ)
    except PermissionError as exc:
        return _say(str(exc), ok=False)
    except OSError as exc:
        return _say(str(exc), ok=False)
    if not token:
        return _say(NO_TOKEN, ok=False)
    if settings.dry_run:
        return _say(PREVIEW_HELPER, ok=False)
    try:
        cfg = _printer(model, address)
    except printers.PrinterError as exc:
        return _say(str(exc), ok=False)
    sleep = sleep or time.sleep
    headers = {"Authorization": f"Bearer {token}"}  # the token is only ever sent in this header, never printed
    http = client or httpx.Client(timeout=20)
    offline = False
    wait = POLL_SECONDS
    printed: set[str] = set()  # labels this run printed: never printed twice, even when the done report was late
    owed: list[str] = []       # printed, but the server hasn't heard "done" yet (it still shows them as printing)

    def report(job_id: str, ok: bool, reason: str = "") -> None:
        if ok:
            http.post(f"{base}/helper/jobs/{job_id}/done", headers=headers)
        else:
            http.post(f"{base}/helper/jobs/{job_id}/failed", headers=headers, json={"reason": reason})

    def tell_done(job_id: str) -> None:
        """Report done. If the server can't be reached, the job stays owed and the next pass tells it again."""
        try:
            report(job_id, True)
        except httpx.HTTPError:
            owed.append(job_id)
            log(DONE_LATER)

    def retry_owed() -> None:
        while owed:
            try:
                report(owed[0], True)
            except httpx.HTTPError:
                return
            owed.pop(0)

    def handle(job: dict) -> None:
        job_id = job["id"]
        if job_id in printed:  # a job this run already printed, reclaimed by the server: tell it, don't print again
            return tell_done(job_id)
        if not printer.is_reachable(cfg):
            return report(job_id, False, "no_printer")
        try:
            images = [Image.open(io.BytesIO(base64.b64decode(p))).convert("L") for p in job["parts"]]
        except Exception:  # a label the helper can't read: reported once, no traceback
            return report(job_id, False, "print_error")
        if any(img.width != cfg.width_px for img in images):
            log(SIZE_NOTE)
            return report(job_id, False, "label_size")
        try:
            for img in images:
                printer.print_image(img, settings, dry_run=False, cfg=cfg)
        except Exception:  # off, unplugged, out of reach: reported failed once; the loop moves on
            log(FAIL_TEXT["print_error"])
            return report(job_id, False, "print_error")
        printed.add(job_id)  # recorded before the report, so a late report can never lead to a second print
        log(f"Printed one label ({job.get('label_kind', 'label')}) at {cfg.address}.")
        tell_done(job_id)  # only after the printer took every part, so a report error never reads as a failure

    try:
        while True:
            retry_owed()
            try:
                r = http.get(f"{base}/helper/jobs", params={"limit": 1}, headers=headers)
            except httpx.HTTPError:
                if not offline:
                    log(UNREACHABLE)
                offline = True
                if once:
                    return 1
                sleep(wait)
                wait = min(wait * 2, OFFLINE_MAX_SECONDS)
                continue
            offline = False
            wait = POLL_SECONDS
            if r.status_code in (401, 403):
                return _say(REFUSED, ok=False)
            if r.status_code != 200:
                return _say("The Next Box server didn't answer the helper as expected. Try again in a minute.", ok=False)
            jobs_now = r.json().get("jobs", [])
            for job in jobs_now:
                try:
                    handle(job)
                except httpx.HTTPError:  # the answer didn't reach the server: say so, plainly, and carry on
                    log("Couldn't tell the Next Box server about a label just now. It may show as stuck for a while.")
            if once:
                retry_owed()
                if not jobs_now:
                    log("No labels are waiting.")
                return 1 if owed else 0
            sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        log("Print Helper stopped.")
        return 0
