"""A throwaway Next Box for the browser tests (tests/browser/*.spec.js).

Playwright starts this (playwright.config.js, `webServer`) and stops it when the tests end. It makes a fresh data
folder with the accounts in accounts.json, then serves the web app on 127.0.0.1 only. Nothing it does can leave this
computer or touch anything real:
- previews only (NEXTBOX_DRY_RUN=1), no printer address, no AI key, no to-do app token, no sign-in apps;
- its own SQLite file in a temporary folder (DATABASE_URL is ignored), deleted when it stops;
- the real .env is never read (NEXTBOX_ENV_FILE points at a file that doesn't exist);
- the superadmin's update check is pointed at a closed port on this computer, so it fails at once instead of
  asking GitHub.
Run by hand to click around: .venv/bin/python tests/browser/serve.py (then open the address it prints).
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))  # this checkout's nextbox, not another one installed in the venv

PORT = int(os.environ.get("NEXTBOX_BROWSER_PORT") or 8790)
# Only this process and the tests know it; it isn't a real key and never leaves this computer.
TEST_KEY = "browser-tests-only"


def prepare(data_dir: Path) -> None:
    """The environment the server reads, then the accounts. Called before nextbox.server is imported."""
    # Nothing from the developer's or Mike's own setup gets in.
    for name in ("DATABASE_URL", "NEXTBOX_PUBLIC_URL", "NEXTBOX_HOSTED", "NEXTBOX_HOSTING", "NEXTBOX_ALLOW_PRIVATE_URLS",
                 "NEXTBOX_FORWARDED_ALLOW_IPS", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "MICROSOFT_CLIENT_ID",
                 "MICROSOFT_CLIENT_SECRET", "TICKTICK_CLIENT_ID", "TICKTICK_CLIENT_SECRET"):
        os.environ.pop(name, None)
    os.environ.update({
        "NEXTBOX_ENV_FILE": str(data_dir / "no-such.env"),  # the real .env is never read
        "NEXTBOX_DATA_DIR": str(data_dir),
        "NEXTBOX_DRY_RUN": "1",          # every print is a preview
        "PRINTER_IP": "",                # and there's no printer to find anyway
        "ANTHROPIC_API_KEY": "",         # Snap and the AI helpers say they're off
        "TODOIST_TOKEN": "",
        "NEXTBOX_KEY": TEST_KEY,
        "NEXTBOX_HOST": "127.0.0.1",
        "NEXTBOX_PORT": str(PORT),
    })
    from nextbox import server
    from nextbox.auth import Accounts
    server.UPDATE_URL = "http://127.0.0.1:9/never-asked"  # a closed port here, not GitHub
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


def main() -> int:
    data_dir = Path(tempfile.mkdtemp(prefix="nextbox-browser-"))
    atexit.register(shutil.rmtree, data_dir, True)
    prepare(data_dir)
    import uvicorn

    from nextbox.server import build_default_app
    app = build_default_app()
    print(f"Next Box for the browser tests: http://127.0.0.1:{PORT}/app  (previews only; data in {data_dir}, "
          "deleted on exit)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
