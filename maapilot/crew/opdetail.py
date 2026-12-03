"""Read an operator's skill masteries and modules from the operator page (read-only).

Masteries: on the operator page every masterable skill icon (精2) carries a small badge in its top-left corner with
three circles; the filled (white) circles are the mastery rank (0-3). No badge (精0 / 精1) → nothing to master yet.

Modules: the panel at the bottom right shows the equipped module's type label ("PUS Y", "ORIGINAL") and its
"STAGE n". 管理 opens the module page: one card per module with its type label and below it "MAX" (stage 3),
"解锁" (locked) or the ︽ upgrade button (unlocked, stage 1-2). For the stage of an unlocked module below MAX
that is not the equipped one, the ︽ button opens the "确认将 <模组> 升至 N 级?" confirmation: we read N and
always tap ✗ (never ✓). Nothing here spends anything.
"""
from __future__ import annotations

import re
import time

import numpy as np

from maapilot.crew.core import Game

# --- mastery badges (1280x720) ------------------------------------------------------------------
SKILL_X0 = 894                       # top circle of skill 1's badge; the next skill is 87.5 px to the right
SKILL_DX = 87.5
BADGE_CIRCLES = ((0, 340), (-4, 347), (4, 347))   # (dx, y): top, bottom-left, bottom-right
FILLED = 180                         # filled circles are white (~253); empty ones grey (~70)
BADGE_MIN = 62                       # an empty badge circle is still lighter than the dark slot without a badge

# --- module panel / page --------------------------------------------------------------------------
MODULE_PANEL_ROI = (880, 520, 380, 150)
MODULE_MANAGE = (1110, 560)
MODULE_PAGE_ROI = (540, 0, 740, 720)
MODULE_STATUS_DY = (20, 80)          # "MAX" / "解锁" / ︽ sit 20-80 px below the label's top
MODULE_BUTTON_DY = 46                # the ︽ upgrade button: this far below the label's centre
UPGRADE_DLG_ROI = (800, 550, 480, 70)
UPGRADE_CANCEL = (923, 658)
MODULE_SCROLLS = 4
MODULE_PAGE_MARK = (r"基[础礎][数數]值", (20, 90, 300, 45))   # the stats header on the left of the module page

LABEL_RE = re.compile(r"^([A-Z]{2,3})\s*([XYΔ△Aα∆DΑ])$")
TYPE_CHAR = {"X": "X", "Y": "Y", "Δ": "D", "△": "D", "∆": "D", "D": "D", "α": "A", "Α": "A", "A": "A"}


class DetailError(RuntimeError):
    pass


def _gray(img: np.ndarray, x: int, y: int) -> float:
    return float(img[y - 1:y + 2, x - 1:x + 2].mean())


def read_masteries(img: np.ndarray, skills: int) -> dict[int, int | None]:
    """{技能序号: 专精 0-3}; a skill without a badge → None (cannot be mastered at this elite, or unread)."""
    out: dict[int, int | None] = {}
    for k in range(1, skills + 1):
        cx = SKILL_X0 + round(SKILL_DX * (k - 1))
        vals = [_gray(img, cx + dx, y) for dx, y in BADGE_CIRCLES]
        if min(vals) < BADGE_MIN:
            out[k] = None
            continue
        out[k] = sum(v >= FILLED for v in vals)
    return out


def module_label(text: str) -> tuple[str, str] | None:
    """"PUSY" / "CRU X" → ("PUS", "Y"); anything else → None."""
    t = "".join(c.upper() if c.isascii() else c for c in text.replace(" ", ""))   # 12-04 真机："PUSy"
    m = LABEL_RE.match(t)
    if not m or t.upper() == "MAX":                     # "MAX"（满级）长得像 "MA" + X
        return None
    t = TYPE_CHAR.get(m.group(2))
    return (m.group(1), t) if t else None


def read_panel(g: Game, img=None) -> dict:
    """The equipped module on the operator page: {"type": "X"/…/"ORIGINAL"/None, "stage": n|None, "locked": bool}."""
    hits = g.ocr(MODULE_PANEL_ROI, img)
    out = {"type": None, "stage": None, "locked": False}
    for h in hits:
        t = h.text.replace(" ", "")
        lab = module_label(t)
        if lab:
            out["type"] = lab[1]
        elif t.upper() == "ORIGINAL":
            out["type"] = "ORIGINAL"
        m = re.search(r"STAGE(\d)", t.upper())
        if m:
            out["stage"] = int(m.group(1))
    if out["type"] is None and any(re.fullmatch(r"模[组組]", h.text.strip()) for h in hits):
        out["locked"] = True                         # 精2 之前：只有灰色的"模组"和锁
    return out


def parse_cards(hits) -> list[dict]:
    """OCR hits of the module page → [{"type", "status": "max"/"locked"/"upgradable", "label": (cx, cy)}],
    only cards whose status area is on screen."""
    cards = []
    for h in hits:
        lab = module_label(h.text)
        if not lab:
            continue
        x, y, w, hh = h.box
        cx, cy = x + w // 2, y + hh // 2
        status = None
        for o in hits:
            ox, oy, ow, oh = o.box
            ocx = ox + ow // 2
            if abs(ocx - cx) > 70 or not (y + MODULE_STATUS_DY[0] <= oy <= y + MODULE_STATUS_DY[1]):
                continue
            if o.text.strip().upper() == "MAX":
                status = "max"
            elif re.search(r"解[锁鎖]", o.text):
                status = "locked"
        if status is None:
            if cy + MODULE_STATUS_DY[1] > 715:          # the status area is cut off: wait for the next scroll
                continue
            status = "upgradable"
        cards.append({"prefix": lab[0], "type": lab[1], "status": status, "label": (cx, cy)})
    return cards


def _upgrade_target(g: Game, at: tuple[int, int]) -> int | None:
    """Open the ︽ confirmation of one module, read "升至 N 级", tap ✗. Returns N (None when unread). Never confirms."""
    g.tap(at[0], at[1] + MODULE_BUTTON_DY, delay=1.5)
    n = None
    for _ in range(3):
        h = g.find(r"升至\s*(\d)\s*[级級]", UPGRADE_DLG_ROI)
        if h:
            n = int(re.search(r"升至\s*(\d)", h.text).group(1))
            break
        time.sleep(0.8)
    if n is None:
        g.save("module_dialog_unread")
        if g.find(r"确认将|確認將", UPGRADE_DLG_ROI) or g.find(r"升至", (800, 540, 480, 90)):
            g.tap(*UPGRADE_CANCEL, delay=1.2)
        else:
            g.back()
        return None
    g.tap(*UPGRADE_CANCEL, delay=1.2)
    if g.find(r"升至", UPGRADE_DLG_ROI):
        g.tap(*UPGRADE_CANCEL, delay=1.2)
        if g.find(r"升至", UPGRADE_DLG_ROI):
            raise DetailError("module upgrade dialog did not close")
    return n


def read_module_page(g: Game, equipped: dict) -> dict[str, dict]:
    """On the module page: {type: {"locked": bool, "level": n|None}} for every real module card (ORIGINAL left out)."""
    found: dict[str, dict] = {}
    for _ in range(2):                                   # the page opens scrolled to the equipped card: go to the top
        g.swipe(900, 220, 900, 620, duration_ms=500, delay=1.0)
    seen_prev = None
    for i in range(MODULE_SCROLLS + 1):
        hits = g.ocr(MODULE_PAGE_ROI)
        cards = parse_cards(hits)
        for c in cards:
            if c["type"] in found:
                continue
            if c["status"] == "max":
                found[c["type"]] = {"locked": False, "level": 3}
            elif c["status"] == "locked":
                found[c["type"]] = {"locked": True, "level": 0}
            elif equipped.get("type") == c["type"] and equipped.get("stage"):
                found[c["type"]] = {"locked": False, "level": equipped["stage"]}
            else:
                n = _upgrade_target(g, c["label"])
                found[c["type"]] = {"locked": False, "level": (n - 1) if n else None}
        # where the labels are: unchanged after a swipe → the list is at its end
        where = sorted((lab[1], round((h.box[1]) / 20)) for h in hits if (lab := module_label(h.text)))
        if i and where == seen_prev:
            break
        seen_prev = where
        if i < MODULE_SCROLLS:
            g.swipe(900, 560, 900, 260, duration_ms=700, delay=1.2)
    return found


def read_detail(g: Game, name: str, elite: int, skills: int, modules: list[dict]) -> dict:
    """On `name`'s operator page: {"mastery": {k: m|None}, "modules": [box.json-style dicts] | None,
    "equipped": type|None, "module_error": why the modules were not read (only then)}. `modules` are the operator's real modules from the game data (uniequip entries).
    Leaves the operator page as it was (comes back from the module page)."""
    img = g.screencap()
    mastery = read_masteries(img, skills) if elite >= 2 else {k: 0 for k in range(1, skills + 1)}
    panel = read_panel(g, img)
    if elite < 2 or not modules:
        mods = [_box_module(m, locked=True, level=0, equipped=False) for m in modules]
        return {"mastery": mastery, "modules": mods, "equipped": panel["type"]}
    if panel["type"] is None and not panel["locked"]:
        # 12-04 凛御银灰：游戏数据里有模组、这个服还没上，干员页没有模组面板（点"管理"那里会进详细资料页）
        return {"mastery": mastery, "modules": None, "equipped": None, "module_error": "no module panel"}
    g.tap(*MODULE_MANAGE, delay=2.0)
    try:
        g.wait(*MODULE_PAGE_MARK, timeout=6)
    except TimeoutError:
        g.save(f"module_page_fail_{name}")
        _back_to_operator_page(g)
        return {"mastery": mastery, "modules": None, "equipped": panel["type"], "module_error": "module page did not open"}
    try:
        found = read_module_page(g, panel)
    finally:
        _back_to_operator_page(g)
    mods = []
    for m in modules:
        f = found.get(m.get("typeName2"))
        if f is None:
            continue                                     # not on this server yet (or not shown): leave it out
        mods.append(_box_module(m, locked=f["locked"], level=f["level"], equipped=panel["type"] == m.get("typeName2")))
    return {"mastery": mastery, "modules": mods, "equipped": panel["type"]}


def _back_to_operator_page(g: Game) -> None:
    """模组页 → 干员页（返回键有时要按两次）。回不去不报错：下一步会从干员列表重新进。"""
    from maapilot.crew.upgrade import on_operator_page
    for _ in range(3):
        g.back(delay=1.5)
        if on_operator_page(g):
            return


def _box_module(m: dict, *, locked: bool, level: int | None, equipped: bool) -> dict:
    return {"id": m.get("uniEquipId"), "name": m.get("uniEquipName"), "type": m.get("typeName2"),
            "level": level, "equipped": equipped, "locked": locked}
