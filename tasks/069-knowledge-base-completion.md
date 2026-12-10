# Task 069 · 知识库剩余能力交付

文档版本：v1.1

更新日期：2026-12-10

## 8. 顺序交付检查点

S1 · 用户明确授权完成任务 068 之后列出的五项。继续沿手动构建的现行设计，Windows/Linux 平台适配和 P1/P2 能力延期。工作区入场 HEAD 为 `74c1ad28`，保留既有设计、契约及测试差异。

用户选择使用自定义历史期限和容量阈值。默认版本、持久引用和在途依赖仍受保护。以下队列按业务依赖推进，不启动其它待办。

| 切片 | 验收结果 |
| --- | --- |
| 论文及资料同 Run | 同一确认冻结两个输入族、各阶段均可核查、同版发布；注入失败、取消和迟到，检查人工稿和候选产物。 |
| 资料检索到入库 | 从已确认的公开检索线索进入安全获取与现有解析；保留来源和失败诊断；人工确认后参与发布。 |
| PDF 表格 | 补通用来源核验、已验证结构或不可核验诊断，守住原文范围和发布门禁。 |
| 版本与权限 | 实际两 Project 同哈希，加版本错配、缺件、撤权及发布交错。 |
| 历史保留与容量 | 宿主配置自定义时间与阈值。验证历史资格、回收互斥、容量状态及引用保护。 |

原文读账本见[读账本](../docs/workorders/evidence/task069_knowledge_completion/reader.json)。本轮证据保存实际运行日志、退出码及 delivery_summary 输出。

### 实现与核验范围

- 联合补充构建共用一个写槽和一份入库确认。预览显示论文、资料、排除或失败项与摘要风险。发布失败保留人工稿，成功后释放未纳入的原始补充项，取消后不接受迟到的图谱结果。
- CKAN 接收只取已确认检索来源中的候选地址。接收、实际解析、补充确认和筛选确认各自校验当前资格。由公开 HTTP 适配器限制重定向与内容体积。部分下载失败继续显示原因，已确认资料可在原检索 Run 发布。
- 已有原生标签 PDF 可通过正式来源核验。采用完整标签清单、显式列头和逐字符映射。无法核验时保留待核验门禁。已有不兼容基线的项目首次增加这类表格仍会拒绝发布，独立隔离复现得到 STATE_REVISION_CONFLICT，默认版保持原值。需补受支持的全量重建路径。
- 两个独立发布 Project 的相同哈希资料已覆盖各自下载和引用回源、跨 Project 混用资料/原件/引用以及错版。复用任务 068 的真实模型跨版及撤权、缺件证据，当前验收未再次调用真实模型。
- 保留配置试算使用命令 `python -m rpb.adapters.knowledge_retention_report --project-id ID --retention-days DAYS --capacity-bytes BYTES`。通过 `RPB_KNOWLEDGE_REPORT_DATABASE_URL` 指定数据库，使用只读可重复读事务。实际回收还须独立记录依赖释放时间，隔离新读取与回收标记，保全重导所需的历史身份并处理共享对象。试算只计算已发布文件和文本对象。

### 执行证据

- 本任务使用定向读账本，压缩恢复后换用 k3-close-resume-20261210。工作区包含任务入场之前的文档、证据和代码差异，原变更继续保留。
- [联合首次存储验收](../docs/workorders/evidence/task069_knowledge_completion/joint-lineage-fixed/summary.json)记录成功、向量失败和图谱失败 3/3。本轮后续回归包含迟到取消。
- [前端生产构建](../docs/workorders/evidence/task069_knowledge_completion/frontend-production/summary.json)、[契约检查](../docs/workorders/evidence/task069_knowledge_completion/openapi-final/summary.json)及 [Python 变更文件 Ruff](../docs/workorders/evidence/task069_knowledge_completion/backend-lint-final/summary.json)通过。契约检查执行在独立 uv 缓存，项目环境未安装新依赖。
- [独立发布、PDF 与 CKAN 复审](../docs/workorders/evidence/task069_knowledge_completion/independent/source)及[隔离和保留复审](../docs/workorders/evidence/task069_knowledge_completion/independent/version)。旧版只有相同文件时的跨 Project、原生标签孤立结构及取消后迟到结果按实际行为核验。
- [隔离组合回归](../docs/workorders/evidence/task069_knowledge_completion/final-isolated-storage/summary.json) 42/42，通过 Chromium 资料接收操作。后续[边界复验](../docs/workorders/evidence/task069_knowledge_completion/final-boundaries/summary.json) 12/12，含未编号表格、无可用结构、迟到源结果、保留期限和容量。两批存在重叠。
- [澳大利亚公开 CKAN 实测](../docs/workorders/evidence/task069_knowledge_completion/public-australia-retry/summary.json)以匿名 GET 查询公开目录，成功下载并校验 118278 字节的公开 JSON。外部仅产生只读流量，未发布外部数据。完整同 Run 入库使用本地隔离回归。
- [契约方向性比较](../docs/workorders/evidence/task069_knowledge_completion/openapi-directional/summary.json)通过。保留旧响应形状的接受能力。严格按旧版响应模式解码的客户端应更新三个扩展 schema 才能展示新增的 CKAN 导入响应。
- [最终小范围复验](../docs/workorders/evidence/task069_knowledge_completion/post-annotation-storage/summary.json) 7/7。[三个新增模块的严格类型检查](../docs/workorders/evidence/task069_knowledge_completion/new-module-types-final/summary.json)通过。全仓严格类型检查在入场 HEAD 和当前源码均报告 61 个文件中的 689 项诊断，逐文件及消息比对无差异。整体工程验收保持开放。
