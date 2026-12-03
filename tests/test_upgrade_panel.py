"""干员页等级面板的读法（maapilot.crew.upgrade._parse_panel）：不连设备，用识字结果。"""
from maapilot.crew.core import OcrHit
from maapilot.crew.upgrade import _max_candidates, _parse_panel


def test_slash_read_as_one_is_dropped():
    assert _max_candidates("160") == [60]               # 繁中服真机：「/60」认成「160」
    assert _max_candidates("/60") == [60]
    assert _max_candidates("/Z0") == [70, 20]          # _parse_panel 先把 O 换成 0
    assert _max_candidates("90") == [90]


def test_parse_panel_e1_max_with_slash_misread():
    # 2026-11-30 繁中服：清流 精1 60/60 的面板识字结果（panel_fail_20261130-082702.json）
    hits = [OcrHit("60", (876, 102, 104, 74), 0.99), OcrHit("160", (970, 170, 47, 27), 0.9),
            OcrHit("EXP", (988, 126, 26, 14), 0.9), OcrHit("+", (1188, 122, 42, 39), 0.9)]
    assert _parse_panel(hits, [45, 60, 70]) == (60, 60)


def test_parse_panel_cap_unread_at_max():
    # 2026-12-04 繁中服：乌尔比安 精2 90/90，小字「/90」整个没读出来，经验条是 MAX：满级时大数字就是上限
    hits = [OcrHit("90", (875, 102, 105, 74), 0.99), OcrHit("EXP", (992, 130, 19, 8), 1.0),
            OcrHit("MAX", (1189, 136, 42, 18), 1.0)]
    assert _parse_panel(hits, [50, 80, 90]) == (90, 90)
    assert _parse_panel(hits[:2], [50, 80, 90]) == (90, None)          # 不是满级：不猜上限
