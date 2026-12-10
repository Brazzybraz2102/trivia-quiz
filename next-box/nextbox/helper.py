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
