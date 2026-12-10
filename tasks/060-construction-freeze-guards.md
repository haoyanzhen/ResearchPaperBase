# 增量入库冻结与分析 Worker 锁校验

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

人工验收 · 2026-12-10 用户确认工作区内已列任务验收通过，接受增量入库冻结与人工内容保护。 [验收记录](../docs/workorders/evidence/task059_061_acceptance_2026-12-10/accepted.json)

S6–S7 · 三项失败修复已工程收口。关联回归 95/95，混合资料发布及综述回源 Chromium 回归 9/9，后端单测与架构测试 1,662/1,662。扩大预览回归的 5 个图谱元数据夹具失败在修复前副本重现，沿 task049 PUB-G02 跟踪。 [最终隔离回归](../docs/workorders/evidence/task060_construction_guards/storage.summary.json) · [混合发布](../docs/workorders/evidence/task060_construction_guards/mixed-browser.summary.json) · [图谱基线对照](../docs/workorders/evidence/task060_construction_guards/baseline-compare.summary.json)

S3–S5 · 独立复核无发现，SQLite 探针 19/19。复核覆盖实际资料 pin 查询、缺失字段的历史版本、异常形态、重复身份、其他项目及其他版本、三处 Worker 锁检查。复用已封存版本读取及原入库事务，文件可用性仍由后续准备阶段验证。 [独立复核](../docs/workorders/evidence/task060_construction_guards/independent/review.json) · [探针](../docs/workorders/evidence/task060_construction_guards/independent/probe.summary.json)

S2 · 入库受理前校验资料清单与版本 pin，分析 Worker 在读取任务输入前检查入库锁。原实现复现资料清单裸 ID、null、无对应 pin 的完整条目被受理，以及三个分析边界先抛出 `KeyError`。修复后入库冻结隔离回归 5/5，后端单测及架构测试 1662/1662。 [修改前冻结](../docs/workorders/evidence/task060_construction_guards/red-freeze.summary.json) · [修改前 Worker](../docs/workorders/evidence/task060_construction_guards/red-unit.summary.json) · [修改后冻结](../docs/workorders/evidence/task060_construction_guards/focused-freeze.summary.json) · [后端回归](../docs/workorders/evidence/task060_construction_guards/backend.summary.json)

S1 · 用户授权修复 [task059 基线对照](059-published-asset-architecture.md#5-验证计划与证据)中复现的三项失败，按现行规则复验增量入库受理和分析 Worker。范围限清单冻结校验和已确认候选的迟到执行保护。

## 1. 授权与范围

承接 [task049 入库与发布](049-ingestion-publication.md#4-需求追踪)、[task048 论文分析](048-paper-analysis.md)和 K3 已交付的混合增量发布。以 [构建默认行为](../docs/design/02-02_construction_versioning_appendix.md#3-构建默认行为)及 [版本与发布持久化](../docs/design/07_data_persistence.md#52-发布原子性与故障边界)为依据。

## 4. 验收规格

| 要求 | 用例 |
| --- | --- |
| 冻结前确认版本资料成员 | 字段缺失的历史纯论文版和空清单可受理。资料清单为 null、含裸 ID、缺必要字段或成员与版本 pin 不一致时，拒绝入库确认，保留当前 Run、写槽和发布头。合法混合版本仍继承相同资料修订 |
| 分析 Worker 先核对入库锁 | 读、派发、提交三处发现内容锁即返回修订冲突。已锁候选的任务载荷缺字段也不进入载荷读取和分析写入。正常论文及资料分析沿用现有流程 |

## 5. 验证计划与证据

定向复现、隔离 PostgreSQL/Chromium 受影响回归、后端单测、架构检查和独立复核。模型与供应商使用测试替身。

- 入库专项保留两种正例，原失败为 null 与裸 ID。新增无版本 pin 的完整清单条目反例，同时断言拒绝后 Run 载荷、写槽和默认版本保持原状。 [原失败](../docs/workorders/evidence/task060_construction_guards/red-freeze.summary.json) · [修复验证](../docs/workorders/evidence/task060_construction_guards/focused-freeze.summary.json)
- Worker 原先先读取 `job["input"]`，已锁定候选的缺字段任务在锁检查前抛出 `KeyError`。读、派发、提交现在均先返回 `STATE_REVISION_CONFLICT`。正常论文和资料分析纳入隔离回归。 [原失败](../docs/workorders/evidence/task060_construction_guards/red-unit.summary.json) · [相关集成回归](../docs/workorders/evidence/task060_construction_guards/storage.summary.json)
- 隔离 PostgreSQL 使用 Unix socket，结束后关闭并删除临时数据库。全仓导入图、契约检查及 18 项契约测试、变更文件 Ruff 和 mypy 通过。 [架构](../docs/workorders/evidence/task060_construction_guards/architecture.summary.json) · [契约](../docs/workorders/evidence/task060_construction_guards/contracts.summary.json) · [实际读取](../docs/workorders/evidence/task060_construction_guards/root-reader.json) · [命令与退出码](../docs/workorders/evidence/task060_construction_guards/verification-commands.json) · [候选指纹](../docs/workorders/evidence/task060_construction_guards/candidate-source.json)
