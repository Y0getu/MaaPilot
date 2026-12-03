"""op upgrade / mastery、craft：快捷脚本换成假的，Game 换成假的，不碰模拟器。"""
import json
from types import SimpleNamespace

import pytest

from maapilot import cli, paths
from maapilot.crew import core, lock
from maapilot.crew import craft as crew_craft
from maapilot.crew import manufacture, mastery, opdetail, shop, upgrade
from maapilot.flows import craft as craft_flow
from maapilot.flows import op
from maapilot.knowledge import items, recipes


def run(capsys, *argv):
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


class FakeGame:
    def __init__(self, *a, **k):
        pass

    def save(self, name):
        paths.DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        p = paths.DEBUG_DIR / f"{name}.png"
        p.write_bytes(b"png")
        return p


@pytest.fixture(autouse=True)
def device(monkeypatch):
    monkeypatch.setattr(lock, "external_maa_pids", lambda: [])
    monkeypatch.setattr(core, "Game", FakeGame)
    paths.PRIVATE.mkdir(parents=True, exist_ok=True)
    paths.CONFIG.write_text("emulator: {address: 'emu:1'}\n", encoding="utf-8")
    monkeypatch.setattr(op, "check_operator", lambda name: {"max_levels": [50, 80, 90], "skills": 3})


def journal_rows():
    return [json.loads(ln) for p in paths.LOGS.glob("*.jsonl") for ln in p.read_text(encoding="utf-8").splitlines()]


def test_upgrade_ok(capsys, monkeypatch):
    seen = {}

    def one(g, name, elite, level, skill):
        seen.update(name=name, elite=elite, level=level, skill=skill)
        return {"name": name, "elite": 2, "level": 1, "skill": 7, "reached": True, "start": {"elite": 1, "level": 70}}
    monkeypatch.setattr(upgrade, "upgrade_one", one)
    monkeypatch.setattr(upgrade, "leave_list_unfiltered", lambda g: None)
    code, out = run(capsys, "op", "upgrade", "遥", "--elite", "2", "--level", "1", "--skill", "7")
    assert code == 0, out
    assert seen == {"name": "遥", "elite": 2, "level": 1, "skill": 7}
    assert out["data"]["before"] == {"elite": 1, "level": 70} and out["data"]["after"]["elite"] == 2
    assert out["data"]["shot"].endswith("op_upgrade_遥.png")
    (row,) = journal_rows()
    assert row["command"] == "op upgrade" and row["ok"] is True
    assert lock.current() is None


def test_upgrade_partial_target_reads_current(capsys, monkeypatch):
    monkeypatch.setattr(upgrade, "read_operator", lambda g, n: {"name": n, "elite": 1, "level": 40, "skill": 4})
    seen = {}

    def one(g, name, elite, level, skill):
        seen.update(elite=elite, level=level)
        return {"elite": elite, "level": level, "skill": skill, "reached": True, "start": {"elite": 1, "level": 40}}
    monkeypatch.setattr(upgrade, "upgrade_one", one)
    monkeypatch.setattr(upgrade, "leave_list_unfiltered", lambda g: None)
    assert run(capsys, "op", "upgrade", "遥", "--level", "60")[0] == 0 and seen == {"elite": 1, "level": 60}
    assert run(capsys, "op", "upgrade", "遥", "--elite", "2")[0] == 0 and seen == {"elite": 2, "level": 1}


def test_upgrade_failure_is_honest(capsys, monkeypatch):
    def boom(g, name, elite, level, skill):
        e = upgrade.UpgradeError("promotion to 精2 not confirmed")
        e.reached = {"elite": 1, "level": 80}
        raise e
    monkeypatch.setattr(upgrade, "upgrade_one", boom)
    code, out = run(capsys, "op", "upgrade", "遥", "--elite", "2", "--level", "1")
    assert code == 1 and out["error"]["code"] == "shortcut_failed"
    assert "not confirmed" in out["error"]["message"]
    assert out["data"]["reached"] == {"elite": 1, "level": 80} and out["data"]["shot"].endswith("op_upgrade_error_遥.png")
    assert out["data"]["stage"] == "升级 / 精英化 / 升技能"
    assert journal_rows()[0]["ok"] is False and lock.current() is None


def test_upgrade_not_reached(capsys, monkeypatch):
    monkeypatch.setattr(upgrade, "upgrade_one", lambda *a: {"elite": 1, "level": 60, "skill": 7, "reached": False})
    monkeypatch.setattr(upgrade, "leave_list_unfiltered", lambda g: None)
    code, out = run(capsys, "op", "upgrade", "遥", "--elite", "1", "--level", "70")
    assert code == 1 and out["error"]["code"] == "shortcut_failed"


@pytest.mark.parametrize("argv", [["遥"], ["遥", "--elite", "3"], ["遥", "--elite", "1", "--level", "81"],
                                  ["遥", "--skill", "8"]])
def test_upgrade_bad_args(capsys, argv):
    code, out = run(capsys, "op", "upgrade", *argv)
    assert code == 2
    rows = journal_rows()                     # 参数写错也记一行（事后能查 agent 哪里用错了）
    assert len(rows) == 1 and rows[0]["command"] == "op upgrade" and rows[0]["exit"] == 2
    assert rows[0]["argv"] == ["op", "upgrade", *argv] and rows[0]["error"] == "bad_arguments"


@pytest.mark.parametrize("status,code,err", [
    ("started", 0, None), ("reached", 0, None), ("room busy", 1, "training_busy"),
    ("blocked: need farming {\"x\": 1}", 1, "short_materials"), ("rank unknown", 1, "shortcut_failed"), ("costs unreadable", 1, "shortcut_failed"),
])
def test_mastery_statuses(capsys, monkeypatch, status, code, err):
    seen = {}

    def start(g, name, skill, depot, max_rank=None):
        seen.update(name=name, skill=skill, max_rank=max_rank)
        return {"name": name, "skill": skill, "status": status, "target_rank": 1, "hours": 8}
    monkeypatch.setattr(mastery, "start_mastery", start)
    c, out = run(capsys, "op", "mastery", "遥", "--skill", "2", "--rank", "3")
    assert c == code and seen == {"name": "遥", "skill": 2, "max_rank": 3}
    assert (out["error"] or {}).get("code") == err


def test_craft_workshop(capsys, monkeypatch):
    monkeypatch.setattr(items, "resolve_item", lambda n: "30073")
    monkeypatch.setattr(items, "display_name", lambda i: "聚酸酯块")
    monkeypatch.setattr(recipes, "workshop_by_name", lambda *a: {"聚酸酯块": {"count": 1}})
    monkeypatch.setattr(craft_flow, "_offer", lambda iid: None)
    done = []
    monkeypatch.setattr(crew_craft, "goto_workshop", lambda g: None)

    def craft_all(g, n, t):
        done.append((n, t))
        return {"verified": True, "swapped": ["芳汀"], "overload": False}
    monkeypatch.setattr(crew_craft, "craft_all", craft_all)
    code, out = run(capsys, "craft", "聚酸酯块", "--count", "3")
    assert code == 0 and done == [("聚酸酯块", 3)] and out["data"]["station"] == "WORKSHOP"
    assert out["data"]["swapped"] == ["芳汀"] and "overload" not in out["data"]


# ---- 加工站心情：一次合完，心情用完在加工页面上换人（12-03 用户说的） -------------------------

def _craft_all_fakes(monkeypatch, fits, swaps):
    """fit_count 依次返回 fits；swap_operator 依次返回 swaps 里的名字（是异常就抛）。→ 记录 craft_once 的调用。"""
    calls = []
    fits, swaps = list(fits), list(swaps)
    monkeypatch.setattr(crew_craft, "select_formula", lambda g, n: None)
    monkeypatch.setattr(crew_craft, "recipe_mood", lambda n: 8)
    monkeypatch.setattr(crew_craft, "fit_count", lambda g, n, left: min(left, fits.pop(0)))

    def swap(g, need):
        s = swaps.pop(0)
        if isinstance(s, Exception):
            raise s
        return s
    monkeypatch.setattr(crew_craft, "swap_operator", swap)

    def once(g, n, t, selected=False):
        calls.append((t, selected))
        return {"verified": True}
    monkeypatch.setattr(crew_craft, "craft_once", once)
    return calls


def test_craft_all_enough_mood_one_batch(monkeypatch):
    calls = _craft_all_fakes(monkeypatch, [8], [])
    res = crew_craft.craft_all(object(), "聚合剂", 8)
    assert calls == [(8, True)] and res["swapped"] == [] and res["verified"] is True and not res["overload"]


def test_craft_all_swaps_when_mood_runs_out(monkeypatch):
    """心情只够 3 份：合 3 份，换芳汀进来，接着把剩下的 5 份合完（不回首页、不分成几条命令）。"""
    calls = _craft_all_fakes(monkeypatch, [3, 0, 5], ["芳汀"])
    res = crew_craft.craft_all(object(), "聚合剂", 8)
    assert calls == [(3, True), (5, True)]
    assert res["swapped"] == ["芳汀"] and res["times"] == 8 and res["verified"] is True


def test_craft_all_overloads_when_nobody_has_mood(monkeypatch):
    """换人页上没人心情够：剩下的照样合（游戏允许超负荷加工），记下 overload。"""
    calls = _craft_all_fakes(monkeypatch, [2, 0], [crew_craft.CraftError("no operator")])
    res = crew_craft.craft_all(object(), "聚合剂", 6)
    assert calls == [(2, True), (4, False)] and res["overload"] is True and res["swapped"] == []


def test_choose_operator_prefers_full_mood_with_workshop_skill():
    c = crew_craft.choose_operator
    a = {"name": "九色鹿", "mood": (24, 24), "workshop": False}
    b = {"name": "芳汀", "mood": (24, 24), "workshop": True}
    d = {"name": "泥岩", "mood": (12, 24), "workshop": True}
    assert c([a, b, d], 8)["name"] == "芳汀"
    assert c([d, a], 8)["name"] == "九色鹿"                    # 心情满的先于半满的
    assert c([d], 8)["name"] == "泥岩"
    assert c([d], 16) is None and c([{"name": "?", "mood": None, "workshop": True}], 1) is None


def test_craft_not_craftable(capsys, monkeypatch):
    monkeypatch.setattr(items, "resolve_item", lambda n: "30011")
    monkeypatch.setattr(items, "display_name", lambda i: "源岩")
    monkeypatch.setattr(recipes, "workshop_by_name", lambda *a: {})
    monkeypatch.setattr(craft_flow, "_offer", lambda iid: None)
    code, out = run(capsys, "craft", "源岩")
    assert code == 2 and out["error"]["code"] == "not_craftable"


def test_craft_dual_chip_not_restored(capsys, monkeypatch):
    monkeypatch.setattr(items, "resolve_item", lambda n: "3263")
    monkeypatch.setattr(items, "display_name", lambda i: "辅助双芯片")
    monkeypatch.setattr(manufacture, "make", lambda n, t: {"item": n, "made": t, "original": "赤金",
                                                          "restored": False, "shot": "private/debug/x.png"})
    code, out = run(capsys, "craft", "辅助双芯片", "--count", "2")
    assert code == 1 and out["error"]["code"] == "not_restored" and out["data"]["made"] == 2


def test_craft_shop_aborted(capsys, monkeypatch):
    from maapilot.knowledge.shops import Offer
    monkeypatch.setattr(items, "resolve_item", lambda n: "32001")
    monkeypatch.setattr(items, "display_name", lambda i: {"32001": "芯片助剂", "4006": "采购凭证"}.get(i, i))
    monkeypatch.setattr(craft_flow, "_offer", lambda iid: Offer(item="32001", shop="凭证交易所", tab="采购凭证区",
                                                                currency="4006", price=90))

    def buy(name, count, *, shop, tab, unit_price, currency):
        raise shop_mod.ShopAborted("余额 50 不够 90", balance=50)
    shop_mod = shop
    monkeypatch.setattr(shop, "buy", buy)
    code, out = run(capsys, "craft", "芯片助剂")
    assert code == 1 and out["error"]["code"] == "not_bought" and out["data"]["balance"] == 50
    monkeypatch.setattr(shop, "buy", lambda n, c, **k: {"before": 700, "after": 610})
    code, out = run(capsys, "craft", "芯片助剂")
    assert code == 0 and out["data"]["currency"] == "采购凭证" and out["data"]["balance_after"] == 610


def test_busy_device(capsys, monkeypatch):
    held = lock.acquire("other")
    try:
        monkeypatch.setattr(lock.os, "getpid", lambda: 4242)
        monkeypatch.setattr(lock, "pid_alive", lambda pid: True)
        code, out = run(capsys, "op", "mastery", "遥", "--skill", "1", "--rank", "1")
    finally:
        monkeypatch.undo()
        held.release()
    assert code == 4 and out["error"]["code"] == "busy"


def test_mastery_misread_costs_is_not_a_shortage(monkeypatch, tmp_path):
    """确认框的材料数没认全（配不上任何一阶的消耗）：不报缺材料，截图交给 agent。10-13 真机：卷3 57/15 被报成差 9。"""
    taps = []
    g = SimpleNamespace(tap=lambda *a, **k: taps.append(a), save=lambda n: tmp_path / f"{n}.png")
    costs = [[("卷2", 8)], [("卷3", 12), ("A", 4)], [("卷3", 15), ("切削原液", 6), ("D32钢", 6)]]
    monkeypatch.setattr(mastery, "open_plan", lambda g: "idle")
    monkeypatch.setattr(mastery, "pick_trainee", lambda g, n: None)
    monkeypatch.setattr(mastery, "_skill_costs", lambda n, s: costs)
    monkeypatch.setattr(mastery, "open_dialog", lambda g, s: {"target_rank": 3, "hours": 24,
                                                               "have_need": [(60, 1), (6, 6), (7, 6), (1, 1)]})
    r = mastery.start_mastery(g, "丰川祥子", 2, {}, max_rank=3)
    assert r["status"] == "costs unreadable" and r["short"] is None and r["shot"].endswith(".png")
    assert taps == [mastery.DLG_CANCEL]


def _hit(text, box):
    from maapilot.crew.core import OcrHit
    return OcrHit(text=text, box=box, score=1.0)


class ModulePageGame:
    """模组页：两页卡片（第一页 X 没满级、Y 锁着；滑一下多出 Δ 满级），︽ 打开的框写着"升至2级"。"""
    def __init__(self):
        self.page, self.dialog, self.taps = 0, False, []

    def ocr(self, roi=None, img=None):
        if self.dialog:
            return [_hit("确认将某模组升至2级?", (850, 570, 380, 30))]
        first = [_hit("CRUX", (852, 499, 48, 22)), _hit("SBLY", (900, 206, 52, 25)), _hit("解锁", (905, 255, 50, 25))]
        return first if self.page == 0 else [_hit("CRUX", (852, 199, 48, 22)), _hit("CRUΔ", (852, 499, 48, 22)),
                                              _hit("MAX", (855, 545, 45, 21))]

    def find(self, pattern, roi=None, img=None):
        import re
        return next((h for h in self.ocr(roi) if re.search(pattern, h.text)), None)

    def tap(self, x, y, delay=0.8):
        self.taps.append((x, y))
        if (x, y) == opdetail.UPGRADE_CANCEL:
            self.dialog = False
        elif y > 520 and self.page == 0:
            self.dialog = True

    def swipe(self, x1, y1, x2, y2, **k):
        self.page = min(self.page + 1, 1) if y2 < y1 else 0      # 往上滑看下面的卡；往下滑回到顶

    def save(self, name):
        return name

    def back(self, delay=1.2):
        pass


def test_read_module_page_reads_every_card(monkeypatch):
    monkeypatch.setattr(opdetail.time, "sleep", lambda s: None)
    g = ModulePageGame()
    found = opdetail.read_module_page(g, {"type": "Y", "stage": None})
    assert found == {"X": {"locked": False, "level": 1}, "Y": {"locked": True, "level": 0},
                     "D": {"locked": False, "level": 3}}
    assert (1120, 658) not in g.taps and opdetail.UPGRADE_CANCEL in g.taps


def test_read_module_page_equipped_stage_needs_no_dialog():
    g = ModulePageGame()
    found = opdetail.read_module_page(g, {"type": "X", "stage": 2})
    assert found["X"] == {"locked": False, "level": 2} and not g.dialog and opdetail.UPGRADE_CANCEL not in g.taps


def test_read_detail_without_module_panel_keeps_masteries():
    """12-04 凛御银灰：游戏数据里有模组、服里还没上，干员页没有模组面板：不点"管理"，专精照样读到，模组记成没读成。"""
    import numpy as np

    class NoPanel(ModulePageGame):
        def screencap(self):
            return np.zeros((720, 1280, 3), np.uint8)

        def ocr(self, roi=None, img=None):
            return []

    g = NoPanel()
    det = opdetail.read_detail(g, "凛御银灰", 2, 3, [{"uniEquipId": "u", "uniEquipName": "m", "typeName2": "X"}])
    assert det["modules"] is None and det["module_error"] == "no module panel"
    assert det["mastery"] == {1: None, 2: None, 3: None} and g.taps == []


def test_txwy_shop_offers():
    """台服：芯片助剂（采购凭证 90，不限）、模组数据块（高级凭证 20，每月 4 个）。12-04 真机。"""
    from maapilot.crew import shop as shop_mod
    from maapilot.knowledge import shops
    o = shops.offers("txwy")
    assert o["32001"].price == 90 and o["32001"].limit is None
    m = o["mod_unlock_token"]
    assert (m.tab, m.currency, m.price, m.limit, m.period) == ("高级凭证区", "4004", 20, 4, "month")
    assert {x.currency for x in o.values()} <= set(shop_mod.BALANCE_ROIS)
