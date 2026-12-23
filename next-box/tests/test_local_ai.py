"""Snap with a local AI (Ollama, NEXTBOX_AI=local, nextbox/local_ai.py, SPEC §8.8). Never a real network:
every request goes to an httpx.MockTransport (conftest fails any test that reaches a real local AI)."""
import dataclasses
import io
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import dump, rows, tiny_jpeg
from nextbox import cli, doctor, local_ai, local_list, scan, server
from nextbox.auth import Accounts
from nextbox.config import PROJECT_DIR, Settings, load_settings
from nextbox.marks import effective
from nextbox.scan import ReadBack, ReadBackFailed, build_prompt, reply_format
from nextbox.server import create_app

GOOD = {"label_code": "261216-AB12",
        "rows": [{"row": 1, "mark": "done", "confidence": 0.93, "note": ""},
                 {"row": 2, "mark": "tomorrow", "confidence": 0.81, "note": ""},
                 {"row": 3, "mark": "none", "confidence": 0.6, "note": "circled"}],
        "notes": "Called the bank.\n[ ] buy stamps", "win": "Finished the taxes"}
MODEL = "qwen2.5vl:7b"
# Task words only the model writes (never on a ticket here), so a test can look for them everywhere.
TASKS = ["Quetzal invoice", "Zebra feeding", "Walrus dentist"]
# GOOD with each row's task words, as "rows" and call 2 of "two-step" ask for them (before each mark).
GOOD_WITH_TASKS = {**GOOD, "rows": [{"row": r["row"], "task": t, **{k: v for k, v in r.items() if k != "row"}}
                                    for r, t in zip(GOOD["rows"], TASKS)]}
# What call 1 of "two-step" answers: a plain list, in words.
LISTED = ("1. Quetzal invoice: a check mark in the box, sure\n2. Zebra feeding: an arrow, fairly sure\n"
          "3. Walrus dentist: empty box, circled\nCode: 261216-AB12\nNotes: Called the bank. [ ] buy stamps\n"
          "Win: Finished the taxes")
# What "list" (the default) answers: one "task words | mark" line per row, then the code, the win and the notes.
SAID = ("Quetzal invoice | check mark\nZebra feeding | arrow\nWalrus dentist | other: circled\nCODE: 261216-AB12\n"
        "WIN: Finished the taxes\nNOTES:\nCalled the bank.\n[ ] buy stamps")
# SAID read in code: no confidence from the model, so a fixed one per mark (local_list.CLEAR, UNSURE).
GOOD_SAID = {"label_code": "261216-AB12",
             "rows": [{"row": 1, "mark": "done", "confidence": 0.8, "note": ""},
                      {"row": 2, "mark": "tomorrow", "confidence": 0.8, "note": ""},
                      {"row": 3, "mark": "note", "confidence": 0.4, "note": "circled"}],
             "notes": "Called the bank.\n[ ] buy stamps", "win": "Finished the taxes"}


def local_settings(tmp_path, **kw) -> Settings:
    values = dict(data_dir=tmp_path, dry_run=True, ai="local", local_vision_model=MODEL,
                  local_ai_url="http://127.0.0.1:11434")
    return Settings(**{**values, **kw})


def asks_for_tasks(body: dict) -> bool:
    return "task" in body.get("format", {}).get("properties", {}).get("rows", {}).get("items", {}).get("properties", {})


def ollama(seen: list, reply=None, status=200, tags=(MODEL,), listed=None, said=None):
    """A stand-in Ollama: answers /api/tags with `tags`, and /api/chat with `reply` (JSON text in message.content)
    when asked for a format (GOOD, or GOOD_WITH_TASKS when the format asks for task words), with `listed` (LISTED)
    when asked in words by call 1 of "two-step", and with `said` (SAID; else `reply`, when given) when asked in
    words by "list"."""
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in tags]})
        if status != 200:
            return httpx.Response(status, json={"error": f'model "{MODEL}" not found, try pulling it first'})
        body = json.loads(request.content)
        if "format" not in body and not body["messages"][0]["content"].endswith(local_ai.LIST_ASK):
            content = said if said is not None else reply if reply is not None else SAID
        elif "format" not in body:
            content = LISTED if listed is None else listed
        elif reply is not None:
            content = reply
        else:
            content = json.dumps(GOOD_WITH_TASKS if asks_for_tasks(body) else GOOD)
        return httpx.Response(200, json={"model": MODEL, "message": {"role": "assistant", "content": content},
                                         "done": True, "done_reason": "stop"})
    return httpx.MockTransport(handle)


def photo_jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "white").save(out, "JPEG")
    return out.getvalue()


# ------------------------------------------------------------------ the adapter
def test_a_good_structured_reply_reads_back_the_same_as_the_cloud_path(tmp_path, monkeypatch):
    seen: list = []
    marks = effective(None)
    fn = local_ai.local_vision(local_settings(tmp_path, local_read="direct"), marks, transport=ollama(seen))
    manifest = [{"row": 1, "content": "Call the bank"}, {"row": 2, "content": "Taxes"}]
    local = fn(b"jpeg bytes", "image/jpeg", manifest)

    # The same JSON through claude_vision itself, with the Anthropic client stood in.
    class Messages:
        def parse(self, **kw):
            parsed = kw["output_format"].model_validate_json(json.dumps(GOOD))
            return SimpleNamespace(stop_reason="end_turn", parsed_output=parsed)

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=Messages()))
    cloud = scan.claude_vision(Settings(anthropic_api_key="sk-test-not-real"), marks)(b"jpeg bytes", "image/jpeg",
                                                                                      manifest)
    assert isinstance(local, ReadBack) and local.model_dump() == cloud.model_dump()
    assert local.model_dump() == ReadBack.model_validate(GOOD).model_dump()
    assert local.local is True and cloud.local is False  # only the local one is held for the person (scan._match)
    assert "local" not in local.model_dump()  # never in the scan's "vision"

    # What went to Ollama: its native chat, not streamed, the photo in `images`, the reply format as `format`.
    (request,) = seen
    assert request.method == "POST" and str(request.url) == "http://127.0.0.1:11434/api/chat"
    body = json.loads(request.content)
    assert body["model"] == MODEL and body["stream"] is False
    assert body["think"] is False  # a thinking model answers in the reply format, without thinking first
    (message,) = body["messages"]
    assert message["images"] == ["anBlZyBieXRlcw=="]  # base64 of b"jpeg bytes"
    assert body["format"]["type"] == "object" and "$ref" not in json.dumps(body["format"])
    assert set(body["format"]["properties"]) == set(reply_format(marks).model_fields)
    assert body["format"]["properties"]["rows"]["items"]["properties"]["mark"]["enum"] == [
        "done", "tomorrow", "drop", "none"]


@pytest.mark.parametrize("style", [None, "bullet_journal"])
def test_the_prompt_sent_is_exactly_build_prompts_text(tmp_path, style):
    seen: list = []
    marks = effective({"mark_style": style} if style else None)
    manifest = [{"row": 1, "content": "Water the plants"}]
    local_ai.local_vision(local_settings(tmp_path, local_read="direct"), marks, transport=ollama(seen))(
        b"x", "image/jpeg", manifest)
    content = json.loads(seen[0].content)["messages"][0]["content"]
    assert content == build_prompt(marks, manifest)
    # The other ways add their own words after build_prompt's text, never a changed copy of its rules.
    for way, added in (("rows", local_ai.ROWS_ASK), ("two-step", local_ai.LIST_ASK), ("think", "")):
        seen.clear()
        local_ai.local_vision(local_settings(tmp_path, local_read=way), marks, transport=ollama(seen))(
            b"x", "image/jpeg", manifest)
        assert json.loads(seen[0].content)["messages"][0]["content"] == build_prompt(marks, manifest) + added
    # Not a copy of the prompt: the module has none of its words.
    assert "printed to-do label" not in Path(local_ai.__file__).read_text()


@pytest.mark.parametrize("way", local_ai.STRATEGIES)
@pytest.mark.parametrize("reply", ["not json at all", json.dumps({"rows": "nope"}), json.dumps({"rows": ["nope"]}),
                                   json.dumps({**GOOD, "rows": [{"row": 1, "mark": "eaten", "confidence": 1}]}),
                                   json.dumps({**GOOD_WITH_TASKS, "rows": [{"row": 1, "task": "nope", "mark": "eaten",
                                                                           "confidence": 1}]})])
def test_a_bad_reply_is_one_plain_sentence_that_never_quotes_it(tmp_path, reply, way):
    fn = local_ai.local_vision(local_settings(tmp_path, local_read=way), None, transport=ollama([], reply=reply))
    with pytest.raises(ReadBackFailed) as err:
        fn(b"x", "image/jpeg", [])
    assert str(err.value) == local_ai.BAD_REPLY and err.value.__suppress_context__
    assert "nope" not in str(err.value) and "eaten" not in str(err.value)


def test_a_timeout_refusal_and_missing_model_are_one_plain_sentence_each(tmp_path):
    def raiser(exc):
        def handle(request):
            raise exc
        return httpx.MockTransport(handle)
    s = local_settings(tmp_path)
    cases = [(raiser(httpx.ReadTimeout("slow")), "The local AI took longer than 120 seconds to read the photo."),
             (raiser(httpx.ConnectError("Connection refused")), local_ai.NOT_RUNNING),
             (ollama([], status=404), f"The local AI doesn't have the model {MODEL}: run ollama pull {MODEL} on "
                                      "that computer."),
             (ollama([], status=500), "The local AI answered with an error (status 500).")]
    for transport, words in cases:
        with pytest.raises(ReadBackFailed) as err:
            local_ai.local_vision(s, None, transport=transport)(b"x", "image/jpeg", [])
        assert str(err.value) == words
        assert scan._why(err.value) == f"ReadBackFailed: {words}"  # what the scan and the event log keep


def test_a_failed_local_read_back_keeps_the_photo_and_says_try_again(ctx, monkeypatch):
    def handle(request):
        raise httpx.ConnectError("Connection refused")
    monkeypatch.setattr(local_ai, "_transport", lambda: httpx.MockTransport(handle))
    ctx = dataclasses.replace(ctx, settings=local_settings(ctx.settings.data_dir))
    rec = scan.scan_photo(ctx, scan.vision_for(ctx.settings, None), tiny_jpeg(), "image/jpeg")
    assert rec["status"] == "failed" and rec["vision_error"] == f"ReadBackFailed: {local_ai.NOT_RUNNING}"


# ------------------------------------------------------------------ where it may run
def test_hosted_refuses_the_local_ai(tmp_path):
    s = local_settings(tmp_path, hosted=True)
    assert local_ai.setup_problem(s) == local_ai.HOSTED_REFUSED
    with pytest.raises(ReadBackFailed) as err:  # even if something asked it to read
        local_ai.local_vision(s, None, transport=ollama(seen := []))(b"x", "image/jpeg", [])
    assert str(err.value) == local_ai.HOSTED_REFUSED and seen == []


@pytest.mark.parametrize("url", ["http://8.8.8.8:11434", "http://ollama.example.com", "ftp://127.0.0.1:11434",
                                 "http://169.254.169.254", "http://100.64.0.1:11434", "http://[2001:db8::1]:11434",
                                 "http://user:pw@127.0.0.1:11434", "127.0.0.1:11434"])
def test_an_address_off_the_home_network_is_refused_before_anything_is_sent(tmp_path, monkeypatch, url):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", ("93.184.216.34", 80))])
    s = local_settings(tmp_path, local_ai_url=url)
    local_ai._checked_once.cache_clear()
    assert local_ai.setup_problem(s) == local_ai.BAD_URL
    seen: list = []
    with pytest.raises(ReadBackFailed) as err:
        local_ai.local_vision(s, None, transport=ollama(seen))(b"x", "image/jpeg", [])
    assert str(err.value) == local_ai.BAD_URL and seen == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434", "http://localhost:11434", "http://192.168.1.20:11434",
                                 "https://10.0.0.5", "http://172.20.0.2:11434/", "http://[::1]:11434",
                                 "http://[fd00::5]:11434"])
def test_this_computer_and_the_home_network_are_allowed(tmp_path, url):
    local_ai._checked_once.cache_clear()
    assert local_ai.setup_problem(local_settings(tmp_path, local_ai_url=url)) is None


def test_a_name_is_checked_and_the_request_goes_to_the_address_it_was_checked_at(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", ("192.168.1.20", 11434))])
    seen: list = []
    s = local_settings(tmp_path, local_ai_url="http://gpu-box.lan:11434")
    local_ai.local_vision(s, None, transport=ollama(seen))(b"x", "image/jpeg", [])
    assert str(seen[0].url) == "http://192.168.1.20:11434/api/chat" and seen[0].headers["host"] == "gpu-box.lan:11434"


def test_a_name_that_doesnt_resolve_once_is_looked_up_again_and_says_so(tmp_path, monkeypatch):
    # At boot, before the router answers: the lookup fails. That isn't kept, so once the name resolves Snap is ready.
    import socket
    answers = iter([socket.gaierror(-2, "Name or service not known"), [(2, 1, 6, "", ("192.168.1.20", 11434))]])

    def getaddrinfo(host, *a, **k):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    s = local_settings(tmp_path, local_ai_url="http://gpu-box.lan:11434")
    local_ai._checked_once.cache_clear()
    problem = local_ai.setup_problem(s)
    assert problem == local_ai.NOT_FOUND.format(host="gpu-box.lan") and problem != local_ai.BAD_URL
    assert "gpu-box.lan" in problem and "must be an http address" not in problem
    assert local_ai.setup_problem(s) is None  # looked up again, and now it's home
    assert local_ai.setup_problem(s) is None  # a good answer is kept: no third lookup (the iterator is empty)


def test_no_model_or_an_unknown_ai_is_one_plain_sentence(tmp_path):
    assert local_ai.setup_problem(local_settings(tmp_path, local_vision_model="")) == local_ai.NO_MODEL
    assert "set NEXTBOX_LOCAL_VISION_MODEL" in local_ai.NO_MODEL
    assert local_ai.setup_problem(local_settings(tmp_path, ai="ollama")) == local_ai.UNKNOWN_AI
    assert local_ai.setup_problem(Settings(data_dir=tmp_path)) is None  # anthropic: the key has its own words


def test_settings_read_the_local_ai_lines_and_show_no_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    assert load_settings().ai == "anthropic"  # today's behaviour unless asked
    assert load_settings().local_ai_url == "http://127.0.0.1:11434" and load_settings().local_vision_model == ""
    monkeypatch.setenv("NEXTBOX_AI", " Local ")
    monkeypatch.setenv("NEXTBOX_LOCAL_AI_URL", "http://owner:hunter2@192.168.1.20:11434/x?k=1")
    monkeypatch.setenv("NEXTBOX_LOCAL_VISION_MODEL", MODEL)
    s = load_settings()
    assert (s.ai, s.local_vision_model) == ("local", MODEL)
    shown = json.dumps(s.redacted())
    assert "hunter2" not in shown and "owner" not in shown and "http://192.168.1.20:11434" in shown
    example = (PROJECT_DIR / ".env.example").read_text()
    for name in ("NEXTBOX_AI=local", "NEXTBOX_LOCAL_AI_URL=", "NEXTBOX_LOCAL_VISION_MODEL="):
        assert name in example


# ------------------------------------------------------------------ the server
def site(ctx, **settings):
    ctx = dataclasses.replace(ctx, tasks_factory=None, today=date.today,
                              settings=local_settings(ctx.settings.data_dir, **settings))
    a = Accounts(ctx.settings.data_dir)
    a.set_password("boss", "boss password", create=True)
    a.create("sam", "sam password")
    app = create_app(ctx)

    def login(name, pw):
        c = TestClient(app, base_url="https://testserver")  # hosted sign-in cookies are https only
        assert c.post("/auth/login", json={"username": name, "password": pw}).status_code == 200
        return c
    return ctx, login


def test_snap_is_ready_with_a_local_ai_and_no_anthropic_key(ctx, monkeypatch):
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen))
    ctx, login = site(ctx)
    assert not ctx.settings.anthropic_api_key
    sam = login("sam", "sam password")
    me = sam.get("/auth/me").json()
    assert me["scan_ready"] is True and me["scan_ai"] == "local" and me["scan_problem"] is None
    assert me["ai_ready"] is False  # the AI helpers stay on Anthropic
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec.get("status") != "failed" and rec["vision"]["label_code"] == GOOD["label_code"]
    assert [r["mark"] for r in rec["vision"]["rows"]] == ["done", "tomorrow", "note"]
    assert [r.url.path for r in seen] == ["/api/chat"]  # list, the default: one call, read in code
    # Nothing sent or read is in the event log.
    logged = json.dumps(rows(ctx.settings.data_dir, "events"))
    assert "Called the bank" not in logged and "printed to-do list" not in logged and "Quetzal" not in logged


@pytest.mark.parametrize("change, words", [({"local_vision_model": ""}, local_ai.NO_MODEL),
                                           ({"hosted": True}, local_ai.HOSTED_REFUSED),
                                           ({"local_ai_url": "http://8.8.8.8:11434"}, local_ai.BAD_URL)])
def test_snap_says_why_a_local_ai_cant_be_used_and_never_calls(ctx, change, words):
    local_ai._checked_once.cache_clear()
    ctx, login = site(ctx, **change)
    boss, sam = login("boss", "boss password"), login("sam", "sam password")
    me = boss.get("/auth/me").json()
    assert me["scan_ready"] is False and me["scan_problem"] == words
    assert sam.get("/auth/me").json()["scan_problem"] == local_ai.ASK_OWNER
    r = boss.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")})
    assert r.status_code == 503 and r.json()["detail"] == words
    r = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")})
    assert r.status_code == 503 and r.json()["detail"] == local_ai.ASK_OWNER
    assert ctx.store.list_scans(10, by="boss") == []


def test_about_and_the_pages_say_photos_stay_home(ctx):
    ctx, login = site(ctx)
    anon = login("sam", "sam password")
    assert anon.get("/about").json()["local_ai"] is True
    privacy = (Path(server.WEB_DIR) / "privacy.html").read_text()
    assert anon.get("/about").json()["home"] is True
    assert "set it to read photos with a local AI at\n    home" in privacy
    assert 'data-needs="local_ai"' in privacy and '<span data-needs="home" hidden>That\'s unless' in privacy
    js = (Path(server.WEB_DIR) / "app.js").read_text()
    assert 'me?.scan_ai === "local"' in js and "SNAP_WHO_LOCAL" in js
    # The local AI may be another computer on the home network (plain http over it), so no page says the photo
    # stays on one computer: only that it's read on the home network and not sent to Anthropic.
    for words in (privacy, js, Path(doctor.__file__).read_text()):
        for claim in ("stay on that computer", "own computer, and stays there", "stay on its owner's computer",
                      "photos stay on your own computer"):
            assert claim not in words
    assert "home network, not by Anthropic" in js
    assert 'id="snapWho"' in (Path(server.WEB_DIR) / "index.html").read_text()
    # Less leaves the house, nothing more is visible: no one is asked to agree again.
    assert server.TERMS_VERSION == 7 and server.DATA_NOTICE_VERSION == 4


def test_hosted_about_never_says_local(ctx):
    ctx, login = site(ctx, hosted=True)
    about = login("sam", "sam password").get("/about").json()
    assert about["local_ai"] is False and about["home"] is False  # privacy.html's local AI sentence stays hidden


def test_the_tray_s_background_doctor_contact_is_written_down():
    # No photo is ever read on its own, but the tray's doctor run (at start, every 10 minutes) asks the local AI
    # for its models: SPEC §8.8, local_ai's docstring and the tray's own say so.
    tray = (PROJECT_DIR / "tray" / "nextbox_tray.py").read_text()
    spec = (PROJECT_DIR / "SPEC.md").read_text()
    section = spec[spec.index("8. **A local AI instead**"):spec.index("`nextbox snap try PHOTO")]
    for words in (local_ai.__doc__, tray.split('"""')[1], section):
        assert "GET /api/tags" in words and "every 10 minutes" in words and "no photo" in words


# ------------------------------------------------------------------ nextbox snap try
def snap_env(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    for k, v in {"NEXTBOX_AI": "local", "NEXTBOX_LOCAL_VISION_MODEL": MODEL, **env}.items():
        monkeypatch.setenv(k, v)
    Accounts(tmp_path).set_password("mike", "mike password", create=True)
    picture = tmp_path / "page.jpg"
    picture.write_bytes(photo_jpeg())
    return picture


def test_snap_try_prints_what_it_read_and_changes_nothing(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen))
    before = {t: rows(tmp_path, t) for t in ("tasks", "scans", "journal", "wins", "events", "tickets")}
    # Every CLI command's own start (mike's starter tags, the secret.key) first, so only reading a photo is compared.
    assert cli.main(["snap", "try", str(tmp_path / "no-such-photo.jpg")]) == 1 and seen == []
    capsys.readouterr()
    everything = dump(tmp_path)

    def files():  # every file in the data folder, and what it holds (the database is checked table by table)
        return {str(f.relative_to(tmp_path)): f.read_bytes() for f in sorted(tmp_path.rglob("*"))
                if f.is_file() and not f.name.startswith("nextbox.db")}
    on_disk = files()
    assert cli.main(["snap", "try", str(picture), "--marks", "simple"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"Read by the local AI ({MODEL} at http://127.0.0.1:11434) in ")
    assert out[0].endswith(" seconds.")
    assert "Ticket code: 261216-AB12" in out
    assert out[1] == "Way of reading: list (NEXTBOX_LOCAL_READ; compare them all with --compare)"
    # List has each row's task words: shown here, on the owner's own screen, and nowhere else.
    assert "Row 1: Quetzal invoice — done, 80% sure" in out
    assert "Row 2: Zebra feeding — move to tomorrow, 80% sure" in out
    assert "Row 3: Walrus dentist — note, 40% sure, looks circled" in out
    assert not any("Raw reply" in line or "| check mark" in line for line in out)  # only with --raw
    assert out[out.index("Notes:") + 1:out.index("Notes:") + 3] == ["  Called the bank.", "  [ ] buy stamps"]
    assert "Win: Finished the taxes" in out
    assert out[-1] == "Nothing was changed: no task, journal page or read-back was saved."
    # Nothing changed or kept: no tasks, read-backs, journal pages, wins, tickets or events.
    after = {t: rows(tmp_path, t) for t in before}
    assert after == before and all(after[t] == [] for t in ("tasks", "scans", "journal", "events"))
    assert dump(tmp_path) == everything  # every table, not only those six
    assert files() == on_disk  # and no file was written or changed
    assert json.loads(seen[0].content)["messages"][0]["content"] == local_list.list_prompt(effective(None), [])


def test_snap_try_with_the_cloud_says_so(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch, NEXTBOX_AI="anthropic")
    assert cli.main(["snap", "try", str(picture)]) == 1  # no key: says how to add one
    assert capsys.readouterr().err.strip() == cli.coaching.NO_KEY_OWNER
    settings = load_settings()
    assert cli.snap_try(settings, picture, "simple", {}, vision=lambda *a: ReadBack.model_validate(GOOD)) == 0
    assert capsys.readouterr().out.startswith("Read by Anthropic's AI in the cloud (claude-sonnet-5-5) in ")


@pytest.mark.parametrize("env, words", [({"NEXTBOX_HOSTED": "1"}, cli.SNAP_TRY_HOSTED),
                                        ({"NEXTBOX_LOCAL_VISION_MODEL": ""}, local_ai.NO_MODEL),
                                        ({"NEXTBOX_LOCAL_AI_URL": "http://8.8.8.8:11434"}, local_ai.BAD_URL)])
def test_snap_try_refuses_in_one_sentence(tmp_path, monkeypatch, capsys, env, words):
    local_ai._checked_once.cache_clear()
    picture = snap_env(tmp_path, monkeypatch, **env)
    assert cli.main(["snap", "try", str(picture)]) == 1
    assert capsys.readouterr().err.strip() == words


def test_snap_try_errors_are_one_sentence_never_a_traceback(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch)

    def handle(request):
        raise httpx.ConnectError("Connection refused")
    monkeypatch.setattr(local_ai, "_transport", lambda: httpx.MockTransport(handle))
    assert cli.main(["snap", "try", str(picture)]) == 1
    assert capsys.readouterr().err.strip() == local_ai.NOT_RUNNING
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([], reply="{ the notes: secret"))
    assert cli.main(["snap", "try", str(picture)]) == 1
    err = capsys.readouterr().err.strip()
    assert err == local_ai.BAD_REPLY and "secret" not in err
    assert cli.main(["snap", "try", str(tmp_path / "missing.jpg")]) == 1
    assert capsys.readouterr().err.strip().startswith("Can't open that photo: ")
    (tmp_path / "words.txt").write_text("not a photo")
    assert cli.main(["snap", "try", str(tmp_path / "words.txt")]) == 1
    assert "Traceback" not in capsys.readouterr().err
    assert rows(tmp_path, "scans") == [] and rows(tmp_path, "events") == []


def test_nextbox_scan_uses_the_local_ai_too(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch, NEXTBOX_LOCAL_VISION_MODEL="")
    assert cli.main(["scan", str(picture)]) == 1  # the local AI's own sentence, not "add a key"
    assert capsys.readouterr().err.strip() == local_ai.NO_MODEL


# ------------------------------------------------------------------ doctor
def lines(settings, transport=None):
    said: list = []
    doctor.snap_ai_check(settings, lambda mark, text, fix="": said.append((mark, text, fix)), transport=transport)
    return said


def test_doctor_says_which_ai_snap_uses_and_whether_the_local_one_answers(tmp_path):
    s = local_settings(tmp_path)
    seen: list = []
    [(mark, text, fix)] = lines(s, ollama(seen))
    assert mark == doctor.OK and text == (f"Snap reads photos with the local AI at http://127.0.0.1:11434 ({MODEL}): "
                                          "photos are read on your home network, never sent to Anthropic")
    assert [r.url.path for r in seen] == ["/api/tags"]  # only the list of models: no photo, no prompt
    [(mark, text, fix)] = lines(local_settings(tmp_path, local_vision_model="llava"), ollama([], tags=("llava:latest",)))
    assert mark == doctor.OK
    [(mark, text, fix)] = lines(s, ollama([], tags=("llama3:8b",)))
    assert mark == doctor.BAD and f"doesn't have the model {MODEL}" in text and fix == f"on that computer: ollama pull {MODEL}"

    def refused(request):
        raise httpx.ConnectError("Connection refused")
    [(mark, text, fix)] = lines(s, httpx.MockTransport(refused))
    assert mark == doctor.BAD and "nothing answers there" in text and "ollama serve" in fix
    [(mark, text, fix)] = lines(Settings(data_dir=tmp_path))
    assert mark == doctor.NOTE and text == "Snap reads photos with Anthropic's AI in the cloud (claude-sonnet-5-5)"


def test_doctor_flags_a_local_ai_on_a_hosted_next_box_without_knocking(tmp_path):
    seen: list = []
    [(mark, text, fix)] = lines(local_settings(tmp_path, hosted=True), ollama(seen))
    assert mark == doctor.BAD and fix == local_ai.HOSTED_REFUSED and seen == []


def test_doctor_in_full_shows_the_line_and_no_secret(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([]))
    monkeypatch.setattr(doctor, "_page_answers", lambda port: False)
    monkeypatch.setattr(doctor, "_service_state", lambda: "no-systemd")
    s = local_settings(tmp_path, server_key="shh-secret", local_ai_url="http://me:pw-secret@127.0.0.1:11434")
    local_ai._checked_once.cache_clear()
    doctor.run_doctor(s, None)
    out = capsys.readouterr().out
    assert local_ai.BAD_URL in out and "pw-secret" not in out and "shh-secret" not in out
    s.local_ai_url = "http://127.0.0.1:11434"
    local_ai._checked_once.cache_clear()
    doctor.run_doctor(s, None)
    out = capsys.readouterr().out
    assert f"✓ Snap reads photos with the local AI at http://127.0.0.1:11434 ({MODEL})" in out
    assert "• ANTHROPIC_API_KEY is missing: the AI helpers" in out  # a note: Snap doesn't need it


# ------------------------------------------------------------------ the docs
def test_the_spec_and_readme_describe_it():
    spec = (PROJECT_DIR / "SPEC.md").read_text()
    section = spec.split("## 8. Photo read-back")[1].split("\n## ")[0]
    for words in ("NEXTBOX_AI", "NEXTBOX_LOCAL_AI_URL", "NEXTBOX_LOCAL_VISION_MODEL", "nextbox snap try",
                  "Hosted refuses it", "The AI helpers (§27) stay", "NEXTBOX_LOCAL_READ", "`list` (**the default**)",
                  "`two-step`", "local_list.parse", "LAST complete block", "`no box`", "`--raw`",
                  "A local AI's marks wait for the person", "NEXTBOX_LOCAL_AUTO_APPLY=1", "`--compare`",
                  "`--with-cloud`"):
        assert words in section, words
    assert "`coach.py` is unchanged" in spec.split("## 27.")[1].split("\n## ")[0]
    readme = (PROJECT_DIR / "README.md").read_text()
    assert "## Snap with a local AI (photos read at home)" in readme and "nextbox snap try" in readme
    local = readme.split("## Snap with a local AI")[1].split("\n## ")[0]
    for words in ("NEXTBOX_LOCAL_READ", "`list` (the default", "two-step", "--compare", "--with-cloud", "--raw",
                  "NEXTBOX_LOCAL_AUTO_APPLY=1"):
        assert words in local, words


# ------------------------------------------------------------------ ways of reading (NEXTBOX_LOCAL_READ)
def bodies(seen: list) -> list[dict]:
    return [json.loads(r.content) for r in seen if r.url.path == "/api/chat"]


def has_image(body: dict) -> bool:
    return any("images" in m for m in body["messages"])


def read_with(tmp_path, way, marks=None, manifest=(), **kw):
    seen: list = []
    got = local_ai.read(local_settings(tmp_path, local_read=way), marks, b"jpeg bytes", list(manifest),
                        transport=ollama(seen, **kw))
    return got, bodies(seen)


def test_list_is_the_default_and_an_unknown_way_is_one_plain_sentence(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    assert load_settings().local_read == "list" and local_ai.DEFAULT_READ == "list"
    assert Settings().local_read == "list" and local_ai.read_strategy(Settings(local_read="")) == "list"
    assert local_ai.STRATEGIES[0] == "list"  # first in --compare
    assert load_settings().local_auto_apply is False
    monkeypatch.setenv("NEXTBOX_LOCAL_READ", " Rows ")
    monkeypatch.setenv("NEXTBOX_LOCAL_AUTO_APPLY", "1")
    assert (load_settings().local_read, load_settings().local_auto_apply) == ("rows", True)
    s = local_settings(tmp_path, local_read="fast")
    assert local_ai.setup_problem(s) == local_ai.UNKNOWN_READ
    assert local_ai.setup_problem(s, strategy_too=False) is None  # --compare tries every way anyway
    with pytest.raises(ReadBackFailed) as err:
        local_ai.local_vision(s, None, transport=ollama(seen := []))(b"x", "image/jpeg", [])
    assert str(err.value) == local_ai.UNKNOWN_READ and seen == []
    # The cloud never reads NEXTBOX_LOCAL_READ.
    assert local_ai.setup_problem(Settings(data_dir=tmp_path, local_read="fast")) is None
    example = (PROJECT_DIR / ".env.example").read_text()
    assert "NEXTBOX_LOCAL_READ=" in example and "NEXTBOX_LOCAL_AUTO_APPLY=" in example


def test_direct_is_the_single_call_as_before(tmp_path):
    (got, [body]) = read_with(tmp_path, "direct")
    assert body == local_ai.chat_body(MODEL, None, b"jpeg bytes", [])
    assert body["think"] is False and has_image(body) and "task" not in json.dumps(body["format"])
    assert got.tasks is None and got.read_back.local is True


def test_rows_asks_for_each_rows_task_words_before_its_mark(tmp_path):
    marks = effective({"mark_style": "bullet_journal"})
    manifest = [{"row": 1, "content": "Water the plants"}]
    (got, [body]) = read_with(tmp_path, "rows", marks, manifest)
    assert body["think"] is False and has_image(body) and body["options"]["temperature"] == 0
    item = body["format"]["properties"]["rows"]["items"]
    order = list(item["properties"])
    assert order.index("row") < order.index("task") < order.index("mark")  # its place, then what's there
    assert item["required"].index("task") < item["required"].index("mark")
    assert item["properties"]["task"]["type"] == "string" and item["properties"]["task"]["maxLength"] == 60
    assert "$ref" not in json.dumps(body["format"])
    assert body["messages"][0]["content"] == build_prompt(marks, manifest) + local_ai.ROWS_ASK
    # The task words keep the model's place and go no further: the ReadBack is the same as without them.
    assert got.tasks == TASKS
    assert got.read_back.model_dump() == ReadBack.model_validate(GOOD).model_dump()
    assert "Quetzal" not in json.dumps(got.read_back.model_dump()) and not hasattr(got.read_back.rows[0], "task")


def test_two_step_reads_in_words_then_turns_the_words_into_the_reply(tmp_path):
    manifest = [{"row": 1, "content": "Water the plants"}]
    (got, [first, second]) = read_with(tmp_path, "two-step", None, manifest)
    # Call 1: the photo and build_prompt's text, asked for a plain list: no format, no thinking.
    assert has_image(first) and "format" not in first and first["think"] is False
    assert first["messages"][0]["content"] == build_prompt(None, manifest) + local_ai.LIST_ASK
    # Call 2: text only (no photo): call 1's words and the same rules, turned into the reply format with task words.
    assert not has_image(second) and second["think"] is False
    assert asks_for_tasks(second) and second["format"] == local_ai.rows_schema(None)
    text = second["messages"][0]["content"]
    assert LISTED in text and build_prompt(None, manifest) in text
    assert got.tasks == TASKS and got.read_back.local is True
    assert got.read_back.model_dump() == ReadBack.model_validate(GOOD).model_dump()


def test_think_is_direct_with_thinking_on_and_a_longer_wait(tmp_path):
    (got, [body]) = read_with(tmp_path, "think")
    assert body == local_ai.chat_body(MODEL, None, b"jpeg bytes", [], think=True) and body["think"] is True
    assert has_image(body) and "format" in body and got.tasks is None

    def slow(request):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(ReadBackFailed) as err:
        local_ai.read(local_settings(tmp_path, local_read="think"), None, b"x", [],
                      transport=httpx.MockTransport(slow))
    assert str(err.value) == "The local AI took longer than 300 seconds to read the photo."


@pytest.mark.parametrize("step", ["list", "json"])
@pytest.mark.parametrize("answer", ["", "   ", None])
def test_a_bad_answer_at_either_step_of_two_step_is_one_plain_sentence(tmp_path, step, answer):
    seen: list = []

    def handle(request):
        seen.append(request)
        body = json.loads(request.content)
        content = (answer if ("format" not in body) == (step == "list") else
                   LISTED if "format" not in body else json.dumps(GOOD_WITH_TASKS))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})
    with pytest.raises(ReadBackFailed) as err:
        local_ai.read(local_settings(tmp_path, local_read="two-step"), None, b"x", [],
                      transport=httpx.MockTransport(handle))
    assert str(err.value) == local_ai.BAD_REPLY
    assert len(seen) == (1 if step == "list" else 2)  # call 1 failing never sends call 2


def test_call_one_of_two_step_failing_says_why_in_one_sentence(tmp_path):
    for status, words in ((404, local_ai.NO_SUCH_MODEL.format(model=MODEL)),
                          (500, local_ai.ERROR_STATUS.format(status=500))):
        with pytest.raises(ReadBackFailed) as err:
            local_ai.read(local_settings(tmp_path, local_read="two-step"), None, b"x", [],
                          transport=ollama(seen := [], status=status))
        assert str(err.value) == words and len(seen) == 1


# ------------------------------------------------------------------ local readings wait for the person
def held_site(ctx, monkeypatch, *, way="two-step", confidence=0.98, **settings):
    """sam's My list with two tasks on a printed ticket, and a stand-in local AI that reads both as done,
    `confidence` sure, writing task words no ticket has."""
    ctx, login = site(ctx, local_read=way, **settings)
    sam = login("sam", "sam password")
    sam.post("/list/dump", json={"text": "Feed the cat today\nCall the vet today"})
    label = sam.post("/print/today", json={"dry_run": True}).json()
    reply = json.dumps({"label_code": label["id"], "notes": "", "win": "",
                        "rows": [{"row": m["row"], "task": TASKS[i], "mark": "done", "confidence": confidence}
                                 for i, m in enumerate(label["manifest"])]})
    # "list" answers in words (no confidence: a clear check mark is local_list.CLEAR sure).
    said = "\n".join(f"{TASKS[i]} | check mark" for i, _ in enumerate(label["manifest"]))
    said += f"\nCODE: {label['id']}\nWIN: none\nNOTES: none"
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, reply=reply, said=said))
    return ctx, sam, label, seen


def open_tasks(c) -> list[str]:
    return sorted(t["content"] for t in c.get("/list").json()["tasks"])


@pytest.mark.parametrize("way", local_ai.STRATEGIES)
def test_a_local_reading_waits_for_the_person_however_sure_it_says_it_is(ctx, monkeypatch, caplog, way):
    import logging
    caplog.set_level(logging.DEBUG)
    ctx, sam, label, seen = held_site(ctx, monkeypatch, way=way)
    before = open_tasks(sam)
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec.get("status") != "failed" and rec["label_id"] == label["id"] and rec["read_by"] == "local"
    # 98% sure, and still nothing applied: both wait for Confirm/Skip, exactly as a low-confidence row does.
    assert rec["applied"] == [] and open_tasks(sam) == before == ["Call the vet", "Feed the cat"]
    held = rec["needs_confirmation"]
    sure = local_list.CLEAR if way == "list" else 0.98
    assert [(p["mark"], p["status"], p["confidence"], p["note"]) for p in held] == [("done", "pending", sure, "")] * 2
    assert sam.get("/list").json()["marks_waiting"] == 2
    # The task words the model wrote never reach the read-back, the reply, the events, the logs or the database.
    shown = json.dumps(rec) + json.dumps(sam.get(f"/scan/{rec['id']}").json())
    for word in ("Quetzal", "Zebra", "Walrus"):
        assert word not in shown and word not in dump(ctx.settings.data_dir) and word not in caplog.text
    assert all("task" not in r for r in rec["vision"]["rows"])
    # Confirm applies, Skip leaves it: the same taps as ever.
    first, second = (p["row"] for p in held)
    rec = sam.post(f"/scan/{rec['id']}/confirm", json={"decisions": {str(first): "confirm", str(second): "skip"}}).json()
    assert [p["status"] for p in rec["needs_confirmation"]] == ["applied", "skipped"]
    assert len(open_tasks(sam)) == 1


def test_a_local_reading_picked_for_another_ticket_still_waits(ctx, monkeypatch):
    ctx, sam, label, seen = held_site(ctx, monkeypatch)
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, reply=json.dumps(
        {"label_code": None, "rows": [{"row": 1, "task": "x", "mark": "done", "confidence": 0.99}]})))
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec["label_id"] is None and rec["candidates"]
    rec = sam.post(f"/scan/{rec['id']}/label", json={"label_id": label["id"]}).json()
    assert rec["applied"] == [] and [p["status"] for p in rec["needs_confirmation"]] == ["pending"]


@pytest.mark.parametrize("confidence, applied", [(0.98, 2), (0.6, 0)])
def test_the_owner_can_let_local_readings_apply_by_themselves(ctx, monkeypatch, confidence, applied):
    ctx, sam, label, seen = held_site(ctx, monkeypatch, local_auto_apply=True, confidence=confidence)
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    # NEXTBOX_LOCAL_AUTO_APPLY=1: sure marks apply as the cloud's do; below 0.7 still waits, as ever.
    assert len(rec["applied"]) == applied and len(rec["needs_confirmation"]) == 2 - applied
    assert len(open_tasks(sam)) == 2 - applied


@pytest.mark.parametrize("local, auto, applies", [(False, False, True), (False, True, True), (True, False, False),
                                                  (True, True, True)])
def test_who_read_it_decides_whether_a_sure_mark_waits(ctx, todo, local, auto, applies):
    from nextbox import jobs
    label = jobs.print_today(ctx)
    ctx.settings.local_auto_apply = auto
    rec = scan.scan_photo(ctx, lambda image, media, manifest: ReadBack(
        label_code=label["id"], rows=[{"row": 1, "mark": "done", "confidence": 0.98}], local=local),
        b"img", "image/jpeg")
    assert len(rec["applied"]) == int(applies) and len(rec["needs_confirmation"]) == int(not applies)
    assert (("close", label["manifest"][0]["task_id"]) in todo.calls) == applies
    assert rec.get("read_by") == ("local" if local else "anthropic")
    assert "local" not in rec["vision"]
    if not applies:
        assert rec["needs_confirmation"][0]["status"] == "pending"


# ------------------------------------------------------------------ nextbox snap try --compare
@pytest.mark.parametrize("read_by, auto, applies", [(None, False, False), (None, True, True), ("local", False, False),
                                                    ("anthropic", False, True)])
def test_a_scan_from_before_2_5_picked_for_a_ticket_waits_too(ctx, todo, read_by, auto, applies):
    # A 2.4 scan waiting for its ticket has no read_by: it may have been the local AI's, so its marks wait.
    from nextbox import jobs
    label = jobs.print_today(ctx)
    ctx.settings.local_auto_apply = auto
    rec = scan.scan_photo(ctx, lambda image, media, manifest: ReadBack(
        label_code=None, rows=[{"row": 1, "mark": "done", "confidence": 0.98}]), b"img", "image/jpeg")
    assert rec["label_id"] is None and rec["candidates"]
    with ctx.store.edit_scan(rec["id"]) as old:
        old.pop("read_by", None)
        if read_by:
            old["read_by"] = read_by
    rec = scan.relabel(ctx, rec["id"], label["id"])
    assert len(rec["applied"]) == int(applies) and len(rec["needs_confirmation"]) == int(not applies)
    assert (("close", label["manifest"][0]["task_id"]) in todo.calls) == applies


def test_a_local_reading_tried_again_still_waits(ctx, monkeypatch):
    ctx, sam, label, seen = held_site(ctx, monkeypatch)
    good = local_ai._transport
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, status=500))
    rec = sam.post("/scan", data={"label_id": label["id"]}, files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec["status"] == "failed" and rec["journal_id"]
    before = open_tasks(sam)
    monkeypatch.setattr(local_ai, "_transport", good)
    rec = sam.post(f"/scan/{rec['id']}/retry").json()
    assert "status" not in rec and rec["read_by"] == "local" and rec["label_id"] == label["id"]
    assert rec["applied"] == [] and [p["status"] for p in rec["needs_confirmation"]] == ["pending"] * 2
    assert open_tasks(sam) == before == ["Call the vet", "Feed the cat"]


def test_nextbox_scan_with_the_local_ai_holds_its_marks(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch, NEXTBOX_DRY_RUN="1")
    assert cli.main(["add", "Feed the cat today"]) == 0 and cli.main(["today"]) == 0
    [ticket] = rows(tmp_path, "tickets")
    reply = json.dumps({"label_code": ticket["id"], "notes": "", "win": "",
                        "rows": [{"row": 1, "task": TASKS[0], "mark": "done", "confidence": 0.98}]})
    said = f"{TASKS[0]} | check mark\nCODE: {ticket['id']}\nWIN: none\nNOTES: none"  # list, the default
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([], reply=reply, said=said))
    capsys.readouterr()
    assert cli.main(["scan", str(picture)]) == 0
    out = capsys.readouterr().out
    rec = json.loads(out[:out.rindex("}") + 1])
    assert rec["read_by"] == "local" and rec["label_id"] == ticket["id"] and rec["applied"] == []
    assert [p["status"] for p in rec["needs_confirmation"]] == ["pending"]
    assert f"1 item(s) need you: nextbox confirm {rec['id']}" in out
    assert [t["done_at"] for t in rows(tmp_path, "tasks")] == [None]  # still open


EMPTY_LISTED = LISTED.replace("Notes: Called the bank. [ ] buy stamps\nWin: Finished the taxes", "no notes\nno win")


@pytest.mark.parametrize("notes, win", [("no notes", "no win"), ("No notes.", '"No win"'), ("none", "None")])
def test_two_step_never_keeps_the_words_for_no_notes_or_no_win(tmp_path, notes, win):
    # Call 1 writes "no notes" / "no win" when there are none (LIST_ASK); call 2 may copy them as if handwritten.
    got, _ = read_with(tmp_path, "two-step", reply=json.dumps({**GOOD_WITH_TASKS, "notes": notes, "win": win}),
                       listed=EMPTY_LISTED)
    assert (got.read_back.notes, got.read_back.win) == ("", "") and got.read_back.local is True
    assert got.read_back.rows == ReadBack.model_validate(GOOD).rows and got.tasks == TASKS
    # Handwriting that only starts like them is kept as written.
    kept = {**GOOD_WITH_TASKS, "notes": "No notes from the meeting yet", "win": "no wine today"}
    got, _ = read_with(tmp_path, "two-step", reply=json.dumps(kept))
    assert (got.read_back.notes, got.read_back.win) == (kept["notes"], kept["win"])


def test_two_step_s_words_for_none_keep_no_journal_page_with_journal_mode_off(ctx, monkeypatch):
    ctx, sam, label, seen = held_site(ctx, monkeypatch)
    assert sam.patch("/settings", json={"journal_mode": False}).status_code == 200
    reply = json.dumps({"label_code": label["id"], "notes": "no notes", "win": "no win",
                        "rows": [{"row": 1, "task": TASKS[0], "mark": "done", "confidence": 0.98}]})
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, reply=reply, listed=EMPTY_LISTED))
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec["label_id"] == label["id"] and "journal_id" not in rec
    assert rows(ctx.settings.data_dir, "journal") == [] and rows(ctx.settings.data_dir, "wins") == []


def test_snap_try_compare_reads_every_way_and_changes_nothing(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen))
    assert cli.main(["snap", "try", str(tmp_path / "no-such-photo.jpg")]) == 1  # the CLI's own start first
    capsys.readouterr()
    everything = dump(tmp_path)
    assert cli.main(["snap", "try", str(picture), "--compare", "--marks", "simple"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"Reading the photo 5 ways with the local AI ({MODEL} at http://127.0.0.1:11434): "
                             "list, direct, rows, two-step, think. NEXTBOX_LOCAL_READ is list.")
    heads = [line.split(":")[0] for line in out if line.endswith(" seconds")]
    assert heads == ["list", "direct", "rows", "two-step", "think"]
    assert out.count("  Ticket code: 261216-AB12") == 5
    assert out.count("  Row 1: Quetzal invoice — done, 80% sure") == 1  # list: its words, read in code
    assert out.count("  Row 3: Walrus dentist — note, 40% sure, looks circled") == 1
    assert out.count("  Row 1: done, 93% sure") == 2  # direct and think: no task words
    assert out.count("  Row 1: Quetzal invoice — done, 93% sure") == 2  # rows and two-step
    assert out.count("  Row 3: Walrus dentist — no mark, 60% sure, looks circled") == 2
    assert out[-1] == cli.NOTHING_CHANGED and "Called the bank." not in "\n".join(out)
    assert not any("Raw reply" in line for line in out)  # only with --raw
    sent = bodies(seen)
    assert len(sent) == 6 and [b["think"] for b in sent] == [False, False, False, False, False, True]
    assert [has_image(b) for b in sent] == [True, True, True, True, False, True]
    assert ["format" in b for b in sent] == [False, True, True, False, True, True]
    assert dump(tmp_path) == everything and rows(tmp_path, "events") == []


def test_snap_try_compare_says_when_one_way_fails_and_goes_on(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch)
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([], reply="{ the notes: secret"))
    assert cli.main(["snap", "try", str(picture), "--compare"]) == 1  # every way failed: the list is still words
    out = capsys.readouterr().out
    for way in local_ai.STRATEGIES:
        assert f"{way}: {local_ai.BAD_REPLY}" in out
    assert "secret" not in out and "Traceback" not in out
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([], listed=""))  # only two-step's list is empty
    assert cli.main(["snap", "try", str(picture), "--compare"]) == 0
    out = capsys.readouterr().out
    assert f"two-step: {local_ai.BAD_REPLY}" in out and "direct: " in out and "think: " in out


def test_snap_try_with_cloud_needs_a_key_and_says_the_photo_goes_to_anthropic(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen))
    assert cli.main(["snap", "try", str(picture), "--compare", "--with-cloud"]) == 1
    assert capsys.readouterr().err.strip() == cli.WITH_CLOUD_NO_KEY and seen == []
    assert cli.main(["snap", "try", str(picture), "--with-cloud"]) == 1  # only with --compare
    assert "--compare" in capsys.readouterr().err and seen == []

    class Messages:
        def parse(self, **kw):
            sent.append(kw)
            parsed = kw["output_format"].model_validate_json(json.dumps(GOOD))
            return SimpleNamespace(stop_reason="end_turn", parsed_output=parsed)
    sent: list = []
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=Messages()))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    assert cli.main(["snap", "try", str(picture), "--compare", "--with-cloud"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == cli.WITH_CLOUD_SENDS.format(model="claude-sonnet-5-5")  # first, before anything is read
    assert any(line.startswith("cloud (claude-sonnet-5-5): ") for line in out) and len(sent) == 1
    assert sent[0]["messages"][0]["content"][1]["text"] == build_prompt(effective(None), [])  # the cloud as ever
    assert rows(tmp_path, "scans") == [] and rows(tmp_path, "events") == []


@pytest.mark.parametrize("args", [["--compare"], ["--compare", "--with-cloud"]])
def test_snap_try_compare_refuses_when_hosted(tmp_path, monkeypatch, capsys, args):
    picture = snap_env(tmp_path, monkeypatch, NEXTBOX_HOSTED="1")
    seen: list = []
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen))
    assert cli.main(["snap", "try", str(picture), *args]) == 1
    assert capsys.readouterr().err.strip() == cli.SNAP_TRY_HOSTED and seen == []


def test_snap_try_with_direct_shows_no_task_words(tmp_path, monkeypatch, capsys):
    picture = snap_env(tmp_path, monkeypatch, NEXTBOX_LOCAL_READ="direct")
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([]))
    assert cli.main(["snap", "try", str(picture), "--marks", "simple"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1].startswith("Way of reading: direct ") and "Row 1: done, 93% sure" in out
    monkeypatch.setenv("NEXTBOX_LOCAL_READ", "sideways")
    assert cli.main(["snap", "try", str(picture)]) == 1
    assert capsys.readouterr().err.strip() == local_ai.UNKNOWN_READ


# ------------------------------------------------------------------ "list": one plain question, read in code
# The owner's own photo (2.5.0, qwen3.5:9b on an RTX 5080): a daily label with two calendar events and no boxes
# ("Trash & recycling pickup", "Farrier visit Barn"), then Team standup ✗, Dentist cleaning ✓, Send invoice → and six
# ✓. A plain chat asking "the task name and the mark in its box" read every mark right. Its answer ended with the
# table below, verbatim; the two lists before it (the first wrong, then "Wait — let's re-examine") are written
# from the owner's description of that answer.
OWNER_REPLY = """Here are the task rows from top to bottom:

1. **Trash & recycling pickup** → *no box*
2. **Team standup** → *check mark*
3. **Dentist cleaning** → *check mark*
4. **Farrier visit Barn** → *no box*
5. **! Send invoice to Harbor Supply** → *empty*
6. **Pick up prescription** → *check mark*
7. **! Renew vehicle registration overdue 2d** → *check mark*
8. **! Pay water bill overdue 1d** → *other: up arrow*
9. **Schedule car inspection moved 3x** → *check mark*
10. **Research replacement filters...** → *check mark*
11. **Water the garden beds** → *check mark*

Wait — let's re-examine the boxes on the right more carefully.

1. **Trash & recycling pickup** → *no box*
2. **Team standup** → *X*
3. **Dentist cleaning** → *✓*
4. **Farrier visit Barn** → *empty*
5. **! Send invoice to Harbor Supply** → *arrow*
6. **Pick up prescription** → *✓*
7. **! Renew vehicle registration overdue 2d** → *✓*
8. **! Pay water bill overdue 1d** → *✓*
9. **Schedule car inspection moved 3x** → *✓*
10. **Research replacement filters...** → *✓*
11. **Water the garden beds** → *✓*

| Task Name | Mark |
|-----------|------|
| Trash & recycling pickup | no box |
| Team standup | X |
| Dentist cleaning | ✓ |
| Farrier visit Barn | empty |
| ! Send invoice to Harbor Supply | arrow |
| Pick up prescription | ✓ |
| ! Renew vehicle registration overdue 2d | ✓ |
| ! Pay water bill overdue 1d | ✓ |
| Schedule car inspection moved 3x | ✓ |
| Research replacement filters... | ✓ |
| Water the garden beds | ✓ |
"""
OWNER_TASKS = ["Team standup", "Dentist cleaning", "Farrier visit Barn", "! Send invoice to Harbor Supply",
               "Pick up prescription", "! Renew vehicle registration overdue 2d", "! Pay water bill overdue 1d",
               "Schedule car inspection moved 3x", "Research replacement filters...", "Water the garden beds"]
# The same label answered in the asked-for shape, both calendar events as "no box" (as they are on the label).
OWNER_SAID = """Trash & recycling pickup | no box
Team standup | X
Dentist cleaning | check mark
Farrier visit Barn | no box
! Send invoice to Harbor Supply | arrow
Pick up prescription | check mark
! Renew vehicle registration overdue 2d | check mark
! Pay water bill overdue 1d | check mark
Schedule car inspection moved 3x | check mark
Research replacement filters for the upstairs HVAC unit and | check mark
Water the garden beds | check mark
CODE: 260929-X5C8
WIN: none
NOTES: none"""


def marks_of(parsed) -> list[tuple]:
    return [(r.row, r.mark, r.which, r.confidence, r.note) for r in parsed.rows]


def test_list_reads_the_owners_answer_from_its_last_table(tmp_path):
    got = local_list.parse(OWNER_REPLY, None)
    # The LAST complete list wins (the first said ✓ for the ✗ and missed the arrow). "no box" rows are left out and
    # the rest numbered 1, 2, 3... as the ticket numbers its rows. Farrier visit is "empty" in that table (on the
    # label it has no box): the parser trusts the model's words, so it's a row, with no mark.
    assert [(r.row, r.mark) for r in got.rows] == [
        (1, "drop"), (2, "done"), (3, "none"), (4, "tomorrow"), (5, "done"), (6, "done"), (7, "done"), (8, "done"),
        (9, "done"), (10, "done")]
    assert got.tasks == OWNER_TASKS
    assert {(r.which, r.confidence, r.note) for r in got.rows} == {(0, local_list.CLEAR, "")}
    assert (got.label_code, got.notes, got.win) == (None, "", "")
    # Through read(): one call, a ReadBack marked local, the task words beside it.
    reading, [body] = read_with(tmp_path, "list", said=OWNER_REPLY)
    assert reading.read_back.local is True and reading.tasks == OWNER_TASKS and "format" not in body
    assert [r.mark for r in reading.read_back.rows] == [r.mark for r in got.rows]


def test_list_leaves_out_both_calendar_rows_when_the_model_says_no_box(tmp_path):
    got = local_list.parse(OWNER_SAID, None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "drop"), (2, "done"), (3, "tomorrow")] + [
        (n, "done") for n in range(4, 10)]
    assert got.tasks[0] == "Team standup" and got.tasks[2] == "! Send invoice to Harbor Supply" and len(got.tasks) == 9
    assert (got.label_code, got.notes, got.win, got.shaped) == ("260929-X5C8", "", "", True)


def test_list_rows_are_numbered_as_the_tickets_manifest_numbers_them(ctx, monkeypatch):
    # A calendar event (no box) above the tasks is not on the manifest, so the boxes are rows 1 and 2.
    ctx, sam, label, seen = held_site(ctx, monkeypatch, way="list")
    assert [m["content"] for m in label["manifest"]] == ["Feed the cat", "Call the vet"]
    said = (f"Dentist (calendar) | no box\nFeed the cat | arrow\nCall the vet | X\nCODE: {label['id']}\nWIN: none\n"
            "NOTES: none")
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, said=said))
    rec = sam.post("/scan", data={"label_id": label["id"]},
                   files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec["label_id"] == label["id"] and rec["read_by"] == "local" and rec["applied"] == []
    assert [(p["row"], p["content"], p["mark"], p["status"]) for p in rec["needs_confirmation"]] == [
        (1, "Feed the cat", "tomorrow", "pending"), (2, "Call the vet", "drop", "pending")]
    body = bodies(seen)[-1]
    assert "1. Feed the cat\n2. Call the vet" in body["messages"][0]["content"]  # the ticket's rows, when known


@pytest.mark.parametrize("reply", [
    "| # | Task | Mark |\n|---|---|---|\n| 1 | **Team standup** | **X** |\n| 2 | *Dentist cleaning* | ✔ |\n"
    "| 3 | Send invoice | → |\n| 4 | Pay water bill | other: up arrow |",
    "1. **Team standup** → *X*\n2. Dentist cleaning → tick\n3. Send invoice → →\n4. Pay water bill → ↑",
    "- Team standup - cross\n- Dentist cleaning: check\n- Send invoice — arrow pointing at the box\n"
    "- Pay water bill: up arrow",
    "Team standup | struck through\nDentist cleaning | V\nSend invoice | right arrow\nPay water bill | other: up arrow",
    "Row 1: Team standup | X\nRow 2: Dentist cleaning | check mark\nRow 3: Send invoice | arrow\n"
    "Row 4: Pay water bill | up arrow",
    "Wait → let's look at the boxes again.\nTeam standup → X\nDentist cleaning → ✓\nSend invoice → arrow\n"
    "Pay water bill → other: up arrow",
])
def test_list_reads_tables_numbered_and_bulleted_lines(reply):
    got = local_list.parse(reply, None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "drop"), (2, "done"), (3, "tomorrow"), (4, "note")]
    assert got.tasks == ["Team standup", "Dentist cleaning", "Send invoice", "Pay water bill"]
    up = got.rows[3]
    assert up.note == "up arrow" and up.confidence == local_list.UNSURE < 0.5  # never a move, never sure


def test_an_odd_mark_from_list_changes_nothing_and_is_named(ctx, todo):
    from nextbox import jobs
    label = jobs.print_today(ctx)
    got = local_list.parse(f"{label['manifest'][0]['content']} | other: up arrow\nCODE: {label['id']}", None)
    rec = scan.scan_photo(ctx, lambda image, media, manifest: ReadBack(
        label_code=got.label_code, rows=got.rows, local=True), b"img", "image/jpeg")
    assert rec["applied"] == [] and rec["needs_confirmation"] == []
    assert [(i["row"], i["mark"], i["reason"], i["note"]) for i in rec["ignored"]] == [
        (1, "note", scan.UNCLEAR, "up arrow")]
    assert todo.calls == [] or all(c[0] not in ("close", "delete", "update") for c in todo.calls)


def test_list_takes_the_last_complete_block_when_it_repeats_itself():
    again = ("Team standup | check mark\nDentist | check mark\nSend invoice | empty\n\n"
             "Team standup | X\nDentist | check mark\nSend invoice | arrow\nCODE: 260929-X5C8")
    assert [r.mark for r in local_list.parse(again, None).rows] == ["drop", "done", "tomorrow"]
    # Cut off part way through its second go (it ran out of words): the first, complete one is used.
    cut = "1. Team standup → X\n2. Dentist → check mark\n3. Send invoice → arrow\n\n1. Team standup → X\n2. Dentist"
    got = local_list.parse(cut, None)
    assert [r.mark for r in got.rows] == ["drop", "done", "tomorrow"] and got.tasks[2] == "Send invoice"


def test_list_reads_the_code_notes_and_win_and_a_printed_row_number():
    reply = ("**Water plants** | check mark | 3\nFeed cat | empty | 4\n"
             "**CODE:** #260930-x5c8\nWIN: Ran 5k\nNOTES:\nCalled the bank.\n[ ] buy stamps | soon")
    got = local_list.parse(reply, None)
    assert [(r.row, r.mark) for r in got.rows] == [(3, "done"), (4, "none")]  # stickers 3 and 4
    assert (got.label_code, got.win, got.notes) == ("260930-X5C8", "Ran 5k", "Called the bank.\n[ ] buy stamps | soon")
    # A photo with notes and no label: no rows and no code, still an answer in the asked-for shape.
    got = local_list.parse("CODE: none\nWIN: none\nNOTES:\nMilk\neggs", None)
    assert (got.rows, got.label_code, got.notes, got.shaped) == ([], None, "Milk\neggs", True)
    got = local_list.parse("CODE: none\nWIN: No win.\nNOTES: No notes", None)
    assert (got.notes, got.win) == ("", "")


@pytest.mark.parametrize("reply", ["I can't see a label in this photo.", "not json at all", "{ the notes: secret",
                                   "Sorry — I cannot help with that.", "", "   "])
def test_a_list_answer_with_nothing_in_it_is_one_plain_sentence(tmp_path, reply):
    with pytest.raises(ReadBackFailed) as err:
        read_with(tmp_path, "list", said=reply)
    assert str(err.value) == local_ai.BAD_REPLY
    assert err.value.__suppress_context__ or err.value.__context__ is None  # never chained to what quoted it
    assert "secret" not in str(err.value)


def test_list_is_one_call_with_the_photo_no_format_and_no_thinking(tmp_path):
    manifest = [{"row": 1, "content": "Water the plants"}]
    (got, [body]) = read_with(tmp_path, "list", None, manifest)
    assert body == local_ai.plain_body(MODEL, None, b"jpeg bytes", manifest)
    assert has_image(body) and "format" not in body and body["think"] is False and body["stream"] is False
    assert body["options"]["temperature"] == 0 and body["messages"][0]["images"] == ["anBlZyBieXRlcw=="]
    prompt = body["messages"][0]["content"]
    assert prompt == local_list.list_prompt(None, manifest)
    # build_prompt's rules where they still apply: the code, the notes word for word, the win, no handwriting in a mark.
    for words in ("code printed after '#' along the bottom edge", "[unclear]", '"[ ] "', "Today's win:",
                  "Never copy handwritten", "SCHEDULE", "Also waiting", "tiny steps", "1. Water the plants",
                  "task name | mark", "check mark", "X", "arrow", "empty", "no box", "other:", "CODE:", "WIN:",
                  "NOTES:", "next to the box counts"):
        assert words in prompt, words
    assert "JSON" not in prompt and "confidence" not in prompt
    assert got.read_back.model_dump() == ReadBack.model_validate(GOOD_SAID).model_dump()
    assert got.tasks == TASKS and got.read_back.local is True


def test_list_reads_custom_marks_by_their_own_names(tmp_path):
    marks = effective({"mark_style": "bullet_journal"})  # × done, > migrate, / started (a note), struck = drop
    prompt = local_list.list_prompt(marks, [])
    for line in ("- X: a cross (× or X) over the box", "- >: a > (an arrow head pointing right)",
                 "- slash: a single slash (/) through the box", "- struck through: a line struck through the task"):
        assert line in prompt, line
    said = "A | X\nB | >\nC | slash\nD | struck through\nE | check mark\nF | empty\nCODE: none"
    (got, [body]) = read_with(tmp_path, "list", marks, said=said)
    assert "format" not in body
    assert [(r.mark, r.which) for r in got.read_back.rows] == [
        ("done", 1), ("tomorrow", 2), ("note", 3), ("drop", 4), ("note", scan.NOT_THEIRS), ("none", 0)]
    assert got.read_back.rows[4].confidence == local_list.UNSURE  # a ✓ isn't one of theirs
    planner = effective({"mark_style": "planner"})
    rows_ = local_list.parse("A | D\nB | dot\nC | X\nD | arrow", planner).rows
    assert [(r.mark, r.which) for r in rows_] == [("note", 5), ("note", 4), ("drop", 3), ("tomorrow", 2)]


def test_list_with_marks_that_would_read_the_same_reads_two_step(tmp_path):
    alike = [{"symbol": "✓", "meaning": "done", "action": "done"}, {"symbol": "√", "meaning": "half", "action": "note"}]
    assert local_list.mark_names(alike) is None
    reply = json.dumps({**GOOD_WITH_TASKS, "rows": [{"row": 1, "task": "A", "mark": "done", "which": 1,
                                                     "confidence": 0.9}]})
    (got, sent) = read_with(tmp_path, "list", alike, reply=reply)
    assert len(sent) == 2 and has_image(sent[0]) and "format" in sent[1]  # two-step's two calls
    assert got.read_back.local is True


def test_list_readings_are_held_and_its_words_go_nowhere(ctx, monkeypatch, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    ctx, sam, label, seen = held_site(ctx, monkeypatch, way="list")
    secret = "Zanzibar"
    said = (f"Quetzal feeding | check mark\nZebra vet | check mark\nCODE: {label['id']}\nWIN: {secret} win\n"
            f"NOTES:\n{secret} notes")
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama(seen, said=said))
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    assert rec["read_by"] == "local" and rec["applied"] == [] and len(rec["needs_confirmation"]) == 2
    assert all(p["status"] == "pending" for p in rec["needs_confirmation"])
    assert open_tasks(sam) == ["Call the vet", "Feed the cat"]
    assert "Quetzal" not in json.dumps(rec) and "check mark" not in json.dumps(rec)
    shown = json.dumps(rows(ctx.settings.data_dir, "events")) + json.dumps(rows(ctx.settings.data_dir, "scans"))
    for word in ("Quetzal", "Zebra", secret, "check mark"):
        assert word not in shown and word not in caplog.text
    # The notes and the win go only to the person's own journal page, as ever.
    [page] = rows(ctx.settings.data_dir, "journal")
    assert secret in json.dumps(page, default=str)


def test_list_readings_apply_by_themselves_only_when_the_owner_says(ctx, monkeypatch):
    ctx, sam, label, seen = held_site(ctx, monkeypatch, way="list", local_auto_apply=True)
    rec = sam.post("/scan", files={"photo": ("p.jpg", tiny_jpeg(), "image/jpeg")}).json()
    # A clear check mark is 80% sure: with NEXTBOX_LOCAL_AUTO_APPLY=1 it applies like a sure cloud mark.
    assert len(rec["applied"]) == 2 and rec["needs_confirmation"] == [] and open_tasks(sam) == []


def test_snap_try_raw_prints_each_reply_on_the_screen_only(tmp_path, monkeypatch, capsys, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    picture = snap_env(tmp_path, monkeypatch)
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([]))
    assert cli.main(["snap", "try", str(tmp_path / "no-such-photo.jpg")]) == 1
    capsys.readouterr()
    everything = dump(tmp_path)
    assert cli.main(["snap", "try", str(picture), "--raw"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "Row 1: Quetzal invoice — done, 80% sure" in out
    at = out.index("Raw reply:")
    assert out[at + 1:at + 4] == ["  | Quetzal invoice | check mark", "  | Zebra feeding | arrow",
                                  "  | Walrus dentist | other: circled"]
    assert out[-1] == cli.NOTHING_CHANGED
    # A reply Next Box can't use: its one sentence, then the reply itself, so the owner can paste it.
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([], said="I see a cat."))
    assert cli.main(["snap", "try", str(picture), "--raw"]) == 1
    said = capsys.readouterr()
    assert said.err.strip() == local_ai.BAD_REPLY and "  | I see a cat." in said.out.splitlines()
    # --compare --raw: each way's replies after its rows (two-step's two).
    monkeypatch.setattr(local_ai, "_transport", lambda: ollama([]))
    assert cli.main(["snap", "try", str(picture), "--compare", "--raw"]) == 0
    out = capsys.readouterr().out
    assert out.count("  Raw reply:") == 4 and out.count("  Raw reply 1 of 2:") == 1
    assert "  Raw reply 2 of 2:" in out
    assert dump(tmp_path) == everything and rows(tmp_path, "events") == [] and rows(tmp_path, "scans") == []
    assert "Quetzal" not in caplog.text and "I see a cat" not in caplog.text


# ------------------------------------------------------------------ "list": review fixes (2.5.1)
def rows_of(reply, marks=None, manifest=None) -> list[tuple]:
    return [(r.row, r.mark) for r in local_list.parse(reply, marks, manifest).rows]


THREE = [{"row": 1, "content": "Team standup"}, {"row": 2, "content": "Dentist cleaning"},
         {"row": 3, "content": "Pay water bill"}]


@pytest.mark.parametrize("reply, manifest, want", [
    # A row it can't read keeps the rows after it on their own tasks: its list numbers, or the ticket's words.
    ("1. Team standup → ✓\nDentist ??? \n3. Pay bill → X", None, [(1, "done"), (3, "drop")]),
    ("1. Team standup → ✓\n2. ??? → empty\n3. Pay water bill → X", THREE, [(1, "done"), (2, "none"), (3, "drop")]),
    # A row read again after its list corrects that row, never the 6th.
    ("1. A → ✓\n2. B → ✓\n3. C → ✓\n4. D → empty\n5. E → X\nWait, row 3 looks wrong…\n3. C → empty", None,
     [(1, "done"), (2, "done"), (3, "none"), (4, "none"), (5, "drop")]),
    # The label's key is never a row.
    ("✓ done | check mark\n→ move | arrow\n✗ drop | X\nTeam standup | ✓\nDentist | empty\nPay bill | X", None,
     [(1, "done"), (2, "none"), (3, "drop")]),
    ("1. ✓ done → check mark\n2. → move → arrow\n3. ✗ drop → X\n4. Team standup → ✓\n5. Dentist → X", None,
     [(1, "done"), (2, "drop")]),
    # SCHEDULE events it called "empty" (not "no box") are not on the ticket: its words line the rows up.
    ("Trash pickup | empty\nTeam standup | ✓\nDentist cleaning | empty\nFarrier visit | empty\nPay water bill | X",
     THREE, [(1, "done"), (2, "none"), (3, "drop")]),
    # Words that match no row on the ticket at all say nothing: numbered top to bottom as before.
    ("Quetzal | ✓\nZebra | X", THREE, [(1, "done"), (2, "drop")]),
])
def test_list_rows_stay_on_their_own_tasks(reply, manifest, want):
    assert rows_of(reply, None, manifest) == want


def test_list_lines_rows_up_with_the_ticket_through_read(tmp_path):
    said = "Trash pickup | empty\nTeam standup | ✓\nFarrier visit | ✓\nDentist cleaning | arrow\nPay water bill | X"
    got, _ = read_with(tmp_path, "list", None, THREE, said=said)
    assert [(r.row, r.mark) for r in got.read_back.rows] == [(1, "done"), (2, "tomorrow"), (3, "drop")]


@pytest.mark.parametrize("extra", ["Notes", "Confidence", "Row number"])
def test_a_table_header_with_another_column_is_never_a_row(extra):
    cells = {"Notes": ("", "faint"), "Confidence": ("high", "90%"), "Row number": ("1", "2")}[extra]
    reply = (f"| Task | Mark | {extra} |\n|---|---|---|\n| Team standup | ✓ | {cells[0]} |\n"
             f"| Dentist | X | {cells[1]} |")
    got = local_list.parse(reply, None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "done"), (2, "drop")] and got.tasks == ["Team standup", "Dentist"]


@pytest.mark.parametrize("reply", [
    "Team standup: ✓\nDentist: X", "Team standup — ✓\nDentist — X", "Team standup - check mark\nDentist - X",
    "**Team standup**: ✓\n**Dentist**: X", "1. Team standup\n   Mark: ✓\n2. Dentist\n   Mark: X",
])
def test_list_reads_plain_lines_with_a_colon_or_dash(reply):
    got = local_list.parse(reply + "\nCODE: 260929-X5C8", None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "done"), (2, "drop")] and got.tasks == ["Team standup", "Dentist"]


def test_list_never_reads_its_prose_as_rows():
    reply = ("Here are the rows:\nWait — let's look again.\nNote: row 2 might be a faint check.\nMark: empty\n"
             "Team standup | ✓\nCODE: 260929-X5C8")
    assert rows_of(reply) == [(1, "done")]


@pytest.mark.parametrize("reply, notes", [
    ("Team standup | ✓\nCODE: 260929-X5C8\nWIN: none\nNOTES: none\nNote: row 2 was hard to read, it might be a "
     "faint check.", ""),
    ("Team standup | ✓\nCODE: 260929-X5C8\nNOTES:\nbuy milk\n\nI hope this helps! Let me know if you need more.",
     "buy milk"),
    ("Team standup | ✓\nNOTES:\nbuy milk\nNote: row 2 was hard to read", "buy milk"),
])
def test_the_models_own_remarks_are_never_kept_as_notes(reply, notes):
    got = local_list.parse(reply, None)
    assert got.notes == notes and [(r.row, r.mark) for r in got.rows] == [(1, "done")]


def test_a_leading_note_from_the_model_keeps_the_rows():
    got = local_list.parse("Note: the photo is a bit blurry.\nTeam standup | ✓\nDentist | X\nCODE: 260929-X5C8", None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "done"), (2, "drop")] and got.notes == ""


def test_a_separator_inside_a_task_never_changes_its_mark():
    got = local_list.parse("1. Move → garage → empty\n2. B → ✓", None)
    assert [(r.row, r.mark) for r in got.rows] == [(1, "none"), (2, "done")]
    got = local_list.parse("Fix X-ray | billing | ✓\nB | X", None)
    assert [(r.row, r.mark, r.note) for r in got.rows] == [(1, "done", ""), (2, "drop", "")]


@pytest.mark.parametrize("words", ["not crossed", "no X", "x?", "maybe a check", "check mark? maybe",
                                   "partially checked", "faint check mark", "a v-shaped tick"])
def test_hedged_or_negated_mark_words_are_unclear(words):
    [row] = local_list.parse(f"A | {words}", None).rows
    assert (row.mark, row.confidence, row.note) == ("note", local_list.UNSURE, "unclear")


def test_words_for_none_are_none():
    got = local_list.parse("A | ✓\nCODE: unclear\nWIN: (nothing written)\nNOTES: (none)", None)
    assert (got.label_code, got.win, got.notes) == (None, "", "")
    assert local_list.parse("A | ✓\nCODE: illegible.", None).label_code is None
    assert local_list.parse("A | ✓\nCODE: MESR", None).label_code == "MESR"  # its last 4 still find a ticket


def test_with_no_code_line_task_words_are_never_the_code():
    assert local_list.parse("Call 555123-ABCD about invoice | ✓", None).label_code is None
    assert local_list.parse("Team | ✓\nThe code is #260929-X5C8.", None).label_code == "260929-X5C8"


def test_a_row_with_no_printed_number_never_takes_another_rows():
    got = local_list.parse("Water plants | ✓ | 3\nPay bill | empty | 1\nCall mom | X", None)
    assert sorted((r.row, r.mark) for r in got.rows) == [(1, "none"), (2, "drop"), (3, "done")]


@pytest.mark.parametrize("style", ["bullet_journal", "planner"])
def test_an_odd_mark_is_never_one_of_their_notes(style):
    marks = effective({"mark_style": style})
    [row] = local_list.parse("A | other: circle", marks).rows
    assert scan._resolve(row.model_dump(), marks) == ("note", None, False)  # unclear: changes nothing, named
