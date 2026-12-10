"""Print Helper v1: `nextbox helper find` and `nextbox helper test` (nextbox/helper.py). No network, no real print."""
import pytest

from nextbox import discover, printer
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
