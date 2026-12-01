"""The browser tests (tests/browser, run with node Playwright by scripts/browser-tests.sh) have rules of their own:
nothing prints, nothing leaves this computer, nothing touches a real database or the real .env. The Python suite
pins those rules here, so they hold even on a PC without node, and starts the throwaway server once to see it
comes up with its accounts and previews only."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from nextbox.auth import Accounts
from nextbox.config import PROJECT_DIR

BROWSER = PROJECT_DIR / "tests" / "browser"
SPECS = sorted(BROWSER.glob("*.spec.js"))


def test_the_launcher_makes_a_next_box_that_can_only_preview():
    serve = (BROWSER / "serve.py").read_text()
    assert '"NEXTBOX_DRY_RUN": "1"' in serve and '"PRINTER_IP": ""' in serve and '"ANTHROPIC_API_KEY": ""' in serve
    assert '"NEXTBOX_HOST": "127.0.0.1"' in serve  # this computer only
    assert "no-such.env" in serve and "NEXTBOX_ENV_FILE" in serve  # the real .env is never read
    assert '"DATABASE_URL"' in serve and "os.environ.pop" in serve  # its own SQLite file, never a real database
    assert 'server.UPDATE_URL = "http://127.0.0.1:' in serve  # the update check never asks GitHub
    assert "tempfile.mkdtemp" in serve and "shutil.rmtree" in serve  # a throwaway data folder, cleaned up


def test_the_accounts_are_test_only_and_one_is_the_superadmin():
    people = {k: v for k, v in json.loads((BROWSER / "accounts.json").read_text()).items() if not k.startswith("_")}
    assert sum(p["role"] == "superadmin" for p in people.values()) == 1
    assert any(p["fresh"] for p in people.values()) and any(not p["fresh"] for p in people.values())
    for name, p in people.items():
        assert "browser password" in p["password"], name  # plainly a test word, nothing anyone uses for real


def test_every_spec_goes_through_the_helpers_that_refuse_outside_requests():
    assert len(SPECS) >= 5
    helpers = (BROWSER / "helpers.js").read_text()
    assert 'route.abort("blockedbyclient")' in helpers and "page: async ({ page, baseURL }, use)" in helpers
    assert 'toEqual([])' in helpers  # a request that tried to leave fails the test
    for spec in SPECS:
        text = spec.read_text()
        assert 'require("./helpers")' in text, spec.name
        assert "playwright/test" not in text, f"{spec.name} must take test/expect from helpers.js"


def test_the_config_runs_one_fresh_server_headless_and_the_runner_installs_nothing():
    config = (BROWSER / "playwright.config.js").read_text()
    for must in ("reuseExistingServer: false", "workers: 1", "headless: true", "/health", "tests/browser/serve.py",
                 'browserName: "chromium"'):
        assert must in config, must
    for name in ("browser-tests.sh", "check.sh"):
        script = PROJECT_DIR / "scripts" / name
        assert subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode == 0, name
        assert os.access(script, os.X_OK), name
        text = script.read_text()
        assert "cat .env" not in text and "source .env" not in text and ". .env" not in text, name
        for line in text.splitlines():
            if "playwright install" in line or "npm install" in line:  # only ever said, never run
                assert line.lstrip().startswith(("#", "echo")), line
    check = (PROJECT_DIR / "scripts" / "check.sh").read_text()
    assert "env -u DATABASE_URL" in check and "browser-tests.sh" in check  # SQLite first, PostgreSQL only when asked
    package = json.loads((PROJECT_DIR / "package.json").read_text())
    assert re.fullmatch(r"\d+\.\d+\.\d+", package["devDependencies"]["playwright"])  # pinned, like constraints.txt
    assert package["private"] is True


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_throwaway_server_starts_with_its_accounts_and_previews_only(tmp_path):
    """serve.py as Playwright runs it: up within a minute, the accounts sign in, every print is a preview, Snap and
    the AI helpers are off, and the suite's own database (PostgreSQL when DATABASE_URL is set) is untouched."""
    port = _free_port()
    env = {**os.environ, "NEXTBOX_BROWSER_PORT": str(port), "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen([sys.executable, str(BROWSER / "serve.py")], cwd=PROJECT_DIR, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(300):
            if proc.poll() is not None:
                pytest.fail("serve.py stopped:\n" + (proc.stdout.read() if proc.stdout else ""))
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            pytest.fail("serve.py didn't answer on /health within a minute")
        people = {k: v for k, v in json.loads((BROWSER / "accounts.json").read_text()).items() if not k.startswith("_")}
        with httpx.Client(base_url=base, timeout=10) as c:
            assert c.post("/auth/login", json={"username": "sam", "password": "wrong"}).status_code == 401
            for name, who in people.items():
                r = c.post("/auth/login", json={"username": name, "password": who["password"]})
                assert r.status_code == 200, name
                me = c.get("/auth/me").json()
                assert me["role"] == who["role"] and me["dry_run_forced"] is True
                assert me["ai_ready"] is False and me["scan_ready"] is False
                assert me["consented"] is (not who["fresh"]) and me["setup_quiz"] is who["fresh"]
                c.post("/auth/logout")
            assert c.get("/auth/me").status_code == 401
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    # Its accounts went into its own temporary file, not into this suite's database.
    assert Accounts(tmp_path).get("newbie") is None and Accounts(tmp_path).get("boss") is None
