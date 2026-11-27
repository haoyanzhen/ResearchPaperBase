# 联合知识版本综述工作流

版本 v1.7　2026-11-27

## 8. 顺序交付检查点

2026-11-27 用户已决定 D1 选 A。待写章节可以打开，首次成功时原子写入正文和修改记录。同一联合版和 27B 完成从浏览器确认大纲到人工保存、引用回读及拒绝未经确认的覆盖。2026-11-27，用户确认“这轮里程碑验收通过，补进项目状态”。该接受覆盖前述流程；明确确认后的替换进入下一轮单独验证。

当前检查点：2026-11-27 用户已验收原 Run 的[引言人工修订与确认](#章节自审后的人工修订和确认)，此前已验收首次生成与明确确认替换。

最新检查点：用户接受明确确认替换里程碑，本地提交 `32dd12fc`。同一引言已完成术语修订及人工确认，见[本轮验证](#章节自审后的人工修订和确认)。

初始 S1。用户授权在上次联合版与 27B 上通过浏览器验证大纲、章节草稿、人工编辑、引用回源和再生成保护，已设计问题可修复，遇未设计问题、冲突或里程碑停下。采用 V1/V2 作为本轮范围，终稿汇总和下载留待后续。上次通过仅限研究会话。原始证据目录为 [task057_review](../docs/workorders/evidence/task057_review/)。

已执行 delivery_context.py read 状态概览、设计权威性、执行步骤 §5，entry tasks/052-remaining-work-hierarchy.md。状态概览首次超出预算，扩大后见 status-read.json；前次 reader context 为 review57。

## 前次浏览器基线（决定 A 之前）

Chromium 156 在同一已登录项目中读回当前版本，核对模型选项并读取综述列表。项目、版本、浏览器版本和 HTTP 状态见[运行摘要](../docs/workorders/evidence/task057_review/browser-final.summary.json)及[工作台截图](../docs/workorders/evidence/task057_review/workspace.png)。工作台无综述操作，服务返回 JSON 404。首次尝试沙箱内数据库未能启动；主机运行第一次因测试脚本缺少绝对 URL 失败，修正后退出 0。三次均执行 delivery_summary.py --log，真实退出码分别为 1、1、0。本轮未创建综述，未派发 27B 请求，未改产品代码。大纲、章节、引用回源、人工编辑及再生成保护均待验证。

独立审查核对实际日志、退出记录与设计。未授权覆盖、失败、取消、过期修订必须保留人工稿，依据已定。经明确授权后是否以旧正文作为模型输入，不影响上述保护用例。

## D1 首次生成前的章节详情

章节条目已经有 ID。初次生成必须使用该 ChapterView 自身的 revision；当前公开详情规格又要求 content 与内容 trace 有值，正文默认至少一个字符且有生成或人工来源。此时尚无正文，不能填充占位内容。见 [04-01 字段约定](../docs/design/04-01_p0_operation_contracts.md#1-阅读与字段约定)、[04-01 第7节](../docs/design/04-01_p0_operation_contracts.md#7-review)及[04-02 目标说明](../docs/design/04-02_transport_task_file_contracts.md)。独立审查确认已有章节身份和修订足以启动任务，缺口仅在首次生成前的详情读取。

建议保留章节自己的 ID 和 revision，待写章节的 content、内容 trace 为 null；首次有效写入时一并生成正文与真实来源。另一选择是列表提供待写章节修订，首次写入前不提供章节正文详情。两种选择均保留章节级并发保护，浏览器请求路径与类型不同。前次用户要求遇到未设计问题或冲突时停下，前次记录止于该公开契约决定；大纲生成本身无此依赖。工程、自动业务验证和里程碑均未完成。恢复时更换 reader context，按最终决定验证首生成前、进行中、成功及失败后的详情，再走完整浏览器流程。

## 4. 本轮需求与验证

|场景|观察与证据入口|
|---|---|
|A 的待写详情|确认大纲后用真实章节 ID 打开；首次受理及运行中两字段为空，成功后正文和来源同时出现。见浏览器观测与 test_review_version_and_cancellation.py。|
|同一联合版及模型|从项目指针、模型选项、各次任务登记及实际模型调用四处对照。模型服务与 tokenizer 兼容性见 ready-a.summary.json。|
|大纲确认与低支撑|确认前拒绝章节生成，预览绑定大纲修订与版本；含低支撑风险时须逐项确认。见 test_review_commands.py 与 ReviewRuns.test.tsx。|
|章节撰写与人工编辑|生成与自审均用本次固定版本。保存后保留人工来源，旧审查仍绑定旧内容。冲突的编辑须由用户核对服务端稿，见前端复测。|
|引用回原文|逐条点击章节引用，对照证据 ID、同版文本修订、PDF 页与 Unicode 字符区间；从章节内下载的每份 PDF 对照冻结文件 SHA-256。|
|未经确认重新生成|页面打开预览后保留人工修改；直接以正确修订和模型但不带确认令牌提交，须收到业务拒绝。比较前后任务集合、正文、引用、修改记录及刷新后的输入。|
|版本、失败与权限|隔离 PostgreSQL 用调度顺序覆盖在途发布、首次失败、取消后的迟到写入、跨项目、删除引用中的版本、治理撤权和非终态任务过期幂等重放。|

## 5. 实现与执行记录

D1 选 A 已写入 04-01 §7.1 与 P27。新增 Review Run 持久化、受理/执行、原子写入、API 和工作台。本次针对大纲确认、章节生成与编辑切片；终稿等后续能力另列。所有真实生成均来自真实浏览器发起的受理，驱动器调用正式 ReviewWorker、本地嵌入运行时和 27B。简报仅含公开论文主题；本次测试在首次模型自审自动重读前，从工作台明确确认本简报分类。

主代理已执行定向读取与 entry，当前 context 为 review57-a，执行配方见 recipe-a.json；S3 工作区基线见 s3-snapshot。脚本接入、模型兼容、构建、浏览器和 PostgreSQL 运行均分别保存完整日志、命令、退出码及 delivery_summary 摘要。初次联调发现浏览器精确标签断言不匹配，以及 PostgreSQL 项目清理时版本外键约束时机错误，均保留首次记录。S3 独立复核还发现并修复过期活动任务收据重复创建、并发编辑冲突核对与草稿恢复，以及章节旧审查展示缺失。

### S4–S7 交付与范围

最终 Run 为 `c9ff141f-fc5d-4015-bad1-912b0950770a`，联合版本为 `60dca950-8224-4096-898e-44453cfc720f`。27B 完成大纲、章节各一次写作和自审。页面确认六章大纲，本轮生成引言。17 条文内编号逐一回到冻结 PDF 第 1、2 页；文件 SHA-256 为 `a85c3a560d423c705df56a6a5d98dcb2d46b540208ac45d1000d362987fce63f`。人工将“白道耀发”改为“白光耀发”并添加编者按；无令牌请求返回 409 STATE_CONFIRMATION_REQUIRED，任务数仍为 2。草稿自审指出“每年约 8 次”的 MOST 波段与能量阈值在章节内欠明确，留给作者审稿。

- [完整浏览器观测](../docs/workorders/evidence/task057_review/milestone/observations.json)；[最终界面重开同一 Run](../docs/workorders/evidence/task057_review/final-ui-readback/observations.json)。后者再次核对 17 条引用、文件、人工修改及拒绝覆盖，未调用模型。
- [两真实标签页](../docs/workorders/evidence/task057_review/two-window-observations.json)使用先前的联调 Run。复制标签独立保存后旧窗口收到 412，刷新仍能恢复自己的未提交稿及服务端对照稿。
- [独立 PDF 核对](../docs/workorders/evidence/task057_review/independent-pdf.summary.json)、[后端单元 1392 项](../docs/workorders/evidence/task057_review/unit-verified.junit.json)、[隔离数据库 102 项](../docs/workorders/evidence/task057_review/storage-verified.junit.json)、[前端 37 项](../docs/workorders/evidence/task057_review/frontend-clone-purge.summary.json)、[生产构建](../docs/workorders/evidence/task057_review/frontend-clone-purge-build.summary.json)。数据库用例经过临时独立库实际提交和清理。修改外键后，断言分别验证发布版本的不可变触发器和延迟外键，二者均拒绝非法变更。
- 独立审查发现的冲突恢复、草稿窗口隔离、审查建议展示和活动任务重放均已修复并复审。S5 保留既有模型配置、知识读取、原文文件访问和服务端校验，未额外改造无关模块。
- 独立部署的调度与整篇综述均不在本次实测范围。全仓架构检查的七处导入问题集中在既有论文列表路由；[入场提交复现](../docs/workorders/evidence/task057_review/arch-before.summary.json)与[当前检查](../docs/workorders/evidence/task057_review/arch-current.summary.json)一致。本轮工程结果供人工验收，未创建 Git 提交。


### 首轮人工接受与 Git 核验

2026-11-27 用户接受上列 Run 的首轮浏览器里程碑。接受时 HEAD 为 `1374611cdd9d5f6fa2754ec7f5644f95e87f1df6`，暂存区为空。已用 delivery_context.py 定向读取项目状态、设计权威规则、任务 entry、执行配方及实施入口“人工接受后的Git提交”；本次核验见[接受记录检查](../docs/workorders/evidence/task057_review/confirmed/acceptance.summary.json)。本条只更新人工接受状态，复用本节所列运行与独立审查。

前轮 S3 快照保留当时的文件内容，但 S6 的 [差异清单](../docs/workorders/evidence/task057_review/s3-final-diff.json)仅列 1 个新增、8 个修改路径，未保存这些最终文件的内容或摘要。其中包括 Review API、持久化、章节界面及测试；当前工作区还混有其他任务的修改。缺少上述最终字节的独立基准，本次暂停上一里程碑本地提交，保留工作区和暂存区。

### 明确确认后的章节重新生成

2026-11-27，用户授权同一 Run、联合版及 27B 对原人工引言明确确认替换，并逐项核对正文、修订、修改记录、引用。FR-017、FR-033、FR-035 及 04-01 §7 约束确认范围、成功后的写入及修订关联。旧人工稿只作为受保护的写入目标；实际生成输入使用原简报、已确认的大纲与同版证据。副作用为原隔离 Run 新增一个任务并成功替换其引言，以及实际模型的章节写作、自审各一次。

| 浏览器验证场景 | 本次观察 |
|---|---|
| 受理 | 同一 Run 和章节，点击“确认替换人工修改”。2 个原任务保持原值，第 3 个任务受理时，原人工稿与记录仍完整。[受理回执](../docs/workorders/evidence/task057_review/confirmed/live/accepted.json) |
| 成功写入与追溯 | 引言从人工修订 `363a83fc-45a2-4b65-ba38-4eea1cf50d9b` 切换到 Agent 草稿 `627e50b0-1210-41a5-93e5-a62fdeace71b`。浏览器显示最后修改者、修改时间及动作，旧自审和新自审按对应修订展示，大纲未变。[完整前后值](../docs/workorders/evidence/task057_review/confirmed/live/observations.json) |
| 持久化与引文 | 独立浏览器重开同一 Run，读取成功任务与同一修订，逐一点击 17 个引用，并核对冻结文本修订、字符偏移、摘录及下载 PDF 的散列，涉及第 1、2 页。[新会话记录](../docs/workorders/evidence/task057_review/confirmed/readback/observations.json) |

补齐章节界面最后修改者与来源动作的显示。明确确认后生成、刷新和回源两次运行均退出 0。新增组件用例在同一界面验证人工稿到新 Agent 稿的替换；[38 项前端测试](../docs/workorders/evidence/task057_review/confirmed/ui-test.summary.json)及[生产构建](../docs/workorders/evidence/task057_review/confirmed/ui-build.summary.json)通过。使用 delivery_context.py entry/read 与 delivery_summary.py --log，见[定向读取记录](../docs/workorders/evidence/task057_review/confirmed/reader-ledger.json)、[实测摘要](../docs/workorders/evidence/task057_review/confirmed/confirmed-browser.summary.json)及[回读摘要](../docs/workorders/evidence/task057_review/confirmed/final-readback.summary.json)。后台执行仍由测试程序驱动正式 worker。新稿包含“白道耀发”误译。经下一轮逐条核对，模型自审指出了频率外推的能量阈值，未指出中文误译。

### 明确确认替换的人工验收与提交范围

2026-11-27 用户明确“这轮里程碑验收通过，补进项目状态，按本轮快照核对并提交已验收范围”。本次提交覆盖前后两轮已接受的 task057 工作流及必要记录。以 confirmed/final-snapshot 归档的实际文件为准，单独提取 04-01 的待写章节契约和项目状态的综述条目。原 Run 第三项任务、新旧修订以及 17 项引用已在独立核对中通过，见[复核结果](../docs/workorders/evidence/task057_review/confirmed/regen-contract-audit.summary.json)。

本地提交 `32dd12fc91e1465e8c6bfb553933189fee570628`（父提交 `1374611c`）已逐个核对 76 个变更文件，提交后暂存区为空。必要产物及验收回执随提交保存；另有本地[提交范围清单](../docs/workorders/evidence/task057_review/manual/accepted-scope.json)及[提交后核验](../docs/workorders/evidence/task057_review/manual/commit.summary.json)。提交树中复核了任务单当时的全部相对链接以及浏览器脚本依赖的 joint 运行入口、版本成员审计和模型配置证明。复现真实浏览器生成仍需保留的隔离数据库、冻结原版 PDF、本地账号和原 27B 服务。源快照含混合工作区，完整归档留在原本地证据位置；其他任务改动与下一里程碑实现保留在工作区。

### 章节自审后的人工修订和确认

用户授权沿用 Run `c9ff141f-fc5d-4015-bad1-912b0950770a`、三篇论文联合版本 `60dca950-8224-4096-898e-44453cfc720f` 以及原 `qwen3.8-27b` 撰写并自审的引言。浏览器选择同一模型。人工保存与人工确认使用既有自审结果，两者均没有派发模型任务。FR-017、FR-033、FR-035 及 04-01 §7 是本轮依据。按交付配方执行 task entry 和定向 read，见[读取记录](../docs/workorders/evidence/task057_review/manual/ledger.json)。

| 核对项 | 实际观察 |
|---|---|
| 正文与修订 | 浏览器仅将引言第二段的“白道耀发”改为“白光耀发”。保存后修订由 `627e50b0-1210-41a5-93e5-a62fdeace71b` 变为 `84cd244f-a5b9-4d7b-9cde-2eab4a6aeb91`，此时尚未确认。[保存后实测](../docs/workorders/evidence/task057_review/manual/edit/observations.json) |
| 确认与修改记录 | 用户操作“确认章节”并在预览中选择“确认当前修订”。确认绑定已保存的章节修订与证据版本；内容修改时间、人工作者及来源动作 `Review.EditChapter` 保留。刷新及新会话均读回同一已确认修订，Run 仍有原来的 3 个任务。[预览](../docs/workorders/evidence/task057_review/manual/confirm/preview.json) · [确认结果](../docs/workorders/evidence/task057_review/manual/confirm/observations.json) |
| 审查意见归属 | 两次历史自审各有 4 条意见。前次绑定 `3ce12942…`，最近一次绑定 `627e50b0…`。页面逐条显示在对应旧稿下，修订和确认均保留全部内容与处理状态。最近一次自审引用英文“66 white-light flares”，并未要求修正中文译词；此次术语更正来自用户。 |
| 引用回源 | 在人工保存、确认和新会话回读三个阶段均逐条打开 17 个编号。引文文本、证据 ID、冻结文本修订、页内位置及原件 SHA-256 与上轮记录逐项一致，位于原论文第 1、2 页。[重开实测](../docs/workorders/evidence/task057_review/manual/readback-final/observations.json) · [原文截图](../docs/workorders/evidence/task057_review/manual/readback/source.png) |

本轮补齐章节确认预览、提交及页面状态，沿用章节锁、幂等回执和已注册证据校验。确认人、确认时间单独持久化。确认后旧的重新生成令牌失效，之后再编辑会撤销旧确认。[16 项后端单测](../docs/workorders/evidence/task057_review/manual/backend-unit-junit.json)、[5 项隔离数据库综述用例](../docs/workorders/evidence/task057_review/manual/backend-scope-final-junit.json)、[40 项前端测试](../docs/workorders/evidence/task057_review/manual/ui-test.summary.json)、[生产构建](../docs/workorders/evidence/task057_review/manual/ui-build.summary.json)通过。各验证均记录真实退出码并执行 delivery_summary.py。宽筛选同时选中入库预览，5 项预期空图技术配置的断言失败；在验收提交的隔离副本精确复现相同 5 项，见[基线核验](../docs/workorders/evidence/task057_review/manual/accepted/ingestion-baseline.json)。限定范围独立复审通过，见[实测审计](../docs/workorders/evidence/task057_review/manual/manual-review-audit.summary.json)和[最终核查](../docs/workorders/evidence/task057_review/manual/independent-s6.summary.json)。工程已收口，用户于 2026-11-27 已验收本次章节修订与确认里程碑，并授权按快照提交与推送。

### 后续工作

六章均为必需章节。引言已确认；测光、光谱与能量、耀发频率、观测局限、宜居性与结论这五章仍需撰写和确认。章节工作流还需补齐同章独立重审、应用或忽略建议、拒绝对过期修订执行操作，以及人工编辑大纲后使受影响的下游确认失效。

随后按已确认的来源修订汇总并终审。终稿流程还需支持保存当前 accepted 稿、拒绝稿件、下载 Markdown 及显式完成后只读。其他项目范围沿用已有任务地图。本节记录剩余工作，具体执行依用户后续授权。
