"""A failed save must not clear the login guard or report success."""
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hhu_gui as gui


@pytest.mark.parametrize("failure", ["config", "task", None])
def test_save_reports_the_completed_operation(tmp_path, monkeypatch, failure):
    flag = tmp_path / "login-paused"
    flag.touch()
    monkeypatch.setattr(gui.hl, "AUTH_FLAG", flag)
    dialog = Mock()
    monkeypatch.setattr(gui, "messagebox", dialog)
    monkeypatch.setattr(gui, "save_all", Mock(side_effect=OSError("write failed") if failure == "config" else None))
    monkeypatch.setattr(gui, "read_config", Mock(return_value={}))
    monkeypatch.setattr(gui, "sync_runtime_config", Mock())
    register = Mock(return_value=(False, "scheduler unavailable") if failure == "task" else (True, ""))
    monkeypatch.setattr(gui, "install_task", register)

    app = Mock()
    app.ent_user.get.return_value = "example"
    app.ent_pass.get.return_value = "sample%password"
    app.cmb_service.get.return_value = "校园网"
    app._selected_service_key.return_value = "校园网"
    app.spn_interval.get.return_value = "2"
    app.spn_exit_min.get.return_value = "0"
    app.var_autostart.get.return_value = True
    # Run App._bg with a synchronous thread/dispatch, preserving its error protocol.
    monkeypatch.setattr(gui.threading, "Thread", lambda target, daemon: Mock(start=target))
    app.after.side_effect = lambda delay, callback: callback()
    app._bg.side_effect = lambda work, done: gui.App._bg(app, work, done)
    gui.App.on_save(app)

    if failure:
        dialog.showerror.assert_called_once()
        dialog.showinfo.assert_not_called()
        assert flag.exists()
        if failure == "config":
            register.assert_not_called()
    else:
        dialog.showinfo.assert_called_once()
        dialog.showerror.assert_not_called()
        assert not flag.exists()
