"""Exercise the configuration form with a temporary INI and queued fake network replies."""
from unittest.mock import Mock

import pytest

import hhu_gui as gui


SERVICES = [
    ("校园外网服务", "校园网(Campus NET)", "0"),
    ("中国联通(江宁)", "中国联通(CUCC NET)", "1"),
]


class Field(dict):
    def __init__(self, value=""):
        super().__init__()
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def delete(self, start, end):
        self.value = ""

    def insert(self, start, value):
        self.value = value


@pytest.fixture
def open_form(tmp_path, monkeypatch):
    monkeypatch.setattr(gui.hl, "CONFIG_FILE", tmp_path / "config.ini")
    monkeypatch.setattr(gui.hl, "AUTH_FLAG", tmp_path / "auth.flag")
    monkeypatch.setattr(gui.hl, "CONFIG", {})
    monkeypatch.setattr(gui.hl, "fetch_services", lambda: SERVICES)
    monkeypatch.setattr(gui.messagebox, "showinfo", Mock())

    def open_with(service, campus_area="jiangning"):
        gui.save_all("student", "example-password", service, 1, "", campus_area=campus_area)
        form = object.__new__(gui.App)
        for name in ("ent_user", "ent_pass", "spn_interval", "spn_exit_min",
                     "cmb_campus", "var_exit_online", "var_notify_ok", "var_notify_fail"):
            setattr(form, name, Field())
        form.cmb_area = Field(next(iter(gui.CAMPUS_AREA)))
        form.cmb_service = Field("校园网")
        form.var_autostart = Field(False)
        form.th = gui.THEMES["默认"]
        form.lbl_service_hint = Mock()
        form.lbl_real = Mock()
        form._refresh_status = Mock()
        form._refresh_autostart = Mock()
        queued = []
        form._bg = lambda work, done, busy=True: queued.append(lambda: done(work()))
        form._fill_from_config()
        return form, queued

    return open_with


def test_changing_interval_preserves_saved_carrier_after_reopening(open_form):
    form, queued = open_form("联通")
    queued.pop(0)()
    assert form.cmb_service.get() == "中国联通(CUCC NET)"
    form.spn_interval.set("6")
    form.on_save()
    queued.pop(0)()
    assert gui.read_config()["service"] == "联通"
    assert gui.read_config()["interval"] == 6


@pytest.mark.parametrize("available", [True, False])
def test_custom_service_survives_refresh_and_save(open_form, monkeypatch, available):
    offerings = SERVICES + ([("visiting-faculty", "访客专线", "2")] if available else [])
    monkeypatch.setattr(gui.hl, "fetch_services", lambda: offerings)
    form, queued = open_form("visiting-faculty")
    queued.pop(0)()
    assert form.cmb_service.get() == ("访客专线" if available else "visiting-faculty")
    form.on_save()
    queued.pop(0)()
    assert gui.read_config()["service"] == "visiting-faculty"


def test_late_refresh_from_previous_campus_leaves_current_options_alone(open_form):
    form, queued = open_form("联通")
    form.cmb_area.set(next(label for label in gui.CAMPUS_AREA if label.startswith("金坛")))
    form._on_campus_area()
    form.cmb_service.set("移动")
    queued.pop(0)()
    assert list(form.cmb_service["values"]) == gui.SERVICE_CHOICES
    assert form.cmb_service.get() == "移动"


@pytest.mark.parametrize("change_selection", [False, True])
def test_online_account_uses_detected_carrier_unless_user_picks_another(
        open_form, monkeypatch, change_selection):
    monkeypatch.setattr(gui.hl, "portal_reachable", lambda: True)
    monkeypatch.setattr(gui.hl, "fetch_user_index", lambda: "fake")
    monkeypatch.setattr(gui.hl, "get_online_info", lambda _: {
        "userId": "student", "realServiceName": "中国联通（认证身份）",
    })
    form, queued = open_form("移动")
    queued.pop(0)()
    form.on_fetch()
    queued.pop(0)()
    if change_selection:
        form.cmb_service.set("校园网(Campus NET)")
    queued.pop(0)()
    form.on_save()
    queued.pop(0)()
    assert gui.read_config()["service"] == ("校园网" if change_selection else "联通")
