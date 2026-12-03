"""compaudit — 可重放的压缩词表来源审查与练习包交割（仅处理项目内人工合成文字）。"""

__version__ = "1.0.0"

# 练习包二进制格式魔数与版本
PKG_MAGIC = b"EXD1"
# 词表结构版本：常驻模板词表停留在 v1，当期合同词表为 v2
RESIDENT_SCHEMA_VERSION = 1
CONTRACT_SCHEMA_VERSION = 2
# 0..255 保留给 UTF-8 字面字节，词条 token id 从 256 起
FIRST_TOKEN_ID = 256
