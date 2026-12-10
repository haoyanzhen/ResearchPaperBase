# Q1/T3 已发布资产查询分层

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

人工验收 · 2026-12-10 用户确认工作区内已列任务验收通过，接受发布资产列表的应用层路由。 [验收记录](../docs/workorders/evidence/task059_061_acceptance_2026-12-10/accepted.json)

S6–S7 · Q1/T3 工程收口。审查文件指纹与最终工作区一致，架构检查从 8 项违规降至 0。权限、历史版本与原游标的限定回归通过。扩大回归发现的 3 项失败均在原实现复现，发生在本任务范围之外的增量入库冻结及分析 Worker 锁校验。 [最终产物指纹](../docs/workorders/evidence/task059_published_assets/candidate-source.json) · [基线对照](../docs/workorders/evidence/task059_published_assets/regression-compare.summary.json)

S3–S5 · 独立审查无发现。审查者自行通过架构检查，并用模拟授权与存储对两个 HTTP 入口做 28 项前后差分，核对响应、游标字节及读取顺序。覆盖复核确认隔离环境另有真实 PostgreSQL 授权、历史版和签名游标证据，Chromium 资料链路覆盖换版续页。复用原签名分页和投影，保留应用层用例及单个读端口。 [独立复核](../docs/workorders/evidence/task059_published_assets/independent/review.json) · [差分验证](../docs/workorders/evidence/task059_published_assets/independent/differential-summary.json)

S2 · 已接通 API → 应用查询 → 适配器。原路由和新路由的隔离 HTTP 回归均为 5/5，全仓导入图由 8 项违规变为通过。扩大回归、基线对照与独立复核待收口。 [定向读取](../docs/workorders/evidence/task059_published_assets/root-reader.json) · [变更前 HTTP](../docs/workorders/evidence/task059_published_assets/baseline-http-isolated.summary.json) · [变更后 HTTP](../docs/workorders/evidence/task059_published_assets/focused-http.summary.json) · [最终架构检查](../docs/workorders/evidence/task059_published_assets/architecture-final.summary.json)

S1 · 用户于 2026-12-08 授权修复 `published_papers.py` 的八项越层导入，保持接口、权限、知识版本及分页行为，并验证受影响回归与全仓架构检查。工程修复无新增业务决策。任务限 Q1/T3。

## 1. 目标与授权

`GET /api/v1/projects/{project_id}/papers` 和 `GET /api/v1/projects/{project_id}/materials` 通过应用层查询读取已发布资产。以现有 HTTP 可观察行为和架构规则作为验收基线。

## 2. 当前依据与基线

- Q1/T3 · [架构边界](../docs/design/00_layers.md#1-设计基线) · [知识读取契约](../docs/design/04-01_p0_operation_contracts.md#5-知识读取与采用新版本)。
- `d71ea4be` 及实际工作区。`published_papers.py` 既有八项适配器层导入。新测试先在原路由验证契约。

## 3. 修改落点

API 路由、已发布资产应用查询、读存储适配器与装配入口。复用现有鉴权事务、项目锁、已发布版本读取、资产投影和签名分页。

## 4. 验收规格

| 要求 | 用例与预期 | 执行依据 |
| --- | --- | --- |
| ARC-01 分层 | 全仓导入图检查通过。HTTP 层调用应用查询，应用端口不暴露数据库连接 | `scripts/check_architecture.py`、`tests/architecture`、独立审查 |
| 既有接口 | 论文、资料返回相同资产投影、实际知识版本及公共分页元数据。未知参数和非法页大小保留错误码 | `test_published_asset_lists_preserve_query_and_access_rules`、`test_browser_material_publication_review`、独立差分 |
| 项目授权 | 无会话、预期主体不符、跨项目、归档、删除及禁用分别保留既有结果 | `test_published_asset_lists_preserve_query_and_access_rules`、`test_download_url_rechecks_project_governance` |
| 版本选择 | 默认版、指定历史版、无版本、错项目版本及跨发布续页行为保持。读取保持在原鉴权事务内，知识库操作仅为查询 | `test_incremental_publication[success]`、`test_browser_material_publication_review`、独立查询顺序差分 |
| 分页 | 保留签名格式、页大小和排序。重复使用、被篡改、过期或绑定到其他类型、主体或版本的游标按既有结果处理 | `test_incremental_publication[success]`、`test_browser_material_publication_review`、独立差分 |

## 5. 验证计划与证据

隔离 PostgreSQL 17.11 与 pgvector 通过临时 Unix socket 提供正式 HTTP 回归，Chromium 资料发布场景覆盖跨发布续页。外部模型与嵌入使用测试替身，验证后确认实例停止且临时目录已删除。 [命令与实际退出码](../docs/workorders/evidence/task059_published_assets/verification-commands.json)

- `scripts/check_architecture.py` 退出 0，架构测试 41/41，静态契约检查和契约单测 18/18。变更范围 Ruff、格式及 mypy 通过。 [架构](../docs/workorders/evidence/task059_published_assets/architecture-final.summary.json) · [架构用例](../docs/workorders/evidence/task059_published_assets/arc-unit.summary.json) · [契约](../docs/workorders/evidence/task059_published_assets/contracts-final.summary.json)
- 隔离集成 73/75。两个增量入库冻结用例在构建接受阶段未拒绝异常资料清单，原实现复现相同失败。已执行的发布资产列表断言均通过。 [最终集成](../docs/workorders/evidence/task059_published_assets/integration-final.summary.json) · [原实现对照](../docs/workorders/evidence/task059_published_assets/baseline-storage-failures.summary.json)
- 后端单测 1617/1618。分析 Worker 锁校验的空任务输入触发 `KeyError: 'input'`，原实现复现。 [后端单测](../docs/workorders/evidence/task059_published_assets/backend-unit-isolated.summary.json) · [原实现对照](../docs/workorders/evidence/task059_published_assets/baseline-unit-failure.summary.json)

## 6. 业务决策与里程碑验收

行为保持型工程任务，沿现有规则验证。
