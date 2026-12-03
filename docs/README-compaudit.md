# compaudit — 可重放的压缩词表来源审查与练习包交割

仅处理项目内人工合成文字（见 `compaudit/data.py`，全部为本项目自造假词块，
不含任何外部语料）。仅依赖 Python 3.10+ 标准库；压缩使用 stdlib `zlib`，
编码稿只剩整数 token 流，练习包可解码恢复到实际原句。

## 隐喻到工程实体的映射

| 题目说法 | 系统实体 |
| --- | --- |
| 厅 / 退休的厅 / 清退 | `hall` + `withdrawal_order`（append-only 撤出指令）+ 退役标志 |
| 资料台登记原稿 | `manuscript` 与 `permission_event`（每合同授权/撤回，append-only） |
| 构建器提取短词到压缩字典 | `extractor.py` n-gram 统计 + `fragment` / `fragment_source` 来源台账 |
| 编码稿只剩整数 | `codec.py`：0–255 为 UTF-8 字面字节，256+ 为词表 token，zlib 压缩 |
| 可重放的词表来源审查 | `audit.py`：白名单、选入片段、磁盘编码、撤出指令四路对账 |
| 合同 / 离线读权 / 读机 | `contract`（离线容量）、`reader`（schema 能力、当班可用性） |
| 通过单 / 练习本 | `delivery` 两种 kind：`pass`（唯一可售承诺）、`exercise_book` |
| 冻结的实压词表通过单 | 词表文件落盘 + sha256 入账，交割时从文件实际读取 |

## 核心来源规则（`registry.fragment_eligibility`）

片段对某合同可用，当且仅当**至少存在一个**来源同时满足：
来源厅未退役（无未撤销撤出指令）且该稿对该合同的最新授权事件为允许。

- 退役厅独家片段：即使本期没有登记它的任何稿，也不得进入新词表，
  旧词表在审查中会被标出非法条目。
- 两厅独立提交同一片段：其中一厅退役或被撤许可，不影响另一厅在授权合同内正常使用。
- 授权事件与撤出指令均为 append-only，SQLite 触发器禁止 UPDATE/DELETE。

## 练习包格式

`EXD1` 魔数 + codec flags + 4 字节 meta 长度 + meta JSON + zlib 载荷 + sha256。
打包后立即回读并逐字比对登记原句；`verify` 命令从磁盘文件重新读取词表与包再验一次。

## 运行

```bash
python3 -m unittest discover -s tests -v     # 15 个测试
python3 -m compaudit.demo                    # 端到端场景，产物在 demo_artifacts/
```

CLI（默认 `compaudit.db` 与 `artifacts/`）：

```bash
python3 -m compaudit.cli hall-add B
python3 -m compaudit.cli hall-retire R decommissioned --day 2026-12-01
python3 -m compaudit.cli ms-add ms1 B "tavalen tavalen ..." --day d1
python3 -m compaudit.cli permit ms1 C1 allow --day d1
python3 -m compaudit.cli contract-add C1 --offline --capacity 100000
python3 -m compaudit.cli reader-add rd2 2
python3 -m compaudit.cli wordlist-build wl1 C1 --day d1
python3 -m compaudit.cli package-build pk1 wl1 C1 ms1 --day d1
python3 -m compaudit.cli deliver dv1 C1 rd2 pk1 pass --day d1
python3 -m compaudit.cli verify pk1
python3 -m compaudit.cli audit C1 run-1 --day d1
```

## 演示覆盖的事实（`python3 -m compaudit.demo`，14 条断言）

1. A 独家缩记在上期公用词表；撤掉 A 的留用许可后，新 B 包不含 A 独家片段。
2. R 厅清退后，其独家片段 `rom/vik/...` 不进入任何新合同词表；
   上期旧词表在审查报告中被标记非法条目。
3. A、B 独立提交的共享片段在撤 A 后仍由 B 的授权支撑，B 包可正常解码。
4. B 拿到冻结实压词表的 `pass` 通过单；练习本作为另一种交付物单独记录。
5. 窗口换旧读机（只支持 schema v1）时新 v2 词表交割被拒，已购离线读权者这班欠交。
6. 艺名/重复符号课程超出离线容量时只能改约，不暗换读机或词表。
7. 长稿用实际编码后大小与当班读机验收，回读逐字一致。
8. 上一季遗留稿：退役厅片段被剔除，其余内容重新许可后正常交割并回读一致。
9. 培训工位串行重建；常驻模板词表不具可售承诺资格（见 `docs/adr-001-*.md`）。

## 模块

- `store.py`：SQLite schema 与 append-only 触发器
- `registry.py`：登记、撤出、授权重放、片段合法性、培训工位
- `extractor.py`：合成文字的 n-gram 统计（仅处理登记稿）
- `wordlist.py`：合同/常驻词表构建、冻结落盘、sha256
- `codec.py`：整数 token 编码、zlib 压缩、带校验的包格式
- `delivery.py`：实际打包、读机/容量校验、两种交付、磁盘回读
- `audit.py`：四路对账的可重放审查，结果写 `audit_run`
