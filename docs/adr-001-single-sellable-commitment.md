# ADR-001：只售“每合同当期绑定词表”，常驻模板词表不作为可售承诺

## 背景
开馆前有两条可建词表的路线：

1. **常驻模板词表**：开馆前只取公开模板建一部，班间沿用同一部、同一老读机。
2. **每合同绑定词表**：每个合同从当期合法样本提取，紧凑班可打包，词表随本批绑定，
   重建需要培训工位。

## 决策
只把路线 2（每合同当期绑定词表）作为可售承诺（delivery kind=`pass`）。
路线 1 保留实现，仅用于对照与离线容量评估，任何 `pass` 交割都会被拒绝，
练习本（`exercise_book`）也必须基于合同绑定词表。

## 理由
- 题目要求“只选一种可售承诺”。
- 常驻词表无法响应撤出指令与逐合同授权撤回：退役厅历史片段会长期滞留，
  违背“清退后下一期不得把只在旧稿出现的片段随字典给别人”。
- 常驻路线对“本季艺名、重复符号特别多、装不进离线容量”的课程没有合规出口，
  只能改约；每合同词表则能用实际编码后大小逐批校验容量。
- 绑定词表随练习包一起冻结，旧阅读器订户不会被暗换：schema 版本不匹配直接拒交，
  而不是静默替换读机或词表。

## 代价与约束
- 重建必须串行占用培训工位（`training_job` 表，活动占用为 0 才允许新构建）。
- 词表与合同一一绑定，跨合同借用在打包阶段即被 `DeliveryRejected` 拒绝。
- 离线容量按 `payload + 绑定词表文件` 的实际磁盘大小判定，超限只给“改约”结论。

## 验证位置
- `tests/test_compaudit.py::DeliveryRules::test_resident_wordlist_is_not_a_sellable_pass`
- `tests/test_compaudit.py::DeliveryRules::test_wordlist_bound_to_other_contract_rejected`
- `compaudit/demo.py` 的 `resident_route_not_sellable` 与 `bulky_course_rebook` 结果。
