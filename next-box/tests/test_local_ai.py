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
from nextbox import cli, doctor, local_ai, scan, server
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


def local_settings(tmp_path, **kw) -> Settings:
    values = dict(data_dir=tmp_path, dry_run=True, ai="local", local_vision_model=MODEL,
                  local_ai_url="http://127.0.0.1:11434")
    return Settings(**{**values, **kw})


def ollama(seen: list, reply=None, status=200, tags=(MODEL,)):
    """A stand-in Ollama: answers /api/chat with `reply` (JSON text in message.content) and /api/tags with `tags`."""
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in tags]})
        if status != 200:
            return httpx.Response(status, json={"error": f'model "{MODEL}" not found, try pulling it first'})
        content = json.dumps(GOOD) if reply is None else reply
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
    fn = local_ai.local_vision(local_settings(tmp_path), marks, transport=ollama(seen))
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
    assert isinstance(local, ReadBack) and local == cloud
    assert local.model_dump() == ReadBack.model_validate(GOOD).model_dump()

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
    local_ai.local_vision(local_settings(tmp_path), marks, transport=ollama(seen))(b"x", "image/jpeg", manifest)
    content = json.loads(seen[0].content)["messages"][0]["content"]
    assert content == build_prompt(marks, manifest)
    # Not a copy of the prompt: the module has none of its words.
    assert "printed to-do label" not in Path(local_ai.__file__).read_text()


@pytest.mark.parametrize("reply", ["not json at all", json.dumps({"rows": "nope"}),
                                   json.dumps({**GOOD, "rows": [{"row": 1, "mark": "eaten", "confidence": 1}]})])
def test_a_bad_reply_is_one_plain_sentence_that_never_quotes_it(tmp_path, reply):
    fn = local_ai.local_vision(local_settings(tmp_path), None, transport=ollama([], reply=reply))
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
    assert [r["mark"] for r in rec["vision"]["rows"]] == ["done", "tomorrow", "none"]
    assert [r.url.path for r in seen] == ["/api/chat"]
    # Nothing sent or read is in the event log.
    logged = json.dumps(rows(ctx.settings.data_dir, "events"))
    assert "Called the bank" not in logged and "printed to-do label" not in logged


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
    assert "Row 1: done, 93% sure" in out and "Row 2: move to tomorrow, 81% sure" in out
    assert "Row 3: no mark, 60% sure, looks circled" in out
    assert out[out.index("Notes:") + 1:out.index("Notes:") + 3] == ["  Called the bank.", "  [ ] buy stamps"]
    assert "Win: Finished the taxes" in out
    assert out[-1] == "Nothing was changed: no task, journal page or read-back was saved."
    # Nothing changed or kept: no tasks, read-backs, journal pages, wins, tickets or events.
    after = {t: rows(tmp_path, t) for t in before}
    assert after == before and all(after[t] == [] for t in ("tasks", "scans", "journal", "events"))
    assert dump(tmp_path) == everything  # every table, not only those six
    assert files() == on_disk  # and no file was written or changed
    assert json.loads(seen[0].content)["messages"][0]["content"] == build_prompt(effective(None), [])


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
                  "Hosted refuses it", "The AI helpers (§27) stay"):
        assert words in section, words
    assert "`coach.py` is unchanged" in spec.split("## 27.")[1].split("\n## ")[0]
    readme = (PROJECT_DIR / "README.md").read_text()
    assert "## Snap with a local AI (photos read at home)" in readme and "nextbox snap try" in readme
