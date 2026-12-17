"""The browser tests (tests/browser, run with node Playwright by scripts/browser-tests.sh) have rules of their own:
nothing prints, nothing leaves this computer, nothing reaches Anthropic, nothing touches a real database or the real
.env. The Python suite pins those rules here, so they hold even on a PC without node, starts the throwaway server
both ways (at home, and hosted) to see it comes up with its accounts and previews only, and checks the GitHub
Actions workflow runs the same steps as scripts/check.sh."""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from nextbox import jobs
from nextbox.auth import Accounts
from nextbox.config import PROJECT_DIR

BROWSER = PROJECT_DIR / "tests" / "browser"
SPECS = sorted(BROWSER.glob("*.spec.js"))
WORKFLOW = PROJECT_DIR.parent / ".github" / "workflows" / "next-box.yml"


def _people() -> dict:
    return {k: v for k, v in json.loads((BROWSER / "accounts.json").read_text()).items() if not k.startswith("_")}


def test_the_launcher_makes_a_next_box_that_can_only_preview():
    serve = (BROWSER / "serve.py").read_text()
    assert '"NEXTBOX_DRY_RUN": "1"' in serve and '"PRINTER_IP": ""' in serve and '"ANTHROPIC_API_KEY": ""' in serve
    assert '"NEXTBOX_HOST": "127.0.0.1"' in serve  # this computer only
    assert "no-such.env" in serve and "NEXTBOX_ENV_FILE" in serve  # the real .env is never read
    assert '"DATABASE_URL"' in serve and "os.environ.pop" in serve  # its own SQLite file, never a real database
    assert 'server.UPDATE_URL = "http://127.0.0.1:' in serve  # the update check never asks GitHub
    assert "tempfile.mkdtemp" in serve and "shutil.rmtree" in serve  # a throwaway data folder, cleaned up
    # The server's day is the browser's day (playwright.config.js timezoneId), so "today" means one thing.
    assert 'os.environ["TZ"] = "America/New_York"' in serve and "time.tzset()" in serve
    config = (BROWSER / "playwright.config.js").read_text()
    assert 'timezoneId: "America/New_York"' in config


def test_snap_reads_back_with_a_stand_in_and_never_anthropic():
    """serve.py wires a fake vision into create_app, as the Python tests do; the real one is never imported."""
    serve = (BROWSER / "serve.py").read_text()
    assert "vision=fake_vision" in serve and "def fake_vision(" in serve
    assert "claude_vision(" not in serve and "import anthropic" not in serve  # the real one is never called
    assert "ReadBack(label_code=None" in serve  # the ticket is the one typed, never guessed from the photo
    photo = BROWSER / "snap-photo.jpg"
    assert photo.stat().st_size < 4096  # a tiny fixture, committed
    from PIL import Image
    with Image.open(io.BytesIO(photo.read_bytes())) as img:
        assert img.format == "JPEG" and img.size[0] <= 64 and img.size[1] <= 64
    helpers = (BROWSER / "helpers.js").read_text()
    assert '"snap-photo.jpg"' in helpers and "SNAP_PHOTO" in (BROWSER / "snap.spec.js").read_text()


def test_the_hosted_run_is_the_same_server_with_the_hosted_flag():
    """`serve.py --hosted` (or NEXTBOX_BROWSER_HOSTED=1) is a Next Box at a hosting company (SPEC §35). The pretend
    host's name is one word in serve.py, and hosted.spec.js uses the same one."""
    serve = (BROWSER / "serve.py").read_text()
    assert '"--hosted" in argv' in serve and 'NEXTBOX_BROWSER_HOSTED' in serve
    assert 'os.environ["NEXTBOX_HOSTED"] = "1"' in serve and '"NEXTBOX_HOSTED"' in serve  # set only when asked, popped first
    hosting = re.search(r'^HOSTING = "([^"]+)"$', serve, re.M).group(1)
    spec = (BROWSER / "hosted.spec.js").read_text()
    assert f'const HOSTING = "{hosting}";' in spec
    assert "Testhost" in hosting  # plainly pretend, not a company Mike uses
    config = (BROWSER / "playwright.config.js").read_text()
    assert 'name: "home"' in config and 'name: "hosted"' in config
    assert config.count("hosted: true") == 1 and config.count("hosted: false") == 1
    assert 'testIgnore: /hosted\\.spec\\.js$/' in config  # hosted.spec.js runs against the hosted server only
    assert '--hosted' in config and "webServer: [server(port, false), server(hostedPort, true)]" in config


def test_the_hosted_and_preview_words_the_specs_expect_are_the_apps_own():
    """The sentences hosted.spec.js and friends.spec.js wait for are the app's, word for word: each one typed into a
    spec is in web/app.js, and the hosted print sentence is read from the page (helpers.js hostedSentence), which
    is app.js PRINT_AWAY_HOSTED, itself pinned equal to jobs.PRINT_AWAY_HOSTED (tests/test_hosted.py)."""
    app = (PROJECT_DIR / "web" / "app.js").read_text()
    typed = re.findall(r'toHaveText\("([^"$`]+)"\)', (BROWSER / "hosted.spec.js").read_text())
    typed += re.findall(r': "(This Next Box [^"]+)";', (BROWSER / "friends.spec.js").read_text())
    assert len(typed) >= 4
    for words in typed:
        assert words in app, words
    assert "page.evaluate(() => PRINT_AWAY_HOSTED)" in (BROWSER / "helpers.js").read_text()
    assert jobs.PRINT_AWAY_HOSTED.startswith("This Next Box runs online")


def test_the_accounts_are_test_only_and_one_is_the_superadmin():
    people = _people()
    assert sum(p["role"] == "superadmin" for p in people.values()) == 1
    assert any(p["fresh"] for p in people.values()) and any(not p["fresh"] for p in people.values())
    assert {"sam", "lee"} <= set(people)  # the two friends in friends.spec.js
    for name, p in people.items():
        assert "browser password" in p["password"], name  # plainly a test word, nothing anyone uses for real


def test_every_spec_goes_through_the_helpers_that_refuse_outside_requests_and_page_errors():
    assert len(SPECS) >= 9
    helpers = (BROWSER / "helpers.js").read_text()
    assert 'route.abort("blockedbyclient")' in helpers and "page: async ({ page, baseURL, pageErrors }, use)" in helpers
    assert helpers.count("toEqual([])") == 2  # a request that tried to leave, or an error thrown on the page, fails the test
    assert 'page.on("pageerror"' in helpers and "pageErrors.allowed.some((re) => re.test(m))" in helpers
    for spec in SPECS:
        text = spec.read_text()
        assert 'require("./helpers")' in text, spec.name
        assert "playwright/test" not in text, f"{spec.name} must take test/expect from helpers.js"
        if "pageErrors.allow(" in text:  # only the spec that tries the error net throws on purpose
            assert spec.name == "errors.spec.js"


def test_the_error_net_shows_one_sentence_and_keeps_the_detail_in_the_console():
    js = (PROJECT_DIR / "web" / "app.js").read_text()
    sentence = "Something went wrong on this screen. Reload the page."
    assert f'const WENT_WRONG = "{sentence}";' in js
    assert 'window.addEventListener("error", (e) => errorNet(' in js
    assert 'window.addEventListener("unhandledrejection", (e) => errorNet(' in js
    net = js[js.index("function errorNet("):js.index("window.addEventListener(\"error\"")]
    assert "console.error(" in net and "{ error: true }" in net
    assert "toast(msg === OFFLINE" in net and "WENT_WRONG, { error: true })" in net  # the message itself is never shown
    assert f'const SENTENCE = "{sentence}";' in (BROWSER / "errors.spec.js").read_text()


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
    for clock in ("UTC", "America/New_York"):  # both clocks, as in the GitHub workflow's matrix
        assert f"env -u DATABASE_URL TZ={clock} " in check, clock
    package = json.loads((PROJECT_DIR / "package.json").read_text())
    assert re.fullmatch(r"\d+\.\d+\.\d+", package["devDependencies"]["playwright"])  # pinned, like constraints.txt
    assert package["private"] is True


def test_the_github_workflow_runs_the_same_checks():
    """The workflow can't run here; its YAML is read and each command checked against what scripts/check.sh and
    this suite run: SQLite on two clocks, PostgreSQL, the heic extra, the browser tests at home and hosted."""
    if not WORKFLOW.is_file():  # an installed copy (~/.local/share/nextbox/app) has next-box/ only, no .github
        pytest.skip(f"no {WORKFLOW.name} here: this copy of Next Box isn't the whole repository (an installed copy)")
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load(WORKFLOW.read_text())
    assert wf["permissions"] == {"contents": "read"} and wf["defaults"]["run"]["working-directory"] == "next-box"
    assert set(wf["jobs"]) == {"python", "browser"}
    python, browser = wf["jobs"]["python"], wf["jobs"]["browser"]
    assert python["strategy"]["matrix"]["clock"] == ["UTC", "America/New_York"] and python["env"]["TZ"] == "${{ matrix.clock }}"
    assert python["strategy"]["fail-fast"] is False  # the other clock still runs when one fails
    runs = [s["run"] for s in python["steps"] if "run" in s]
    assert any("-e '.[dev,postgres,heic]'" in r and "-c constraints.txt" in r for r in runs)
    assert any(r.strip() == ".venv/bin/python -m pytest -q -p no:cacheprovider" for r in runs)
    pg = [s for s in python["steps"] if s.get("env", {}).get("DATABASE_URL")]
    assert len(pg) == 1 and pg[0]["env"]["DATABASE_URL"].startswith("postgresql://") and pg[0]["if"] == "matrix.clock == 'UTC'"
    assert python["services"]["postgres"]["image"].startswith("postgres:")
    assert any("createdb" in r and "nbtest_practice" in r for r in runs)  # the backup lesson's practice twin
    bruns = [s["run"] for s in browser["steps"] if "run" in s]
    assert "scripts/browser-tests.sh --project=home" in bruns and "scripts/browser-tests.sh --project=hosted" in bruns
    installs = [s for s in browser["steps"] if "playwright install" in s.get("run", "")]
    assert len(installs) == 1 and installs[0]["name"].startswith("Install Playwright")  # the one place it's installed
    assert not any("playwright install" in r for r in runs)
    # Every command starts with something this checkout has or CI brings (its venv, node, the PostgreSQL client).
    for run in runs + bruns:
        for line in run.strip().splitlines():
            first = re.sub(r"^(\w+=\S+\s+)*", "", line.strip()).split()[0]
            assert first in {"python", ".venv/bin/pip", ".venv/bin/python", "npm", "npx", "createdb",
                             "scripts/browser-tests.sh"}, line
    for extra in ("heic", "postgres", "dev"):  # the extras it installs exist
        assert extra in (PROJECT_DIR / "pyproject.toml").read_text()


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(port: int, hosted: bool) -> subprocess.Popen:
    env = {**os.environ, "NEXTBOX_BROWSER_PORT": str(port), "PYTHONUNBUFFERED": "1"}
    args = [sys.executable, str(BROWSER / "serve.py")] + (["--hosted"] if hosted else [])
    proc = subprocess.Popen(args, cwd=PROJECT_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(300):
        if proc.poll() is not None:
            pytest.fail("serve.py stopped:\n" + (proc.stdout.read() if proc.stdout else ""))
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                return proc
        except httpx.HTTPError:
            time.sleep(0.2)
    pytest.fail("serve.py didn't answer on /health within a minute")


def _stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.mark.parametrize("hosted", [False, True], ids=["home", "hosted"])
def test_the_throwaway_server_starts_with_its_accounts_and_previews_only(tmp_path, hosted):
    """serve.py as Playwright runs it, both ways: up within a minute, the accounts sign in, every print is a
    preview, the AI helpers are off while Snap has its stand-in, the hosted one says it's hosted and names the
    pretend host, and the suite's own database (PostgreSQL when DATABASE_URL is set) is untouched."""
    port = _free_port()
    proc = _start(port, hosted)
    try:
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, timeout=10) as c:
            assert c.post("/auth/login", json={"username": "sam", "password": "wrong"}).status_code == 401
            for name, who in _people().items():
                r = c.post("/auth/login", json={"username": name, "password": who["password"]})
                assert r.status_code == 200, name
                # Hosted, the sign-in cookie is Secure (the host only ever serves https), so a plain http client
                # wouldn't send it back by itself: hand it over as the browser (on 127.0.0.1) does.
                session = {"Cookie": r.headers["set-cookie"].split(";")[0]}
                assert ("Secure" in r.headers["set-cookie"]) is hosted
                me = c.get("/auth/me", headers=session).json()
                assert me["role"] == who["role"] and me["dry_run_forced"] is True
                assert me["ai_ready"] is False and me["scan_ready"] is True  # no key; Snap has the stand-in
                assert me["hosted"] is hosted and me["prints_here"] is (not hosted)
                assert me["consented"] is (not who["fresh"]) and me["setup_quiz"] is who["fresh"]
                if who["role"] == "superadmin" and hosted:  # nothing at the host looks for printers (SPEC §35)
                    r = c.post("/admin/printers/discover", headers={**session, "Origin": base})
                    assert r.status_code == 403 and r.json()["detail"] == jobs.NO_NETWORK_HOSTED
                assert c.post("/auth/logout", headers={**session, "Origin": base}).status_code == 200
                assert c.get("/auth/me", headers=session).status_code == 401
            about = c.get("/about").json()
            assert about["hosted"] is hosted
            assert about["hosting"] == ("Testhost Hosting" if hosted else "")
            # The shared key: refused everywhere when hosted, fine on the home network otherwise.
            r = c.get("/status", headers={"X-NextBox-Key": "browser-tests-only"})
            assert r.status_code == (403 if hosted else 200)
    finally:
        _stop(proc)
    # Its accounts went into its own temporary file, not into this suite's database.
    assert Accounts(tmp_path).get("newbie") is None and Accounts(tmp_path).get("boss") is None
