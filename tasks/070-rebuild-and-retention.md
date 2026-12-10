# Task 070 · 表格重建与历史回收

文档版本：v1.2
更新日期：2026-12-10

## 8. 顺序交付检查点

S1 用户授权完成 task069 的剩余两项。已有 Project 可以走显式表格重建。历史保留默认一个月，版本容量默认五个，超过只报告；实际回收限到期且无依赖的产物。延期项不进入本轮。入口 HEAD 74c1ad28，复用未提交的 task069 实际产物，保留其他工作。

### 交付范围

- 已有项目可勾选“按当前规则重建已有知识并纳入本次补充”。冻结原基线，重新核验保留论文、资料及新输入，生成完整向量和图谱后原子发布。新版本沿用既有资产修订。来源无法核验时继续阻止发布。普通宿主支持原生标签来源；指定固定核验包的宿主仍依照所安装包的信任范围处理。
- 默认一个 UTC 日历月。原默认版在被替代且无依赖时开始计时。最后一个持久依赖解除时记录释放时间。上线前已存在且没有可证时间的历史版从首次确认无依赖的执行扫描开始计时。默认每 Project 五个可读版本，超限只返回告警。回收不受是否超限影响。
- 迁移 0036 保留发布历史、版本身份、移除后重导依据和共享对象。标记与读取经 Project 行锁互斥；标记后正式旧版读取返回 410。退役独占向量/图谱成员及断开的索引记录由数据库事务清除，文件在可重试队列中异步删除。
- 运维命令使用目标库环境变量 `RPB_KNOWLEDGE_RETENTION_DATABASE_URL`。默认只预览；使用 `python -m rpb.adapters.knowledge_retention --project-id ID --apply --storage-root PATH` 执行。文件根须与目标数据库配套。通过 `--retention-months` 和 `--capacity-versions` 覆盖默认值。命令每次处理一个项目，允许从宿主调度器按部署节奏运行。当前执行验收只使用隔离数据库和临时存储。

### 执行和审查

- 定向读账本及实际命令、日志、真实退出码和 delivery_summary 输出均见[本轮证据目录](../docs/workorders/evidence/task070_rebuild_retention/)。
- [Chromium 验收](../docs/workorders/evidence/task070_rebuild_retention/chromium-rebuild-final/summary.json)通过。浏览器选择重建，完成处理及人工分析确认，并在已有版本之上发布新表格版本。
- [混合基线独立验收](../docs/workorders/evidence/task070_rebuild_retention/independent-rebuild/summary.json) 6/6。保留旧论文及资料修订和字节，覆盖连续两次表格重建、权限撤销与依赖失效。
- [OpenAPI](../docs/workorders/evidence/task070_rebuild_retention/contracts/summary.json)及[前端构建](../docs/workorders/evidence/task070_rebuild_retention/build-ui/summary.json)通过。
- [最终隔离验收](../docs/workorders/evidence/task070_rebuild_retention/acceptance/summary.json) 35/35，包含浏览器、真实 PostgreSQL、PDF 沙箱及受控模型和嵌入。验证六版仅告警、期限、保护依赖、文件失败重试、读取互斥、迁移、混合发布和版本级回源。数据库与临时目录均已清理。
- [独立回收复审](../docs/workorders/evidence/task070_rebuild_retention/independent-retention/summary.json) 5/5，未发现遗留阻断。检查即时拒绝改绑、延迟外键、回收标记和新读互斥、共享文件与退役后读取。两轮复审与组合验收有重叠。
- [定向单元和架构](../docs/workorders/evidence/task070_rebuild_retention/unit/summary.json) 77/77。[相关模块类型](../docs/workorders/evidence/task070_rebuild_retention/types-final/summary.json)、[变更文件 Ruff](../docs/workorders/evidence/task070_rebuild_retention/final-lint/summary.json)和[最终契约](../docs/workorders/evidence/task070_rebuild_retention/contracts-final/summary.json)通过。

S7 两项在本轮授权范围内完成工程验收。实际产物指纹见 [artifact.json](../docs/workorders/evidence/task070_rebuild_retention/artifact.json)。用户于 2026-12-10 明确验收通过并授权本地提交。提交包含本轮重建和回收，以及本轮验收所依赖的任务 069 改动。生产回收未启用。
