# Task 065 混合论文与资料检索

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

- 流程 v1.11，2026-12-10 用户指令“从混合构建和检索开始，先完成这个”，执行任务 058 的 CFG-05a 与 T-K3.3d.1。S7 工程已收口，2026-12-10 用户确认“验收通过，然后继续做下一个事项”。
- 所属里程碑 K3 混合检索。手动 Run 从论文源与公开资料源同时检索，呈现分类结果和失败范围，经人工确认后进入本 Run 去重阶段。自动验证及独立复审见第 5 节。
- 初始 Git HEAD 为 `ec00dfe7`。并行提交的已完成工作形成 `60007b55`，该提交与本任务分列。任务 065 的范围基线和定向读取指纹保存在 [证据目录](../docs/workorders/evidence/task065_mixed_retrieval/)。
- 定向读取使用 `delivery_context.py`，主账本 `reader.json`，上下文 `task065-start`。第一次启动时的大范围状态和 task058 entry 超预算，已补任务 058 第 332–339 行、状态第 35–50 行及本轮原始规范。验证及独立审查见第 5 节。
- 最终范围、工作区指纹和文档校验见 [人工验收基线](../docs/workorders/evidence/task065_mixed_retrieval/reviewed-artifact.json)。本轮按验收范围准备本地提交。

## 1. 目标与授权

- 在已有个人或系统数据源中配置公开 CKAN 目录。沿用源解析和检索词确认，检索结果记录可回溯的来源及文件线索。候选内分项失败、不可用来源和全部失败都有诊断。
- 交付范围截至检索确认和进入去重/筛选。资料后续评分、人工纠错、下载解析以及混合发布故障分别沿任务 058 原有责任项。生产 Provider 联验需具体目标和已有授权。

## 2. 当前依据与基线

- [FR-003](../docs/design/01_functional_requirements.md#fr-003-用户研究数据源配置管理) 的入口与资源地址分离、启用、限流及测试分类。
- [FR-021](../docs/design/01_functional_requirements.md#fr-021-多源论文与资料检索) 及[资产附录 §4](../docs/design/02-03_construction_assets_appendix.md#4-检索与候选处理) 的检索冻结、来源溯源、部分失败、人工确认及标题门禁；P1/P2 分期沿原规则。
- [任务 058](058-project-material-publication.md) 的 CFG-05a 与 T-K3.3d.1。

## 3. 修改落点

| 模块 | 职责 |
| --- | --- |
| Account & Config | 注册匿名 CKAN 协议、复用配置 CRUD、测试与启停策略。 |
| Construction | CKAN Action API 线索、按源预算、Run 候选与持久诊断、人工确认、候选按组展示。 |
| 前端及契约 | 配置与数据侧栏、论文/资料结果、保持已有字段兼容。 |

本次选择公开 CKAN 作为首个非论文来源。数据源类型为 `ckan`，入口填写目录根地址，保留站点的路径前缀，例如 `https://open.canada.ca/data/en`。适配器使用匿名 GET 调用 `/api/3/action/package_search`，以冻结检索词分页查目录元数据。连接测试取一个样本包并返回线索分类。 [CKAN API](https://docs.ckan.org/en/2.11/api/) · [加拿大开放政府 API](https://open.canada.ca/en/access-our-application-programming-interface-api)

| 资料线索或故障 | 检索行为 |
| --- | --- |
| 已接入的 P0 文件格式 | 从目录格式、MIME 或文件后缀识别线索。论文与可下载资料分计数。资源标题缺失显示待补充，人工确认检索后仍不参与去重。 |
| 网页、其它格式、缺链接 | 分类型记录诊断，单来源最多保留 20 条线索样本。此类线索不消耗可下载资料额度。 |
| 有日期范围 | 使用目录明确提供的 `issued`，应用 UTC 半开区间。日期缺失、无效、越界分项计数。 |
| 来源失败、限流和禁用 | 按来源与检索词保留诊断。一源失败时可核对成功结果。全部来源不可用时没有检索确认。 |
| 已有资料 | 人工确认后按本 Run 内及本 Project 资料标题／格式组生成初步去重判断。资料线索在入库预览中显示未纳入。 |

## 4. 验收规格

| ID | 验收要求 | 可运行用例 |
| --- | --- | --- |
| MR01 | 公开入口连接测试、匿名、启停、按词失败、系统配置保密 | `test_material_retrieval.py::test_mr01_*`；`test_mixed_material_retrieval.py::test_mr01_*` |
| MR02 | 同一 Run 保留论文与 P0 资料候选的来源证据，支持分页、日期、缺标题和跨词额度，网页或其它格式不耗可下载资料额度 | `test_material_retrieval.py::test_mr02_*`；`test_mixed_material_retrieval.py::test_mr02_mr03_mr04_mixed_retrieval_and_manual_gate`、`test_mr02_shared_run_budget_across_frozen_terms` |
| MR03 | 部分失败保留命中，全部失败无确认，来源在派发后禁用时丢弃该来源迟到的结果 | `test_mixed_material_retrieval.py::test_mr03_*`、`test_mr02_mr03_mr04_mixed_retrieval_and_manual_gate` |
| MR04 | 验证确认前后、陈旧确认、幂等重放、归档撤权及已发布资料匹配。确定无默认版本或已有资料改写 | `test_mixed_material_retrieval.py::test_mr02_mr03_mr04_mixed_retrieval_and_manual_gate`、`test_mr01_mr04_source_disabled_before_freeze_and_archived_confirmation`、`test_mr04_existing_material_match_keeps_published_revision_and_provenance` |
| MR05 | Chromium 核对分计数、来源与词、跳转、移动端无横向溢出及人工确认 | `test_mixed_material_retrieval.py::test_mr05_browser_mixed_results_jump_show_failure_then_confirm` |

## 5. 验证计划与证据

命令、原始输出、退出码及实际调用 `delivery_summary.py` 的结果见各批次目录。隔离 PostgreSQL 17.11 实例只接受临时 Unix socket，通过非管理员角色执行业务测试，Worker 的提交只落临时库。回环 HTTP 使用 CKAN Action API 响应格式，论文响应为受控测试数据。监督程序记录关停 PostgreSQL 及移除临时目录。

| 验证 | 结果与证据 |
| --- | --- |
| MR01–MR04 后端及协议边界 | 最终定向 49/49。放开本机回环和进程隔离后，全量单测及架构 1,732/1,732。 [定向摘要](../docs/workorders/evidence/task065_mixed_retrieval/search-boundaries-final/summary.json) · [后端摘要](../docs/workorders/evidence/task065_mixed_retrieval/unit-local/summary.json) |
| MR01–MR05 真实存储与浏览器 | 混合检索专项 11/11，受影响的来源设置、构建、基线匹配与发布回归 151/151。含发布版只读对照、来源禁用交错、显式来源删除、浏览器分组与移动端。用 Node 24 产物再跑具名 Chromium 用例 1/1。 [混合专项](../docs/workorders/evidence/task065_mixed_retrieval/mixed-acceptance/summary.json) · [扩大回归](../docs/workorders/evidence/task065_mixed_retrieval/storage-regression/summary.json) · [Chromium 复验](../docs/workorders/evidence/task065_mixed_retrieval/chromium-lts/summary.json) |
| 构建、前端及契约 | Node 24.22.3 和 npm 11.12.1 下前端 82/82，TypeScript/Vite 构建、改动范围 Ruff 和 OpenAPI 结构检查退出 0。 [前端构建与测试](../docs/workorders/evidence/task065_mixed_retrieval/frontend-lts/summary.json) · [契约](../docs/workorders/evidence/task065_mixed_retrieval/structure-reviewed/summary.json) |
| S3 与 S6 独立审查 | 检查配额隔离、无有效来源诊断、MIME、系统配置名与资源来源投影。独立反例与修复复审通过。 [S3](../docs/workorders/evidence/task065_mixed_retrieval/independent/review-notes.md) · [S6](../docs/workorders/evidence/task065_mixed_retrieval/independent/s6-review.md) · [来源标识复审](../docs/workorders/evidence/task065_mixed_retrieval/independent/s6-projection-checks/summary.json) |
| MR01–MR02 真实公开 CKAN | 用户于 2026-12-10 授权一次匿名公开查询。实际适配器以固定公开数据集 ID 发出 1 次 GET，收到 HTTP 200，返回 `OpenAPI Specification` JSON 资料线索及下载 URL。未获取文件内容，未发送项目资料或凭据。默认沙箱第一次在发送前失败，请求数为 0。 [首次日志](../docs/workorders/evidence/task065_mixed_retrieval/public-ckan/summary.json) · [线上联验](../docs/workorders/evidence/task065_mixed_retrieval/public-ckan-local/summary.json) |

首次默认沙箱执行不能启动 PostgreSQL 的共享内存，且阻止部分既有单测的回环监听和 PDF 进程隔离。后续隔离执行完成对应检查。扩大回归先发现旧资料计数断言、来源注册表固定认证模式和旧迁移号断言。最终批次核对可下载线索与独立诊断，按 Provider 能力构造配置，并比较拒绝降级前后实际数据库修订与当前脚本头。旧纸源的认证承诺仍由 SC02 的固定用例覆盖。Mypy 仍报告三条已有未注解诊断，使用 HEAD 文件作为 `--shadow-file` 复现同样诊断。严格契约对比对扩展返回非零并已完成方向审查。请求新增 `ckan`。响应增加可选字段和资料候选分支，使用旧枚举或封闭候选联合类型的外部客户端需要更新。 [类型诊断](../docs/workorders/evidence/task065_mixed_retrieval/types-final/summary.json) · [类型基线](../docs/workorders/evidence/task065_mixed_retrieval/types-baseline/summary.json) · [严格契约记录](../docs/workorders/evidence/task065_mixed_retrieval/gate-reviewed/summary.json) · [测试调整复审](../docs/workorders/evidence/task065_mixed_retrieval/independent/s6-regression-checks/)

## 6. 业务决定与里程碑验收

沿用已有来源及知识版本规则。用户授权的单次公开查询已执行，里程碑于 2026-12-10 获人工接受。浏览器验收场景使用一条确认检索词、一个论文成功来源、一个 CKAN 成功来源和一个失败来源。先核对右侧计数、失败来源及词，再从侧栏跳到两组结果，确认进入去重。 [MR05 浏览器用例](../backend/tests/integration/test_mixed_material_retrieval.py)
