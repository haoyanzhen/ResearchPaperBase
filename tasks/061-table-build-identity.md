# 表格构建身份字段对齐

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

人工验收 · 2026-12-10 用户确认工作区内已列任务验收通过，接受表格构建身份对齐。 [验收记录](../docs/workorders/evidence/task059_061_acceptance_2026-12-10/accepted.json)

S6–S7 · 表格构建身份对齐已工程收口。原 24 项通过；扩大隔离 PostgreSQL/Chromium 回归 172/172，含上一轮 140 项及此前失败的 8 项结构化表格生命周期。最终内容指纹与独立审查一致，临时数据库均已清理。 [结果对照](../docs/workorders/evidence/task061_table_build_identity/comparison.summary.json) · [扩大回归](../docs/workorders/evidence/task061_table_build_identity/related-storage.summary.json)

S3–S5 · 独立审查无发现，14 项单元、全仓架构和差异检查通过。审查核对了 PDF 项目和修订条件、当前 attempt 或历史基线保护、来源与文本摘要、未核验门禁和诊断围栏。历史重建代码及 24 项定向集成用例的文件指纹与入场一致。 [独立审查](../docs/workorders/evidence/task061_table_build_identity/independent/review.json) · [独立单测](../docs/workorders/evidence/task061_table_build_identity/independent/unit.summary.json)

S2 · 来源核验、待核验门禁与布局诊断均从构建输入读取 `asset_id` 与 `asset_revision`。受保护 PDF 查询、历史基线 pin 与派发围栏沿原规则。原 24 项隔离用例全部通过，后端单元和架构用例 1,662/1,662，严格类型及全仓导入图通过。 [定向回归](../docs/workorders/evidence/task061_table_build_identity/focused.summary.json) · [后端回归](../docs/workorders/evidence/task061_table_build_identity/backend.summary.json) · [静态检查](../docs/workorders/evidence/task061_table_build_identity/static-final.summary.json)

S1 · 用户授权对齐表格核验和发布门禁的构建身份字段，并复跑已定位的 24 项与相关回归。同一隔离批次在 `94f9a5fa` 为 24/24，首个坏提交 `60659584` 与入场工作区均为 1/24。沿途审计同时发现待核验布局诊断复用旧字段。改动范围包含该门禁依赖的布局诊断。 [四版本复跑证据](../docs/workorders/evidence/task061_table_build_identity/baseline-replay.summary.json)

## 1. 授权与范围

对齐内存构建候选身份，保留 [表格核验规则](../docs/design/06_agent_knowledge_services.md#a092-输入分块与可定位证据)及 [发布原子性](../docs/design/07_data_persistence.md#52-发布原子性与故障边界)。历史版本清单、数据库列和公开契约沿原语义读取。

## 4. 验收规格

| 要求 | 具名验证 |
| --- | --- |
| 核验来源 | 当前与旧基线 PDF 仍从同项目及指定资产修订读取，按 attempt 或版本 pin 核验，来源无法确认继续阻断。执行 `test_graph_boundary_storage.py`、`test_verified_table_construction.py`、`test_verified_table_boundaries.py` |
| 发布门禁 | 未核验表格保存待核验诊断，零模型派发和零发布。布局失败、诊断预算及 claim、lease、authority 变化继续沿原限制。执行 `test_table_publication_gate.py`、`test_table_review.py`、`test_knowledge_table_diagnostics.py` |
| 历史版本 | 旧封存保持原版可读，禁止旧 profile 混入新构建。执行 `test_graph_json_upgrade.py`、`test_structured_version_lifecycle.py`、`test_rebuild_publication.py` |

## 5. 验证计划与证据

隔离 PostgreSQL 17.11 与 pgvector 通过临时 Unix socket 运行，模型和来源使用测试替身。原 24 项用例 ID 与入场结果逐一核对，扩大回归覆盖图谱、表格核验、结构化版本生命周期和混合资料端到端发布。后端单元与架构用例 1,662/1,662，静态契约检查和 18 项契约用例通过。 [命令与实际退出码](../docs/workorders/evidence/task061_table_build_identity/verification-commands.json) · [定向读取](../docs/workorders/evidence/task061_table_build_identity/root-reader.json) · [产物指纹](../docs/workorders/evidence/task061_table_build_identity/candidate-source.json) · [契约检查](../docs/workorders/evidence/task061_table_build_identity/contracts.summary.json)
