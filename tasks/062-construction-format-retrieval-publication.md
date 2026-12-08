# 构建与知识库续补

文档版本：v1.0
更新日期：2026-12-08

## 8. 顺序交付检查点

人工接受 · 2026-12-08 用户回复“ok，验收通过，提交后看看知识库还有什么未完成的项”。接受任务 062 已交付的 YAML/YML 静态资料生命周期、手动多源和发布回归及评分取消修复。327 项隔离回归绑定已审工作区，包含未提交的其他交付。提交候选单独验证，范围限定为本任务及其证据。 [提交前核验](../docs/workorders/evidence/construction_followup_2026-12-08/acceptance/preflight.summary.json)

S6–S7 · 已工程收口。最终隔离回归按资料 44 项、检索与取消 117 项、发布 166 项分三批执行，共 327/327 通过。此前 task061 的 172 个用例均覆盖。首轮扩大回归的三项迁移和格式夹具小修已复验，两项取消用例各扩为两条边界场景。最终三批均确认临时数据库停止并清理。YAML/YML 于 2026-12-08 获限定人工验收。 [最终执行及覆盖核对](../docs/workorders/evidence/construction_followup_2026-12-08/regression-closeout.summary.json) · [最终后端单测与架构](../docs/workorders/evidence/construction_followup_2026-12-08/backend-post-cleanup.summary.json) · [独立复审核对](../docs/workorders/evidence/construction_followup_2026-12-08/reviewed-final-scope.json)

S3–S5 · 独立审查、覆盖复核与简化检查完成。独立审查指出标签只验证其与节点类型的兼容性，已修订契约措辞。补跨后缀同标题异正文和原件鉴权回归，复审无阻塞。复用既有资料发布及版本事务，保留格式适配器的静态预算。 [独立审查](../docs/workorders/evidence/construction_followup_2026-12-08/independent/review.json) · [独立单测](../docs/workorders/evidence/construction_followup_2026-12-08/independent/tests.summary.json)

扩大回归返工 · 首轮 305/310。CR14 改为比对实际入场迁移版本，保留重复写者、占槽降级和持久 Run 降级拒绝。Markdown/RST 用 P1 CSV 验证 415 和零登记。PD07 分别核对确认前清理、确认后保留候选和统计，沿 02-04 的已确认保护和 task049 已验收范围。评分取消仍保留人工决定及依据，仅在没有受保护候选内容时清理评分任务的临时输入和结果副本，单独保留已经确认的检索候选。 [首轮扩大回归](../docs/workorders/evidence/construction_followup_2026-12-08/related-storage.summary.json) · [独立夹具复审](../docs/workorders/evidence/construction_followup_2026-12-08/independent-fixtures/review.json) · [独立 PD07 复审](../docs/workorders/evidence/construction_followup_2026-12-08/independent-pd07/review.json) · [评分副本复现](../docs/workorders/evidence/construction_followup_2026-12-08/score-cancel-red.summary.json) · [独立评分取消复审](../docs/workorders/evidence/construction_followup_2026-12-08/independent-ps14/review.json)

S1 · 流程 v1.11。已核对 task040、task049、task058 和 task061。本轮以 YAML 两种扩展名为下一格式切片，同时补手动多源检索与发布回归。 [入场范围](../docs/workorders/evidence/construction_followup_2026-12-08/entry-status.txt) · [定向读取](../docs/workorders/evidence/construction_followup_2026-12-08/root-reader.json)

## 1. 目标与授权

2026-12-08 用户要求继续「构建与知识库」，补格式、多源检索和发布回归。本轮接入 PP-G02d 的 UTF-8 YAML/YML 手动资料，在默认来源策略下补手动论文多源检索的适配器回归，并扩大 task049/061 发布回归。YAML/YML 构成下一格式验收切片。多源回归沿用 M-P0-12 和 M-P0-18 的现行规则。

## 2. 当前依据与基线

格式范围以 [04-02 §4.2](../docs/design/04-02_transport_task_file_contracts.md#42-基础校验与解析边界) 和 [PP-G02d](046-paper-processing-gate.md#12-fr-024剩余范围与平台交接2026-10-30) 为准。检索按 [FR-021](../docs/design/01_functional_requirements.md#fr-021-多源论文与资料检索) 执行冻结、分源诊断和人工确认。发布按 [FR-026](../docs/design/01_functional_requirements.md#fr-026-知识库入库与图谱构建) 执行版本闭包、原子切换和完整零结果核验。入场 HEAD 为 d71ea4be，实际基线含既有未提交与未跟踪产物。

## 3. 修改落点

资料上传和准备通过 material_yaml.py 复用文本资料链，material_identity.py 登记原扩展名媒体类型和同组关系，工作台接受两种后缀。采用项目嵌入环境已使用的 PyYAML 6.0.3，读取语法事件并保留原始字符范围。集合限 128 层，文件限 50,000 个含引用权重的节点。原件媒体类型沿 [RFC 9512](https://www.rfc-editor.org/rfc/rfc9512.html)。检索与发布回归覆盖实际应用事务和适配器调度，使用合成来源响应。

## 4. 验收规格

| 规则 | 可观察结果及用例 |
| --- | --- |
| FR-023、024 / PP-G02d | 两种扩展名均保留注释、CRLF、Unicode 和附件字节。语法、编码、标签、别名及预算失败返回 422。表格伪装返回 415，失败无登记。无正文语法流保留准备失败。test_material_yaml.py、test_yaml_material.py |
| FR-022、025、026 / T-K3 | YAML/YML 按同一格式组判重，重复备用原件不进入发布。人工可确认模型草稿，发布后旧版可读取原句、字符范围和原件。移除后跨扩展名显式重导沿用资料 ID 并保存新修订。test_browser_txt_analysis_draft_and_publication、test_browser_material_publication_review 的 yaml、yml 参数 |
| FR-021、022 / 手动检索 | 同一冻结词调用三种 Provider。OpenAlex 以剩余额度取下一页，Semantic Scholar 超时后保留 arXiv 与 OpenAlex 结果及原始来源和词。用户确认后分组，阶段未发布。test_multi_source_http_pages_keep_provenance_and_partial_failure |
| FR-026 / 零结果 | 已发布基线存在时，两个来源均完整零条且经两次人工确认后才完成 no_change。分页证明矛盾或来源失败时不得走核验成功分支。三个场景均保留原版和发布事件总数。test_multi_source_zero_results_require_every_source_to_finish |
| FR-015、022 / 取消清理 | 未确认候选清理，检索确认后保留候选、来源、确认依据与统计。纯机器评分任务输入和结果副本清理，有人工评分时副本与依据保留。取消废弃候选或保持既有发布结果，迟到模型不得提交。PD07、PS05、PS14 与 test_run_temporary_cleanup |
| FR-026 / 受影响发布边界 | 复验首版、增量、回滚、迟到执行、表格发布、旧版 pin、图谱重建和资料回源。 |

## 5. 验证计划与证据

实际命令、完整日志、JUnit 和摘要保存在 [本轮证据目录](../docs/workorders/evidence/construction_followup_2026-12-08)。数据库运行使用仓库测试监督器启动独立 PostgreSQL/pgvector 临时 Unix socket。浏览器走本地应用，模型、嵌入和 Provider 响应使用测试替身。

后端单元与架构测试 1,681/1,681，前端单测 82/82，生产构建与依赖锁检查通过。Ruff、适配器严格类型、全仓导入图检查和 18 项契约测试通过，OpenAPI 与入场版本兼容。默认沙箱限制了数据库共享内存及现有测试的回环端口，在允许本地测试资源后复验。 [后端](../docs/workorders/evidence/construction_followup_2026-12-08/backend-final.summary.json) · [前端单测](../docs/workorders/evidence/construction_followup_2026-12-08/frontend-unit.summary.json) · [生产构建](../docs/workorders/evidence/construction_followup_2026-12-08/frontend-build.summary.json) · [契约](../docs/workorders/evidence/construction_followup_2026-12-08/contracts-reconfirmed.summary.json) · [静态检查](../docs/workorders/evidence/construction_followup_2026-12-08/static-retry.summary.json)

评分取消变更的额外 mypy 检查在 runs.py 的既有资料确认路径报告两处未标注类型。使用同模块路径替换为入场版本后复现相同诊断。该变更的 Ruff、格式和架构检查通过。 [本轮类型结果](../docs/workorders/evidence/construction_followup_2026-12-08/cancel-final-static.summary.json) · [入场类型对照](../docs/workorders/evidence/construction_followup_2026-12-08/cancel-types-shadow-baseline.summary.json) · [架构检查](../docs/workorders/evidence/construction_followup_2026-12-08/cancel-architecture.summary.json)

## 6. 业务决定与里程碑验收

沿用现行发布、权限与用户确认规则。YAML/YML 限定验收场景为上传带注释和别名的文件，确认资料及分析并发布，从综述打开引文和同字节原附件。移除后换扩展名重导，核对资料 ID 沿用、新修订生效及旧版引用仍可读。资料 PDF、Word、演示文档及线上 Provider 验收仍为后续范围。
