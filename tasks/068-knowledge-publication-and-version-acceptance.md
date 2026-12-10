# Task 068 · 知识库发布与按版访问验收

文档版本：v1.1

更新日期：2026-12-10

## 8. 顺序交付检查点

人工验收 · 2026-12-10 用户确认验收本轮交付。通过范围为旧版论文与新增资料的故障补偿和回收、真实 27B 同会话跨版及按版回源、非论文 PDF 的结构诊断与门禁。沿用已通过的专项、扩大回归及独立复审。第 5 节的开放事项继续跟踪。 [验收与提交记录](../docs/workorders/evidence/task068_knowledge_closure/acceptance/)

S1 · 本轮用户授权表格最后两项，发布、补偿与回收，以及版本、引用与权限。先以正常入口在隔离 Project 完成故障与回源复核，再检查真实模型跨版及 PDF 结构核验。其它已验收工作正在独立提交。历史保留时长和容量政策按现行决策职责处理。

入场执行了状态、设计权威性和 DELIVERY_TOOLS §5 定向读取，定位 task050/051/058/061 与 09 §4。状态概览及 task058 顶部超预算，改为读取相关行及 task058 §12。实际工作树和读账本见[入场记录](../docs/workorders/evidence/task068_knowledge_closure/)。

S2 · 混合版本发布的文件暂存回滚、向量写入失败、图谱写入失败三个场景通过。失败登记同步终结发布领取。原版 PDF 在补偿期间仍能下载。清理回收本 Run 未发布资料的暂存文件与修订，保留历史版本依赖、人工稿和诊断。失败 Run 经所有者显式清理后，原始上传可重新选择并经新 Run 的现行确认链发布。旧 Run 禁写和发布后的新版回收保护亦已验证。 [三项执行证据](../docs/workorders/evidence/task068_knowledge_closure/mixed-release/summary.json)

S2 · 实际非论文 PDF 的带线表格已在本机沙箱核对。修复诊断以论文修订字段查询资料 PDF 的问题。布局提议绑定资料原件与规范文本，结构未核验继续阻止发布。Chromium 回归以真实发布跨越同一研究 Session 的两个轮次，关页恢复后原引用分别绑定两版。LLM 和向量测试用受控替身。 [隔离联验](../docs/workorders/evidence/task068_knowledge_closure/pdf-citation-final/summary.json)

S3–S6 · 两组独立审查分别发现取消后发布领取诊断仍为运行中、历史引用测试只涉及摘要和账号级停用。已用公开取消入口覆盖图谱派发后的迟到响应，并用真实 PDF 补原件比对、物理缺件与恢复、项目访问撤销。独立复核通过全文原件和项目访问用例。 [补偿初审](../docs/workorders/evidence/task068_knowledge_closure/independent/publication/storage-summary.json) · [按版访问复审](../docs/workorders/evidence/task068_knowledge_closure/independent/version-final/summary.json)

S6 · 向量和图谱失败、临时文件回滚、取消后迟到及相关隔离存储回归 27/27。最终强化的向量清理、原 PDF 恢复与资产隔离断言 3/3。后端单测和架构 1732/1732。全量严格类型检查与入场源码各有 689 条同诊断，本轮比较无新增，类型检查仍未通过。 [隔离存储](../docs/workorders/evidence/task068_knowledge_closure/cancellation-final/summary.json) · [最终定向](../docs/workorders/evidence/task068_knowledge_closure/final-targets/summary.json) · [后端与架构](../docs/workorders/evidence/task068_knowledge_closure/backend-final/summary.json) · [类型对照](../docs/workorders/evidence/task068_knowledge_closure/types-compare/summary.json) · [取消补偿独立复审](../docs/workorders/evidence/task068_knowledge_closure/independent/publication-final/storage-summary.json)

S6 · 27B 回环入口恢复后，真实 Qwen 3.8 27B、离线 E5、Chromium 和隔离 PostgreSQL 同会话验收通过。使用合成 TXT 和 PDF，图谱抽取使用替身。首轮模型响应后、应用提交前发布 V2，首轮按 V1 回答 ALDER 为 24 毫伏；同一会话的 BIRCH 追问按 V2 回答 61 毫伏，并向模型传递完整的已采纳 V1 对话。重开，两条引文按原版本回源，错版返回 404，下载原件与上传逐字节相同。修复研究资料引用错误请求论文详情和下载端点的问题，浏览器按资产类型选择端点并校验 Project、资产和版本。 [真实验收](../docs/workorders/evidence/task068_knowledge_closure/live-27b-b-storage/summary.json) · [两轮记录](../docs/workorders/evidence/task068_knowledge_closure/live-27b-b/observations.json) · [会话截图](../docs/workorders/evidence/task068_knowledge_closure/live-27b-b/conversation.png) · [实际模型请求核对](../docs/workorders/evidence/task068_knowledge_closure/live-wire-check/summary.json)

S6 · 扩大隔离回归选中 197 项，先通过 190 项，跳过的 7 项需显式配置 Office 原件。复用限定验收的样本和本地 LibreOffice 复跑 Office 8/8，补齐这 7 项。前端在 Node 24 上通过 87 项与生产构建。 [扩大回归](../docs/workorders/evidence/task068_knowledge_closure/storage-broad/summary.json) · [Office](../docs/workorders/evidence/task068_knowledge_closure/office-regression/summary.json) · [前端](../docs/workorders/evidence/task068_knowledge_closure/frontend-final-supported/summary.json) · [构建](../docs/workorders/evidence/task068_knowledge_closure/frontend-build-supported/summary.json)

S7 · 本轮限定范围工程收口。最终浏览器及引用专项 7/7。修正两个丢失响应测试的同步点，仍逐项检查请求次数及持久状态。真实模型联验后增加资料图谱返回标签，按支持的 Node 24 独立复验相关前端 19/19。第 5 节所列完整验收缺口仍开放。 [最终浏览器复验](../docs/workorders/evidence/task068_knowledge_closure/browser-verified/summary.json) · [独立前端复验](../docs/workorders/evidence/task068_knowledge_closure/independent/frontend-supported/summary.json)

## 4. 需求与验收

| 依据 | 场景 |
| --- | --- |
| FR-023/026、KV-I05/I06、任务 058 §12 | `test_mixed_publication_failure` 注入暂存回滚和向量、图谱写入故障，验证旧头、历史原件、人工稿、失败诊断、补偿、后续成功；派发后取消测试验证迟到 Worker 和回收。 |
| FR-018/028、KV-V01/V02 | `test_research_browser_turn_history_stream_restore_and_original_evidence` 与 `test_live_27b_research_cross_version` 在在途回复中完成真实发布，旧轮保留原版，同 Session 下一问采用新版；重开后两轮引用分别按原版验证。 |
| FR-033、KV-C01–C04、KV-I07/I08 | `test_research_evidence_immutable_resolution_keeps_original_published_version` 核对正文和原 PDF，拒绝错版和错 Project，物理缺件返回 410，项目删除及账号停用后拒绝访问。同哈希的双已发布 Project 与独立 ACL 撤权另待具名覆盖。 |
| 06 A09.2、TRACK-018 | `test_pdf_material_table_diagnostics_bind_original_pdf` 经实际 PDF 沙箱读取原页布局，未经核验禁止发布；回收回归核对被依赖的历史文件。 |

## 5. 设计核对与开放事项

- 版本更迭沿用 2026-10-16 已确认的 [不可变版本快照及资产复用](../docs/design/02-02_construction_versioning_appendix.md#25-不可变逻辑快照与资产复用边界)。新旧版本可共用不可变资产修订，历史引用按原版本与原修订回源。新受理轮次用当时最新已发布版本。
- [历史保留与访问例外](../docs/design/02-02_construction_versioning_appendix.md#7-历史保留与访问例外)及[回收协议](../docs/design/07_data_persistence.md#53-在途读取与回收的并发边界)保护持久依赖和在途读取。历史版本自身的保留期限与容量阈值需人工决定。
- 混合发布故障测试覆盖已发布论文与本轮新增资料组成的版本闭包。同轮首次写入两类新成员的故障与竞争仍需单独验证。
- 通用 PDF 自动核验仍缺任意布局的可信证据，现行门禁与可信核验包保留。真实 27B 验收使用既有回环入口，激活用例前设 `KNOWLEDGE_27B_EVIDENCE` 为一个新的输出目录，并提供 `E5_TEST_MODEL_DIR`、`E5_TEST_PYTHON` 和已核对的 27B tokenizer 证明。真实模型测试默认跳过。
