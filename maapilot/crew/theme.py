"""首页主题（日间、夜间、大荒……）：首页 → 主界面装扮 → 更换主题 → 在左边的列表里按名字找 → 确认。

先交给 MaaCore 自己的 SwitchTheme 任务（`via_maa`，参数 `{"themes": [名字…]}`，按名字切，12-04 实机 16–35 秒）；
MaaCore 跑不起来（没装、加载 / 连接失败、超时）时才用下面我们自己按 OCR 点的流程（`set_theme`）。

用户 12-04 要求：跑任务前切到「日间」（MAA 认的是默认主题的首页），做完切回自己用的主题（`config.yaml` 的
`ui_theme: {work, rest}`）。真机（繁中服）12-04：
- 进装扮页：日间主题点助理旁边的换装按钮（约 305,404）；大荒主题那个按钮藏起来了，点左上角（约 47,40）才进得去。
  日间主题下左上角是设置（齿轮），点错了 ensure_home 会退回来。认得出装扮页靠底栏的「更换主题」。
- 主题列表在左边一列（约 x 30–370），每张卡右下角是名字（OCR 框约 x 318–364）；按更新时间排，打开时滚到正在用的那张。
- 选中别的主题后右下角是「确认」（约 1165,663），点了回到装扮页；正在用的那张是「已设定」（灰的）。
"""
from __future__ import annotations

import re
import time

from maapilot.crew import nav
from maapilot.crew.core import Game

ENTRIES = ((305, 404), (47, 40))           # 进装扮页：日间等主题的换装按钮、大荒的左上角
DECOR_ROI = (540, 620, 200, 80)            # 装扮页底栏「更换主题」
CHANGE_THEME = (629, 650)
LIST_HEAD_ROI = (25, 95, 200, 40)          # 主题列表上面的「更新时间」
LIST_ROI = (25, 130, 350, 520)             # 主题卡（名字在卡的右下角）
NAME_ROI = (20, 615, 400, 55)              # 左下角：选中的那张的大字名字
BUTTON_ROI = (1080, 635, 175, 60)          # 右下角：确认 / 已设定
CONFIRM = (1165, 663)
BACK = (45, 40)
SCROLLS = 8                                # 列表最多往下翻几次


MAA_TIMEOUT_S = 240


def maa_result(name: str, run) -> dict:
    """MaaCore SwitchTheme 的结果 → {theme, changed}；没切成 ThemeError。12-04 实机看到的回调：
    切了：点过 SwitchThemeByNameConfirmTheme，任务链完成；本来就是它：选中后 SwitchThemeByNameCancelTheme，任务链报错（10000）；
    列表里没有：SubTaskExtraInfo SwitchThemeNotFound。"""
    from maapilot.crew import maacore
    tasks = [((m.get("details") or {}).get("details") or {}).get("task") for m in run.messages
             if m.get("msg") == MSG_SUBTASK_START]
    if run.extra("SwitchThemeNotFound"):
        raise ThemeError("find", f"主题列表里找不到「{name}」（名字要和游戏里一样）")
    if "SwitchThemeByNameConfirmTheme" in tasks:
        return {"theme": name, "changed": True, "by": "maa"}
    if "SwitchThemeByNameLockedTheme" in tasks:
        raise ThemeError("locked", f"「{name}」不能设定（可能还没解锁）")
    if run.extra("SwitchThemeSkipped") or ("SwitchThemeByNameSelectTheme" in tasks
                                            and "SwitchThemeByNameCancelTheme" in tasks):
        return {"theme": name, "changed": False, "by": "maa"}
    failed = any(m.get("msg") == maacore.MSG_TASKCHAIN_ERROR for m in run.messages)
    raise ThemeError("maa", f"MAA 换主题没做成（{'任务出错' if failed else '没看到结果'}，经过见 {run.log}）")


MSG_SUBTASK_START = 20001


def via_maa(name: str) -> dict | None:
    """用 MaaCore 的 SwitchTheme 切。MaaCore 跑不起来 → None（调用方改用 set_theme）。调用方拿着模拟器锁、configure 过设备。"""
    from maapilot.crew import maacore
    if maacore.find() is None:
        return None
    # themes 是候选（MaaCore 从里面挑一个，12-04 实机给了 [日間, 日间] 它挑了简体的、台服找不到）：只给一个，照写的原样
    run = maacore.run_task("SwitchTheme", {"themes": [str(name).strip()]}, label="switch-theme", timeout_s=MAA_TIMEOUT_S)
    if run.error or run.timed_out:
        return None
    return maa_result(str(name).strip(), run)


class ThemeError(RuntimeError):
    """没切成：stage 是卡在哪一步。"""

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage


def simplify(name: str) -> str:
    from maapilot.crew import hant
    return hant.to_simplified(str(name or "").strip())


def leave(g: Game) -> bool:
    """退出主题列表、装扮页，回到首页。装扮页上首页是透出来的，nav.is_home 也认得到「终端」（12-04 实机），
    所以先按左上返回直到看不到这两页的标志，再 ensure_home。"""
    for _ in range(4):
        if g.find(r"更新时间", LIST_HEAD_ROI) or g.find(r"更换主题", DECOR_ROI):
            g.tap(*BACK, delay=1.8)
            continue
        break
    return nav.ensure_home(g)


def _open_decor(g: Game) -> None:
    for xy in ENTRIES:
        if not leave(g):
            raise ThemeError("home", "回不到首页")
        g.tap(*xy, delay=2.0)
        if g.find(r"更换主题", DECOR_ROI):
            return
    raise ThemeError("decor", "进不了主界面装扮页（找不到「更换主题」）")


def _find_card_once(g: Game, name: str):
    rx = re.compile("^" + re.escape(name) + "$")
    for h in g.ocr(LIST_ROI):
        if rx.search(h.text.strip()):
            return h
    return None


def _find_card(g: Game, name: str):
    """列表停稳了再认：刚打开、刚滑过时列表还在动（12-04 实机：认到「日间」后点下去，选中的是滚过来的「迷城」）。
    连着两次认到同一个位置才算。"""
    prev = None
    for _ in range(4):
        h = _find_card_once(g, name)
        if h is None:
            return None
        if prev is not None and abs(h.center[1] - prev.center[1]) <= 8:
            return h
        prev = h
        time.sleep(0.6)
    return None


def _scroll_top(g: Game) -> None:
    for _ in range(4):
        g.swipe(200, 180, 200, 600, duration_ms=300, delay=0.6)


def set_theme(g: Game, name: str) -> dict:
    """切到主题 name（繁简都行）。→ {theme, changed（原来不是它）}；没切成 ThemeError（截图已存）。"""
    want = simplify(name)
    if not want:
        raise ThemeError("args", "主题名是空的")
    _open_decor(g)
    g.tap(*CHANGE_THEME, delay=2.0)
    try:
        g.wait(r"更新时间", LIST_HEAD_ROI, timeout=8, overlays=False)
    except TimeoutError:
        raise ThemeError("list", "点了「更换主题」没看到主题列表") from None
    time.sleep(1.0)                               # 打开后列表会自己滚到正在用的那张
    hit = _find_card(g, want)                     # 打开时滚在正在用的那张：常常一眼就在
    if hit is None:
        _scroll_top(g)
        for _ in range(SCROLLS + 1):
            hit = _find_card(g, want)
            if hit is not None:
                break
            g.swipe(200, 560, 200, 260, duration_ms=800, delay=0.8)
    if hit is None:
        g.save("theme_not_found")
        leave(g)
        raise ThemeError("find", f"主题列表里找不到「{name}」（没解锁的主题也在列表里，名字要和游戏里一样）")
    for attempt in range(2):                      # 点偏了（列表还在动）就重新认一次再点
        x, y = hit.center
        g.tap(max(x - 120, 60), max(y - 40, LIST_ROI[1] + 5), delay=1.5)   # 点卡片中间
        if g.find("^" + re.escape(want) + "$", NAME_ROI):
            break
        hit = _find_card(g, want) if attempt == 0 else None
        if hit is None:
            break
    if not g.find("^" + re.escape(want) + "$", NAME_ROI):
        g.save("theme_not_selected")
        leave(g)
        raise ThemeError("select", f"点了「{name}」，左下角显示的不是它")
    changed = g.find(r"已设定", BUTTON_ROI) is None
    if changed:
        if g.find(r"确认", BUTTON_ROI) is None:      # 没解锁的主题：没有「确认」
            g.save("theme_locked")
            leave(g)
            raise ThemeError("locked", f"「{name}」不能设定（可能还没解锁）")
        g.tap(*CONFIRM, delay=2.0)
        try:
            g.wait(r"更换主题", DECOR_ROI, timeout=8, overlays=False)
        except TimeoutError:
            raise ThemeError("confirm", "点了「确认」没回到装扮页") from None
    if not leave(g):
        raise ThemeError("home", "切完回不到首页")
    return {"theme": name, "changed": changed}
