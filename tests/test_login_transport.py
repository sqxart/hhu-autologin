# -*- coding: utf-8 -*-
"""Offline regression checks for the password-bearing login boundary."""
import configparser
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hhu_login as hl


HTTPS_LOGIN = "https://eportal.hhu.edu.cn/eportal/InterFace.do?method=login"
HTTP_LOGIN = "http://eportal.hhu.edu.cn/eportal/InterFace.do?method=login"


@pytest.fixture
def login(monkeypatch, tmp_path):
    account = {
        "username": "offline-student-8675309",
        "password": "offline-password-&-secret",
        "service": "校园网", "debug": True, "wifi_ssid": "",
        "notify_enabled": False, "notify_on_failure": False,
    }
    monkeypatch.setattr(hl, "CONFIG", account)
    monkeypatch.setattr(hl, "AUTH_FLAG", tmp_path / "auth_failed.flag")
    monkeypatch.setattr(hl, "LOG_DIR", tmp_path)
    monkeypatch.setattr(hl, "DEBUG_LOG", tmp_path / "debug.log")
    # A discovered HTTP page must never choose the destination of credentials.
    monkeypatch.setattr(hl, "find_login_page", lambda: (
        "http://untrusted.invalid/eportal/index.jsp?wlanuserip=fixture", ""
    ))
    monkeypatch.setattr(hl, "fetch_services", lambda qs="": [
        ("校园外网服务(out-campus NET)", "校园网", "0")
    ])
    monkeypatch.setattr(hl, "online", lambda: True)
    monkeypatch.setattr(hl.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(hl, "notify_success", lambda: None)
    calls = []

    def http(url, timeout=6, data=None):
        calls.append((url, data))
        return 200, {}, b'{"result":"success"}'

    monkeypatch.setattr(hl, "http", http)
    return account, calls


@pytest.mark.parametrize("setting", [None, False, "false", "true", 1])
def test_missing_or_non_boolean_opt_in_never_sends_plaintext(login, setting):
    account, calls = login
    if setting is not None:
        account["allow_insecure_http_login"] = setting
    assert hl.do_login() == 0
    assert [url for url, _ in calls] == [HTTPS_LOGIN]
    assert "password=" + hl.ece(account["password"]) in calls[0][1]
    assert "passwordEncrypt=false" in calls[0][1]


def test_explicit_http_opt_in_uses_only_fixed_portal_and_warns(login, capsys):
    account, calls = login
    account["allow_insecure_http_login"] = True
    assert hl.do_login() == 0
    assert [url for url, _ in calls] == [HTTP_LOGIN]
    output = capsys.readouterr().out
    assert "明文" in output
    assert "allow_insecure_http_login" in output
    assert "明文" in hl.DEBUG_LOG.read_text(encoding="utf-8")


@pytest.mark.parametrize("failure", [
    urllib.error.URLError(ssl.SSLCertVerificationError("offline certificate failure")),
    urllib.error.URLError("offline connection refused"),
])
def test_https_transport_failure_never_downgrades_or_sets_auth_flag(login, monkeypatch, capsys, failure):
    _, calls = login
    class FailingOpener:
        def open(self, req, timeout):
            calls.append((req.full_url, req.data))
            raise failure
    # Exercise the real HTTP wrapper, including TLS error handling.
    monkeypatch.setattr(hl, "http", _original_http)
    monkeypatch.setattr(hl, "OP", FailingOpener())
    assert hl.do_login() == 6
    assert [url for url, _ in calls] == [HTTPS_LOGIN]
    assert not hl.AUTH_FLAG.exists()
    output = capsys.readouterr().out
    assert "HTTPS" in output
    assert "证书" in output
    assert "allow_insecure_http_login" in output


_original_http = hl.http


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_https_login_redirect_is_not_followed(login, monkeypatch, status):
    _, calls = login
    def redirect(url, timeout=6, data=None):
        calls.append((url, data))
        return status, {"Location": "http://untrusted.invalid/login"}, b""
    monkeypatch.setattr(hl, "http", redirect)
    assert hl.do_login() == 6
    assert [url for url, _ in calls] == [HTTPS_LOGIN]
    assert not hl.AUTH_FLAG.exists()


@pytest.mark.parametrize("entry", ["do_login", "run_once", "run_check"])
def test_all_cli_login_paths_share_the_secure_submission_boundary(login, monkeypatch, entry):
    _, calls = login
    monkeypatch.setattr(hl, "online", lambda: False)
    monkeypatch.setattr(hl, "ssid_gate", lambda: True)
    monkeypatch.setattr(hl, "current_wifi_ssid", lambda: "")
    def unavailable(url, timeout=6, data=None):
        calls.append((url, data))
        return None, {}, b"offline TLS failure"
    monkeypatch.setattr(hl, "http", unavailable)
    assert getattr(hl, entry)() == 6
    assert [url for url, _ in calls] == [HTTPS_LOGIN]
    assert not hl.AUTH_FLAG.exists()


def test_https_uses_normal_certificate_verification_and_refuses_redirects():
    handlers = [h for h in hl.OP.handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert len(handlers) == 1
    context = handlers[0]._context
    assert context is None or (context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED)
    assert hl.NoRedirect().redirect_request(None, None, 302, "", {}, "http://untrusted.invalid") is None


@pytest.mark.parametrize("enabled", [False, True])
def test_cli_and_gui_propagate_explicit_setting_and_save_preserves_it(tmp_path, monkeypatch, enabled):
    # No Tk window is created; importing GUI configuration functions is offline.
    import hhu_gui as gui
    cfg = tmp_path / "config.ini"
    cfg.write_text(
        "[account]\nusername=fixture\npassword=fixture-password\nservice=校园网\n"
        "[advanced]\nallow_insecure_http_login=" + str(enabled).lower() + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(hl, "CONFIG_FILE", cfg)
    monkeypatch.setattr(hl, "config", configparser.ConfigParser())
    monkeypatch.setattr(hl, "CONFIG", {})
    hl.load_config()
    assert hl.CONFIG["allow_insecure_http_login"] is enabled
    gui_config = gui.read_config()
    assert gui_config["allow_insecure_http_login"] is enabled
    hl.CONFIG.clear()
    gui.sync_runtime_config(gui_config)
    assert hl.CONFIG["allow_insecure_http_login"] is enabled
    gui.save_all("fixture", "new-fixture-password", "校园网", 2, "")
    assert gui.read_config()["allow_insecure_http_login"] is enabled


def test_old_configuration_defaults_to_https_in_cli_and_gui(tmp_path, monkeypatch):
    import hhu_gui as gui
    cfg = tmp_path / "config.ini"
    cfg.write_text("[account]\nusername=fixture\npassword=fixture-password\n", encoding="utf-8")
    monkeypatch.setattr(hl, "CONFIG_FILE", cfg)
    monkeypatch.setattr(hl, "config", configparser.ConfigParser())
    monkeypatch.setattr(hl, "CONFIG", {})
    hl.load_config()
    assert hl.CONFIG["allow_insecure_http_login"] is False
    assert gui.read_config()["allow_insecure_http_login"] is False


def test_portal_echo_cannot_put_credentials_in_logs_or_auth_flag(login, monkeypatch, capsys):
    import json
    account, _ = login
    password = account["password"]
    echo = " / ".join([account["username"], password, hl.ece(password)])
    response = json.dumps({"result": "fail", "message": echo}).encode()
    monkeypatch.setattr(hl, "http", lambda *args, **kwargs: (200, {}, response))
    assert hl.do_login() == 4
    output = capsys.readouterr().out
    logs = hl.DEBUG_LOG.read_text(encoding="utf-8") + hl.AUTH_FLAG.read_text(encoding="utf-8")
    for secret in (account["username"], password, hl.ece(password)):
        assert secret not in logs
        assert secret not in output
