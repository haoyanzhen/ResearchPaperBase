# Task 067 单篇论文补充与处理

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

S1 根据 2026-12-10 用户指令启动本项。工作区包含 task066 及更早任务的已有改动，以实际工作区为基线。本次指令授权单篇论文补充和失败处理恢复，未包含对上一里程碑的明确验收。主代理定向读取证据见 [reader.json](../docs/workorders/evidence/task067_paper_supplements/reader.json)，context `single-paper-s1`。

S2–S6 完成四入口、同一论文构建、替换及重试的实现与需求自验。独立复核发现网页与 DOI 草稿混合、旧分析响应投影及侧栏的阶段和栏位问题，已修正并复验。独立前端及后端复审通过。 [后端复审](../docs/workorders/evidence/task067_paper_supplements/independent/backend-s6/review.md) · [前端与契约复审](../docs/workorders/evidence/task067_paper_supplements/independent/ui-s6/review.md)

S7 本地工程收口，K3 单篇论文补充与处理已于 2026-12-10 获用户验收。工作区基线和实际校验命令见 [产物快照证据](../docs/workorders/evidence/task067_paper_supplements/final-artifacts.json)。

验收提交核对复用最终专项、扩大回归及独立复审证据。验收快照与工作区业务文件一致，本轮验证隔离提交的契约结构、版本、引用和文件范围。混合的项目状态与 API 设计仅取本任务段落，覆盖清单同步隔离设计指纹。 [提交核验清单](../docs/workorders/evidence/task067_paper_supplements/acceptance/preflight.json)

## 1. 目标与授权

提供 DOI、arXiv、URL、仅 PDF 四个手动补充入口，人工核对并确认元数据后进入同一论文构建流程。支持可恢复的解析失败、摘要降级和本轮候选替换 PDF。补齐处理与分析侧栏及来源标记。

## 2. 当前依据与基线

FR-023、FR-024、FR-025；领域附录 02-03 第 5–6 节；API 04-01 第 4 节和 A08；UI 03-02 P15、P18、P19。沿既有去重规则、构建槽、确认修订、材料分类及正式版本发布边界。

## 3. 修改落点

补充受理和准备队列、Run 论文候选输入和处理命令、构建工作台和论文证据展示、契约和验证。

## 4. 验收规格

| 需求 | 验收场景及测试 |
| --- | --- |
| FR-023 DOI、arXiv、URL 与仅 PDF | `test_paper_supplement_identifier_entry` 覆盖三类输入、PDF 直链、真实来源请求形状、幂等回执与项目隔离；`test_paper_supplement_file_validation_and_local_draft` 覆盖 PDF 内嵌字段、本地缺项、人工补标题、超限、损坏和错误类型。 |
| FR-023 受理、冲突、撤权与去重 | `test_paper_supplement_url_metadata_conflict_requires_source_choice` 验证冲突草稿拆分、所选 DOI 及原提交 URL；`test_paper_supplement_preparation_deduplicates_workers_and_rechecks_authority` 确定性交错验证重复领取和撤权。发布联验覆盖冻结、已发布项目内同标题命中和默认版本保持。 |
| FR-024 处理失败、重试与替换 | `test_paper_supplement_retry_replace_publish_and_preserve_previous_version` 覆盖原来源重试、新处理修订、未确认替换件和错标题拒绝、同一候选的真 PDF 替换、保留旧文件、入库内容锁和按版本读回。 |
| FR-024/025 摘要降级与人工内容保护 | 发布联验覆盖摘要原文进入分析与向量发布，且论文详情仍标为摘要；`test_paper_supplement_replacing_summary_keeps_human_analysis` 覆盖旧稿保留、结果失效和重新生成的既有覆盖保护。 |
| UI P15/P18/P19 | `test_paper_supplement_recovery_in_browser` 以真实 Chromium 覆盖无文本失败及摘要降级两种起始结果、PDF 上传与确认、替换、重新处理和侧栏。原有检索侧栏及资料入口仍由回归批次覆盖。 |

## 5. 验证计划与证据

定向入口使用 `delivery_context.py entry tasks/067-paper-supplements.md`，后续按 ledger 中的原文区段读取 FR、API、UI、项目状态和执行说明第 5 节。首次状态概览超过预算，随后读取当前业务切片原文行。pytest 与 Chromium 使用隔离 PostgreSQL、合成输入、真实 PDF 解析与可控来源和模型。工作区保存完整运行输出、真实退出码，再执行 `delivery_summary.py`。

- [最终专项联验](../docs/workorders/evidence/task067_paper_supplements/paper-s6-3210418/summary.json) 11/11。覆盖构建增量发布、旧版回读和两个 Chromium 场景。
- [受理接口最终复验](../docs/workorders/evidence/task067_paper_supplements/sources-final-2f5d774/summary.json) 6/6，覆盖最终标识受理实现。
- [扩大实库回归](../docs/workorders/evidence/task067_paper_supplements/storage-final-df92d17/summary.json) 135/135，包含既有资料构建、论文检索、筛选、处理、分析和发布。迁移回滚断言按操作前迁移修订核对。
- [后端单测及架构](../docs/workorders/evidence/task067_paper_supplements/all-unit-0f7570f/summary.json) 1,732/1,732。
- [前端构建](../docs/workorders/evidence/task067_paper_supplements/build-candidate-f02ef30/summary.json) 和 [前端单测](../docs/workorders/evidence/task067_paper_supplements/frontend-suite-a3447af/summary.json) 82/82，通过。
- [OpenAPI 结构](../docs/workorders/evidence/task067_paper_supplements/contracts-final-1ede890/summary.json) 与 [新增后端模块类型检查](../docs/workorders/evidence/task067_paper_supplements/types-new-files-1f1cd09/summary.json) 通过。严格契约消费者需同步论文补充来源、步骤类型和恢复响应。全仓 mypy 与当前 Git 基线同为 689 条既有诊断。 [类型基线对照](../docs/workorders/evidence/task067_paper_supplements/types-direction-9273a9e/summary.json)
- 普通沙箱无法启动 macOS PostgreSQL 共享内存。改用获准的临时实例，禁用 TCP、专用非超管角色并清理。 [初次环境结果](../docs/workorders/evidence/task067_paper_supplements/storage-baseline-a3280f9/summary.json)

## 6. 业务决策与里程碑验收

K3 单篇论文补充与处理为本次交接的验收范围。可在构建工作台提交标识或上传单个 PDF，确认元数据后启动补充构建。待处理结果显示失败或摘要降级时，先在补充入口确认新 PDF，再在候选中选择替换，重新处理并确认。发布依据和旧版结果可按版本核对。2026-12-10 用户在本对话明确验收：“「单篇论文补充与处理」验收通过，按流程提交本次改动”。

## 7. 单一交付报告

四入口、当前构建内的失败恢复和摘要来源展示已完成。PDF-only 元数据采用隔离本地提取与人工修正，URL 采用 DOI/arXiv、公开页面引用标签或 PDF 本地提取。真实供应商连通、LLM 元数据建议以及共享上传接口的全量机器契约继续跟踪。
