"""Print Helper v1: `nextbox helper find` and `nextbox helper test` (nextbox/helper.py). No network, no real print."""
import os

import pytest

from nextbox import discover, helper, printer
from nextbox.cli import main
from nextbox.discover import Found


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.delenv("NEXTBOX_DRY_RUN", raising=False)
    monkeypatch.delenv("NEXTBOX_HOSTED", raising=False)
    return tmp_path


def _found(monkeypatch, printers):
    monkeypatch.setattr(discover, "find", lambda limit=None: (printers, "zeroconf"))


def _sent(monkeypatch):
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    return sent


BROTHER = Found(address="192.168.1.50", host="BRW5413795FE5CF.local", name="Brother QL-1110NWB",
                model="QL-1110NWB", driver="brother_ql", brother_model="QL-1110NWB")


def test_find_lists_each_label_printer_with_model_and_address(env, monkeypatch, capsys):
    _found(monkeypatch, [BROTHER, Found(address="192.168.1.77", model="Office Laser", driver=None)])
    assert main(["helper", "find"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == ["QL-1110NWB, address 192.168.1.50"]  # the regular printer isn't a label printer


def test_find_with_none_found_says_so_in_one_sentence(env, monkeypatch, capsys):
    _found(monkeypatch, [])
    assert main(["helper", "find"]) == 1
    err = capsys.readouterr().err
    assert "No label printer was found" in err and "Traceback" not in err


def test_find_when_the_search_cannot_run_gives_one_sentence(env, monkeypatch, capsys):
    def broken(limit=None):
        raise discover.FindError("Next Box couldn't search the network just now. Type the printer's address instead.")
    monkeypatch.setattr(discover, "find", broken)
    assert main(["helper", "find"]) == 1
    assert "couldn't search the network" in capsys.readouterr().err


def test_test_without_the_phrase_prints_nothing(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda prompt="": "yes please")
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB"]) == 1
    assert sent == []
    assert "Nothing was printed" in capsys.readouterr().err


def test_test_with_no_terminal_to_answer_prints_nothing(env, monkeypatch):
    sent = _sent(monkeypatch)

    def no_input(prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", no_input)
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB"]) == 1
    assert sent == []


def test_test_with_the_typed_phrase_sends_one_label(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": " print it ")
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB"]) == 0
    assert len(sent) == 1 and sent[0].address == "192.168.1.50" and sent[0].model == "QL-1110NWB"
    assert "Sent one test label to 192.168.1.50" in capsys.readouterr().out


def test_yes_print_it_flag_sends_one_label_without_asking(env, monkeypatch):
    sent = _sent(monkeypatch)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)

    def must_not_ask(prompt=""):
        raise AssertionError("asked")
    monkeypatch.setattr("builtins.input", must_not_ask)
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "brother_ql", "--yes-print-it"]) == 0
    assert len(sent) == 1 and sent[0].driver == "brother_ql"


def test_unreachable_address_gives_one_sentence_and_exit_1(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: False)
    assert main(["helper", "test", "--address", "192.168.1.99", "--model", "QL-1110NWB", "--yes-print-it"]) == 1
    assert sent == []
    err = capsys.readouterr().err
    assert "Couldn't reach a printer at 192.168.1.99" in err and "Traceback" not in err


def test_a_bad_address_or_model_is_one_sentence(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    assert main(["helper", "test", "--address", "not an address!!", "--model", "QL-1110NWB", "--yes-print-it"]) == 1
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-9999", "--yes-print-it"]) == 1
    assert sent == []
    assert "Next Box doesn't know the model 'QL-9999'" in capsys.readouterr().err


def test_dry_run_renders_but_never_sends(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    assert main(["--dry-run", "helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB",
                 "--yes-print-it"]) == 0
    assert sent == []
    assert "nothing was sent" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [
    ["helper", "find"],
    ["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB", "--yes-print-it"],
])
def test_hosted_refuses_both_commands(env, monkeypatch, capsys, argv):
    monkeypatch.setenv("NEXTBOX_HOSTED", "1")
    sent = _sent(monkeypatch)

    def must_not_search(limit=None):
        raise AssertionError("searched the network on a hosted Next Box")

    def must_not_probe(target, timeout=2.0):
        raise AssertionError("probed a printer address on a hosted Next Box")
    monkeypatch.setattr(discover, "find", must_not_search)
    monkeypatch.setattr(printer, "is_reachable", must_not_probe)
    assert main(argv) == 1
    assert sent == []
    assert "hosted" in capsys.readouterr().err


@pytest.mark.parametrize("failure", [ImportError("No module named brother_ql"), KeyError("ql")])
def test_a_send_failure_of_any_kind_is_one_sentence(env, monkeypatch, capsys, failure):
    def broken_send(img, cfg):
        raise failure
    monkeypatch.setattr(printer, "_send_raster", broken_send)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB", "--yes-print-it"]) == 1
    err = capsys.readouterr().err
    assert "didn't take the label" in err and "Traceback" not in err


def test_a_render_failure_of_any_kind_is_one_sentence(env, monkeypatch, capsys):
    sent = _sent(monkeypatch)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)

    def broken_render(*args, **kwargs):
        raise KeyError("font")
    monkeypatch.setattr("nextbox.render.render_label", broken_render)
    assert main(["helper", "test", "--address", "192.168.1.50", "--model", "QL-1110NWB", "--yes-print-it"]) == 1
    assert sent == []
    err = capsys.readouterr().err
    assert "didn't take the label" in err and "Traceback" not in err


@pytest.mark.parametrize("failure", [OSError("no avahi-browse"), RuntimeError("zeroconf closed")])
def test_find_with_an_unwrapped_search_error_is_one_sentence(env, monkeypatch, capsys, failure):
    def broken(limit=None):
        raise failure
    monkeypatch.setattr(discover, "find", broken)
    assert main(["helper", "find"]) == 1
    err = capsys.readouterr().err
    assert discover.COULDNT in err and "Traceback" not in err


# --- Print Helper v2: `nextbox helper run` (the home PC claims labels from a hosted Next Box) ----------------------
import base64  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402

import httpx  # noqa: E402
from PIL import Image  # noqa: E402

from nextbox.config import Settings  # noqa: E402

TOKEN = "helper-secret-token-XYZ-123456789"


def _label_png(width=696):
    buf = io.BytesIO()
    Image.new("L", (width, 40), 255).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), timeout=5)


def _run_settings(tmp_path, **kw):
    return Settings(data_dir=tmp_path, dry_run=False, **kw)


def _token_file(tmp_path, mode=0o600):
    path = tmp_path / "helper-token.txt"
    path.write_text(TOKEN + "\n", encoding="utf-8")
    path.chmod(mode)
    return str(path)


@pytest.mark.parametrize("server", ["http://nextbox.example.com", "ftp://127.0.0.1", "http://192.168.1.5:8000",
                                    "nextbox.example.com", ""])
def test_helper_run_refuses_a_server_that_is_not_https_or_this_computer(tmp_path, monkeypatch, capsys, server):
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    code = helper.run(_run_settings(tmp_path), server, "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    assert code == 1 and sent == []
    assert "https://" in capsys.readouterr().err


def test_helper_run_is_refused_on_a_hosted_next_box(tmp_path, capsys):
    code = helper.run(_run_settings(tmp_path, hosted=True), "https://nextbox.example.com", "192.168.1.50",
                      "QL-1110NWB", token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    assert code == 1 and "hosted" in capsys.readouterr().err


def test_a_token_file_others_can_read_is_refused_and_the_token_never_printed(tmp_path, capsys):
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path, mode=0o644), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    captured = capsys.readouterr()
    assert code == 1 and "chmod 600" in captured.err
    assert TOKEN not in captured.out + captured.err


def test_no_token_is_one_plain_sentence(tmp_path, capsys):
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      once=True, environ={}, client=_client(lambda req: pytest.fail("called")))
    assert code == 1 and "NEXTBOX_HELPER_TOKEN" in capsys.readouterr().err


def test_the_token_comes_from_the_environment_variable_when_no_file_is_given(tmp_path, monkeypatch):
    seen = []

    def handler(req):
        seen.append(req.headers.get("authorization"))
        return httpx.Response(200, json={"jobs": []})
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      once=True, environ={"NEXTBOX_HELPER_TOKEN": TOKEN}, client=_client(handler))
    assert code == 0 and seen == [f"Bearer {TOKEN}"]


@pytest.mark.parametrize("argv", [
    ["helper", "run", "--server", "https://nextbox.example.com", "--model", "QL-1110NWB"],      # no address
    ["helper", "run", "--server", "https://nextbox.example.com", "--address", "192.168.1.50"],  # no model
])
def test_the_helper_never_runs_without_the_printer_config(tmp_path, monkeypatch, argv):
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    with pytest.raises(SystemExit):
        main(argv)
    assert sent == []


def test_a_bad_model_refuses_before_any_request(tmp_path, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-9999",
                      token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    assert code == 1 and sent == [] and "QL-9999" in capsys.readouterr().err


def test_a_preview_helper_refuses_rather_than_reporting_prints_that_never_happen(tmp_path, capsys):
    code = helper.run(Settings(data_dir=tmp_path, dry_run=True), "https://nextbox.example.com", "192.168.1.50",
                      "QL-1110NWB", token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    assert code == 1 and "preview" in capsys.readouterr().err


def test_one_pass_prints_the_label_once_and_reports_done(tmp_path, monkeypatch, capsys):
    sent, reports = [], []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append((img.size, cfg.address)))
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"jobs": [{"id": "job1", "label_kind": "text",
                                                       "parts": [_label_png()]}]})
        reports.append((req.url.path, json.loads(req.content or b"{}")))
        return httpx.Response(200, json={"ok": True})
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True, client=_client(handler))
    assert code == 0
    assert sent == [((696, 40), "192.168.1.50")]                       # printed once, through the printer module
    assert reports == [("/helper/jobs/job1/done", {})]
    assert TOKEN not in capsys.readouterr().out


def test_a_failed_print_is_reported_failed_once_and_the_loop_moves_on(tmp_path, monkeypatch):
    reports = []

    def broken(img, cfg):
        raise OSError("no route to 192.168.1.50")
    monkeypatch.setattr(printer, "_send_raster", broken)
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"jobs": [{"id": "job9", "label_kind": "text",
                                                       "parts": [_label_png()]}]})
        reports.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, json={"ok": True})
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True, client=_client(handler))
    assert code == 0
    assert reports == [("/helper/jobs/job9/failed", {"reason": "print_error"})]


def test_no_waiting_labels_is_said_plainly_and_nothing_prints(tmp_path, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: httpx.Response(200, json={"jobs": []})))
    assert code == 0 and sent == [] and "No labels are waiting" in capsys.readouterr().out


def test_a_revoked_token_stops_the_helper_with_one_sentence(tmp_path, capsys):
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: httpx.Response(401, json={"detail": "revoked"})))
    err = capsys.readouterr().err
    assert code == 1 and "pair a new one" in err and "Traceback" not in err


def test_a_label_whose_done_report_failed_is_not_printed_again(tmp_path, monkeypatch):
    """The printer took the label but the done report never arrived. The server reclaims the job later and offers it
    again: this helper tells the server it's done and does not print the label a second time."""
    sent = []
    monkeypatch.setattr(printer, "_send_raster", lambda img, cfg: sent.append(cfg))
    monkeypatch.setattr(printer, "is_reachable", lambda target, timeout=2.0: True)
    state = {"gets": 0, "done_calls": 0}
    done_paths = []

    def handler(req):
        if req.method == "GET":
            state["gets"] += 1
            jobs = [{"id": "job5", "label_kind": "text", "parts": [_label_png()]}] if state["gets"] <= 2 else []
            return httpx.Response(200, json={"jobs": jobs})
        state["done_calls"] += 1
        if state["done_calls"] == 1:
            raise httpx.ConnectError("reset", request=req)  # the first done report is lost
        done_paths.append(req.url.path)
        return httpx.Response(200, json={"ok": True})
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) >= 3:
            raise KeyboardInterrupt  # end the loop after three passes
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), client=_client(handler), sleep=sleep, log=lambda m: None)
    assert code == 0
    assert len(sent) == 1                                   # printed once
    assert set(done_paths) == {"/helper/jobs/job5/done"}    # and reported done


def test_an_unreachable_server_is_retried_with_longer_waits_up_to_a_minute(tmp_path):
    def down(req):
        raise httpx.ConnectError("no network", request=req)
    waits, logged = [], []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) >= 8:
            raise KeyboardInterrupt
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), client=_client(down), sleep=sleep, log=logged.append)
    assert code == 0
    assert waits == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0, 60.0, 60.0]
    assert logged == [helper.UNREACHABLE, "Print Helper stopped."]  # said once, not on every retry
    assert "each time it's started" not in helper.UNREACHABLE and "Ctrl-C" in helper.UNREACHABLE


def test_on_windows_a_token_file_is_refused_with_the_environment_variable_advice(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(helper, "os", type("FakeOS", (), {"name": "nt", "stat": staticmethod(os.stat), "environ": os.environ}))
    code = helper.run(_run_settings(tmp_path), "https://nextbox.example.com", "192.168.1.50", "QL-1110NWB",
                      token_file=_token_file(tmp_path), once=True,
                      client=_client(lambda req: pytest.fail("called the server")))
    err = capsys.readouterr().err
    assert code == 1 and "NEXTBOX_HELPER_TOKEN" in err and "chmod" not in err and TOKEN not in err
