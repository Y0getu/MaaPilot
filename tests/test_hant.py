"""繁中服（txwy）：识字结果和用户给的名字先繁转简，再和简体的代码、游戏数据比；国服原样不动。"""
from types import SimpleNamespace

import pytest

from maapilot.crew import core, hant
from maapilot.flows import _common
from maapilot.knowledge import items
from tests import resources


def test_table_is_well_formed():
    trad, simp = hant.TABLE_FILE.read_text(encoding="utf-8").splitlines()[:2]
    assert len(trad) == len(simp) > 2000
    assert len(set(trad)) == len(trad)                        # 一个繁体字只有一个对照
    assert all(t != s for t, s in zip(trad, simp))


@pytest.mark.parametrize("trad,simp", [
    ("等級", "等级"), ("幹員", "干员"), ("銀灰", "银灰"), ("離開羅德島基建", "离开罗德岛基建"), ("倉庫", "仓库"),
    ("專精", "专精"), ("製造站", "制造站"), ("採購中心", "采购中心"), ("編隊", "编队"), ("確認", "确认"),
])
def test_to_simplified(trad, simp):
    assert hant.to_simplified(trad) == simp


def test_simplified_and_ascii_untouched():
    for s in ("等级 干员 精英化 加工站", "LV 90", "15-15", "RMA70-12", ""):
        assert hant.to_simplified(s) == s


def _write_cfg(private, server):
    line = f"server: {server}\n" if server else ""
    private.mkdir(parents=True, exist_ok=True)
    (private / "config.yaml").write_text("emulator:\n  address: '127.0.0.1:16384'\n" + line, encoding="utf-8")


@pytest.mark.parametrize("server,on", [("txwy", True), ("Official", False), ("Bilibili", False), (None, False)])
def test_active_follows_server(_tmp_private, server, on):
    _write_cfg(_tmp_private, server)
    assert hant.active() is on


# ---- Game.ocr ----------------------------------------------------------------------

class _Tasker:
    def __init__(self, texts):
        self.texts = texts
        self.expected = None

    def post_recognition(self, kind, param, img):
        self.expected = list(param.expected)
        results = [SimpleNamespace(text=t, box=(i * 10, 0, 10, 10), score=0.9) for i, t in enumerate(self.texts)]
        detail = SimpleNamespace(nodes=[SimpleNamespace(recognition=SimpleNamespace(all_results=results))])
        return SimpleNamespace(wait=lambda: SimpleNamespace(get=lambda: detail))


def _game(texts, hant_on):
    g = core.Game.__new__(core.Game)
    g.tasker = _Tasker(texts)
    g._shot = None
    g.__dict__["_hant_on"] = hant_on
    return g


IMG = object()


def test_ocr_converts_on_txwy_and_filters_after_converting():
    g = _game(["等級", "幹員", "LV 90"], hant_on=True)
    assert [h.text for h in g.ocr(img=IMG)] == ["等级", "干员", "LV 90"]
    assert g.find(r"等级", img=IMG).text == "等级"                  # 写死的简体字在繁中服也找得到
    hits = g.ocr(img=IMG, expected=["干员"])
    assert [h.text for h in hits] == ["干员"]
    assert g.tasker.expected == []                                  # 简体 expected 不交给 MaaFramework（会滤掉繁体字）


def test_ocr_unchanged_on_official():
    g = _game(["等級", "等级"], hant_on=False)
    assert [h.text for h in g.ocr(img=IMG)] == ["等級", "等级"]
    g.ocr(img=IMG, expected=["等级"])
    assert g.tasker.expected == ["等级"]                            # 国服照旧交给 MaaFramework 过滤


def test_hant_read_from_config_once(_tmp_private):
    _write_cfg(_tmp_private, "txwy")
    g = core.Game.__new__(core.Game)
    assert g._hant() is True
    _write_cfg(_tmp_private, "Official")
    assert g._hant() is True                                        # 同一个 Game 只看一次配置


# ---- 名字 ----------------------------------------------------------------------------

OPS = {"银灰": {"rarity": 6}, "能天使": {"rarity": 6}}


def test_operator_name_accepts_traditional(monkeypatch):
    monkeypatch.setattr("maapilot.knowledge.gamedata.operators", lambda: OPS)
    assert _common.operator_name("銀灰") == "银灰"
    assert _common.operator_name("银灰") == "银灰"
    assert _common.check_operator("銀灰") == OPS["银灰"]
    assert _common.operator_name("不存在") == "不存在"


def test_unknown_operator_still_refused(monkeypatch):
    from maapilot.cliutil import CliError
    monkeypatch.setattr("maapilot.knowledge.gamedata.operators", lambda: OPS)
    with pytest.raises(CliError) as e:
        _common.check_operator("不存在的人")
    assert e.value.code == "unknown_name"


@resources.needs_data("character_table", "item_table")
def test_calc_need_accepts_traditional_operator_name():
    from maapilot.tools import calc
    d = calc.need("干员 杜賓 → 技能 2级", "技能 1级", ignore_goals=True)    # 繁体名：以前炸 UnknownNameError
    assert {i["name"]: i["count"] for i in d["need"]["items"]} == {"技巧概要·卷1": 2}
    assert d == {**calc.need("干员 杜宾 → 技能 2级", "技能 1级", ignore_goals=True), "object": d["object"]}


@resources.needs_data("item_table")
def test_fight_drops_use_simplified_names():
    from maapilot.tools import maa_cmd
    out = maa_cmd._drops({"龍門幣": 144, "基礎作戰記錄": 3, "固源岩": 3, "不知道的東西": 1})
    assert out == [{"id": "4001", "name": "龙门币", "count": 144}, {"id": "2001", "name": "基础作战记录", "count": 3},
                   {"id": "30012", "name": "固源岩", "count": 3}, {"id": None, "name": "不知道的東西", "count": 1}]
    # 12-02 真机 PR-C-2：繁中服叫「晶片」，国服叫「芯片」
    assert maa_cmd._drops({"先鋒晶片組": 1}) == [{"id": "3212", "name": "先锋芯片组", "count": 1}]


@resources.needs_data("item_table")
def test_no_cn_item_uses_a_txwy_term():
    """TERMS 换掉的词国服的物品名里不能有（不然会把真的国服名字换坏）。"""
    from maapilot.knowledge.gamedata import _items_by_name
    assert not [n for n in _items_by_name() for tw in hant.TERMS if tw in n]


def test_terms_applied_after_chars():
    assert hant.to_simplified("先鋒晶片組") == "先锋芯片组"
    assert hant.to_simplified("狙擊雙晶片") == "狙击双芯片"
    assert hant.to_simplified("晶片助劑") == "芯片助剂"
    # 12-03 真机：基建房间、加工站的按钮
    assert hant.to_simplified("設施資訊") == "设施信息"
    assert hant.to_simplified("點選進行加工") == "点击进行加工"


def test_item_accepts_traditional(monkeypatch):
    by_name = {"固源岩组": {"itemId": "30013"}, "龙门币": {"itemId": "4001"}}
    monkeypatch.setattr(items, "_items", lambda: {})
    monkeypatch.setattr(items, "_items_by_name", lambda: by_name)
    assert items.resolve_item("固源岩組") == "30013"
    assert items.resolve_item("龍門幣") == "4001"
    assert items.resolve_item("龙门币") == "4001"
    with pytest.raises(items.UnknownNameError):
        items.resolve_item("沒有這個")
