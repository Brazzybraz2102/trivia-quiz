from pathlib import Path

import pytest

from nextbox.auth import Accounts, AuthError
from nextbox.cli import main


def test_the_real_password_hash_cost_is_unchanged_and_tests_only_lower_it(tmp_path):
    """Sign-ins hash with scrypt n=2**14 (about 45 ms). The suite lowers n for its own accounts (conftest
    quick_password_hashes) because it hashes thousands of times; this is the pin that the real setting stayed, and
    that a hash made at the real cost still verifies in the same process."""
    from nextbox import auth
    assert auth._SCRYPT["n"] == 2 ** 4  # the fixture is on in this process
    assert '_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}' in Path(auth.__file__).read_text()  # as shipped
    auth._SCRYPT["n"] = 2 ** 14  # the fixture's monkeypatch puts the test setting back when this test ends
    a = Accounts(tmp_path)
    a.set_password("mike", "long enough", create=True)
    assert a.verify("mike", "long enough") and not a.verify("mike", "wrong one!")


def test_password_rules(tmp_path):
    a = Accounts(tmp_path)
    with pytest.raises(AuthError):
        a.set_password("mike", "short", create=True)
    with pytest.raises(AuthError):
        a.set_password("Bad Name!", "long enough", create=True)
    a.set_password("mike", "long enough", create=True)
    with pytest.raises(AuthError):
        a.set_password("mike", "long enough", create=True)
    assert a.verify("mike", "long enough") and not a.verify("mike", "wrong one!")
    assert not a.verify("nobody", "long enough")
    from conftest import dump
    assert "long enough" not in dump(tmp_path)
    if (tmp_path / "nextbox.db").exists():  # SQLite: the database file is private
        assert oct((tmp_path / "nextbox.db").stat().st_mode)[-3:] == "600"


def test_cli_user_add(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "hunter2hunter2")
    assert main(["user", "add", "mike"]) == 0
    assert main(["user", "list"]) == 0
    assert "mike" in capsys.readouterr().out
    assert Accounts(tmp_path).verify("mike", "hunter2hunter2")


def test_cli_roles_and_recovery(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEXTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXTBOX_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "hunter2hunter2")
    assert main(["user", "add", "mike"]) == 0
    assert main(["user", "add", "sam", "admin"]) == 0
    assert main(["user", "disable", "sam"]) == 0
    assert main(["user", "role", "mike", "user"]) == 1   # last superadmin is protected
    assert main(["user", "list"]) == 0
    out = capsys.readouterr().out
    assert "superadmin" in out and "disabled" in out
