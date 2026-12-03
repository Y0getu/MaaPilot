

def test_character_prefers_operator_over_trap_with_same_name():
    """Mon3tr、可露希尔：同名的召唤物 / 装置排在表后面，按名字找时要拿到干员本人。"""
    from maapilot.knowledge import gamedata
    for n in ("Mon3tr", "可露希尔"):
        try:
            c = gamedata.character(n)
        except gamedata.UnknownNameError:
            continue                       # 数据表里还没有这名干员
        assert c["profession"] not in ("TOKEN", "TRAP") and len(c["phases"]) == 3
