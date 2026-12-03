"""繁中服（txwy）的繁体字 → 简体字：识字结果、用户给的名字先转成简体，再和代码里写的简体字、游戏数据（国服）比。

只按单字对照（`hant_t2s.txt`：第一行繁体、第二行对应的简体，同一位置一对；用 Windows 的 LCMapStringEx
LCMAP_SIMPLIFIED_CHINESE 逐字生成），不做词级转换：界面上的字比的是按钮、标题，单字就够了。
不连设备、不导入 MaaFramework，可以离线测试。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

TABLE_FILE = Path(__file__).with_name("hant_t2s.txt")
SERVERS = frozenset({"txwy"})          # 界面是繁体字的服


# 繁中服的译名和国服不只是字形不同的词（逐字转完再换）。12-02 真机：掉落「先鋒晶片組」= 国服「先锋芯片组」。
# 国服的游戏数据里没有带「晶片」的物品，换掉不会认错别的。
# 12-03 真机：基建房间左侧「設施資訊」= 国服「设施信息」，加工站「點選進行加工」= 国服「点击进行加工」。
TERMS = {"晶片": "芯片", "资讯": "信息", "点选": "点击"}


@lru_cache(maxsize=1)
def _table() -> dict[int, str]:
    trad, simp = TABLE_FILE.read_text(encoding="utf-8").splitlines()[:2]
    if len(trad) != len(simp):
        raise ValueError(f"{TABLE_FILE.name} 两行长度不一样（{len(trad)} / {len(simp)}）")
    return {ord(t): s for t, s in zip(trad, simp)}


def to_simplified(text: str) -> str:
    """繁体字换成简体字，再把繁中服的译名换成国服的（TERMS）；本来就是简体、或不是汉字的原样不动。"""
    out = text.translate(_table())
    for tw, cn in TERMS.items():
        out = out.replace(tw, cn)
    return out


def active(cfg: dict | None = None) -> bool:
    """config.yaml 的 server 是繁体界面的服 → True。配置读不了 → False（按国服办）。"""
    try:
        from maapilot import config
        return config.server(cfg) in SERVERS
    except Exception:                                    # noqa: BLE001 - 读不了配置就按国服
        return False
