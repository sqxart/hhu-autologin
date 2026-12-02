import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hhu_gui as gui
import hhu_login as hl


@pytest.fixture
def off_campus(monkeypatch, tmp_path):
    monkeypatch.setattr(hl, "CONFIG", {"wifi_ssid": "Campus"})
    monkeypatch.setattr(hl, "current_wifi_ssid", lambda: "Home")
    monkeypatch.setattr(hl, "AUTH_FLAG", tmp_path / "flag")
    monkeypatch.setattr(hl, "online", Mock(side_effect=AssertionError("unexpected network probe")))
    monkeypatch.setattr(hl, "do_login", Mock(side_effect=AssertionError("unexpected login")))
    monkeypatch.setattr(hl, "say", Mock())
    monkeypatch.setattr(hl, "dlog", Mock())


@pytest.mark.parametrize("already_online", [True, False])
def test_guard_waits_for_allowed_wifi_before_stopping(off_campus, monkeypatch, already_online):
    monkeypatch.setattr(gui, "read_config", lambda: {"auto_exit_after_login": True})
    app = SimpleNamespace(_daemon_on=True, _exiting=False, _daemon_interval=1, after=Mock(),
                          _stop_daemon=Mock(), _bg=lambda work, done, busy: done(work()))
    app._daemon_done = lambda res: gui.App._daemon_done(app, res)
    app._daemon_tick = lambda: gui.App._daemon_tick(app)
    app._daemon_tick()
    app._stop_daemon.assert_not_called()
    app.after.assert_called_once_with(60000, app._daemon_tick)

    monkeypatch.setattr(hl, "current_wifi_ssid", lambda: "Campus")
    monkeypatch.setattr(hl, "online", lambda: already_online)
    login = Mock(return_value=0)
    monkeypatch.setattr(hl, "do_login", login)
    app.after.call_args.args[1]()
    app._stop_daemon.assert_called_once()
    assert login.call_count == (0 if already_online else 1)


def test_skip_keeps_cli_success_code_and_has_its_own_gui_message(off_campus, monkeypatch):
    assert hl.run_once() == 0
    info = Mock()
    monkeypatch.setattr(gui.messagebox, "showinfo", info)
    app = SimpleNamespace(_bg=lambda work, done: done(work()), _refresh_status=Mock())
    gui.App.on_check(app)
    assert "跳过" in info.call_args.args[1]
