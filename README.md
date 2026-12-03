# 数据保留执行台

使用 Python 3.10 或更新版本，自带标准库即可运行。以下命令在当前目录记录合成示例。

    python3 retention.py register u1 lab form
    python3 retention.py process u1 archive 2026-10-01
    python3 retention.py show u1

运行 `python3 retention.py --help` 查看本地数据文件选项。命令把查询或更新结果输出为 JSON。

# compaudit：可重放的压缩词表来源审查与练习包交割

`compaudit/` 在同一套 sqlite + append-only 事件风格上实现合同词表来源审查、
整数编码练习包与交割校验，只处理 `compaudit/data.py` 内的人工合成文字、只用标准库。

    python3 -m unittest discover -s tests -v
    python3 -m compaudit.demo

完整说明见 `docs/README-compaudit.md`，可售承诺选型见
`docs/adr-001-single-sellable-commitment.md`。
