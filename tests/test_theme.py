"""首页主题切换（crew/theme.py）：用一个按页面走的假游戏，不碰模拟器。"""
from __future__ import annotations

import re

import pytest

from maapilot.crew import nav, theme
from maapilot.crew.core import OcrHit

THEMES = ["日间", "夜间", "银淞", "迷城", "词祭", "大荒", "视相", "悬想"]
ROW_H = 132                                  # 一张卡的高度（实机约 132）
VISIBLE = 4


def _inside(box, roi):
    x, y, w, h = box
    rx, ry, rw, rh = roi
    return rx <= x and ry <= y and x + w <= rx + rw and y + h <= ry + rh


class FakeGame:
    """页面：home / settings / decor / list。list 里 top 是最上面那张卡的序号，selected 是左下角显示的那张。"""

    def __init__(self, current="大荒", locked=()):
        self.page = "home"
        self.current = current
        self.locked = set(locked)
        self.top = 0
        self.selected = None
        self.taps = []

    # --- 屏幕上的字 ---
    def _texts(self):
        if self.page == "home":
            return [("终端", (900, 110, 150, 90))]
        if self.page == "settings":
            return [("设置", (600, 40, 80, 30))]
        out = [("终端", (900, 110, 150, 90))]                  # 装扮页上首页是透出来的
        if self.page == "decor":
            return out + [("更换主题", (577, 659, 104, 30))]
        out.append(("更新时间", (32, 104, 114, 23)))
        for i in range(self.top, min(self.top + VISIBLE, len(THEMES))):
            y = 232 + (i - self.top) * ROW_H
            out.append((THEMES[i], (321, y, 43, 26)))
        if self.selected:
            out.append((self.selected, (30, 626, 64, 37)))
            if self.selected == self.current:
                out.append(("已设定", (1157, 649, 59, 26)))
            elif self.selected not in self.locked:
                out.append(("确认", (1150, 650, 50, 26)))
        return out

    def ocr(self, roi=(0, 0, 1280, 720), img=None):
        return [OcrHit(t, b, 0.9) for t, b in self._texts() if _inside(b, roi)]

    def find(self, pattern, roi=(0, 0, 1280, 720), img=None):
        rx = re.compile(pattern)
        return next((h for h in self.ocr(roi) if rx.search(h.text)), None)

    def wait(self, pattern, roi=(0, 0, 1280, 720), timeout=15, interval=0.8, *, overlays=True):
        h = self.find(pattern, roi)
        if h is None:
            raise TimeoutError(pattern)
        return h

    # --- 操作 ---
    def tap(self, x, y, delay=0.8):
        self.taps.append((x, y))
        if self.page == "home":
            if (x, y) == (305, 404):
                self.page = "decor"
            elif (x, y) == (47, 40):
                self.page = "settings"
        elif self.page == "decor":
            if (x, y) == theme.CHANGE_THEME:
                self.page, self.selected = "list", self.current
                i = THEMES.index(self.current)
                self.top = max(0, min(i, len(THEMES) - VISIBLE))
            elif (x, y) == theme.BACK:
                self.page = "home"
        elif self.page == "list":
            if (x, y) == theme.BACK:
                self.page, self.selected = "decor", None
            elif (x, y) == theme.CONFIRM and self.selected and self.selected not in self.locked:
                self.current, self.page, self.selected = self.selected, "decor", None
            elif x < 380 and 140 < y < 640:
                i = self.top + (y - 140) // ROW_H
                if 0 <= i < len(THEMES):
                    self.selected = THEMES[i]

    def swipe(self, x1, y1, x2, y2, duration_ms=400, delay=0.8):
        if self.page == "list":
            step = 1 if y2 < y1 else -1
            self.top = max(0, min(self.top + step * 2, len(THEMES) - VISIBLE))

    def key_back(self, delay=0):
        if self.page in ("settings", "decor"):
            self.page = "home"
        elif self.page == "list":
            self.page = "decor"

    def save(self, name):
        return None


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(theme.time, "sleep", lambda s: None)
    monkeypatch.setattr(nav, "dismiss_dialogs", lambda g: None)
    monkeypatch.setattr(nav, "open_drawer", lambda g: g.page == "home" or g.key_back() or False)


def test_switch_to_day_from_far_down_the_list():
    g = FakeGame(current="悬想")
    assert theme.set_theme(g, "日間") == {"theme": "日間", "changed": True}
    assert g.current == "日间" and g.page == "home"


def test_switch_back_to_dahuang():
    g = FakeGame(current="日间")
    assert theme.set_theme(g, "大荒")["changed"] is True
    assert g.current == "大荒" and g.page == "home"


def test_already_current_changes_nothing():
    g = FakeGame(current="日间")
    assert theme.set_theme(g, "日间") == {"theme": "日间", "changed": False}
    assert g.current == "日间" and g.page == "home" and theme.CONFIRM not in g.taps


def test_unknown_theme_goes_home_and_fails():
    g = FakeGame(current="大荒")
    with pytest.raises(theme.ThemeError) as e:
        theme.set_theme(g, "不存在")
    assert e.value.stage == "find" and g.current == "大荒" and g.page == "home"


def test_locked_theme_is_not_set():
    g = FakeGame(current="大荒", locked={"银淞"})
    with pytest.raises(theme.ThemeError) as e:
        theme.set_theme(g, "银淞")
    assert e.value.stage == "locked" and g.current == "大荒" and g.page == "home"


def test_starts_on_the_decor_page():
    """上次停在装扮页（首页透出来，is_home 也认得到）：照样先退出来再进。"""
    g = FakeGame(current="大荒")
    g.page = "decor"
    assert theme.set_theme(g, "日间")["changed"] is True
    assert g.current == "日间" and g.page == "home"


# --- MaaCore 自己的 SwitchTheme ---------------------------------------------------------------------------------------

class FakeRun:
    def __init__(self, tasks=(), extra=(), chain_error=False, error=None, timed_out=False):
        self.messages = [{"msg": 20001, "details": {"details": {"task": t}}} for t in tasks]
        self.messages += [{"msg": 20003, "details": {"what": w, "details": d}} for w, d in extra]
        if chain_error:
            self.messages.append({"msg": 10000, "details": {}})
        self.error, self.timed_out, self.log = error, timed_out, "x.log"

    def extra(self, what):
        return [m["details"]["details"] for m in self.messages if m["msg"] == 20003 and m["details"]["what"] == what]


def test_maa_changed():
    run = FakeRun(["SwitchThemeByNameSelectTheme", "SwitchThemeByNameConfirmTheme", "SwitchThemeByNameReturnAfterChange"])
    assert theme.maa_result("日間", run) == {"theme": "日間", "changed": True, "by": "maa"}


def test_maa_already_set():
    run = FakeRun(["SwitchThemeByNameSelectTheme", "SwitchThemeByNameCancelTheme"], chain_error=True)
    assert theme.maa_result("日間", run)["changed"] is False


def test_maa_not_found():
    run = FakeRun(["SwitchThemeByNameCancelTheme"], extra=[("SwitchThemeNotFound", {"theme": "日间"})], chain_error=True)
    with pytest.raises(theme.ThemeError) as e:
        theme.maa_result("日间", run)
    assert e.value.stage == "find"


def test_maa_unclear_result_fails():
    with pytest.raises(theme.ThemeError) as e:
        theme.maa_result("日間", FakeRun(["SwitchThemeByNameBegin"], chain_error=True))
    assert e.value.stage == "maa"


def test_via_maa_passes_one_name_and_falls_back_when_core_fails(monkeypatch):
    from maapilot.crew import maacore
    seen = []
    monkeypatch.setattr(maacore, "find", lambda: ("6.23.3", None))
    monkeypatch.setattr(maacore, "run_task", lambda task, params, **kw: seen.append((task, params)) or FakeRun(error="连不上"))
    assert theme.via_maa("日間") is None
    assert seen == [("SwitchTheme", {"themes": ["日間"]})]
    monkeypatch.setattr(maacore, "find", lambda: None)
    assert theme.via_maa("日間") is None
