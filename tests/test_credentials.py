import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hhu_gui as gui
import hhu_login as hl


@pytest.fixture
def ini(tmp_path, monkeypatch):
    path = tmp_path / "config.ini"
    monkeypatch.setattr(hl, "CONFIG_FILE", path)
    monkeypatch.setattr(hl, "CONFIG", {})
    monkeypatch.setattr(hl, "AUTH_FLAG", tmp_path / "flag")
    monkeypatch.setattr(hl, "dlog", lambda message: None)
    return path


def assert_password(expected):
    assert gui.read_config()["password"] == expected
    hl.load_config()
    assert hl.CONFIG["password"] == expected


@pytest.mark.parametrize("password", ["甲%乙", "test%%value", "%(username)s", "  pass%  "])
@pytest.mark.parametrize("writer", ["wizard", "gui"])
def test_new_passwords_round_trip(ini, writer, password):
    if writer == "wizard":
        hl.save_account("student", password, "校园网")
    else:
        gui.save_all("student", password, "校园网", 2, "")
    assert_password(password)


@pytest.mark.parametrize(("legacy", "expected"), [
    ("old%%word", "old%word"),
    ("%(username)s%%test", "student%test"),
    ("manual%word", "manual%word"),
])
def test_setup_keeps_existing_credential(ini, monkeypatch, legacy, expected):
    ini.write_text(f"[account]\nusername=student\npassword={legacy}\n", encoding="utf-8")
    assert_password(expected)
    monkeypatch.setattr(hl, "portal_reachable", lambda: False)
    monkeypatch.setattr(hl, "online", lambda: False)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert hl.run_setup() == 0
    assert_password(expected)


def test_failed_gui_save_leaves_original_file_untouched(ini, monkeypatch):
    original = b"[account]\nusername=student\npassword=old\n"
    ini.write_bytes(original)

    def reject_replace(staged, target):
        assert Path(target) == ini
        assert Path(staged).parent == ini.parent
        assert "[notify]" in Path(staged).read_text(encoding="utf-8")
        raise PermissionError("cannot replace")

    monkeypatch.setattr(os, "replace", reject_replace)
    with pytest.raises(PermissionError):
        gui.save_all("new-user", "new", "移动", 2, "Campus")
    assert ini.read_bytes() == original
    assert list(ini.parent.iterdir()) == [ini]


def test_gui_and_cli_read_literal_form_fields_after_saving(ini):
    fields = {"username": "student%id", "service": "special%20network",
              "wifi_ssid": "Campus%%-%(username)s", "password": "test%%pw"}
    gui.save_all(interval=2, **fields)
    hl.load_config()
    for key, expected in fields.items():
        assert gui.read_config()[key] == hl.CONFIG[key] == expected


def test_existing_interpolated_fields_survive_wizard_save(ini):
    ini.write_text("[DEFAULT]\narea=Campus\n[account]\nusername=student%%42\n"
                   "service=%(area)s%%20service\npassword=p%%w\n"
                   "[guard]\nwifi_ssid=%(area)s%%5G\n", encoding="utf-8")
    original = gui.read_config()
    hl.save_account(original["username"], original["password"], original["service"])
    hl.load_config()
    for key, expected in {"username": "student%42", "password": "p%w",
                          "service": "Campus%20service", "wifi_ssid": "Campus%5G"}.items():
        assert original[key] == gui.read_config()[key] == hl.CONFIG[key] == expected
