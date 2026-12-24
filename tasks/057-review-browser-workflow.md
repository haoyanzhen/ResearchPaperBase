# 联合知识版本综述工作流

版本 v1.80　2026-12-24

## 8. 顺序交付检查点

### 2026-12-24 章节交付人工接受与归档

用户明确通过本轮人工审批并授权提交推送。基线 codex 3306a31b，起始索引为空，保留其他工作。8f7afe9c 包含已验收的 21 个源码和测试文件，覆盖章节结构兼容、一次重写、自审未完成保稿、独立预览及接收异常恢复。复用 [Linux 实测](../docs/workorders/evidence/review41/REPORT.md)和原独立审查。共享文档只取本轮内容。归档报告、页面、关联样本与选定日志，构建包、临时库、配置和完整工作日志留本机。

本轮验收限定在上述章节能力。试用前仍需对齐当前章节未核验草稿和自审未完成的接口说明，在正式调度与实际选模路径上复验任务恢复和权限，并由成员核对同一课题的科学论断与来源。研究模块沿[首版核对](../docs/reports/research_v1_readiness.md)处理仪器归属、精度和适用条件，旧版测试与本次综述复测分开。未代签全站科研质量或干净安装恢复。

### 2026-12-24 Linux 章节写作接收复测

用户授权复测。S1–S2 锁定前次首章、原始 SSE、首答请求和知识版本。S3 独立核查见 /private/tmp/r41ind/check.json。S4–S5 去掉测试转接器的响应拼装，保留应用原生接收器，不改产品逻辑。试用站部署 20921cd0，隔离副本浏览器验证旧两例均可读，新测正文 4 轮，未核验草稿 0 轮，无可读输出 0 轮。S6 独立复核通过，见 review41/final.json、final.log 和 ledger7。S7 见 [复测报告](../docs/workorders/evidence/review41/REPORT.md)及 review41 的 web、posthealth、finaldiff2、close3 记录。finaldiff 复用已有报告路径失败，close2 检出该错误，改用新路径复核。生产调度、原生选模与里程碑验收仍开放。

### 2026-12-23 章节流中断保护

用户授权在写作流接收阶段保留残稿。S1–S2 先复现再接入，S3 独立探针 /private/tmp/r40ind/probe.summary 发现半帧 EOF 和旧回放返回类型问题，S4–S5 增加截断帧反例、恢复二元接口并复用原引用与提交事务。S6 327 项后端和架构、69 项前端、43 项隔离回归通过，独立复核 /private/tmp/r40ind/probe6.summary 和 storage6.summary。S7 核对 finaldiff、close 与文档版本，里程碑待人工验收。[验证报告](../docs/workorders/evidence/review40/REPORT.md)。未部署、未提交、未新增外部调用。

### 2026-12-23 Linux 未核验草稿实测

用户授权部署并复测原案例。S1–S2 [范围和补测](../docs/workorders/evidence/review39/PLAN.md)、Linux 备份切换、原失败稿回放。S3 独立复核 /private/tmp/r39ind/ind.json。S4–S5 第四轮流内错误后独立回读，补充模拟截断回放，修正测试转接器收尾。S6 [实测报告](../docs/workorders/evidence/review39/REPORT.md)及[逐轮原文](../docs/workorders/evidence/review39/index.html)。独立复审通过（/private/tmp/r39ind/end6.json）。S7 已核对发布哈希、文档、摘要和隔离清理记录，未改变产品逻辑或接入配置。人工验收待定。

### 2026-12-23 章节未核验草稿

用户授权实现重试失败后的残稿直出。S1–S2 严格区分预览和正式章节，复现旧版丢弃可读段落。S3 独立复核发现第二次返回合法结构但无效引用会丢稿，S4 增补重写无效引用、权限变化、人工稿与复制反例，S5 复用现有引用渲染和提交事务。S6 独立复核 /private/tmp/v38ind/probe6.json、end.json，修正新增失败任务的精确顺序断言并重跑 commands。两批合并复核 54/54 通过（/private/tmp/v38ind/merged.json）。S7 以 finaldiff、close2 核对变更、摘要、文档与哈希，里程碑验收仍待用户决定。详见[验证记录](../docs/workorders/evidence/review38/REPORT.md)。仅本地，未部署、未重新调用模型、未提交。

### 2026-12-22 自动写作重试与 Linux 复验

用户授权对严重残缺的章节写作自动重试一次，审核不变，部署并复验 Qwen4-Max。[方案](../docs/workorders/evidence/review37/PLAN.md) · [实测结果](../docs/workorders/evidence/review37/REPORT.md) · [逐轮对照及直出预览](../docs/workorders/evidence/review37/index.html)。S1–S2 实现及测试，S3 独立复核，S4 补齐协议和拒绝响应反例，S5 缩小结构异常捕获范围，S6 部署与复验。实验未改变试用站模型配置或将失败残稿并入正式正文。

### 2026-12-22 正文数组兼容与残句提示

用户授权沿用自审流程，兼容正文数组、提示疑似残句、更新 Linux 并复验 Qwen4-Max。S1 [范围](../docs/workorders/evidence/review36/PLAN.md)，S2 实现和回归，S3 只读复核，S4–S5 核对畸形输入与提示边界，沿用正文结构校验和提交保护，S6 [部署复验](../docs/workorders/evidence/review36/REPORT.md)与[网页](../docs/workorders/evidence/review36/index.html)。S6 独立复核通过（/private/tmp/r36ind/check6.json）。S7 本次工程与复验收口，保留此前未提交的成果，科研验收仍由用户决定。

### 2026-12-22 Linux 试用站更新与三模型复验

用户授权部署和原例真实对照。S1–S2 以 review30 版本和 review34 实现为基线，备份切换、原站登录下载复核，三款模型各两次第一章生成及一次固定稿审核。[报告](../docs/workorders/evidence/review35/REPORT.md) · [逐稿复核页](../docs/workorders/evidence/review35/index.html)。S3 独立检查、S4–S5 补齐真实回复重载及两类历史失败回放、剔除动态确认凭据、S6 独立复核通过。S7 本轮部署和对照记录完成，业务验收待定。没有调整应用源码，未启用常驻外部模型。

主上下文 r35 实调 delivery_context.py read 状态 §2、设计索引 §1、057 §8、交付工具 §5，entry 057，见 review35/ledger、entry。run.py 实调 delivery_summary.py --log --exit-code，记录见 review35 各批次 run.json、run.log、summary.json。preflight 受限，preflight2 通过。FR-033 真实任务见 local、flash、max 及各自第 2 轮，固定稿见 *Fixed。脚本异常与任务终态区别见报告。重载与保稿见 restore*、whitespace、badAdvice。部署、原稿核验与页面见 deploy、health、web、close。独立证据在 /private/tmp/r35ind 的 check.json、final.json。

### 2026-12-22 章节自审未完成时保稿

用户授权依据三个模型实测改进。S1 [方案](../docs/workorders/evidence/review34/PLAN.md)限定 FR-033，S2 完成实现与回归，S3 独立发现自审容量和历史分页问题，S4 补测并修复，S5 复用审查记录和原提交事务，S6 [验证记录](../docs/workorders/evidence/review34/REPORT.md)。S6 独立复审通过（/private/tmp/v34ind 的 ledger6、final.json、suite.json、type2.json），S7 本次工程范围已收口。人工科研验收与 Linux 部署未执行。

### 2026-12-22 Qwen4-Max 同稿审核

用户授权在原光学案例用现有 Token Plan 接口对照测试三次。[实验记录](../docs/workorders/evidence/max33/REPORT.md) · [逐条复核](../docs/workorders/evidence/max33/index.html)。未修改应用。实调 delivery_context.py read 状态 §2、设计索引 §1、057 §8、交付工具 §5 及 entry 057，见 max33 的 ledger、entry 和 ledgerB、entryB，上下文 max33、max33b。run.py 调用 delivery_summary.py --log --exit-code，run-fixed、run-self 因格式拒绝退出 1，run-write、offline、view、web、close 分别记录写稿和复核证据。独立复核见 /private/tmp/max33ind。

### 2026-12-22 DeepSeek 同稿审核

用户授权按 V29 原失败案例对比 DeepSeek Flash。对原光学案例向已有 DeepSeek 接口发送固定稿审核、同证据写作及其自审，共三次，不改服务和业务数据。[实验记录](../docs/workorders/evidence/flash32/REPORT.md) · [九条意见及原文](../docs/workorders/evidence/flash32/index.html)。实调 delivery_context.py read 状态 §2、设计索引 §1、057 §8、交付工具 §5 和 entry 057，见 flash32/ledger、entry，上下文 flash32。run.py 对 trial、report、offline、web 和 close 调用 delivery_summary.py --log --exit-code。独立复核使用 /private/tmp/flash32ind。

### 2026-12-22 原首章审核异常隔离回放

用户授权固定 V29 和 8192 上限复现，保留中间输入与输出。[结果与边界](../docs/workorders/evidence/replay31/REPORT.md) · [原文对照](../docs/workorders/evidence/replay31/index.html)。仅使用 after30 隔离副本及原免费本地模型，不改变生产逻辑。实调 delivery_context.py read 状态 §2、设计索引 §1、057 §8、交付工具 §5，entry 057。replay31/ledger 使用 replay31 上下文。run.py 对 gpu、trial1、verify、analysis、page、web、web2 等实调 delivery_summary.py --log --exit-code。独立复核依据及已知限制见报告。

### 2026-12-22 综述模块归档

用户明确授权按模块提交并统一推送。起点为 codex 的 `5aabf65e`，初始索引为空。按后端和契约、前端、验收记录划分。复用同日工程验证及[独立复审](../docs/workorders/evidence/review30/independent.md)，不改变科研签收状态。共享进度与契约仅取综述相关内容，契约摘要按该版本重算。仓库保留验收页面、选定原稿与原文、报告所引日志及测试摘要。完整本地归档的散列清单包含未随 Git 发布的构建包和中间文件。历史 V2 草稿与汇总预览中的确认令牌已脱敏。

归档核验实调 delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、实施入口「人工接受后的Git提交」、057 §8、071 §6，entry 两项任务。Mac 本地 /private/tmp/rpb-review-push 使用独立 ledger、上下文 push30，run.py 记录日志、退出码及 delivery_summary.py --log --exit-code 摘要。以 review30/final 快照和证据清单为基准，比对候选 Git 树及文件，复核契约、相对链接和推送目标。

### 2026-12-22 综述进度、取消与 Linux 浏览器验收

用户选择保留 V29，授权体验改良及 Linux 工程验收。FR-032 至 FR-035、R071-1 至 R071-4 的变更、风险及对应测试见[记录](../docs/workorders/evidence/review30/REPORT.md)。只对本轮新建测试稿执行确认，不代表用户科研签收。实调 python3 scripts/delivery_context.py read 项目状态 §2、设计索引 §1、DELIVERY_TOOLS §5、057 §8、071 §4/6，entry 两项任务。初读 rev30，恢复后 rev30b，台账 [ledger](../docs/workorders/evidence/review30/ledger)、[ledgerB](../docs/workorders/evidence/review30/ledgerB)。run.py、db.py 保存命令、完整日志和实际退出码，调用 delivery_summary.py --log 或 JUnit 并传 --exit-code。独立审查另用 /private/tmp/review30-independent 的 s3 上下文。

### 2026-12-22 综述证据归属审读

用户授权借鉴研究问答约束改良综述 Agent 并测试。FR-032 大纲提问、FR-033 章节独立核查与单列查漏目标、FR-034 摘要与终审，保持 FR-035 记录与保护。见 [V29 对照报告](../docs/workorders/evidence/review29/REPORT.md) 和[逐段网页](../docs/workorders/evidence/review29/index.html)。沿用研究模型结论，不重跑 31 题。未改变部署、既有稿件或科研签收。

实调 delivery_context.py read 状态 §2、设计索引 §1、工具 §5、057 §8、FR-033/034，entry 057，context v29、ledger 位于 /private/tmp/rpb-review29。review29 的 run.py、db.py 实调 delivery_summary.py --log 或 JUnit 加 --exit-code。base 绑定原工作树。首轮单测 HTTP 回环权限失败后重跑，unitfinal 715、finaldb 52 通过。test_review_generation、test_review_worker、test_review_final 核查覆盖问题、真实请求结构、跨版终审和单独抽换。S3/S6 独立复核见 /private/tmp/r29chk。两次候选后恢复原写作输入并移除摘要重复引文。最终检查入口 verify、diffFinal、verifySnapshot。

### 2026-12-12 综述三章交付与引用回放

用户要求优先完成综述。按 task057 entry、工具说明第 5 节和[本次读取账本](../docs/workorders/evidence/review-boundary-1212/close-reader.json)核对最终工作树。使用已签收稿的原始修订和已登记的两版证据，执行现行 assemble_body、bibliography 和 completed_markdown。校对稿保留 27 处逐段标记，完成稿按位置合并成 13 个来源标记。原文 20 处逐一回查，Lacour PDF 对应 14 处，合订 TXT 对应 6 处。附录按校对稿编号列出原始论文链接。两份文件是当前格式的独立导出，历史完成记录及成员下载回执仍对应原稿。

[三章校对稿](../docs/workorders/evidence/review-boundary-1212/review-proof.md) · [三章完成稿](../docs/workorders/evidence/review-boundary-1212/review-completed.md) · [逐处原文及位置](../docs/workorders/evidence/review-boundary-1212/review-locations.json) · [回放摘要](../docs/workorders/evidence/review-boundary-1212/full-manuscript.summary.json) · [独立逐字符复核](../docs/workorders/evidence/review-boundary-1212/independent/close.md)

最终代码复验通过。接口声明后重新执行[后端 60 项](../docs/workorders/evidence/review-boundary-1212/final-unit.junit.json)、[前端 60 项](../docs/workorders/evidence/review-boundary-1212/final-ui.summary.json)、[隔离数据库和浏览器 52 项](../docs/workorders/evidence/review-boundary-1212/final-db.junit.json)与[生产构建](../docs/workorders/evidence/review-boundary-1212/final-build.summary.json)。使用 delivery_summary.py 按实际退出码处理 JUnit 和普通日志。临时数据库已关闭清理。综述 P0 工程验证完成，整站发布另验。

### 2026-12-12 综述 P0 调用边界与独立复验

用户明确本轮先完成综述，深研框架留待后续讨论。采用 FR-032 至 FR-035 和 V1 至 V4 任务卡。Review Run 的生成和审查只需要当前项目受理版本的 Knowledge 读取、模型请求容量和结构化提案。已在 ReviewWorker 声明 ReviewModel 契约；同一模型适配器可服务两种任务，综述不需要新建 Research Session 或执行研究问答。若将来需要自主研究，另议受控调用契约。

- FR-032 对应简报、按章支撑、大纲审查及确认。验证入口为 test_review_brief_*、test_review_outline_* 和 test_review_worker.py。
- FR-033 对应生成、修订、引用、来源与撤权。test_review_commands.py、test_review_version_and_cancellation.py、test_material_review_publication.py 和 test_review_generation.py 覆盖这些路径。新增测试从章节任务走到真实适配器的请求构造和回包解析，使用受控传输，核对无对话历史、无资料不造引文、审查响应无效不发布。
- FR-034 和 FR-035 对应汇总、终审、跨版回源、追溯、下载、拒绝及完成后保护。入口为 test_review_final.py、test_review_final_editor_browser.py、test_final_components.py 及 Review 工作台测试。复用已签收光学干涉稿，重核下载件和 20 处原文。Linux 整站实测归 task071，FR-036 完整版本管理沿 P2 分期。

执行了 task057 entry、状态、设计权威性、FR 3.7 和工具说明第 5 节定向读取。主代理上下文 review-only-1，见[读取账本](../docs/workorders/evidence/review-boundary-1212/reader.json)。完整检查日志与实际退出码由 delivery_summary.py 汇总。[后端](../docs/workorders/evidence/review-boundary-1212/unit.junit.json) · [前端](../docs/workorders/evidence/review-boundary-1212/ui.summary.json) · [光学干涉验收稿核验](../docs/workorders/evidence/review-boundary-1212/manuscript.summary.json)

本轮综述 P0 工程复验完成。后端单元 60 项、前端 60 项、隔离 PostgreSQL 和 Chromium 集成 52 项通过。集成套件在接口类型声明前启动，声明只收窄依赖类型；独立代理在最终工作树复跑 14 项 Worker 及 19 项集成与浏览器测试，无跳过。既有质量签收仅适用于先前确认的稿件。本轮沿用受控模型传输和已存实稿核验。[集成报告](../docs/workorders/evidence/review-boundary-1212/db.junit.json) · [独立复核](../docs/workorders/evidence/review-boundary-1212/independent/review.md)

### 2026-12-12 综述质量验收

用户确认“质量通过”。范围为指定光学干涉课题的综述稿件质量。[已验收稿](../docs/workorders/evidence/review071/live/optical-interferometry-review.md)对应三章跨版本完成稿。本地提交 `32e3d1cc` 只含验收稿、下载回执和质量签收记录；提交前复核了稿件 SHA、成员下载和 20 处原版引文。成员端实测与深研续问修复按 [task071](071-mac-lan-first-release.md) 单独记录。

### 2026-12-10 综述 P0 补验与光学干涉课题

用户确认引用格式：初稿用 `[1 p1]` 表示第 1 篇论文的第 1 处引用内容，同篇其他内容沿用论文索引。校对完毕的正文只显示论文索引 `[1]`。用户选择在显式“完成综述”时简化；章节确认、首次汇总、终审、编辑保存及校对中下载均保留内容编号。

本轮引用改动覆盖章节生成与编辑、跨章汇总、校对下载、显式完成、按正文位置回源及旧稿兼容。按项目登记的论文或资料资产编号，同一资产内的证据分别保留原知识版本、证据 ID 和片段定位。四篇摘要合并导入的一份 TXT 仍按一项资料编号。使用已有 Qwen 光学干涉稿回放，Lacour 原章的 88 条证据在四个段落各收为一个 `[1]`，回查证据 ID 全集一致。可对读[校对稿](../docs/workorders/evidence/review-cite-format/optical/qwen-proof.md)及[完成稿](../docs/workorders/evidence/review-cite-format/optical/qwen-completed.md)。

定向读取使用 `delivery_context.py entry tasks/057-review-browser-workflow.md` 与 `read`，含交付工具第 5 节，见[本轮账本](../docs/workorders/evidence/review-cite-format/reader.json)。各验证执行后将本轮退出码与 JUnit 或日志传入 `delivery_summary.py`。[隔离 PostgreSQL／浏览器 39 例](../docs/workorders/evidence/review-cite-format/release-db/summary.json)、[后端 138 例](../docs/workorders/evidence/review-cite-format/release-unit/summary.json)、[前端 90 例](../docs/workorders/evidence/review-cite-format/ui/frontend2.summary.json)、[资料格式浏览器 12 例](../docs/workorders/evidence/review-cite-format/ui/material.summary.json)、[实稿回放](../docs/workorders/evidence/review-cite-format/optical-s6/summary.json)、[静态契约](../docs/workorders/evidence/review-cite-format/contracts-final/summary.json)。交叉审查补验了人工 Markdown 链接、同 ID 不同资产类型、旧书目与跨版回源，见[独立复核](../docs/workorders/evidence/review-cite-format/independent/)。

用户反馈：就可读性和学习阶梯而言，更喜欢 Qwen 初稿。后续生成文本实测默认使用 Qwen，本轮可复用的基线为 qwen3.8-27b。用户暂未评价科学价值，并指出多条正文编号指向同一论文影响阅读。

用户授权逐项完成综述余项，并允许在服务器上实测 task071 的指定课题。基线为 fd4b1f7e 与入场工作树。简报与大纲受影响确认、章节并行及同章写互斥、取消或撤权后人工稿保护见 [章节验证](../docs/workorders/evidence/review071/chapter/)。混合版本汇总、终审授权、下载与拒绝交错、完成后各写入口及再次完成见 [终稿验证](../docs/workorders/evidence/review071/final/)。交叉独立复核补测了已确认章节取消重生成后拒绝迟到成功，以及完成后各写命令的精确拒绝码和新幂等键重交。[独立复验](../docs/workorders/evidence/review071/independent/)

执行了 delivery_context.py read 项目状态第 2 节、设计权威性、DELIVERY_TOOLS 第 5 节及 entry task057/task071，工具配方指纹见 [主代理账本](../docs/workorders/evidence/review071/root-reader.json)。后端单测初次因回环 HTTP 端口受限，宿主复验 43/43；综述前端三套 55/55。[单测摘要](../docs/workorders/evidence/review071/unit-host/summary.json) · [前端摘要](../docs/workorders/evidence/review071/frontend/summary.json)。各批运行调用 delivery_summary.py 关联本次 JUnit 或普通日志与退出码。服务器 Firefox 已通过仅回环的 SSH 转发打开隔离工作台，业务浏览器及模型质量验收单独记录。

定稿候选的综述集成 39/39（隔离 PostgreSQL 与 Chromium）、相关后端单测 51/51，均无跳过。生产调整限于大纲、章节、摘要及审查使用的证据规则；同条件比较、历史时点和测量模式须有原文依据。[集成复验](../docs/workorders/evidence/review071/s6-db/summary.json) · [单元复验](../docs/workorders/evidence/review071/s6-unit/summary.json) · [真实请求独立审查](../docs/workorders/evidence/review071/independent/claim/review.json)

实测项目先发布 V1 的公开 TXT 摘录，然后加入 Lacour 的完整 PDF 发布 V2。三章在同一 Review Run 经编辑和重确认后混版汇总，终稿含 V2 的 14 条和 V1 的 6 条注册原句。完成后试写精确拒绝；服务器 Firefox 在完成态点击下载的 5719 字节与交付文件逐字节一致。该服务器经回环 SSH 转发访问，普通成员直连 Mac 局域网地址以及课题组人员实际签收仍待验。[交付稿](../docs/workorders/evidence/review071/live/optical-interferometry-review.md) · [完成回执](../docs/workorders/evidence/review071/live/completed-download-proof.json) · [第二设备下载](../docs/workorders/evidence/review071/firefox/completed/delivered-bytes.json)

原始 27B 模型稿仍出现比较对象替换及用改进目标推断设备现状的科学错误。自审识别了后者，前者由操作者回源修正。最终结果依靠已设计的人工编辑、明确确认及留存历史流程。工程操作者保留模型原稿、已确认校订和原版出处。质量改善仅限有同输入对照的样本。[生成对照](../docs/workorders/evidence/review071/claim-scope/findings.md) · [三章及版本实测索引](../docs/workorders/evidence/review071/live/README.md)

工程收口状态：本次综述工作流、负例与终稿下载有现行测试和真实产物；自动科研质量及独立深研验收仍开放。只读终稿交付已通过[最终产物核对](../docs/workorders/evidence/review071/verification/summary.json)。一次性数据库与工作台已关闭，测试库已清理。专用项目的本机私有临时恢复副本仅做了导出与目录校验，未据此签收备份恢复。[清理日志](../docs/workorders/evidence/review071/site/server.log) · [隔离备份记录](../docs/workorders/evidence/review071/close-backup/summary.json)

**2026-12-04 整理交接。** 12-03 人工接受的隔离跨版 Review 流程已在本地提交 `6aa8b8ec`，同日验收的其余综述切片已在本地提交 `94f9a5fa`。前者使用确定性适配器验证实际 Construction 发布、在途任务和完成稿原版回读；后者的专项结果见下方原始记录。真实 ProjectMaterial 解析、入版及附件回源依用户决定交 [task058 T-K3.4–6](058-project-material-publication.md#9-首个-txt-里程碑的交接与验收)，由 Review 消费已登记、已授权的原版证据。完整综述验收及真实模型质量另行取证。

**2026-12-03，按用户授权的综述余项队列交付。** 首项终稿覆盖保护已单独人工接受并提交 `a477adb9`。提交前从 `6aa8b8ec` 拆出 19 个验收范围文件，独立目录重新构建并执行隔离用例 5/5，通过后逐项核对源文件 SHA-256、提交树及空暂存区。文章的资料分类、拒绝、后续大纲支撑导航和分页继续在工作树交付。[提交范围及证据](../docs/workorders/evidence/task057_review/final-components-20261203/accepted-scope.json)。

本轮采用用户选择的 GET model_selection。用户已决定本轮仅交付综述；真实 ProjectMaterial 附件的解析、发布和读取归 Construction K3。资料分支只验证前端按实际资产类型请求原版及不可读时的反馈。论文支撑在隔离项目通过正常发布、证据登记和浏览器回源验证。模型使用确定性测试适配器。终稿下载直接流式读取已保存 Markdown，当前实现没有单稿托管临时文件；拒绝后禁止正文回读、编辑和下载，拒绝轨迹保留，其他已接受稿保持可读。

| 需求 | 可观察行为与覆盖依据 |
|---|---|
| FR-017/034 终稿覆盖 | test_review_final.py 的 protected_aggregate / components、test_protected_final_model_bound_preview_and_components。覆盖换模型、扩围、提交前人工修改、回读旧稿、按所选组件修改；用户已验收首项。 |
| FR-033/034 引用配对 | test_final_components.py 和隔离 API 保存。检查分组书目、缺项、错配、重复条目、代码示例和越界编号；保留人工稿。 |
| FR-034/035 拒绝、资料分类与来源 | test_final_rejection_preview_retains_manuscript_until_confirmed、test_finalize_and_review_mixed_versions。显式拒绝、重复回执拒读、其他稿件保留、来源一致性与公开模型输入资格；人工稿变更按修订登记。 |
| FR-032/033 大纲支撑与历史 | test_review_generation.py、test_independent_review_brief_browser_persisted_expansion、test_chapter_review_pages_hold_position_after_new_assessment。按章存选定段落，校验版本与证据，原版图节点只读打开；23 条审查中插入第 24 条后翻页仍准确。 |
| FR-018/034 并发 | test_finalize_and_review_mixed_versions 及跨发布浏览器场景。受理后来源变更、下载时并发保存或项目删除、完成与新任务受理及人工编辑竞争。 |

定向读取使用 delivery_context.py read 状态、设计权威性和 DELIVERY_TOOLS §5，entry task057；提交前另读 IMPLEMENTATION_ENTRY 的人工接受后提交规则。JUnit 和普通日志按执行退出码运行 delivery_summary.py。独立复核修复了下划线标题越界、同稿投影、原书目基线、拒绝后旧回执、图节点入口、同版重审旧详情及跨行代码书目误配。[测试及复核证据](../docs/workorders/evidence/task057_review/final-components-20261203/)。

2026-12-03 用户已验收本轮其余综述切片，并要求提交 Git。隔离 PostgreSQL/Chromium 综述集成 37/37，后端专项单测 47/47，前端 82/82、生产构建均通过。两位独立审查者复核了终稿保护、引用配对、历史分页和大纲支撑导航。静态契约在任务前的同一基线可复现 131/133 清单漂移；按照已有指纹的原始文档逐条核对，补登记简报预览、章节资料登记两个既有综述动作，保持未类型化标记。现行契约及与任务前 OpenAPI 对照检查通过。详细报告见[数据库与浏览器](../docs/workorders/evidence/task057_review/final-components-20261203/release-db.summary.json)、[单测](../docs/workorders/evidence/task057_review/final-components-20261203/release-unit.summary.json)、[前端](../docs/workorders/evidence/task057_review/final-components-20261203/queue-frontend-final.summary.json)、[契约](../docs/workorders/evidence/task057_review/final-components-20261203/contracts-release.summary.json)。

用户于 2026-12-03 验收终稿覆盖保护限定里程碑（T-V3.2a）。GET 汇总预览可带所选模型，令牌绑定来源、当前终稿和范围；换模型、迟到结果均不能覆盖人工稿。隔离 Chromium 已验证摘要再生成与重汇总，隔离综述回归 35/35。独立复核已关闭书目范围、旧修订和提交竞态问题。

**2026-12-03，综述跨知识版本发布端到端限定里程碑，已于 2026-12-03 通过人工验收。** 上一里程碑历史稿侧栏按用户验收提交到本地 Git `dd61fd70`，提交前核对全部 12 项送验指纹，提交后 29 个路径的候选树与提交树一致，暂存区为空。全局工作地图仍为未跟踪的混合规划文件。按 delivery_context.py entry/read 核对任务、实施入口及工具配方；提交收尾与本轮检验分开。

S1–S2：使用两个一次性隔离 Project、PostgreSQL 17/pgvector 与 Chromium。Construction 发布首版一篇论文，经第二个 Construction Run 保留原论文修订并新增一篇，成功发布 V2。论文源、嵌入和生成/审查模型使用确定性测试适配器；实际发布、证据登记、版本读取与综述事务沿应用路径执行。验收包含：
- 章节生成在 V1 受理，V2 提交后执行，模型只看到 V1 成员。浏览器见版本更新提示，继续人工编辑并从旧稿打开 V1 引用。同一 Run 的后续重审在 V2 受理，保留 V1 原引文上下文，且可明确选取 V2 独有论文的段落。
- 另一综述在 V1 汇总、终审并显式完成。V2 发布后重新打开，仍为 succeeded 只读，终稿内容及修订与发布前相同，Markdown 下载逐字节一致，终稿引用仍打开 V1 原段落。

S3–S6：独立审查要求区分同篇论文的不同段落，已补浏览器实际请求与已登记证据 ID、版本、资产与文本修订、片段及定位比对，按字符偏移回查首版不可变文本。复用已有发布和工作台夹具；生产代码未改。两条 Chromium 专项及增量发布失败、回滚与综述回归共 17/17，零跳过；Ruff 通过。delivery_summary.py 按实际退出码汇总 JUnit 与普通日志。[最终执行记录](../docs/workorders/evidence/task057_review/cross-publication-20261203/db-final.summary.json) · [发布及任务标识](../docs/workorders/evidence/task057_review/cross-publication-20261203/observations.json)。该切片不包含原三篇联合版评测库写入、真实模型质量或 Research Session 全模块验收。

**2026-12-03，T-V2.5a 历史审查关联的章节侧栏，用户已于 2026-12-03 验收并授权本地提交。** 用户已验收上一切片原版节点导航；本地提交 `e06d2b95`，仅 26 个已核对路径，提交树与提交前候选树一致，暂存区为空。混合项目状态仅提交验收条款，未跟踪的全局工作地图保留在工作区。启动执行 delivery_context.py read 状态、设计权威性与实施入口提交规则，entry task057；本任务独立于提交核验。

S1–S2：从当前章节的旧审查或整纲再生成后保留的旧章进入“查看这次审查的旧稿”。按项目、Run、章节与审查对应的内容修订只读返回存档正文、原版证据与同修订意见；已应用/忽略采用原审查的实际处理状态。旧稿不展示当前遗漏清单。缺少审查或原稿、证据登记失效及无权访问安全拒绝。保持当前草稿与确认。验收场景：保存一次人工修改，打开修改前审查的旧稿、查看其原文，再关闭；整纲替换后从“保留的旧章正文”重复查看。

S3–S6：独立审查发现 UUID 解析限制，已按非空不透明修订修复。复用现行章节读取、原版导航及登记核验，历史入口独立于当前默认知识版本。测试覆盖角色身份变化、项目删除、旧证据登记失效、默认头切换及移除、只读保护、同修订建议处置、关闭/切换后的迟到响应，以及保留章的 Legacy/Observed+1 修订。隔离 PostgreSQL/Chromium 回归 10/10、前端 81/81、构建及 Ruff 通过，独立前端专项 45/45。两处受影响 Python 模块额外运行严格 mypy，基线 94 项，当前 86 项；按文件与诊断文本比对无新增，此检查仍未全绿。读取及真实退出码/JUnit 的 delivery_summary 结果见[执行证据](../docs/workorders/evidence/task057_review/sidebar-history-20261203/)。真实跨版本发布端到端验收和完整版本管理均未计入本里程碑。

**2026-12-03，T-V2.5a 原版节点导航限定切片已通过人工验收。** 用户同意沿用现行正文证据契约。正文与资产目标保留空图字段；可核验的逐字摘录、端点标识和偏移独立保留。当前章和已保留旧章的引用入口显示章节绑定版。打开原文后可从来源资产或已定位端点读取同项目原版节点摘要。请求校验 actor、项目、版本与节点，关闭或切换引用后丢弃迟到结果。验收操作：从已生成章节打开引用原文，点击来源资产节点，对照原版标签与类型，再回看原段落。

S2 与 S6 在一次性 PG17/pgvector 验证 11 个图端点用例（含来源撤权）；隔离 Chromium 从普通章节引用打开同版实际节点并核对 GET 参数、标签和类型。前端全套 79 项通过，生产构建与 Ruff 通过。首次沙箱 initdb 受限后改用经许可的隔离本机集群，测试均使用独立目标。S3/S4 独立审查要求补来源节点浏览器链路与迟到覆盖，关闭及切换各覆盖成功/拒绝。S5 复用已授权图谱读取和既有请求序号；S6 独立复验组件专项 11/11。主代理调用 delivery_context.py read 工具第5节，执行 delivery_summary.py 汇总日志及 JUnit，见[执行证据](../docs/workorders/evidence/task057_review/sidebar-node-read-20261203/)。用户于 2026-12-03 明确验收此限定切片并授权本地提交；历史稿完整侧栏投影、真实跨版本场景仍开放。

**2026-12-03，T-V2.5a S1，图节点回源契约冲突。** T-V2.5b 的两处地图记录已同步人工验收。继续核对章节侧栏时，[04-01 的 EvidenceTarget 规则](../docs/design/04-01_p0_operation_contracts.md)要求 text 引用的 graph_node_ids 为空，而 [resolve_support](../backend/src/rpb/adapters/knowledge_graph_read.py) 会在具有可核验端点时向 text 目标写入节点、边和图版本。按类型筛选会遗漏这类导航；仅按字段存在筛选则将混合形态作为章节契约。建议保留正文引用和原文定位，把同版已核验图关系作为关联导航单独表示；备选是修订共享契约，正式支持 text 目标附带图导航。独立复核确认现行契约已有修正依据。原端点位置和身份有测试约束；本轮按用户指定的冲突停点交接。若选择允许混合目标，才需要变更共享契约。现有章节版本、原版段落和修订绑定规则仍适用。主代理使用 delivery_context.py entry/read，独立审查核对地图两行与验收锚点，文档检查使用 delivery_summary.py --log，见[本轮证据](../docs/workorders/evidence/task057_review/sidebar-contract-20261203/)。

T-V2.5b 人工验收已本地提交 `04428700`。提交后逐项核对 51 个路径及 SHA-256，暂存区为空。

**2026-12-03，T-V2.5 限定里程碑：未引用的重要知识资产，用户已验收。** 用户确认“可以列出”。自审和独立重审可从本次输入明确选取遗漏资产的段落；保存时按同一项目资产身份过滤仍有有效正文引用的项。旧审查随旧修订保留。隔离 Chromium 从生成带引用的章节开始，人工删除最后一个标记、保存、确认测试资料分类、重审，随后从该意见打开审查原版段落。既有自由文本审查缺少明确定位时清单为空。完整侧栏、真实模型和非论文资料入库不在此次验收范围。[需求与执行证据](#t-v25-章节审查遗漏资产)


**2026-12-03，T-V2.5 S1，用户选 A。** 已写入 FR-033。独立核对确认同一资产跨版本仍按资产身份排除。人工删去某论文最后一个正文标记后证据仍登记；ReviewReferences 按登记表提供原文入口，assemble_body 仅将正文有效标记对应的证据列入终稿。若重审当前修订明确指出该论文遗漏，两种口径给出相反结果。建议按当前已保存正文的有效标记判断；也可按登记表排除。两个既有入口各有用途。待决定仅限此边例。已执行 delivery_context.py entry/read、独立源码核对与 delivery_summary.py --log；[读取记录](../docs/workorders/evidence/task057_review/sidebar-design-20261203/reader.json)及[差异检查摘要](../docs/workorders/evidence/task057_review/sidebar-design-20261203/summary.json)。

**T-V2.5 S1，2026-12-01，章节侧栏待业务决定。** 用户授权从已验收的 T-V1.6 继续，遇未设计、冲突或里程碑停止。FR-033 要求展示“未引用的重要知识资产”，但尚未确定谁判定重要、以哪一章为准。建议以当前章节对应修订的审查中明确指出遗漏且能定位的原版资产为准；另一选项为查询版本内与章节相关的资产，过滤已引用项并按相关性推荐。前者可回查审查依据，后者即使没有审查也能给出候选，需要另定排序与展示边界。等待裁决；运行时未改。恢复已执行 delivery_context.py entry/read，见[读取记录](../docs/workorders/evidence/task057_review/sidebar-design-20261201/reader.json)及[检查点差异检查摘要](../docs/workorders/evidence/task057_review/sidebar-design-20261201/summary.json)。

T-V1.6 人工验收已本地提交 `6c3ccd72`。已核对提交树、49 个路径及空暂存区；提交后的 SHA 按流程记录于本检查点。

**当前里程碑（2026-12-01）：T-V1.6 已有大纲局部编辑、整纲再生成和独立审查，工程已收口，用户已验收。** 用户选择 A 和 1。局部修改保存后，只有当前修订重审成功，才可按实际风险确认。整纲再生成逐项预览失效确认，并在成功时为全部新章分配新 ID。旧章正文、引用、审查与确认历史按原身份保留。验收可从已有大纲进入“编辑大纲”“独立审查大纲”“重新生成整份大纲”。[需求与执行证据](#t-v16-已有大纲的三个动作)

本轮使用 delivery_context.py read/entry（context tv16-build，[主读取记录](../docs/workorders/evidence/task057_review/outline-implementation-20261201/reader.json)），执行配方第 5 节与 S1 基线为 9fd26bdb。S3 独立审查发现当前人工大纲读取授权、人工修改状态、关页草稿、冲突刷新、旧章读取入口和模型预览漂移问题，均已修复。S4 补充权限变化、历史身份、确定性交错和 0031 降级断言。S5 复用审查历史保留、来源闭包与持久草稿逻辑。S6 使用实际退出码及 delivery_summary.py 校验 JUnit 与普通日志。后端独立核验[11 项](../docs/workorders/evidence/task057_review/outline-implementation-20261201/backend-independent-verified.junit.json)并另验角色、迁移；前端独立[修复复验](../docs/workorders/evidence/task057_review/outline-implementation-20261201/frontend-independent/repair-run.summary.json)及[模型漂移](../docs/workorders/evidence/task057_review/outline-implementation-20261201/frontend-independent/model-fixed.summary.json)。[后端单测 1398 项](../docs/workorders/evidence/task057_review/outline-implementation-20261201/unit-host.junit.json)、[隔离综述集成 29 项](../docs/workorders/evidence/task057_review/outline-implementation-20261201/review-delivery.junit.json)、[前端 68 项](../docs/workorders/evidence/task057_review/outline-implementation-20261201/vitest-delivery.summary.json)和[生产构建](../docs/workorders/evidence/task057_review/outline-implementation-20261201/build-delivery.summary.json)通过。2026-12-01 用户在本对话确认“ok，人工验收，提交git”。提交前核对 27 个送验文件指纹全部一致，复用上述执行证据；混合设计及状态文件仅提交本卡条款，全局未跟踪任务地图留在工作区。验收依据以[送验文件指纹](../docs/workorders/evidence/task057_review/outline-implementation-20261201/submission-files.json)为准。

**T-V1.6 S1，2026-12-01，整纲再生成已选 A。** 用户确认逐项预览、成功后全部采用新章节 ID，并按旧 ID 保留正文、引用、审查及确认历史。决定已写入 02 与 04-01。下列首次 S1 的身份问题已解决。

新的待决项是局部修改后的确认资格。例如给已审查的大纲新增一章后，新修订尚无支撑评估。FR-032 要求审查绑定修订、确认记录真实低支撑风险；05 §综述允许确认低支撑大纲。现行规则没有给“尚未评估”指定确认资格。建议先成功重审当前修订，再带实际风险确认；备选为允许显式确认“支撑未知”后继续写作。旧评估保留在原修订。独立代理核对了 FR-032、02、05 及人工输入分类规则；后者已有明确规则。按授权在新缺口暂停，三个运行时功能及业务验收仍待交付。

本轮启动执行 delivery_context.py read/entry；专项原文与工具第 5 节见[读取记录](../docs/workorders/evidence/task057_review/outline-a-20261201/reader.json)。文档一致性与差异检查实际退出码由 delivery_summary.py --log [汇总](../docs/workorders/evidence/task057_review/outline-a-20261201/check.summary.json)。

**T-V1.6 S1（2026-12-01）** 用户授权已有大纲局部编辑、再生成及独立审查，遇未设计项停止。T-V1.5 已提交 `9fd26bdb`。恢复时执行 delivery_context.py entry 本任务，定向读取设计权威性与工具说明第 5 节；核对 FR-032、04-01 §7、02 §ReviewRun 及当前模型 ChapterPlan。

待决定：整份大纲再生成时，新方案中的章节如何继承原章节身份？人工 OutlinePatch 通过既有 ID 明确继承；模型 ChapterPlan 仅给标题、类型、是否必需和要点。当已有人工章被改名、合并或重排时，按标题或位置推断会改变人工正文与新章的归属。建议整纲再生成分配全新章节 ID，旧稿、原引用、审查与确认历史按原 ID 保留，新结构重新确认并逐章写作。另一选项为生成候选后由用户明确指定沿用的旧章，再按映射预览失效与提交。本轮未选定策略、未修改运行代码；局部编辑与只追加的独立审查已有契约，恢复时可单列交付。实际 reader 调用见[读取记录](../docs/workorders/evidence/task057_review/outline-s1-20261201/reader-ledger.json)，git diff --check 的实际退出码由 delivery_summary.py --log [汇总](../docs/workorders/evidence/task057_review/outline-s1-20261201/doc-check.summary.json)。

**已验收里程碑（2026-12-01）：T-V1.5 简报编辑、影响预览和重新确认，用户已验收通过。** 工作台可编辑当前输入、预览将失效的确认并保存。旧扩写仍标明来源修订。已确认的大纲或章节（含可选章）在预览中逐项列出；保存后须重新确认全部受影响来源方可汇总或完成。原稿与确认历史保留，连续编辑保留未解除的门禁。

| 需求场景 | 执行结果 |
|---|---|
| 预览不写入；预览后修改参数、确认漂移、过期或撤权；受保护内容与模型输入分类 | [接口及隔离存储专项](../docs/workorders/evidence/task057_review/brief-edit-20261201/edit-authority.summary.json) |
| 两个窗口竞争保存，故障回滚 | [确定性交错](../docs/workorders/evidence/task057_review/brief-edit-20261201/race.summary.json) |
| 大纲、已确认的可选章、重复修改、章节人工编辑及旧凭据 | [独立存储复验](../docs/workorders/evidence/task057_review/brief-edit-20261201/edit-independent-repeat.summary.json) |
| 浏览器预览及取消、保留正文、保存、逐项重确认、完成和重开 | [Chromium 流程](../docs/workorders/evidence/task057_review/brief-edit-20261201/ui-browser-verified.summary.json)；[综述集成回归 18 项](../docs/workorders/evidence/task057_review/brief-edit-20261201/acceptance.summary.json) |
| 界面冲突保留草稿、未保存时禁止完成及构建 | [前端 59 项](../docs/workorders/evidence/task057_review/brief-edit-20261201/ui-tests-verified.summary.json) · [生产构建](../docs/workorders/evidence/task057_review/brief-edit-20261201/ui-build-verified.summary.json) · [独立复验](../docs/workorders/evidence/task057_review/brief-edit-20261201/reconfirm-independent-ui-final.summary.json) |

提交核验与本轮 S1 分开执行。主代理以 delivery_context.py read/entry 定向读取（context b3），用 delivery_summary.py 汇总独立 PostgreSQL 和 Chromium 的 JUnit、前端与构建日志。隔离实例已停止并清理。本轮独立复核发现未保存简报可能因显式完成而丢失，已修复并回归。2026-12-01 用户验收通过。提交前按 submission-files.json 核对全部 16 个文件指纹，复用送验时的自动验证与独立复核。

T-V1.4 验收已在本地提交 `071ad465`。已核对提交范围并通过 git show --check，随后推进 T-V1.5。

**上一里程碑（2026-12-01）：T-V1.4 已保存简报独立读取，用户已验收通过。** 在工作台创建综述，生成中打开输入简报可查看用户原文。大纲和自审成功后同一面板显示扩写主题、范围、背景。关页重开从持久化记录回读。旧简报无扩写显示“未记录”，保留原版本及来源。下一项为 T-V1.5 简报编辑、影响预览及重新确认。

| 验收场景 | 执行证据 |
|---|---|
| 合法扩写随大纲提交；缺字段、空白或失败不提交 | [生成与工作线程 19 项](../docs/workorders/evidence/task057_review/brief-read-20261201/model.summary.json) · [独立复验](../docs/workorders/evidence/task057_review/brief-read-20261201/independent-model.summary.json) |
| 原始输入、扩写、创建版本与追溯回读；历史兼容、换版、未登录、跨项目及删除 | [隔离 PostgreSQL 回归 11 项](../docs/workorders/evidence/task057_review/brief-read-20261201/storage-pinned.summary.json) |
| 生成期间打开、完成后刷新、关页重开、历史缺失 | [Chromium 两项](../docs/workorders/evidence/task057_review/brief-20261201/ui-browser-verified.summary.json)。使用实际工作线程和隔离存储，模型使用固定测试响应。 |
| 迟到响应、局部读取失败及父资源失权、保护输入 | [前端全套 55 项](../docs/workorders/evidence/task057_review/brief-20261201/ui-stable.summary.json) · [独立组件复核](../docs/workorders/evidence/task057_review/brief-read-20261201/independent-read-ui-rerun.summary.json) · [生产构建](../docs/workorders/evidence/task057_review/brief-20261201/ui-build-final.summary.json) |

执行记录使用 delivery_context.py 的 read/entry 定向读取及独立 ledger，pytest JUnit 和构建日志通过 delivery_summary.py 汇总。独立审查发现的生成后刷新、简报读取失败时保留父稿及合法人工查看边界均已复核。

2026-11-28 工作台终稿编辑与终审意见处理已在本地提交 `6a75eb80`。送验清单的三个代码与测试文件与提交逐字节匹配；两份文档在提交时另更新验收状态，当前工作树还包含后续交接。提交后执行 git show --check HEAD，经 delivery_summary.py --log 汇总，退出码 0。

2026-12-01 用户裁决 A。保存简报修改后保留正文及历次确认。影响预览列出的大纲或章节须重新确认；在全部受影响来源重新确认前，禁止汇总和显式完成。

2026-12-01 用户选择同时展示原始输入与独立保存的扩写结果，历史缺失显示“未记录”。T-V1.4 验收范围为生成后重新打开、历史缺失态、权限和无副作用读取。

此前 T-V1.4 停在简报读取契约冲突。FR-032 要求 Agent 扩写，02 §8 要求保存扩写范围和背景，04-01 §7 的 ReviewBrief 只有 topic/scope/requirements 及版本和追溯。现有创建路径直接保存用户输入。待定独立读取是否展示扩写结果及旧数据缺失时如何呈现。

此前按 FR-032 核对输入简报编辑。04-01 §7 要求修改后预览下游失效范围；02 规定完成时核对大纲与必需章节来源。现有条款尚未规定仅简报改变、来源修订未变时，已确认大纲与章节是否继续满足汇总和完成条件。待决定：保留历史与人工正文，要求重新确认受影响来源，或只提示简报已更新并继续允许沿用原确认。此选择改变完成资格，暂停 T-V1.5 简报编辑及影响预览的最终语义。独立读取由 T-V1.4 承接。见[综述任务卡](../docs/workorders/remaining_work_hierarchy_2026-11-05.md#42-综述任务卡)。

当前验收检查点（2026-11-28）。从既有终稿保存及意见处理接口补齐工作台。两独立窗口复核冲突、显式重新采用新修订、持久化及完成后只读。用户已验收工作台终稿编辑和终审意见处理。[验收证据](#工作台终稿编辑与意见处理验收)。

2026-11-28 用户明确验收：「终稿下载和综述显式完成验收通过，记录到项目状态并做本地提交。」接受范围为原隔离 Run 中 daec91f0 的固定修订下载、显式完成和完成后只读及下载。用户另授权盘点并继续已设计的综述缺项。 已为接受范围创建本地提交 `ee390e23`，冻结清单和提交树 40 个文件一致，仅隔离合入综述状态段落。[提交独立核验](../docs/workorders/evidence/task057_review/post-completion-20261128/accepted-independent-verify.summary.json)。

送验检查点（2026-11-28）。原隔离 Run 已显式完成并重新打开为只读，完成前后均下载到与 `daec91f0` 逐字节一致的 Markdown。下载与显式完成提交人工验收。[验收记录](#终稿下载与显式完成验收)。

2026-11-28 用户明确验收：「修订终稿 daec91f0 验收通过，记录到项目状态。」接受范围为同一稿件的中文摘要与关键词、原终审记录的误报状态、六章及 183 处原文定位的保留。接受基线见[修订稿](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/manuscript.md)及[独立核验](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/independent.summary.json)。另授权进入终稿下载和综述显式完成。 已接受范围以本地提交 `1fe03fd8` 收口。机械核验对照 61 个精确 blob，隔离了项目状态和操作契约的混合改动，复用上轮专项及独立证据。[提交核验](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-accepted-commit.summary.json)。

送验检查点（2026-11-28）。按用户要求在原 Run 原稿件保存中文摘要及关键词，并在旧稿终审记录中把片段编号误判标记为误报。已逐字复核六章正文及参考文献，重新回查 183 处原文定位。修订 `daec91f0` 提交人工验收。[修正核验](#d5-终稿修正及复核)。

2026-11-28 用户确认第 2–6 章的五个已保存修订均可作为公开资料供模型读取，并授权用 27B 完成终稿汇总和终审。确认依据为本轮用户对确切修订的确认及此前关于测试论文公开性的确认。按既有入口记录至原隔离 Run 对应修订。

当前检查点（2026-11-28）。原 Run 已登记五个已保存修订的公开分类和依据。27B 真实汇总与终审成功，新浏览器核回保存修订及 183 处原文定位。发现双语混排和一条需要剔除的终审建议，详见 [D5 A 原 Run 真实汇总与终审](#d5-a-原-run-真实汇总与终审)。里程碑待人工验收。

2026-11-28 用户选择 D4 A。应用流程与 API 已明确跨版本章节可汇总，汇总与终审分别冻结该次任务版本。再次核对原 Run 的六个来源修订和 184 条章节引用后，用户随后选择 [D5 A](#d5-首次汇总的正文编辑范围)，授权按已确认章节原文汇总，并对汇总稿追加终审意见。

2026-11-28，五章修订稿已验收并在同一 Run 完成章节确认，本地提交 `4ad37752`。验收收口独立比对已接受证据、现存工作区和本地提交的 27 个文件；未重跑未变业务代码。终稿汇总推进至 [D4 汇总时的跨版本来源规则](#d4-汇总时的跨版本来源规则)，本轮停在设计冲突。[本地提交核验](../docs/workorders/evidence/task057_review/d3-a-20261128/five-corrections-accepted.summary.json)

2026-11-28，用户确认「五章修订稿验收通过，记录到项目状态并确认这五章」。浏览器确认第 2–6 章已验收的各个修订。新窗口回读六章均已确认，各章节正文、证据、原审查及大纲保持一致。[章节确认记录](#五章修订稿验收与逐章确认)

2026-11-28，五章草稿和引文回查的验收已本地提交为 `a2d6675a`。同一 Run 的第 2–6 章已逐条核对自审并保存修订，复查全部 167 处原版引用，现停在修订稿待确认的里程碑。[按原文修订五章](#按原文修订五章) · [提交范围核验](../docs/workorders/evidence/task057_review/d3-a-20261128/five-drafts-accepted.summary.json)

2026-11-28 原 Run 其余五章草稿与自审已完成，新增 167 处引用均可回到原文。引言仍为已确认修订 `84cd244f`。用户确认「五章草稿生成与引文回查验收通过，记录到项目状态。接着按原文核对并修正自审指出的问题，继续推进综述，直到遇到未设计、冲突或下一个里程碑」。该接受覆盖五章草稿与引文回查。[五章草稿与验证](#其余五章草稿与引文回查)

2026-11-28，引言重审已获人工验收并以 `a05ff127` 本地提交。比对 15 个源码与测试文件、复用有效独立复核与运行证据，隔离三个混合文档的相关改动，复核暂存及提交的 54 个文件。在临时目录仅用提交包的单次推理回执重跑验收核验。下一阶段另行使用同一公开联合版和 27B 生成其余五章供审阅。[提交核验](../docs/workorders/evidence/task057_review/d3-a-20261128/accepted-commit.summary.json)

2026-11-28 用户确认测试论文均为公开资料，并授权继续实验。原 Run 的已确认引言修订 `84cd244f` 已在浏览器登记公开来源，完成 27B 独立重审；新窗口回读 6 条审查意见、原有 2 次审查记录及全部 17 处原版引用。用户已验收同版引言独立重审。[真实运行与回读](#d3-原联合版真实重审)

2026-11-28 用户选择 D3 A。按修订确认章节来源和独立重审已实现。隔离验证覆盖旧稿来源登记、未确认或不可追溯来源拒绝、权限变化、任务取消及原稿保护。真实联合版引言重审等待用户对含“白光耀发”修订的已保存正文（`84cd244f`）确认资料分类与依据。[D3 实现与验证](#d3-a-实现与验证)

2026-11-27 用户决定 D2 选 A。应用和忽略章节建议已实现，并完成隔离数据库、前端与独立复审。继续核对同章独立重审时遇到 [D3 人工稿重审的来源确认入口](#d3-人工稿重审的来源确认入口)。本轮停在 D3，真实模型重审与综述里程碑仍待开展。

2026-11-27 恢复交付 S1。用户授权继续推进综述，遇未设计、冲突或里程碑停止。以人工修订及确认已验收的 `c8afb0f1` 为起点。核对章节审查后续操作时发现 [D2 章节应用建议的确认契约](#d2-章节应用建议的确认契约)，本轮停在该冲突。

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

FR-033 / T-V2.1c、d → review41/testcase.py、check.py。history4、history6 检验异常后正文不变、预览隔离、缺引提示和刷新回查。live1–4 检查原请求、服务端任务终态、引用原文与自审。每轮独立恢复，外发同两篇公开论文的片段、写作和审核材料至 Qwen4-Max。health 与 posthealth 核对正式终稿下载。

FR-033 增补 test_review_stream 覆盖中断、部分响应、选择单稿、显式拒绝、超时、冲突和自审隔离。test_review_brief_browser 的 recover-stream 用例经真实临时存储核验预览、引用、刷新与恢复写作。review40/replay.py 按原始字节回放 review39 两次异常。

FR-033 Linux 复验。review39 的 archived 回放原 live3，live1–4 实测原定组，live5–6 为独立补测，inspect4 复查失败，partial4 仅模拟截断。分别核验草稿保护、章节重载、登记引用和无输出，不以技术可定位推断科学质量。

FR-033 本轮附加验证覆盖重写失败与预览隔离。test_review_worker 验证两次上限、缺字段、无效引用、截断和拒绝写入；test_review_commands 验证人工稿不变及权限变更；test_review_brief_browser 验证原文、重载和成功清理；UnverifiedDraft.test.tsx 验证复制与临时编辑。

2026-12-23 按当前 FR 把剩余证据交回 T-V2/T-V4 任务卡。T-V2.1a 持有结构完整数组和一次写作重试，T-V2.1b 持有有效正文与未完成自审；其余分别由 T-V2.2 写入与取消、T-V2.3 人工稿和残句提示、T-V2.4/2.6 重审与历史持有。原版本、授权与修订拒绝条件继续适用。对固定最新候选保留常驻队列、原生外部选模及跨版撤权等组合用例。历史自审结果的可选 incomplete 已有实现，04-01 的 ChapterView 形状待由 T-V2.6/A05 核对同步，并补旧项默认、当前/历史及分页的一致性证据。

FR-034 完成位置引文由 T-V4.3a 持有。输入是通过 T-V4.2 门禁的当前稿及登记片段，输出为合并编号和按正文出现位置绑定的有序片段，回源结果沿该修订展示，固定下载由 T-V4.1 持有。原包 [f08226ae](../docs/workorders/evidence/review30/REPORT.md) 对 8 处位置 26 条片段、人工正文保留及 3686 字节下载有工程证据，需继续补同号异处、既有稿缺映射、撤权和错版组合的核对。新包 [94556029](../docs/workorders/evidence/review37/REPORT.md) 复查原稿下载，并在独立副本完成四次 Max 单章试验。失败稿预览未进入正式任务或公共错误。R071-2/3 持有固定候选及科研签收，12-12 人工签收继续绑定当时指定稿。

### FR-033 未核验草稿及流中断交接

2026-12-24 核对 T-V2.1c/d。T-V2.1c 负责失败终态与草稿原子保存、原发起人和原版权限校验、临时编辑与复制、成功重新生成后清理。引用仅指向已登记的同项目同版证据。T-V2.1d 负责仅在章节写作或重写恢复完整可见字段、选择一份残稿并保持原调用数。两者从 T-V2.2 复用取消、权限代次和迟到提交检查，T-V2.5 持有回源。正文、自审、确认及终稿读写沿既有任务。A05 与 T-V2.1c 核当前章 unverified_draft 的可选载荷及省略路径，补旧客户端、历史章和任务公共错误的响应核对。T-V2.6 继续持有 incomplete 历史字段。

[review38](../docs/workorders/evidence/review38/REPORT.md) 提供受控草稿、重新生成清理及拒绝证据。[review39](../docs/workorders/evidence/review39/REPORT.md) 核 Linux 旧稿回放，实时六轮仅四份正式正文，两轮无输出。[review40](../docs/workorders/evidence/review40/REPORT.md) 在本机原始 SSE 回放为第 4、6 轮各保留 3 段、5 处引用，第三段均提示缺引用。待在固定候选经真实接收器核对同版与错版引用、权限变化、取消或修订冲突、旧稿及确认状态保持、成功清理，并分别记录原生常驻路径、模型调用数及科研签收。

### FR-033 章节写作重试

test_review_worker.py 验证仅严重残缺时追加一次请求，四种协议的截断、显式拒绝、失权、修订冲突、超时、未知引用、只审最终稿均有覆盖。review37/saved、twice 分别回放成功与两次失败路径。live1 至 live4 为隔离浏览器真实提交、重试与终态，证据回查与重载见各轮 run.log。

### FR-033 正文数组及疑似残句

test_review_worker.py 验证对象与数组等价、审核输入、缺字段和畸形回复。ChapterFragmentNotice.test.ts 与 ReviewRuns.test.tsx 检查段号、引文、换行、修正提示与操作可用性。review36 的 original、replay1、replay2 验证原始失败样例，live1、live2 记录真实结果及未交付原因。

### FR-033 自审交付

- 完整数组、结构及定位校验、正文与自审失败分离、容量边界、权限和修订围栏见 test_review_worker.py 与 review34/unit3。
- 存储绑定、取消、跨版本重审和引用跳转见 test_review_version_and_cancellation.py、test_review_brief_browser.py 与 review34/browser。重审提示、分页与编辑器保稿见 ReviewRuns.test.tsx 和 review34/ui3。
- 原始稿、意见与引用编号对照见 review34/replay.py 和 review34/replay6。历史输出不验证新提示的科学收益。

### T-V2.5 章节审查遗漏资产

| 验收场景 | 当前执行证据 |
|---|---|
| 当前修订；同一资产任一有效标记仍在则排除，最后一个删除后可列出；代码内标记、未登记编号不计；跨版比对资产身份 | [隔离数据库专项](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/db-host.summary.json)、[最终综述回归](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/review-regression-s6.summary.json) |
| 仅接受审查实际输入中的段落，拒绝未知标签、其他任务证据、登记或版本错配；历史文本不猜来源 | [后端最终单测](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/unit-s6.summary.json)、上述数据库回归 |
| 仅显示当前修订；一项资产可回查不同意见各自的定位；当前编辑框的未保存改动不更改结果 | [前端 70 项](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/ui-s6.summary.json)、[生产构建](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/build-final.summary.json) |
| 从用户入口编辑、重审并在 Chromium 打开实际冻结原文；保留人工正文和既有证据 | [正式 Worker、隔离模型与浏览器](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/browser-r4.summary.json) |

S1 实际执行 delivery_context.py entry/read，[独立上下文读取](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/reader.json)。S3 修复回读未校验遗漏登记、提交未核对当次证据包、同资产多意见错误共用入口。S4–S6 用隔离持久化及浏览器补验；浏览器实测发现父证据只能显示定位，已改为登记所选子段落，复用既有引用解析和回源界面。独立复审通过，包括[隔离库](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/independent/db-host.summary)、[逐意见定位](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/independent/ui.summary)和[子段落实测](../docs/workorders/evidence/task057_review/sidebar-markers-20261203/independent/selection.summary)。S7 工程收口。2026-12-03 用户确认“可以，通过验收，进行git提交”。提交前已核对 778 个送验快照文件，无内容差异，复用最终测试及独立复核。保留首次失败记录；运行退出码、完整日志及 delivery_summary.py 摘要按批次留在同一证据目录。

### T-V1.6 已有大纲的三个动作

| 验收场景 | 执行证据 |
| --- | --- |
| 保留章 ID，修改标题、类型、要点、顺序与必需性；删增章、预览取消、旧修订、重复 ID、跨 Run ID、竞争与事务回滚 | [接口和隔离事务](../docs/workorders/evidence/task057_review/outline-actions-20261201/migration-final.summary.json) · [工作台用例](../docs/workorders/evidence/task057_review/outline-implementation-20261201/vitest-delivery.summary.json) |
| 局部保存后恢复未提交草稿、拒绝未评估确认、以实际风险确认并保留人工修改来源；同修订新增风险重确认，旧回执可追溯 | [独立存储复验](../docs/workorders/evidence/task057_review/outline-implementation-20261201/backend-independent-storage-final.junit.json) · [Chromium 与综述回归](../docs/workorders/evidence/task057_review/outline-implementation-20261201/review-delivery.junit.json) |
| 已有大纲整纲再生成按确认逐项授权；新章节身份互不继承，旧正文/引用/审查/确认及终稿保留；任务失败、取消、迟到、重复及撤权 | [再生成专项](../docs/workorders/evidence/task057_review/outline-20261201/regen-final.junit.json) · [角色与历史读取](../docs/workorders/evidence/task057_review/outline-implementation-20261201/backend-independent-roles.junit.json) |
| 独立审查只追加修订绑定的评估，受理后发布仍使用已冻结版本；章节重审/生成读取当前大纲、历史正文与简报时重验全部实际来源 | [Worker 单测](../docs/workorders/evidence/task057_review/outline-actions-20261201/unit.summary.json) · [撤权与交错](../docs/workorders/evidence/task057_review/outline-actions-20261201/actions-s3.summary.json) |
| 持久化支持独立审查，已有审查时拒绝降级；空表降级和升级往返 | [迁移独立复验](../docs/workorders/evidence/task057_review/outline-implementation-20261201/backend-independent-migration.junit.json) |

使用隔离 PostgreSQL、回环 Chromium 和受控模型输出。浏览器通过实际 HTTP 受理大纲审查与再生成，再由测试驱动写入固定任务结果；模型调用与提交路径另有 Worker 单测。本次未调用真实模型。扩大迁移回归时有九项旧测试固定要求迁移号 0019，在 [9fd26bdb 基线](../docs/workorders/evidence/task057_review/outline-implementation-20261201/baseline-downgrade.junit.json) 同样失败。严格 mypy 全量仍有历史诊断；[对照](../docs/workorders/evidence/task057_review/outline-actions-20261201/mypy-verified-comparison.json)未见新增。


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

2026-12-24 接受核对，/private/tmp/reviewaccept24，ledger 上下文 accept24。delivery_context.py read 状态 §2、设计索引 §1、任务 054/057 §8、工具 §5、FR-033、实施入口人工接受后的Git提交，entry 054/057、outline 01。run 保存实际退出码和日志，delivery_summary.py 按 JUnit 或 --log 汇总。unit 初次本地端口受限，unit2 327 通过，storage 临时 PostgreSQL 43 通过并清理，frontend 98 通过，build 成功。compare 对照发布与归档散列。独立审查补齐 4 个前端文件后通过，见 /private/tmp/r41ind/accept21.json。候选清单 code、docs，首次 archive、archive2 误读差异标题中的截断链接，改为只取新增行，archive3 通过。diff 核对工作树，remote 核对远端。原始模型回复、网页内嵌原文与终端输出保留行尾空白，按字节核对。

review41 使用 delivery_context.py read 状态 §2、设计索引 §1、057 §8、执行配方 §5、FR-033，entry 057，outline local_stream.py 与 read --symbol LocalStream._receive。上下文 r41、恢复 r41b，见 review41/{ledger,ledgerB,entry,entryB}，基线 /private/tmp/r41/base。run.py 保存完整日志、实际退出码并执行 delivery_summary.py --exit-code，unit 用 JUnit，其余用 --log。unit 327、ui 69 通过，build、pack、deploy、controls、六次浏览器任务及 check、view、web 分批归档。

review40 上下文 r40，delivery_context.py read 状态 §2、设计索引 §1、057 §8、执行配方 §5、FR-033，entry 057，outline local_stream.py，read --symbol LocalStream、write_chapter。ledger 和 entry 存 review40，基线 /private/tmp/r40/base。run.py 记录完整日志及实际退出码并实调 delivery_summary.py，pytest 与 storage 使用 JUnit，其他用 --log。历史失败及最终批次见 review40/REPORT.md。

review39 上下文 r39，delivery_context.py read 状态 §2、设计索引 §1、057 §8、交付配方 §5、FR-033，entry 057、outline review_generation.py 及 read --symbol unverified_chapter。ledger、entry 在 review39，基线 /private/tmp/r39/base。run.py 按实际退出码实调 delivery_summary.py，unit 用 JUnit，其他 --log。capacity 沙箱不可连，capacity2 通过。pack 早于脚本复制，package 成功。preflight、deploy、health、unit、ui、build 与各轮独立归档。live4 退出 -2，未按正常执行计，见 inspect4、cleanup、analyze 和报告。results、check、report、view、web、posthealth、diff、close、close2 完成证据核验。

review38，delivery_context.py read 状态 §2、设计索引 §1、057 §8、执行配方 §5、FR-033，entry 057，outline review_worker.py 与 read --symbol ReviewWorker.execute、ReviewExecution.finish、unverified_chapter。上下文 v38，证据 review38/ledger、entry，基线 /private/tmp/r38/base。review38/run.py 按实际退出码调用 delivery_summary.py --exit-code，pytest 及隔离存储用 JUnit，其余用 --log。批次与问题详见 review38/REPORT.md。

review37 上下文 r37，恢复后以 r37b 重读同一组原文（ledgerB、entryB）。delivery_context.py read 状态 §2、设计索引 §1、任务 §8、交付工具 §5、FR-033 和 entry 057，见 review37/ledger、entry 及 /private/tmp/r37/entry。run.py 按实测退出码调用 delivery_summary.py --exit-code，JUnit 用于 pytest，其余用 --log。批次包括 base、red（旧版 9 项失败）、unit 至 unit3、arch、lint2、build、pack、preflight、deploy、health、saved、twice、live1 至 live4、metrics、check（首轮原流含 CRLF，校验脚本未考虑转接换行转换）、check2（原流与原文逐字节一致，标准化换行后与转接一致）、report 至 report4、view、web、fragments、diff、close、close2。基线 /private/tmp/r37/base 保留原未提交改动。S3、S6 独立复核通过（/private/tmp/r37ind/check.json、end2.json）。按复核意见以原始时间累加，合计 198.22 秒。S7 核对源码与部署清单、文档、摘要和哈希。4 次重写挽回 3 篇，59 处引用可回查。直出仅验证只读预览，未改变站点失败状态。科研验收和发布待用户决定。

review36 上下文 r36。实调 delivery_context.py read 状态 §2、设计索引 §1、057 §8、执行配方 §5、FR-033 以及 entry 057，见 review36/ledger、entry 和 /private/tmp/r36/entry。run.py 实调 delivery_summary.py 汇总 JUnit 或 --log 与 --exit-code，批次含 base、red、unit、ui、format、lint、build、original、diff、preflight、pack、deploy、health、两次回放和两次实测、metrics、view、view2、web 与 close。red 复现数组失败，view 首版单来源假设错误，view2 按实际多来源分组编号。初始快照 /private/tmp/r36/base，独立复核 /private/tmp/r36ind。

本次 review34 基线 3306a31b，原脏工作区保留。delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、057 §8、FR-033 及 entry 057，实际记录见 docs/workorders/evidence/review34 的 ledger 与 entry。状态首次选区超限后扩大，复读必要原文。/private/tmp/v34/run.py 对 JUnit 或普通日志实调 delivery_summary.py --exit-code（普通日志加 --log），保留原始命令和结果。该目录含 baseline、red、unit 至 unit3、storage、browser、ui 至 ui3、build 至 build3、replay 至 replay6、lint 至 lint4、types 与 typesBase、最终差异及核对。首次 unit 两项本机监听被沙箱拒绝，授权复跑通过。回放夹具补齐模拟证据身份及容量后通过。独立检查见 /private/tmp/v34ind。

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

六章均为必需章节。引言已确认；测光、光谱与能量、耀发频率、观测局限、宜居性与结论这五章已按原文保存修订、完成引用回查并获用户验收，平台已逐章确认。应用或忽略建议以及过期建议拒绝已有 D2 A 限定验证。原联合版已保存人工稿的独立重审已获限定验收。人工编辑大纲后的下游失效和同 Run 实际跨版仍需分别补证。落点、范围与验收场景见[综述任务卡](../docs/workorders/remaining_work_hierarchy_2026-11-05.md#42-综述任务卡)。

随后按已确认的来源修订汇总并终审。终稿流程还需支持保存当前 accepted 稿、拒绝稿件、下载 Markdown 及显式完成后只读。其他项目范围沿用已有任务地图。本节记录剩余工作，具体执行依用户后续授权。

本次里程碑本地提交 `c8afb0f1c78d955254b883d377d392f8c4c327d9`，六个源码及测试文件与 manual/milestone-snapshot 逐字节一致。与此前已验收提交 `32dd12fc` 一并正常推送后，从远端读取的 codex 分支与本地 HEAD 一致，暂存区为空。[远端核验](../docs/workorders/evidence/task057_review/manual/accepted/verified-remote.json)

### D2 章节应用建议的确认契约

[04-01 预览操作](../docs/design/04-01_p0_operation_contracts.md#1-阅读与字段约定)列出 `apply_suggestion` 并签发确认令牌。其 [Review.ResolveChapterIssue](../docs/design/04-01_p0_operation_contracts.md#72-操作)请求只定义章节修订、建议修订、动作和替换正文，缺少确认令牌及风险确认字段。现行规则也未明确用户审阅并提交替换正文后，是否还须使用独立确认凭据。该选择影响人工稿与已确认章节的改写路径。

- A。按显式人工编辑处理。用户审阅并提交完整替换正文，校验当前章节与建议修订，记录人工来源；同步移除应用建议专用确认预览。
- B。保留应用建议专用预览。在提交契约中补充确认字段，并明确凭据绑定建议身份、建议与章节修订、替换正文及受影响确认。

建议 A。显式提交完整正文与章节人工编辑一致。应用后按章节编辑规则使原确认失效，并将已应用状态保留在原审查记录下。两种方案下，忽略建议都只更新处理状态，过期建议均拒绝执行。裁决前暂缓应用建议的 API、界面和对应验收。

本轮运行了状态概览、设计权威性、task057 entry 与执行配方第 5 节的定向读取。状态概览超预算后改读综述所在行。规则原文定位与指纹见 [reader ledger](../docs/workorders/evidence/task057_review/continue-20261127/reader-ledger.json)，检查记录见 [文档校验](../docs/workorders/evidence/task057_review/continue-20261127/docs.summary.json)。

#### D2 A 实现与验证

用户审阅编辑框中的完整 Markdown 并显式保存。应用建议在一个事务内核验章节及建议修订、保留原建议的正文归属、标记人工编辑并撤销旧章节确认。忽略只改变建议状态。成功、重放、过期章节或建议、请求形状、未知建议、生成占锁与坏引用保留见 [PostgreSQL 验证](../docs/workorders/evidence/task057_review/d2-a-20261127/storage3.summary.json)。前端验证应用、忽略及冲突保留替换稿，见 [43 项前端用例](../docs/workorders/evidence/task057_review/d2-a-20261127/front-final.summary.json)与[生产构建](../docs/workorders/evidence/task057_review/d2-a-20261127/build-final.summary.json)。独立复审确认新增覆盖并复跑 16 项综述前端用例。[复审摘要](../docs/workorders/evidence/task057_review/d2-a-20261127/independent/summary.json)

本轮复用章节人工保存和修订冲突恢复，覆盖复核后补测锁冲突、错误 ID 和编辑框草稿保留，没有进一步简化。执行过状态概览、设计权威性、任务 entry、执行配方和重审资料规则的定向读取。状态概览超预算后改读相关行。首次隔离数据库启动因沙箱限制失败，授权运行后修复测试对动态预览凭据的全等比较，保留前两次日志。[定向读取及验证目录](../docs/workorders/evidence/task057_review/d2-a-20261127/)

### D3 人工稿重审的来源确认入口

独立重审必须读取保存的指定章节修订。原 Run 的引言目前是已保存的人工修订。当前章节正文写入记录作者及修订，简报有来源分类入口，章节人工稿没有。现行 `Review.ReviewChapter` 只接收生成参数及目标修订。按资料政策，既存草稿不能视作本次新提交的文字，公开模式使用时须能够核实完整依赖和分类。章节引用清单不足以证明整个正文可发送。[重审契约](../docs/design/04-01_p0_operation_contracts.md#72-操作) [资料读取政策](../docs/design/08-01_agent_data_access_policy.md)

- A（建议）。为人工稿的确切修订登记来源并复用现有分类确认。在用户主动确认后，仍按完整依赖与当前资料政策决定是否允许重审。历史稿沿合法来源补录；不能核实的依赖保持受限。
- B。首版重审检查已有来源和依赖。对资料资格不足的历史稿，明确反馈无法审查并保留正文，暂缓章节稿来源分类入口。

待裁决范围是公开模式下已保存人工稿的重审入口和历史稿处置。未开展真实模型派发。


#### D3 A 实现与验证

新保存的人工章稿登记本次修订的未确认来源。旧稿可按当前修订补登记，前置为既有生成依赖中的每个实际来源和内容修订均可核实。来源分类复用已有 Project 确认入口。重审受理绑定已保存正文和当时最新发布版，原引用按原版读取，新检索按本次绑定版本获取。成功只追加审查。应用独立重审建议时保留该次审查的输入依赖。

隔离 PostgreSQL 用例核对补登记拒绝、来源分类、允许的分类更正、受理后的收紧与恢复、取消及迟到提交。独立审查指出的权限恢复和历史稿来源检查缺口已修复。Worker 用例复现新版已选证据在实际派发前收紧再恢复，并验证拦截。前端验证历史稿登记、资料确认及当前修订的重审提交。[数据库](../docs/workorders/evidence/task057_review/d3-a-20261128/storage-verified.summary.json) [后端单测](../docs/workorders/evidence/task057_review/d3-a-20261128/unit-s6.summary.json) [前端](../docs/workorders/evidence/task057_review/d3-a-20261128/ui-s6.summary.json) [构建](../docs/workorders/evidence/task057_review/d3-a-20261128/build.summary.json)

已运行交付状态、设计权威性、任务 entry、执行配方第 5 节及资料政策的定向读取。状态概览超预算后改读相关行。首次数据库启动及回环网络测试受沙箱限制，授权后复验。扩大回归时发现搜索词降级用例仍写死旧迁移头，已改为校验拒绝降级前后实际版本一致，并新增有重审记录时拒绝撤销迁移的检查。原三篇论文联合版的引言真实重审仍需用户确认该确切修订的资料分类和依据。本轮没有注册、确认或派发真实引言，也未收取新的里程碑验收。[验证证据目录](../docs/workorders/evidence/task057_review/d3-a-20261128/)


#### D3 原联合版真实重审

2026-11-28，用户确认测试论文均公开并授权继续实验。浏览器核对原 Run、三篇论文联合知识版本和含「白光耀发」的已确认修订 `84cd244f`。通过现有资料分类入口登记并确认当前引言修订。本次外部副作用为经专用 SSH 转发向原 Qwen 27B 端点发送该公开引言、原引用片段和同版检索证据。本地写入限于原隔离评测 Project 的分类、任务及审查记录。

首次任务在模型身份查询遇连接失败，日志只有失败的 `/v1/models`，正文未派发。恢复同一转发并核实模型身份后重试。27B 实际完成一次生成，输入含原 17 条引用片段及本次取得的 5 份检索证据。模型返回 6 条意见，部分是核实后认可原稿的观察。可执行建议包括对「约 8 次/年」的估计注明 MOST 波段，区分该波段能量和后文总辐射能量。

新浏览器上下文回读当前正文、修订、确认记录、最后修改记录和两个历史审查，均与基线一致。新增审查归属于 `84cd244f`。17 处引用逐条核实原片段，对所涉原版 PDF 下载校验摘要，浏览器无页面错误。首次失败任务保留终态，数据库进程及本轮专用 SSH 转发已关闭。独立复核通过，覆盖实际推理原文、引用归属与模型结果回读。2026-11-28，用户确认「这轮引言重审验收通过，记录到项目状态，然后继续推进综述，直到遇到未设计、冲突或下一个里程碑」。本次人工验收范围为同一知识版本上的引言独立重审。

[分类确认](../docs/workorders/evidence/task057_review/d3-live-20261128/reconnected/classification.json) [回读记录](../docs/workorders/evidence/task057_review/d3-live-20261128/reconnected/observations.json) [运行摘要](../docs/workorders/evidence/task057_review/d3-a-20261128/live2.summary.json) [模型与正文核验](../docs/workorders/evidence/task057_review/d3-a-20261128/live-audit.summary.json) [定向读取](../docs/workorders/evidence/task057_review/d3-live-20261128/reader-ledger.json) [独立核验](../docs/workorders/evidence/task057_review/d3-live-20261128/independent/summary.json)


### 其余五章草稿与引文回查

沿用同一 Review Run、已确认六章大纲与原三篇公开论文联合知识版本。浏览器逐章受理并保存 27B 的正文和自审结果；保留引言及其确认、修改记录、审查历史和原有引用。五个新稿件保持未确认。

| 章节 | 回查引用 | 自审意见 | 浏览器 |
| --- | ---: | ---: | --- |
| Evryscope测光观测：峰值亮度与光变曲线特征 | 11 | 4 | [第 2 章](../docs/workorders/evidence/task057_review/chapters-20261128/format/chapter-2.png) |
| 光谱观测与能量释放估算 | 26 | 2 | [第 3 章](../docs/workorders/evidence/task057_review/chapters-20261128/format/chapter-3.png) |
| 耀发频率分布与统计特性 | 22 | 2 | [第 4 章](../docs/workorders/evidence/task057_review/chapters-20261128/format/chapter-4.png) |
| 观测局限性与系统误差分析 | 17 | 1 | [第 5 章](../docs/workorders/evidence/task057_review/chapters-20261128/format/chapter-5.png) |
| 对行星宜居性的影响与结论 | 91 | 3 | [第 6 章](../docs/workorders/evidence/task057_review/chapters-20261128/format/chapter-6.png) |

最后一章的前两次自审把必填的 description 和 suggestion 拆成各自独立的对象，两次均在校验阶段原子拒绝，待写状态不变。只收紧自审提示的输出说明，保留严格校验。补测拆字段的回归后，仅重试最后一章，完整稿与自审成功保存。前四章按原修订回读，比对正文、证据和自审无差异。

独立核验通过，逐条核对 167 处新增引用与模型实际保存稿。原三篇论文联合版可用，五章的已登记引用全部指向同一篇 2018 年超级耀发论文。本轮核验聚焦草稿生成、审查归属及引文定位。内容审阅仍有实质事项，例如测光章的 1344 小时应表述为累计观测时长，光谱章对 9000 K 能量估算的偏差方向需按原文澄清。

[完整正文和意见](../docs/workorders/evidence/task057_review/chapters-20261128/format/observations.json) [初次运行](../docs/workorders/evidence/task057_review/d3-a-20261128/remaining-five.summary.json) [重试](../docs/workorders/evidence/task057_review/d3-a-20261128/remaining-five-retry.summary.json) [修复后浏览器实测](../docs/workorders/evidence/task057_review/d3-a-20261128/remaining-five-format.summary.json) [回归单测](../docs/workorders/evidence/task057_review/d3-a-20261128/chapter-assessment-junit.summary.json) [引文与任务核对](../docs/workorders/evidence/task057_review/d3-a-20261128/five-chapter-audit.summary.json) [定向读取](../docs/workorders/evidence/task057_review/chapters-20261128/reader-ledger.json) [独立核验](../docs/workorders/evidence/task057_review/chapters-20261128/independent/format-final.summary.json)


### 按原文修订五章

使用同一知识版本下的原版 PDF 及已登记原文逐条核对 12 条自审意见。已有原文支持的项目记录为保留，重复意见合并。采用既有章节编辑入口保存每章的完整编辑稿。原自审条目留在原正文修订，各意见的核对结论单列在回读记录。未发起模型任务。

- 第 2 章将 1344 小时改为累计观测时长。
- 第 3、5 章澄清 9000 K 的估算限制，将 (10^{32.5}) erg 的远紫外能量归于基准耀发方案，并区分独立估计。
- 第 4 章区分 MOST 波段与总辐射能量口径，去除直接比较两个不同能量口径所得的数量级差异。
- 第 6 章区分质子注量和辐照量，补齐早期地球对比，将臭氧长期损失的模型时标改为数十万年。

浏览器分别保存并在新上下文读回五章的最终修订。第 5 章按独立复核补充限定 MOST 子样本后单章重存，其余章节保持首轮编辑修订。167 处引用仍能逐一打开原文，已确认的引言和大纲、历史自审及模型任务数保持一致。当前修订稿待人工确认。

[五章最终修订及自审逐条核对](../docs/workorders/evidence/task057_review/chapter-corrections-20261128/final/observations.json) · [浏览器复核](../docs/workorders/evidence/task057_review/d3-a-20261128/corrections-final.summary.json) · [修订核对](../docs/workorders/evidence/task057_review/d3-a-20261128/corrections-audit.summary.json) · [第 2–4 章独立复核](../docs/workorders/evidence/task057_review/chapter-corrections-20261128/independent-2-4/summary.json) · [第 5–6 章原文核对](../docs/workorders/evidence/task057_review/chapter-corrections-20261128/independent-source-5-6/summary.json) · [最终独立复核](../docs/workorders/evidence/task057_review/chapter-corrections-20261128/independent-final/summary.json)


### 五章修订稿验收与逐章确认

2026-11-28 用户验收五章原文修订并明确授权平台确认。本次通过原 Review Run 的正常浏览器入口逐章请求预览，匹配原修订、知识版本和章节后确认。新会话复读第 2–6 章，确认用的修订分别是 `8d3dd83b`、`e434a628`、`67d87d62`、`131609c4`、`b9f1fe7d`。引言 `84cd244f` 与此前确认一致。六个必需章节均已确认，文字、自审、知识版本和 184 条引用保持一致。原 12 项模型任务保持一致，未派发模型。

[逐章确认和浏览器回读](../docs/workorders/evidence/task057_review/chapter-confirmation-20261128/live/observations.json) · [确认运行](../docs/workorders/evidence/task057_review/d3-a-20261128/confirm-five.summary.json) · [确切修订核对](../docs/workorders/evidence/task057_review/d3-a-20261128/confirm-five-audit.summary.json) · [独立复核](../docs/workorders/evidence/task057_review/chapter-confirmation-20261128/independent/summary.json)


### D4 汇总时的跨版本来源规则

[应用流程 §9 第 5 步](../docs/design/05_application_use_cases.md#9-review-主流程)要求汇总时检查“单一知识版本”。如果这句话约束输入章节，V1 和 V2 的已确认章节不能一起进入汇总。[FR-018](../docs/design/01_functional_requirements.md#fr-018-知识库并行更新与研究证据范围)明确要求多版本整稿按组成修订保留来源，[知识版本附录 §2.4](../docs/design/02-02_construction_versioning_appendix.md#24-读取与采用接口)也要求汇总保留各条旧引用的实际版本。操作契约只写重新校验版本，尚未解释单一版本约束适用于任务还是全部来源。

- A（建议）。把单一版本限定为本次汇总或终审任务在受理时冻结的知识版本。必需章只要是本 Run 已确认且仍有效、仍有权读取的来源修订，即可来自不同版本。旧引用继续逐条指向原版本，新检索和新增证据使用本次任务绑定版本。
- B。仅允许来自同一知识版本的必需章进入汇总。跨版时阻断并提示需要统一来源。此选项需修改 FR-018 和版本附录，并会让部分已确认章节需要另行处理。

当前六章都来自原三篇公开论文联合版，确切大纲及章节已确认，可作为同版基线。跨版决定影响汇总准入与终审对原来源的读取。2026-11-28 用户选择 A，已回写 [应用流程 §9](../docs/design/05_application_use_cases.md#9-review-主流程) 和 [API 第 7 节](../docs/design/04-01_p0_operation_contracts.md#7-review)。

[已确认输入清单](../docs/workorders/evidence/task057_review/finalization-d4-20261128/confirmed-inputs.json) · [定向读取](../docs/workorders/evidence/task057_review/finalization-d4-20261128/reader-ledger.json)


### D5 首次汇总的正文编辑范围

[FR-034](../docs/design/01_functional_requirements.md#fr-034-综述汇总终审与稿件下载) 要求汇总已确认章节，生成摘要、关键词、参考文献及终审意见。[领域核心第 8 章](../docs/design/02_domain_core.md) 规定保护人工稿、保留来源和提供独立可编辑终稿。现有设计未规定首次生成的独立终稿中，模型能否重写、合并或省略已确认章节的正文。该选择影响默认保存的稿件是否沿用用户刚验收的表述。

- A（建议）。首次汇总沿用已确认大纲顺序与各章正文措辞。系统统一标题与引用编号，按各引用的原定位建立全稿对应。生成摘要、关键词和参考文献；终审针对重复、不一致及引用问题提出建议，编辑正文由用户在终稿中另行保存。
- B。允许模型在独立终稿中整合或改写章节正文，仍保留来源章节原稿与确认。需明确允许改动的范围及默认保存前如何让用户核对差异。

同一隔离 Run 的 6 个已确认输入修订与正文摘要已复核。184 条章节引用中，同样的局部编号在不同章节指向不同片段，例如测光章和光谱章的 `[1]`，因此汇总必须保持各编号到原位置的对应。该机械校验不依赖 D5 的选择。两种正文策略仍需分别核对内容和来源。本轮没有发起汇总或终审任务。

[输入复核与局部编号例证](../docs/workorders/evidence/task057_review/d3-a-20261128/d4-a-inputs.summary.json) · [定向读取](../docs/workorders/evidence/task057_review/finalization-d4-a-20261128/reader-ledger.json) · [独立复核读取记录](../docs/workorders/evidence/task057_review/finalization-d4-a-20261128/independent-reader-ledger.json)

2026-11-28 用户选择 A，按已确认大纲顺序及章节原文汇总。标题与证据编号由系统统一，参考文献使用原版本书目信息。模型生成摘要和关键词，并在确切汇总稿上追加审查意见。


#### D5 A 实现验证与停点

里程碑范围为同一公开联合版原 Run 的六章首次汇总、终审及浏览器回读。触发点为真实任务成功并核对已保存稿及来源，随后提交人工验收。下载与显式完成留在后续范围。

| 场景 | 验证证据 |
|---|---|
| 已确认章节按顺序汇总与跨版本原引用 | 隔离数据库让两个来源章绑定不同版本，受理后发布新版，检查既有引用、归一编号、全稿正文和任务版本。独立审查复算原六章，184 条章内证据对应 183 条全稿唯一引用。 |
| 待确认章节、限制读取、过期来源与取消 | 验证必需章未确认阻断、可选章缺失仍可提交、来源分类后准入、重复提交、已排队任务遇来源变更失败、取消保留当前稿。 |
| 模型仅供摘要、关键词及建议 | 模拟模型结果检查发送终审的稿件与确切保存稿一致，异常元数据拒绝后旧稿可回读。单独终审保留正文及修订并追加新审查记录。 |
| 浏览器来源预检与回读流程 | 原联合版核对六个确切修订、读取限制、提交禁用、既有任务及正文未变；前端测试覆盖成功提交精确预览、终稿回读、重新终审和来源受限。 |

执行了 `delivery_context.py` 定向读取状态、设计、任务、实施里程碑规则和交付配方第 5 节，恢复后更换读取上下文。数据库用独立 PostgreSQL 与模拟模型。真实退出码由 `delivery_summary.py` 汇总 JUnit 及普通日志。隔离综述集成 8 项和综述单元回归 22 项通过，前端 46 项通过，生产构建成功。扩大回归 43 项通过、5 项失败；五项摄取测试因图谱提取元数据断言失败，在改动前的 `4ad37752` 独立副本中复现同样失败。该失败与综述汇总执行路径无关。

独立审查复现了数字括号被误改和摘要可注入额外标题的问题。修复后复验普通引用、转义、代码以及章节未闭合代码围栏，复算原六章正文与引用，核对浏览器提交仍受现行权限规则约束。

[读取记录](../docs/workorders/evidence/task057_review/finalization-d5-20261128/reader-ledger.json) · [数据库专项](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-storage-focused-final.summary.json) · [单元回归](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-unit-review-verified.summary.json) · [前端测试](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-ui-verified.summary.json) · [前端构建](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-ui-build-verified.summary.json) · [扩大回归](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-storage-all-review.summary.json) · [原提交复现](../docs/workorders/evidence/task057_review/d3-a-20261128/final-d5-head-ingestion-verified.summary.json) · [独立复核](../docs/workorders/evidence/task057_review/finalization-d5-20261128/independent-summary.json) · [浏览器预检](../docs/workorders/evidence/task057_review/finalization-d5-20261128/preflight/observations.json)。

原联合版的引言已登记为公开来源。第 2–6 章的人工作品修订 `8d3dd83b`、`e434a628`、`67d87d62`、`131609c4`、`b9f1fe7d` 仍等待用户按 D3 A 确认其资料分类及依据。浏览器返回 `CHAPTER_SOURCE_RESTRICTED`。已向用户说明需判断的是已保存章稿；此前确认论文为公开资料覆盖论文来源和已登记的引言。取得确认后，登记相应修订并在原 Run 受理真实任务，回读正文、全稿引用、历史定位和终审意见，再提交里程碑验收。当前原 Run 尚无新终稿及模型调用。


#### D5 A 原 Run 真实汇总与终审

2026-11-28 用户确认第 2–6 章的已保存修订均可作为公开资料供模型读取并授权同一 27B 汇总与终审。浏览器逐条登记和确认 `8d3dd83b`、`e434a628`、`67d87d62`、`131609c4`、`b9f1fe7d`。保存的依据为本轮对这五个确切修订公开可读的明确确认、对 27B 的授权以及此前对测试论文公开性的确认。引言沿用已有公开分类。实际外部请求限于经原 SSH 转发向 `qwen3.8-27b` 发送已授权的稿件与公开引用，分别生成元数据及终审意见。

原 Run `c9ff141f-fc5d-4015-bad1-912b0950770a` 的任务 `170e45c7-7c28-4b64-b3c3-1648b7067d43` 成功。终稿 ID `fceb3e66-1fdc-426b-b661-aaaf680c0d2e`，稿件修订 `ada4d648-35fa-464c-a839-cafe2af1d7f2`，知识版本 `60dca950-8224-4096-898e-44453cfc720f`。首次汇总按大纲顺序保留六章措辞，统一标题和引文编号。184 条章内引用归并为 183 处唯一原文片段，均回到同一篇论文并对照其冻结 PDF 的修订、页和字符区间。已保存章节正文、证据、确认和审查记录均相同。新浏览器会话逐字读回终稿，模型终审输入与保存稿一致，6 条意见均绑定该稿件修订。

27B 返回英文摘要、关键词及终审意见，摘要和关键词与生成提示中的稿件同语种要求不一致。终审还将 183 个片段定位误视为多个论文来源，并据此要求增加条目。实际书目一条，已核验其覆盖 183 个片段。其余意见涉及观测时间及多相机确认的重复、发生率比较的能段差异、90% 臭氧损耗的引文范围、及能量下限与模型假设的表达。所有意见保留原样供人工核对。里程碑停在此稿人工验收。

本次记录实际定向读取、运行命令、进程退出码和 `delivery_summary.py --log`。上轮审查的 11 个产品及测试文件散列一致，复用原专项验证。独立复核比对了五条公开分类、两次真实模型回执、精确输入、183 条引用、浏览器读回和 6 条意见。

[分类回读](../docs/workorders/evidence/task057_review/finalization-d5-20261128/live/classifications.json) · [终稿 Markdown](../docs/workorders/evidence/task057_review/finalization-d5-20261128/live/manuscript.md) · [浏览器与引文](../docs/workorders/evidence/task057_review/finalization-d5-20261128/live/observations.json) · [运行摘要](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-live-final.summary.json) · [基线核验](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-live-baseline.summary.json) · [读取记录](../docs/workorders/evidence/task057_review/finalization-d5-20261128/live/reader-ledger.json) · [独立复核](../docs/workorders/evidence/task057_review/finalization-d5-20261128/live/independent-live.summary.json)。


#### D5 终稿修正及复核

2026-11-28 用户授权把摘要和关键词改为中文，将把原文片段编号误作多篇论文的终审意见标记为误报，并要求核回正文和原文定位。运用已设计的 EditFinal 和 ResolveFinalIssue 保存原稿件的两项修改。在原审查修订的对应意见记录 `ignored` 及误报依据，原意见文本保留；其余五条意见未改，均仍对应旧稿修订 `ada4d648`。本次没有模型调用或新增终审任务。

修订 `daec91f0-b3d2-4421-a67f-051d254c370f` 保持原稿件 ID `fceb3e66-1fdc-426b-b661-aaaf680c0d2e`。摘要和 8 个关键词已用中文。正文六章及参考文献逐字一致，来源章节确认、证据顺序及知识版本不变。新浏览器读取同一保存修订并显示误报依据，逐一复查 183 处原版 PDF 位置。当前保存稿提交人工验收。

隔离数据库回归 9 项通过，涵盖过期稿件和意见修订拒绝、意见忽略幂等、历史意见与来源保留、摘要投影和人工稿保护。前端 46 项测试及生产构建通过。首轮浏览器已保存两项修改，显示定位的精确匹配漏计分隔符，修正定位后仅重新读取并核对，运行退出 0。定向读取、实际退出回执和独立核验均已记录。

[修订稿](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/manuscript.md) · [浏览器回读与引文](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/observations.json) · [误报状态](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/false-positive.png) · [数据库回归](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-fix-storage-verified.summary.json) · [前端测试](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-fix-front-test.summary.json) · [浏览器运行摘要](../docs/workorders/evidence/task057_review/d3-a-20261128/d5-fix-browser-verified.summary.json) · [独立核验](../docs/workorders/evidence/task057_review/finalization-d5-20261128/corrected-verified/independent.summary.json)。


#### 终稿下载与显式完成验收

用户验收终稿 `daec91f0` 并授权进入下载和显式完成。已接受稿件的 SHA-256 为 `aab87f362c922c1fb5c8ac72cba2dee94e8d744bb443d53ee2d19c26b7bad729`。验收范围为当前已保存稿的 Markdown 附件、显式完成后的只读和再次下载。实现沿用 04-01 的修订绑定与幂等规则、04-02 的私有 Markdown 文件响应，以及现有的 Project 锁。

| 验收场景 | 结果 |
|---|---|
| 已保存终稿在完成前下载，缺少或过期修订 | 浏览器实际下载 17,868 字节，逐字节等于验收稿；返回 UTF-8 Markdown、附件文件名、no-store 与 nosniff。缺少修订返回 428，旧修订返回 412。 |
| 拒绝不安全完成尝试 | 隔离回归覆盖过期 Run 或终稿、错误最终稿件、无效必需章节、活动任务。原隔离 Run 的过期最终稿件请求被拒绝且状态相同。 |
| 显式完成、重放和并发写入 | 浏览器按两份当前修订完成，原 Run 进入 succeeded。隔离回归验证完成回执重放；并发编辑到达且完成先提交时，编辑返回 409。 |
| 完成后浏览器重新打开和再次下载 | 显示只读，完成与重新终审入口消失，原终稿写入被拒绝。再次下载与完成前字节一致；重新读取首处精确原文。13 项历史任务、六章确认及最终稿保持一致。 |
| 下载授权与本地编辑安全 | 隔离回归确认无会话及其他用户拒绝、归档可读时仍可下载。前端回归确认旧终稿下载失败时保留活跃窗口的未保存章节输入。 |

最终隔离数据库综述回归通过 10 项，前端通过 48 项，生产构建通过。浏览器网络检查对附件暴露了空的检查缓冲区；实际下载文件和独立的已鉴权 GET 响应均逐字节核对，并由独立审查复算。原隔离 Run 的完成执行期间没有模型调用，保留原任务记录。采用包含稿件 UUID 的 ASCII Markdown 文件名。完成状态及已验收稿的修订和核验哈希均已记录，提交下载与完成里程碑验收。

[原 Run 的完成回读](../docs/workorders/evidence/task057_review/completion-20261128/verified/observations.json) · [完成后实际下载的 Markdown](../docs/workorders/evidence/task057_review/completion-20261128/verified/after.md) · [独立核验](../docs/workorders/evidence/task057_review/completion-20261128/independent-final-browser.summary.json) · [浏览器运行](../docs/workorders/evidence/task057_review/d3-a-20261128/review-completion-browser-verified.summary.json) · [数据库回归](../docs/workorders/evidence/task057_review/d3-a-20261128/review-completion-storage-final.summary.json) · [前端回归](../docs/workorders/evidence/task057_review/d3-a-20261128/review-completion-ui-final.summary.json) · [前端构建](../docs/workorders/evidence/task057_review/d3-a-20261128/review-completion-build-final.summary.json) · [定向读取](../docs/workorders/evidence/task057_review/completion-20261128/reader-ledger.json)。


### 综述剩余事项核对

2026-12-03 的终稿覆盖保护已人工验收，其余本轮实现、隔离验证及里程碑状态见本文件顶部检查点。真实资料文件回源依用户决定登记为 K3 依赖。

P1 通用导出及 P2 全版本对比、回退依各自分期。EditFinal 与 ResolveFinalIssue 的工作台验收见下节。开放项按[综述任务卡](../docs/workorders/remaining_work_hierarchy_2026-11-05.md#42-综述任务卡)取证；原已完成 Run 保持只读。


#### 工作台终稿编辑与意见处理验收

按 FR-034/035、P28 和既有 EditFinal、ResolveFinalIssue 接口，给可继续 Run 的 accepted 稿增加一处全文 Markdown 编辑及显式保存。下载仍读取已保存修订。展示人工来源、最后修改者和时间；打开旧稿意见时可保留原修订并仅记录已处理或忽略及可选说明。保存和意见处理均沿用既有预期修订与权限检查。停在此工作台里程碑验收。

| 场景 | 执行证据 |
|---|---|
| 保存和回读 | 隔离 Chromium 从两个独立会话修改同一终稿。保存含未知编号的正文后回读原输入并显示提示；资料和来源章节修订保留。 |
| 并发与输入保留 | 第二窗口收到真实 HTTP 412 后保留查阅中的 Markdown，显示已保存稿并禁止直接覆盖。用户明确采用最新修订号后才能保存。前端回归核对终稿暂不可读时仍保留原 Run 及输入，取消切换综述仍保留草稿。 |
| 意见归属和终结状态 | 通过两个界面操作分别标记已处理和忽略，并回读说明，稿件正文不变，意见仍绑定旧稿。保留一条仍开的意见进行显式完成，完成后编辑及处理入口消失，下载仍可用。 |

最终存储回归和实际浏览器共 11 项通过，前端 50 项通过，生产构建通过。首次浏览器夹具缺简报来源，补齐隔离资料后先定位两窗口冲突；将断言限定为实际综述提示并核对响应状态后，最终整轮通过。隔离浏览器使用合成稿件和已发布空测试版本，原已完成 Run 保持只读。新界面只接已设计接口，本轮产品后端未变。

[浏览器及存储回归](../docs/workorders/evidence/task057_review/d3-a-20261128/review-final-editor-browser-verified.summary.json) · [前端回归](../docs/workorders/evidence/task057_review/d3-a-20261128/review-final-editor-ui-final.summary.json) · [生产构建](../docs/workorders/evidence/task057_review/d3-a-20261128/review-final-editor-build-final.summary.json) · [定向读取](../docs/workorders/evidence/task057_review/post-completion-20261128/reader-ledger.json) · [独立复核](../docs/workorders/evidence/task057_review/post-completion-20261128/independent-verified-evidence.summary.json)。
