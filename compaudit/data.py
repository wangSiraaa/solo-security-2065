"""项目内人工合成文字。所有句子均为本项目自造的假词块，不含任何外部语料。

设计要点：
- 词块内有刻意重复的音节，使 n-gram 达到提取阈值（模拟重复符号/艺名特别多的课程）。
- A、B 两厅独立提交过同一个片段（共有词块），A 另有独家片段。
- 上一季遗留稿含退役厅独家片段，其余内容由在役厅在新季重新许可。
"""
from __future__ import annotations

# A 厅独家缩记稿（上期公用词表里藏有它的片段）
A_EXCLUSIVE = (
    "linmora linmora kiralin linmora kiralin"
    " morakira linmora sanari kiralin sanari"
)

# A、B 两厅独立提交的相同正文（共享片段来源）
SHARED = (
    "tavalen tavalen lentava valenta tavalen"
    " lentava tavalen korivali lentava korivali"
)

# B 厅本季新正文，只用公开词（无 A 独家片段）
B_NEW = (
    "tavalen lentava valenta korivali korivali"
    " lentava valenta tavalen noventa noventa"
)

# 长稿：紧凑班用，验证实际编码后大小
LONG = (
    "tavalen lentava valenta korivali " * 40
    + "noventa korivali lentava " * 30
)

# 上一季遗留稿：带退役厅 R 旧稿的痕迹编号，但正文由在役厅 B 在新季重新许可，
# 不含 R 独家片段 romavik（该片段只存在于 R 自己的旧稿 ms-R-old）
LEGACY = (
    "tavalen lentava valenta korivali tavalen"
    " lentava valenta korivali noventa tavalen"
)

# 离线容量装不下的艺名/重复符号课程（极长且重复极多）
BULKY = ("zazakaka zazakaka " * 400) + ("miruvina miruvina " * 400)

# 公开模板（常驻词表的唯一合法来源）
PUBLIC_TEMPLATE = (
    "tavalen lentava valenta korivali noventa"
    " tavalen lentava valenta korivali"
)

# R 厅（已退休）的旧稿，只有它出现 romavik 片段
R_OLD = "romavik romavik romavik vikroma romavik"


def all_texts() -> dict[str, str]:
    return {
        "A_EXCLUSIVE": A_EXCLUSIVE,
        "SHARED": SHARED,
        "B_NEW": B_NEW,
        "LONG": LONG,
        "LEGACY": LEGACY,
        "BULKY": BULKY,
        "PUBLIC_TEMPLATE": PUBLIC_TEMPLATE,
        "R_OLD": R_OLD,
    }
