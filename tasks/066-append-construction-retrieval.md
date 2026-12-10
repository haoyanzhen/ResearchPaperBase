# Task 066 同一构建追加检索与候选纠错

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

- 用户于 2026-12-10 验收任务 065 并指示“继续做下一个事项”。按原清单交付检索与候选纠错。任务 065 已单独提交 `972b436e`。
- DD-G04、DD-G01 与 DD-G05 的本轮范围为同一 Run 追加检索、跨 Run 论文身份裁决、检索资料撤销误合并和论文显式重导。自动验证及 S6 独立复审通过，S7 工程已收口。2026-12-10 用户明确确认“任务 066 验收通过，进行提交”。
- S1 使用定向读取账本 [reader.json](../docs/workorders/evidence/task066_append_retrieval/reader.json)，context `task066-s1`。任务 065 接受后核验与本轮验证分列。
- 本次验收基线为 [工作区产物指纹](../docs/workorders/evidence/task066_append_retrieval/reviewed-artifact.json)。

## 1. 已定行为

[FR-022](../docs/design/01_functional_requirements.md#fr-022-论文与资料去重评分与筛选)、[领域附录 §3.2](../docs/design/02-02_construction_versioning_appendix.md#32-同-run-返回检索与纯修订构建)、[操作契约 §6](../docs/design/04-01_p0_operation_contracts.md)、[DD-G04/05](042-paper-deduplication-gate.md#11-剩余fr-022子条目规划2026-10-29)。

## 3. 修改落点

- Construction 追加入口以 Run 当前修订受理，并持久记录输入修订、旧等待项、受影响阶段和候选。Worker 沿用项目槽与冻结来源，计算本 Run 各来源实际剩余额度并使用新尝试派发。原词、基线、时间范围、配置与输入快照保留。
- 论文去重保留旧人工分组，相关组新增来源时保留原判定并标记依据失效。跨 Run 可按本 Project 已发布身份核对同标题候选。资料检索候选允许在入库确认前撤销误合并，记录操作者和旧匹配目标，更新本轮计数并换发等待确认。纯上传资料的同标题异正文仍按 D-K3-03 改名。
- 显式论文重导复用候选纠错入口，以历史移除版本、修订和当前候选绑定用户确认。成功发布生成同一 ProjectPaper 和全局 PaperIdentity 的新内容修订。旧版及移除版可继续各自读取。当前关联内容保持只读。

## 4. 验收规格

| 要求 | 对应场景与用例 |
| --- | --- |
| DD-G04 追加资格、不可变初始输入、每源总预算 | `test_append_keeps_immutable_snapshot_and_only_uses_remaining_and_updates_affected_group`、`test_append_refuses_phase_revision_unconfirmed_duplicate_and_new_source`、`test_append_uses_remaining_material_budget_without_reopening_paper_budget` |
| DD-G04 诊断、人工内容与迟到结果 | `test_append_failure_preserves_previous_confirmed_candidates`、`test_append_cancel_discards_late_results`、`test_append_in_browser_keeps_same_run` |
| DD-G01 跨 Run 同标题身份、人工区分和已有候选匹配 | `test_cross_run_paper_distinction_and_later_match_use_published_project_ids` 验证出版后的两个身份及第三次检索中明确匹配。 |
| DD-G05 资料误合并撤销、统计与等待确认 | `test_material_split_preserves_source_and_updates_counts`、`test_material_split_refreshes_processing_proof_but_preserves_paper_work`、`test_material_split_in_browser` |
| PUB-G06 论文移除后显式重导 | `test_removal_published_scope[all]` 先验证普通检索不能恢复，随后验证错误证据和旧候选修订拒绝、显式确认重放、新版复用身份且原出版版和移除版不变。 |

## 5. 验证计划与证据

执行使用受控 Provider、可回收的 Unix socket 临时 PostgreSQL 17.11 和 Chromium。命令、完整日志、实际退出码和 `delivery_summary.py` 输出随各批次保存。任务 065 提交前复用其已验收测试证据，本轮回归与该提交核验分列。

- 最终定向联验 20/20，覆盖公开 API、真实提交、跨 Run、候选修订历史和浏览器入口。 [定向联验](../docs/workorders/evidence/task066_append_retrieval/candidate-final/summary.json)
- 受影响的构建、基线匹配、版本发布、公开回源和 Chromium 回归 136/136。专项与扩大批次有重叠。 [扩大回归](../docs/workorders/evidence/task066_append_retrieval/regression-first/summary.json)
- 最终前端构建上的追加检索与资料撤销 Chromium 复验 2/2。 [最终浏览器](../docs/workorders/evidence/task066_append_retrieval/chromium-reviewed/summary.json)
- 全量后端单测及架构 1,732/1,732，前端 Node 24 构建、类型检查与 82/82 单测通过。 [后端](../docs/workorders/evidence/task066_append_retrieval/unit-first/summary.json) · [前端](../docs/workorders/evidence/task066_append_retrieval/frontend-latest-check/summary.json) · [构建](../docs/workorders/evidence/task066_append_retrieval/build-reviewed/summary.json)
- S3 和 S6 独立检查冻结输入、续查额度、处理等待拆分保留论文作业、内容锁、论文历史目标和接口契约。独立定向单测 86/86，实库由主代理执行。 [独立首审](../docs/workorders/evidence/task066_append_retrieval/independent/review.md) · [独立复审](../docs/workorders/evidence/task066_append_retrieval/independent/s6/review.md)
- OpenAPI 结构检查通过。严格基线比较识别到追加响应、输入修订以及去重决定的契约扩展，已完成方向复审。 [结构](../docs/workorders/evidence/task066_append_retrieval/contract-synchronized/summary.json) · [严格比较](../docs/workorders/evidence/task066_append_retrieval/contract-direction/summary.json)
- Mypy 仍有 5 条已存在的类型诊断，使用已验收提交文件影射复现相同诊断。 [基线](../docs/workorders/evidence/task066_append_retrieval/mypy-baseline/summary.json) · [当前](../docs/workorders/evidence/task066_append_retrieval/mypy-final/summary.json)

## 6. 业务决定与里程碑验收

现有 FR-022、D-CW-03、D-K3-03 和移除后重导规则继续适用。本里程碑验收时先核对筛选等待点的“追加本轮检索词”，再核对同一 Run 中的新来源及重新确认。资料重复组可由用户填写理由并撤销，论文在成功移除后可从新的检索候选选择对应历史目标再走完整入库流程。

验收后按业务产物指纹复用测试和独立复审，隔离提交任务范围并核对规范指纹。 [提交前核验](../docs/workorders/evidence/task066_append_retrieval/acceptance-check/summary.json)
