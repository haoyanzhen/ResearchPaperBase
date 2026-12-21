# Task054 Research 轮次与问答闭环

文档版本：v1.48
更新日期：2026-12-21

## 8. 最新检查点

2026-12-21，用户指示“将研究模块进行提交，可以酌情进行分块，然后统一push”。Task054 以 69fd7099 为提交基线，R28 联验为工程依据。代码与契约 cdf8caa1，固定评测 bf521cad。独立综述改动、旧评测准备、交付工具与本机运行记录另留工作区。报告所链本机日志、私有部署配置与原始中间数据不随仓库分发。提交授权不替代科研签收。

本次实调 delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、054 和 071 §8，entry 054/071。主证据 /private/tmp/rpb-push-1221，context push1221，独立复核 /private/tmp/rpb-pushreview-1221。暂存树 pytest 研究 640 项、模型评测 41 项、前端 94 项及构建和契约检查通过。delivery_summary.py 对 research2.xml、models2.xml 和 front、build、contracts2 等日志使用实际 --exit-code。首次测试的回环端口权限、契约解释器选择、评测单题依赖均已处理和复验。

2026-12-20，用户授权流式、权限隔离和首版余项。[R28 联验](../docs/workorders/evidence/stream28/REPORT.md)含候选、验收证据和遗留边界。实调 delivery_context.py read 状态 §2、设计 README §1、DELIVERY_TOOLS §5、054 §8、071 §4，entry 054/071。恢复后 stream28b 独立 ledgerB 重读，前序 ledger 同目录。stream28/run.py 保存完整日志、run.json 退出码，实调 delivery_summary.py 对 JUnit 或 --log 加 --exit-code 汇总。S6 独立复核未见阻断，已修正 E 自由档审核说明。S7 以 stream28 的 consistency、finalState 和 verifyfinal 核对交付，科研签收保留给用户。

2026-12-20，Qwen4-Max 问号补充审读和修订校验分布，保留推荐与默认档位。[首版核对](../docs/reports/research_v1_readiness.md)据本地源码和发布记录更新，未重部署或签收。证据 return18/readiness-ledger，delivery_context.py read 项目状态 §2、设计索引 §1、交付工具 §5、任务 054/071 §8，entry 054/071。run.py 记录退出码、完整输出及 delivery_summary.py --log，readybase、readydiff、readyfinal、readyverify 绑定工作树。

2026-12-20，用户指定原 Token Plan 接口，单次补齐 61 份并保留交互首题。[复盘](../docs/reports/research_agent_retrospective.md)与[匿名评阅网页](../docs/workorders/evidence/return18/qwen31.html)。证据根 return18。delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、任务 §8，entry 054 及 tp20ledger。run.py 保存实际退出和完整日志并调用 delivery_summary.py --log。tbase 在首个请求发出后、源码修改前建立，tpdiff、tpfinal、tpverify 绑定工作树。实验只涉及合成材料，套餐有封禁风险，未安排重跑。未部署或作里程碑验收。

2026-12-19 22:26，R18 已撤下逐题确认。见[复盘](../docs/reports/research_agent_retrospective.md)。return18/qledger 记录 delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、本任务 §8，entry 054 见 qa.entry。qabaseline、qadiff、qafinal、qaverify 绑定工作树，run.py 保存退出码并调用 delivery_summary.py 汇总 JUnit 或 --log。qlaunch 识别 61 个缺项后退出 1，普通 DASHSCOPE_API_KEY 缺失，无服务端响应。未将交互套餐用于自动化，未改变其他模型和旧 R14 对照。

2026-12-19 22:18，交互单题与每日补测。见[复盘](../docs/reports/research_agent_retrospective.md)。证据 return18。delivery_context.py read 项目状态 §2、设计索引 §1、交付工具 §5、任务 §8，entry 054，daily-ledger。run.py 保存原始退出并调用 delivery_summary.py 对 JUnit 或 --log 汇总。dailybase、dailydiff、dailyfinal、dailyverify 绑定工作树。用户确认的 Qwen LANTERN 1 自由档见 qwen1、q1-scores.json、qpage，后续自动尝试 qauto 在首个缺项发送前退出 1。Gemini 仅用固定合成题，status 尚缺 59 份，schedule 验证本机每日 16:15 已启用，尚未到首次调度。独立复核后补午夜检查、停止标记。首次 dailypages 脚本生成失败为空，不采信，改用 check_daily_pages.py 实跑见 dailypages2。未作整组验收。

2026-12-19，按用户授权恢复 R18 作答、总结实验及补测。[复盘](../docs/reports/research_agent_retrospective.md) · [逐题网页](../docs/workorders/evidence/return18/index.html)。证据根 docs/workorders/evidence/return18。delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5、本任务 §8，entry 054/071，恢复后 ledgerB 留存上述读取，首次 ledger 在收集审查证据时被覆盖。run.py 调用 delivery_summary.py 处理 JUnit 或 --log 并传实际退出码，db.py 分别汇总两者。base、delta、final、verifyfinal 绑定工作树。S3 独立核对归档，补强成员 B 与严格修订断言。S6 未见阻断，审查读取见 review-ledger、review-ledger6。references 复查链接、版本、发布差异和测试结果。独立评阅见 blind、lantern-scores.json、render。限额记录 quota，试跑 gem、low 未完成，low 确认日上限后主动终止（-15）。保留失败样本，不替换模型。

2026-12-19，用户授权两轮设计实现实验。见[报告](../docs/workorders/evidence/last27/REPORT.md)。证据根 last27，delivery_context.py read 项目状态 §2、设计索引 §1、交付工具 §5、本任务 §8，entry 054，ledger last27。base、final、verifyfinal 快照。run.py 逐项存真实日志及退出码并执行 delivery_summary.py --log。gpu、host、r26run、eval26、r27run、blind1–3、verify、totals、browser 核对模型、输入、统计、展示。独立 S3 发现算式边界和同文编号风险，S4 补齐 test2，S5 共用冻结材料和请求逻辑，S6 复审见 /private/tmp/verifylast27/s6final.sum。评分来自 /private/tmp/study27first 和 /private/tmp/study27last。公式误提示留在实答，guard 为独立回放。未部署。

2026-12-19，授权在原 R24 六份回答上测试正确性与覆盖能否双提升。见[对照报告](../docs/workorders/evidence/audit25/REPORT.md)。主证据 audit25，delivery_context.py read 状态 §2、设计索引 §1、工具 §5、054 §8 与 entry 054 见 ledger audit25、entry。base、final、verify 为快照。run.py 存各步骤完整日志、退出码和 delivery_summary.py --log 摘要。gpu、host、freeze、live、freezeD、liveD、validate、mix、render、web 对应本机预检、冻结、实测、用量、混排及网页。独立 S3 发现空替换和重复目标，已修复并加 tests2，S6 核对 /private/tmp/review25/s6.sum、extra.sum。独立评分 /private/tmp/r25score 与 scores.json。B 与 C 完全相同，展示合并，未改变正式路径。

2026-12-18 22:48，按用户授权先完成 [R24 设计](../docs/workorders/evidence/light24/DESIGN.md)，再实施 Linux Qwen 成员 B 轻量作答并同题复测。证据根 docs/workorders/evidence/light24，主代理 delivery_context.py read 状态 §2、设计索引 §1、交付工具 §5 与 deliver，entry 054、071，见 ledger light24 与两个 entry。快照 base、delta、final、verifyfinal。run.py 记录各步骤完整日志、退出码，实际执行 delivery_summary.py 对 JUnit 或普通日志 --log 摘要。S3 独立回归 110 项，S4 补成员入口、空证据及截断。S5 复用既有顾问式 writer、引用与发布校验，未重写审稿协议。S6 独立回归 112 项，核对 311 文件，见 /private/tmp/r24review/s6*。工程验证通过，科研质量退步。

2026-12-18 R23，用户授权优化 Token 计数及修订、审核保真，优先科学正确、其次完整、最后速度。部署范围仅 Task071 既有 Linux 隔离实例，使用原 V2 项目和本机 Qwen。两轮新会话各三题，复用同日同口径 R22 两轮归档，外部模型和正式环境不变。

[R23 实验报告](../docs/workorders/evidence/q23/REPORT.md)记录了 R23-P、R23-C 的实测范围。计数耗时降 95.7%，但同有回答的四对中错误或无据断言增多，第三题两轮均未交付，科研验收未通过。无推广决定。

2026-12-17 R22，用户授权优化回答速度、信息覆盖和科学表达，要求考虑模型可能忽略上下文。按此前不补测真实模型的范围完成本地改动、回归与独立复核，见[诊断说明和证据](../docs/workorders/evidence/agent17/REPORT.md)。真实提速、科研质量与注意力归因沿 §4 的 R22-Q 待验证。Linux 仍为 Task071 前次候选，科研签收待办。

2026-12-16 R21 S7 本地工程收口。用户要求查漏并补齐首版研究模块。依据 [Task071 条件 2–4](071-mac-lan-first-release.md#4-四项发布条件) 和 FR-028，处理追问、逐轮依据与成员 Worker。范围、运行步骤及待验目标见[首版核对](../docs/reports/research_v1_readiness.md)。未部署或变更正式策略，不触发外部模型，真实科研签收未完成。

2026-12-15 R20 S6。用户要求问号内更直观的模型对照与成品预览。[交互预览](../docs/workorders/evidence/dr-guide15/preview.html)复用应用的 AgentConstraint 和样式。[设计 §1](../docs/design/06-04_research_routing.md)限定为显示层优化，使用既有统计，未连接真实模型、未部署，里程碑待人工验收。

2026-12-15 R19 S6。用户要求移除中间约束档，本机 Qwen 推荐严格。新问题仅自由与严格，默认自由。按 [06-04 §1–2](../docs/design/06-04_research_routing.md) 与 [API](../docs/design/04-01_p0_operation_contracts.md) 保护旧命令、历史与既有任务。未改部署或模型，未重跑付费评测，里程碑未验收。

2026-12-15 R18 S6。用户授权 4 模型、每档 31 道固定合成题，三档真实生成并按充分、语义或科学错误、引用错误、时间、令牌与公开费率估价汇总。Qwen 本机无计费，外部沿用两家指定供应商与服务端限额。[报告](../docs/workorders/evidence/dr-level15/report.md)、[实答](../docs/workorders/evidence/dr-level15/levels.html)、[汇总表](../docs/workorders/evidence/dr-level15/levels.csv)。不涉及业务实现、正式部署或里程碑验收。

2026-12-15 R17 S6 已复核。用户明确要求直接接入研究问答，三档自由（默认）、约束、严格对应快速、定向、深入，问号解释含既有模型对照及 deepseek-flash-1214 展示名。范围为 [06-04 §1–2](../docs/design/06-04_research_routing.md) 和 [API 契约](../docs/design/04-01_p0_operation_contracts.md)，不改正式配置、不重测真模型，自动路径与里程碑验收另待决定。

2026-12-15 R16 S6。用户要求完整汇总测试并设计按模型选择 Agent 路径。新增[报告](../docs/reports/research_agent_evaluation.md)、[逐题网页](../docs/workorders/evidence/dr-route15/report.html)与[设计提案](../docs/design/06-04_research_routing.md)。本轮仅复用归档，无真实调用、业务实现、策略更改或部署。路径试点与里程碑尚未验收。

2026-12-15 R15 S6。用户授权在项目测试配置保存两家 API 凭据，使用服务端限额跑三个指定模型的 31 道合成题。已完成配对实测与独立科学评阅。保留原工作区及正式策略，未提交凭据，未进行生产或里程碑验收。

2026-12-15 R14 S6 实施与对照测量完成，质量结论有保留。用户批准优先交付、可追溯引用、独立审核建议与同题直接对照。[设计](../docs/design/06-03_research_delivery.md)先行，dr-value15/ledger context value15，entry、base、design、freeze、red、red2、unit3、mock1 保存现状。仅本机无计费隔离合成测试，保留既有任务和策略，里程碑待人工验收。原直接组有输出截断，观察后增设短答对照，不替换预先固定的主比较。

2026-12-15 R13 S6 实施及分组验证结束，真实质量未达标。主测交付 18/35，最后一次定向复测交付 4/8。详见 §5。用户批准先设计再实施协作式审核。[设计](../docs/design/06-02_research_peer_review.md) 先于源码，保留本机无计费合成评测边界。dr-peer14 使用 delivery_context.py read 状态 §2、索引 §1、entry Task054、read 实施 §2、工具 §5、Agent §5/6、generate，ledger/context peer14。base 保留混合工作区，run.py 执行 delivery_summary.py --log 或 JUnit。里程碑待人工接受。

2026-12-14 R12 S6 三轮盲测及同题复测均未达到全交付或充分性要求。按用户要求增加双向争议核验和局部限答，保持原调用、计费、引用、权限及知识版约束。全新同主题合成论文，三名独立盲出题者，预先冻结九题、参考要点、三轮计划。使用 dr-dialog14 的 ledger/context dialog14，delivery_context.py read 状态 §2、设计索引 §1、entry Task054、read 工具 §5、实施入口 §2，base 快照。run.py、browser.py 留存退出码并执行 delivery_summary.py --log 或 JUnit。red 先复现缺少交互协议。

2026-12-14 R11 S6 端到端尚未全通过（流程 v1.11）。用户要求测试中增加中间输出，据失败归因改进 Agent 并覆盖多场景。dr-diagnostics14/base 快照含未提交文件。delivery_context.py read 状态 §2、索引 §1、entry 本任务、read 工具 §5 与实施入口 §2，ledger diag14。恢复后使用 recovery-ledger 和新上下文 diag14b，重新 read 状态 §2、设计索引 §1、entry 本任务、read 工具 §5 和任务 §8。仅授权本机免费合成项目，未改正式部署。run.py 与 browser.py 记录日志和真实退出码，执行 delivery_summary.py --log 或 JUnit。

2026-12-14 R10 S7 评测与网页完成，受测系统两轮均未通过全交付。S6 独立审查未发现报告阻断项，见 dr-transfer14/review/check6.log。docsfinal、whitespace、deltafinal 记录文档与最终变更范围。用户授权全新同主题材料、读者盲出题、端到端泛化与科学推理测评和网页。仅按原许可在 Mac 隔离库调用本机无计费 Qwen 27B，合成短文，独立两项目串行，主轮先于复测，不取两者最优。按新题实测，不调整系统及判据。工程交付范围是评测及报告，受测系统是否达标按实测单列，人工验收待提交。执行 delivery_context.py read 状态 §2、设计索引 §1、entry 本任务、read 工具 §5 和 test_blind_readers；dr-transfer14 的 ledger 使用 trans14。base 为改动前快照。run.py 与 browser.py 对实际退出码执行 delivery_summary.py，普通日志带 --log，测试用 JUnit。三位独立出题者仅阅读论文和角色要求，初题碰撞后独立换题，freeze 在测试前固定论文、题面、参考答案、判据、运行器、主要业务实现。S3 独立复核判据与隔离，恢复后使用 recovery-ledger 的 trans14b 重读状态 §2、设计索引 §1、entry 本任务和工具 §5。

2026-12-14 R9 S7 本轮工程收口，实施入口流程 v1.11。S3 独立审查发现增加一条新主张能让被否决的旧主张重新发布。S4 两种修订路径共同检查同一主张与引文，补缺出处、JSON 协议、预算、句柄、计算区间与假设隔离，S5 复用 produce，保留全文审读及严格定位。S6 代码独立复审通过。[两次同配置浏览器记录](../docs/workorders/evidence/dr-opt14/results.html)各 9/9 交付，40 和 35 处定位通过。跨版四轮及隔离回归通过。独立复核见 review/end.log。无新增业务待决项，里程碑待人工接受。

2026-12-14 R9 S1–S2。用户授权按 R8 固定题优化端到端可用性，尽量减少拒答。保留引文真实性、同版、审读、失败不发布和调用上限，不扩展生产或收费服务。仅授权本机免费 Qwen 27B 合成材料，隔离库串行。里程碑为固定九题、跨版四轮及相关回归，待人工确认。证据在 dr-opt14，delivery_context.py read 状态 §2、索引 §1、entry 本任务、read 工具 §5、Agent.generate 与 06-01 §5–6，ledger context opt14。base 为变更前快照。run.py 和 browser.py 调用 delivery_summary.py 处理 JUnit 或 --log，传实际 --exit-code。red 两项先失败，unit2 发现受保护列表原地追加，修正后复验。首轮探索运行 blind1 以其中保留的 agent.txt 和 prompts.txt 为准。

2026-12-13 R8 新增 [九道读者盲题及两轮实答](../docs/workorders/evidence/dr-blind-1213/blind.html)，保留 R7 原四轮。首跑 1024 上限，1、7、8、9 未交付，5 份实答中 4 份部分覆盖，1 份解释依据不足。对照 4096 上限，3、7、9 未交付，6 份实答。两个独立项目各跑一次，均因未交付而退出 1（PROVIDER_FAILED），不能据此归因或验收。首跑未记停止原因，对照轮无 length 停止。11 + 15 处引用可回查，不能据此认定答对。两次隔离库均已清理。未修改业务实现、生产配置或正式评测集。

执行记录在 dr-blind-1213。delivery_context.py 的 read、entry 见 root.json（drblind13）及恢复后 recover.json（drblind13b，entry 独立运行）。初始快照 base 在首版测试写入后创建，逐轮以 baseline.json、after.json 和 freeze 哈希为准。browser.py 对 first、comparison 调用 delivery_summary.py 读取 tests.xml，普通日志经 run.py 调用 --log，均带 --exit-code，保留原始日志。reviewlint、integrity2、webtest 分别检查测试代码、归档和 Chromium 网页。integrity2 更正了首次归档脚本对未记录停止原因的缺省显示。S3、S6 独立审查见 review/check.log 及 review/s6.log，核对两轮记录、26 处引用、评分及测试脚本差异，未发现报告阻断项。两轮未交付仍是开放问题，R8 不作工程通过或人工验收声明。

2026-12-13 R7 工程收口。用户授权范围、验收矩阵及失败留存见下。最终浏览器 [四轮回答及原版引用](../docs/workorders/evidence/dr-module1212/live9/live/observations.json)、[逐轮调用](../docs/workorders/evidence/dr-module1212/live9/live/turns.jsonl)、[独立复审](../docs/workorders/evidence/dr-module1212/review/summary9.json)。本机 E 隔离演示已启动并回读当前构建，独立空库，最长 30 分钟。Linux 未部署。无新增业务决策，R7 待人工里程碑接受，未提交。

2026-12-12 R7，用户授权完成深研模块接入，限定 Mac 隔离项目、合成资料、本机回环 18000 的免费 Qwen 27B，四类费用与总额为零。测试不设总时限，最大并发五，隔离库串行，九题与浏览器测试各单路，合计最多两路。不改 Linux、真实项目或扩展阅读范围。S1–S7 在原工作树上接通阶段状态、采纳摘要、演示进程和精确计数。里程碑以比较、缺口、历史追问及旧版定位为一组，待人验。

2026-12-12 Git 交接。Task054 R5–R6 人工验收已提交至本地 codex 分支 `69fd709982eac1c88b8f1897fe9dcfca8b0bc2b0`，父提交 `32e3d1cc`。提交后按候选树核对 144 个路径和 12 个验收指纹，暂存区为空。未推送。未提交的综述、部署、维护及历史文档等既有改动继续保留。本条按实施入口留作后续检查点，不改写已验收提交。

2026-12-12，Task054 R5–R6 深度研究 Agent 主体架构人工验收通过。用户在本会话明确表示“ok，人工验收通过，同步项目进度，并进行git提交”。验收包含同版补查、B+ 数值推导、E 决策与证据记忆、预算和派发保护、回答审读与引用。部署仍默认 B，未启用付费策略，未授权推送。真实项目全量质量评估及扩展阅读不在本次验收范围。

验收快照为 [final.sha256](../docs/workorders/evidence/agent-core-1212/final.sha256)，[验证报告](../docs/workorders/evidence/agent-core-1212/REPORT.md)及独立复核记录保持原样。提交前 HEAD 为 `32e3d1cc`，原暂存区为空，工作区含其他未提交任务。定向执行 delivery_context.py read 状态 §2、设计索引 §1、工具 §5、实施入口“人工接受后的Git提交”、报告测试层次与结果及 entry 本任务。12 项验收指纹及集成 32 项文件核对一致；混合文档只取研究相关段落。为排除对未提交综述改动的依赖，在 HEAD 加本次候选源码的独立目录执行 408 项测试，通过且无跳过。完整隔离数据库、浏览器与模型沿用验收结果，不重复调用。核验使用 delivery_summary.py（JUnit 或 --log，传入实际退出码），见[提交核验](../docs/workorders/evidence/agent-core-1212/acceptance/unit/summary.json)。提交范围仅包含上述交付、对应检索与审读依赖、测试和记录。

2026-12-12 用户批准覆盖旧设计并完成主体架构。正式依据为 [06-01](../docs/design/06-01_research_agent.md)，旧稿存档。S1–S7 主体实现与独立复核见 R6；交付时未启用业务配置，人工验收见上方记录。后续扩展不在本轮。运行 delivery_context.py read 状态 §2（6000 不足后 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline v1.3、read 工具 §5、决策 §3、worker/turns 原文。证据 agent-core-1212/root.json，context agentcore1212。run.py 保存实际命令、退出码和完整日志，执行 delivery_summary.py tests.xml --exit-code 0 或 run.log --log --exit-code 实际值；集成使用 agent-core-integration/browser.py final2，JUnit 与日志摘要均保留。复测前失败及修补见第 5 节。

2026-12-12 设计专项。用户授权形成完整方案并做三轮独立审计与修订。[候选设计](../docs/proposals/research_agent_design_2026-12-12.md)与[三轮意见和处置](../docs/workorders/evidence/agent-design-1212/audit.md)仅覆盖设计，未改生产代码、现行 FR 或权限，扩展决策与里程碑待定。已执行 delivery_context.py read 状态 §2（6000 不足改 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline 06、read 工具 §5 与 FR-028、06 §3.5/5、04-01 §6、02-04 §5，context agentdesign1212，原文指纹见证据目录 root.json。各版 check0–check3 使用 run.py 调 check.py，实际命令与退出码在 run.json，delivery_summary.py run.log --log --exit-code 0 摘要见各 summary.json。核对版本、链接、快照与审计增量；文档任务未运行应用或模型测试。

2026-12-12 扩样。按用户要求增加六个合成样本，实际调用 Qwen 27B，未改业务代码。5 例发布，1 例比较题未交付。独立复核确认。见第 5 节，真实项目全链路及里程碑仍待验收。

2026-12-12 恢复。用户授权开始实现并确认 FR-028 项目内只读补查边界。原问答已交付部分作为基线，本轮按 S1–S7 单独跟踪 R5。ResearchWorker 复用首检和权限检查，ResearchProvider 添加一次性决策，审读区分摘录缺口与全项目否定。未改综述、前端或存储结构。真实 Qwen 问答质量及深研里程碑未验收。

2026-12-12 早先交接（已由上项更新）。下次恢复深研时，先读[研究 Agent 框架临时讨论稿](../docs/proposals/research_agent_discussion_2026-12-12.md)，与用户讨论模型在证据不足时的自主检索与停止边界。该提案待议，本轮只收口综述。

2026-11-27 用户阶段性通过原三篇论文联合版上的 27B 同版三轮问答、关页恢复续问及四条侧栏原文核对。研究切片随 `1374611c` 提交并有当日远端回执。历史模型消息按 0、2、4 条逐次回读。受控跨版本用例沿用原证据；自然发布新版后的真实切换、原版引用与整体研究验收仍开放。真实质量与发布证据由 [task056](056-research-real-evaluation.md) 维护。[真实浏览器接受范围](../docs/workorders/evidence/task056_real_eval/browser-session-20261127/report.md)。

以下为 2026-11-06 计数与受控切片收口记录。

- 2026-11-06用户确认D-RG-01：允许官方计数、经过验证的tokenizer、官方估计加保守余量，保持B不静默截断历史；继续实现到新设计问题或研究里程碑。随后明确“先整理评测方案和候选论文，暂不调用真实模型”。
- 本轮计数适配/边界修复工程切片已完成S2–S7；独立审查发现最终摘要与准备失败摘要缺口均已修复并复审闭合。06 A09.5已更新，默认ResearchProvider已接官方原端点resolver；本地tokenizer仅保留可信部署注入契约，未宣称已验证具体本地模型。未知能力或兼容网关仍拒绝。
- context `capacity-1106`；实际bootstrap、entry、outline/read、工具§5、测试完整log/exit/summary见`docs/workorders/evidence/task054_research_turns/capacity/`，root-ledger及run_check.py可恢复。初批pytest误用普通log摘要，后续改JUnit并重验；越界行范围均失败后纠正，启动Git状态输出过大后改限定路径；无倒填通过。存储外层log与内部JUnit均实际调用summary。
- 最终82单元、16前端、build、专项lint通过；`remaining-pg`26及`lost-pg`2通过（合计28受影响集成，其中6浏览器；无skip，隔离PG均清理）。不把初批44或旧153与后续批次简单相加。旧轮次受理/治理未改，初批44中相关用例及旧受影响回归依据实际文件未变复用；Worker/导航/浏览器使用本轮最终证据。
- 补齐旧覆盖清单：账号禁用/删除后旧下载URL拒绝、归档仍可读；Agent私人拒绝下人工原版图/支持读取；引用缺失保留、真正撤权清理与父子迟到响应；浏览器图节点/支持点击和真实PDF下载；取消/empty已提交丢响应恢复；合法签名过期预览拒绝；计数变化/边界及准备、打包、最终摘要。图分页用真实API与组件分页分别验证，不称专门浏览器多页大图实测。
- 最终源快照`capacity/final-source`含当时573文件，之后仅事实记录/审查产物及navigation测试内同一import的名称排序变化（load,save,policy_view→load,policy_view,save，无行为变化）；以snapshot diff核对。当前无提交/push，混合树保留。S5复核将容量摘要持久化合并为Worker helper，其余不做附带重构。
- 本地工程切片已收口；整体R1–R4研究里程碑未验收。真实模型兼容性与质量未实测，按用户决定不调用；[评测方案与候选论文](../docs/workorders/research_quality_plan_2026-11-06.md)已整理，含4篇候选、12类题目、三通道比较、标注/盲审和成本记录。真实目标、资料许可/标注与预算未确认前不进入外部评测；不把此暂停解释为批准缩小研究里程碑。

## 1. 目标与授权

同一Session逐轮受理最新版，历史保持各自原版；按B携带所有已受理用户消息与成功回复，失败片段仅诊断展示。授权范围为研究R1–R4及其必要依赖，参见[任务体系](../docs/workorders/remaining_work_hierarchy_2026-11-05.md#41-研究首个里程碑r1r4)。真实模型质量另列，不自动调用外部模型。

## 2. 当前依据与基线

FR-018/028、02 §7、02-02 §2.4/2.5、04-01 §6、04-02 §2/3、05/05-01受理与派发协议、06 A06/A09、08-01当前资料政策、09验收规格。会话基础在task051；历史决定在[task053](053-research-history-boundary.md)。

## 3. 修改落点

Research应用/领域、存储及迁移、API及Task适配、工作台、相应隔离数据库/单元/浏览器测试；按最小行为切片逐步落实。

## 4. 验收规格

R18 恢复要求。自由、严格、成员有证据的轻量回答均撤下额外词面提示，保留引用校验与安全回退。旧轮次及权限版本不变。使用相同原题，两档完整之前单列样本，禁用跨版本代测。

| 编号 | 需求及预期 | 证据状态 |
| --- | --- | --- |
| R1 | 轮次/任务/版本依赖原子登记；重放同一对象，异参冲突，发布确定交错，拒绝/回滚无残留 | 受理/治理复审及114既有受影响回归通过；注册历史来源后24通过，最终153项扩大回归通过 |
| RH-01 | 按B逐轮交错全部已受理输入和成功采纳回复；失败/取消输入保留，片段/诊断不入模型；当前输入一次 | 历史选择、先政策再正文及数据库用例通过；本地HTTP实际字节探针通过 |
| R2 | 固定版真实向量/词法/图检索、完整token预算、来源政策，空证据显式继续 | 真实PG/图与关闭图对照7通过；两阶段预算原反例复审8通过；受控生成已接入，D-RG-01已决定，正式计数适配及最终追溯验证见顶部检查点 |
| R3 | 流式状态、失败片段、取消及迟到提交保护，断线恢复只恢复显示 | Worker8通过；独立中断/政策收紧保留片段且不采纳通过；前端代次缺陷已修；最终浏览器未知发送后刷新同键重放、取消及empty显式确认通过 |
| R4 | 引用原版授权读取及跳转，浏览器V1在途→发布V2→同Session下轮V2 | browser-version 1/1及知识导航/引用3/3；独立篡改/丢文件/跨Project/账号/迁移/独立下载鉴权通过 |
| R5 | 在途发布不换版，最多两轮，重复或充分即停，保留依赖，非法决策、权限变更、取消不重放，未解问题明确范围 | 见第 5 节补查验证 |
| R6 | B+ 与 E 受理冻结、受控计算、子问题与约束证据、拒绝路径、派发预算、版本恢复 | 见 §5 的 T1–T8 证据；分页和真实项目质量不计入通过 |
| R7 | FR-028 同版补查阶段、已采纳安全摘要、本机 E 与只读引用 | test_research_local、researchStream、test_browser_research_agent、test_research_agent_core、test_live_research_cross_version |
| R8 | 三种读者各三题，逐题独立会话、已采纳回答及同版引用可回查，失败保留，按盲题要点评阅 | 见 §5，两轮均有未交付，开放诊断 R8-D 与质量复核 R8-Q |
| R8-D | FR-028 失败诊断及无半成品写入。T-R2.4 在隔离项目内沿受理版核对各阶段调用、终止与失败；T-R3.1 消费失败终态，刷新后可读回原提问、失败状态和允许展示的诊断，未采纳片段不得成为成功回复；成功对照回读已采纳回答 | 固定九题和材料，逐题关联尝试及阶段，保存失败与成功对照。第 7、9 题两轮均失败。首跑缺逐调用停止原因，对照日志记录无 length 停止；当前公开错误码不足以定位各题具体失败。待补定位证据，保留原始失败 |
| R8-Q | FR-028 答复与原文范围。T-R2.6 按冻结要点核对实答、来源、解释和限定，T-R2.5 负责解释及审读差异，T-R4 负责同版定位读回 | 将交付、定位与语义评分逐题对齐；保留未交付、部分覆盖、依据不足的不同结果，检查跨材料证据和结论范围。已有首跑逐题评阅、两轮共 26 处定位，缺对照轮同口径逐题评分。这里记录受控样本的待补证据；正式 task056 和 R071-3 按原条件验收 |
| R9 | FR-028 原句选择、分离引文、拒绝无效编号及无变化修订、保留已核验主张，逐题检查实答和引用 | test_research_agent、test_blind_readers、test_live_research_cross_version，交付与定位通过，语义限制见 §5 |
| R11 | 合成测试可观察模型输出、计算、审核与修订，去除重复普通引用，拒绝伪操作数和重标，按权重验证漏检率，动态提示保留 JSON 协议 | test_blind_readers、test_transfer_readers、test_research_agent、test_research_provider 与 dr-diagnostics14，见 §5 |
| R12 | 逐项双向复核、有限反驳、争议推论隔离后复审，三轮新盲题同版本真实评测与网页 | test_revision_reply、test_defend_verified_fact、test_no_narrowing、test_unscoped_disputes、test_final_review、test_bad_reply、test_dialog_readers，见 §5 |
| R10 | 新材料和独立题面，隔离运行、逐题证据同版定位、失败留档、按冻结判据评阅与网页核对 | test_transfer_readers 两次未通过全交付，bothcheck 通过，见 §5 |
| R13 | L0 完整性终止、L1 实质异议、L2 条件推论和 L3 编辑意见分级，重审保留原文与分项交付。限制模型输入计算，双轮盲测和独立审核 | test_research_peer、test_research_agent、test_peer_readers、test_peer_operator_regression，实测未达到全题正确有据，见 §5 |
| R13-C | FR-028 T-R2.5，综合器与评议控制器由受理版证据和候选生成分项结果或失败。测试混合等级、错误反驳、完整数字与单位、局部保留和全局异议。T-R4 回读最终实际使用的引文及原件 | 约束覆盖见 §5。主测仍有 2 份核心错误及 4 处引文支持不足，最终八题复测仍有 1 份核心错误。待用固定反例验证无程序证明的计算和部分采纳的末审，逐项核对被剔除结论无引文、错版或撤权无回退 |
| R13-S | FR-028 T-R2.4，核对冻结策略、受理版、项目权限、取消及最多 22 次生成。T-R3.1/T-R3.4 验证同一尝试的终态、断线回读和可见摘要 | 补显式并发屏障。并发发布新版时，在途仍绑定受理版并可按原规则完成。撤权或取消后不得迟到采纳，也不得换版补证。整体失败可回读输入和失败状态，部分采纳仅保存一次且摘要只含已采纳内容。现有分组回归及调用记录尚未证明这些交错已在协作路径逐项通过 |
| R13-Q | FR-028 T-R2.6，评测方先冻结源码、材料、盲题、判据、参数，隔离独立审读、旧题回归和新题多轮。逐题核交付、正确性、语义支持、子问覆盖、误拒漏检、稳定性与调用量。T-R2.5 接收反例 | MIRREN 两轮各 1/4 且仅部分正确。最后 4/8 属澄清后的已见题。待用同一最终基线对独立新题重复，保留原分母、失败、修订前后差异及不确定项。正式 task056/A09.3 和 R071-3 的真实课题证据分别开放 |

| R14 | 交付优先，原文定位、自由文本、修订保护、异常与截断、隔离和计费，固定同题对照 | test_research_delivery、test_advisory_frozen_delivery、test_research_agent_core 及四组 test_*_readers，逐题证据见 §5 |
| R15 | 本机私有凭据、官方端点匹配与隔离、固定论文、结果完整性、匿名评分、逐题引用及配对比较 | [测试入口](../evaluations/research_models/compare.py)、test_compare、report、web、check，见 §5 |
| R16 | 279 份盲评解码、配对与分组统计、原答入口、模型与题型路径、手选及预算边界 | stats、build2、review、web1、final，见 §5。未来功能验收见 06-04 §6 |
| R17 | 选档及冻结、重放、旧任务、未启用拒绝、真实调用顺序、风险范围与引用、帮助和历史 | test_research_delivery、test_research_agent_core、test_browser_research_agent、ResearchConversation.test、check_api_contracts，见 §5 |
| R18 | 固定输入、四款三档、逐题独立匿名评阅、耗时与回执计费、引用回读、报告交互 | dr-level15 的 plan、live、blind、score、test、report、web，核验见 §5 |
| R19 | 两档选择与帮助数据、自由默认、旧档只读与重放、未受理拒绝、既有任务保持执行 | ResearchConversation.test、test_browser_research_agent、test_research_agent_core 和 dr-two15/final，见 §5 |
| R20 | 四指标同尺度、方向与差值、完整题数、推荐、窄屏、无选档副作用、问答集成 | AgentConstraint.test、test_browser_research_agent、dr-guide15/web.py 及 §5 证据 |
| R21-H | FR-028 T-R2.2 主责。历史输入与现行资料政策 → 完整获权历史或可诊断拒绝。T-R1.2 持有同指纹回执，T-R3.4 持有确认提示、失败重读和草稿 | 验分类延迟不误发、可定位未确认问题、受限历史零派发、重放不新增轮次。受控证据见 §5 的 ResearchConversation.test、test_browser_research_turns、test_research_worker。固定 Linux 课题的同会话跨版由 T-R3.3 交 R071-3 |
| R21-E | FR-028 T-R4.3 主责。成功采纳且实际入选的上下文 → 本轮来源投影及历史选择。T-R3.1 持有成功/失败终态，T-R4.1/.2 负责授权原版文段、图谱和文件 | 验空证据或失败不生成成功摘要、旧版引用错版或撤权时拒绝、返回保留历史轮次，图路径只随受支持的原文显示。受控证据见 §5 的 test_research_local、test_research_worker、test_browser_research_turns、test_published_project_isolation。真实科学支持沿 R071-3 逐题核对 |
| R21-W | O1/O3 主责成员研究进程安装及核对，T-R3.1/T-R3.2 持有领取、终态及停止边界。成员库、独立密钥和 E5 指纹 → 检查回执或研究队列处理结果 | 检查模式不领取，错库、路径权限和运行时无效时拒绝；进程只处理研究队列，停止不重发。受控证据见 §5 的 test_research_member_worker_queue、test_research_local 和离线 E5。构建、综述及备份不由研究进程执行，成员环境联验交 R071-1/2 |
| R14-C | FR-028 T-R2.5 写最终顾问正文和引用，输入为本轮受理版、策略及获准证据。T-R3.1 只提交同次已完成结果，T-R4 回读最终引文；普通 B/B+、非顾问 E 与全文直答对照沿各自规则 | 从 §5 复用错误句柄、复算、无效修补和异常回退案例。对当前两档补齐逐项追踪：带不完整提示的可用终稿、无正文或传输中断、取消/撤权先于发布、无效补丁保留合法原句；正文、事件、历史、侧栏与原件同版一致，不能把失败草稿保存为成功或产出越权引用 |
| R18-Q | FR-028 T-R2.6 负责两档受控质量比较，依赖可冻结的 E 顾问执行、合法发布版本及独立新题。T-R2.5 消费科学错误与支持不足，T-R4 核对可定位引用；账单、路由试点、A09.3 与 R071-3 分别归原入口 | 复用 31 道旧合成题的 372 份档案作为回归。另用同一候选、真实同版检索、冻结新语料与新题多轮配对，逐题保存交付、充分、科学错误、定位与语义支持、截断、P50/P95 和可核对回执；记录失败和两档取舍，保留旧档统计。待独立新样本，现行单次全文结果仅用于帮助 |
| R19-A | FR-028 T-R1.1 写送题受理、幂等收据与档位快照，T-R2.4 消费受理版和冻结档位、权限与原预算。仅接 E 顾问的新自由或严格请求；档位不可用时显式请求拒绝，自动路由不在范围 | 先复用 §5 的 R19 107 例。按最终候选绑定未指定默认、显式严格、旧 guided 同键同指纹原样重放、改指纹冲突、无有效收据的 guided 拒绝及不可用拒绝。补重复请求与配置/知识版更新交错的同次可观测证据；旧任务继续原档，新任务按新受理版，无重复任务、变档或重复结算 |
| R20-U | FR-028 T-R3.4 持有能力标志的界面投影、帮助和历史读回，消费 T-R1.1 的受理结果及 R18 固定数据。帮助图表只读；无证据确认、非顾问模式与旧档历史仍走原入口 | 复用 §5 的 R20 最终 96 项 UI、交互预览和两项隔离浏览器证据。按当前候选逐项核四指标、四模型、同尺度、方向与窄屏标签；开关帮助和切指标不送题也不改变选档。重开会话显示历史档位，界面按原请求重试并交 R19-A 校验收据，发新题只呈现自由/严格。固定候选联验及人工接受仍开放 |
| R25 | FR-028 T-R2.6 持有固定 R24 六份初稿、原题及原引文的局部核查盲评。向 T-R2.5 交单位、适用对象、实测与推测的反例。仅修改实验副本，新增检索及正式写入沿原任务。 | 验每项修复、新引入错误、原可靠点、覆盖与调用量，拒绝越界引用和重复目标；原文不足单列。B/C 的可靠要点 23→25，累计错误标签仍为 22，覆盖 34/36。D 为探索组，丢失 3 个原可靠点。新题净纠错及端到端结果仍开放。 |
| R26/27 | 原实验入口保留。R26、R27 由下列子场景分记冻结输入、工具边界与质量。 | 两轮均仅为离线合成评测，见 §5。 |
| R26 | FR-028 T-R2.6 持有冻结的 31 份自由档旧答与原文，T-R2.5 接收有据、可定位的冲突提示及漏提示。实验只追加提示结果，旧答只读。 | 核原答一致、定位与语义支持、空提示、截断和漏检彼此可区分。31 次中 30 空、1 截断，有效提示为 0。后续如获授权，冻结独立新题并逐题核支持与遗漏。 |
| R27 | FR-028 T-R2.6 持有同题全文、重新配对盲评和错引、缺引分母，向 T-R2.5 交算式与语义反例。受限表达式及引用编号仅限实验，T-R4 的业务原版授权回读独立。 | 核算式边界、普通公式和计算标记、歧义编号、单位与前提；旧答和业务状态只读。本轮错引题 16→13，充分题 11→7，科学错误题 17→20。独立新题仍缺；生产接入须另有明确授权。 |
| R28 | FR-028 联验父项。保留 R28-P/S/Q 的输出、权限、跨版和科研证据；入口依赖仍沿原 T-R2/T-R3/T-R4。 | [R28 联验](../docs/workorders/evidence/stream28/REPORT.md)绑定 Linux 候选，覆盖成员 B；计费 E 使用隔离模拟回执。 |
| R28-P | FR-028 T-R2.5 主责正文和引文，持有 `local_stream.py` 与 `research_delivery.py` 的生成投影。T-R2.4 交冻版、获权证据、计数与预算；T-R3.1 消费闭合段。E 完成所选步骤及结算回执后才投影。 | 检查断块、推理字段、畸形流及未闭合段、正式终稿与段快照的拼接。结算失败不得形成可采纳正文；E 中断时记录已列引用与已显示段落的关系。B 实机有正文增量，E 仅受控证据。 |
| R28-S | FR-018/028 T-R3.1 主责 `research_worker.py` 的事件/正文持久化和成功采纳；T-R3.2 持有取消与权限失效，T-R3.3 持有复连和同会话下轮切版，T-R4 持有原版回读及当前鉴权。 | 检查刷新后输出不重复、撤权或取消后停止增长且不采纳，历史和在途仍绑定原版。实机跨版取消为 94 字未采纳；在途完成与下轮新版交错仅有隔离存储验证。 |
| R28-Q | FR-028 T-R2.6 主责固定候选的观测和评阅记录。T-R3.4 交实际阶段与首段时间，T-R4 交 50 条原句定位，T-R2.5 接科学反例，R071-3 持有指定课题签收。 | 保存 V1 三答、V2 两答、逐题误归因/精度与原文支持；区分首个非空轮询快照和模型首 token。独立新语料、计费 E 实机、正式 A09.3 与人工签收沿各自前置。 |
| R18-R | FR-028 T-R2.5 持有恢复后的自由作答、严格审读和至多一次修订。T-R2.4 交原受理版、获权证据与原预算，T-R3.1 写终态，T-R4 回读原版引文。成员 Qwen 的 B 有摘录时走自由作答，E 选档沿 R19-A，其他供应商普通 B 沿原入口。 | 验可用初稿保留、无效修订及无效引用拒绝、取消或撤权先于采纳、限时与受理版不漂移。原 311 文件归档、六答及 69 引文保留历史时点；同会话跨版实测已交 R28-S/Q 与 R071-2/3，科研签收开放。 |
| R18-S | FR-028 T-R2.6 持有 Gemini 4 Hydrogen 与 Qwen4-Max 的冻结合成题、档位、成功件及独立评分。T-R3.4 消费阶段与帮助投影；T-R2.5 承接脱敏审读/修订校验原因、保留可用初稿和回执。生产权限、资料和路由沿原入口。 | Gemini 首次续跑连接中断未新增，累计 3 份、余 59；保存上限和停止回执。Qwen 先前普通 API 预检失败保留，随后独立 Token Plan 批次补齐 31 题两档；严格档 12 题审读、2 题修订未通过校验，实际原因及样本外配对待核。Qwen 无后续自动运行，默认自由沿原决定。 |
| R24 | FR-028 成员 B 轻量作答实验。R24-P/C/Q 持有下列分项责任和验收规格 | 既有编号保留为实验入口，运行证据见 §5 |
| R24-P | FR-028 T-R2.4 主责成员 Qwen 默认 B 的受理版、权限与原文优先装包，沿 R22 同序精计；交 T-R2.5 完整的已选获权原文及定位目录。显式 E、其他供应商和成员实例以外入口沿各自策略 | 核对容量临界、单条超限后仍可选短路径、空证据显式继续、撤权或预算不符的发送拒绝。阶段用量包含追问、重试和截断；缺报保留未知，不能记零。T-R1.1 保持受理版，T-R3.1 消费失败和提交结果；最终固定候选联验开放 |
| R24-C | FR-028 T-R2.5 主责轻量正文、原文锚点绑定和失败提示。以 T-R2.4 本轮目录及候选片段为输入，T-R3.1 持有终态提交，T-R4 按受理版回读；仅在无可用文本或结构不可恢复时允许一次简化生成 | 验合法句柄可定位、未知或歧义编号不注册、可读缺引带提示、授权失败不重试、不可用结果不保存为成功。后续按固定初稿核对适用对象、单位、推测与实测、跨对象误引及新增错误；固定初稿的逐题净纠错及一次核查实测归 R25；跨轮及业务路径证据仍开放 |
| R24-Q | FR-028 T-R2.6 主责固定候选对照，依赖获授权的新旧候选、冻结模型/知识版/题目及可回查的实际原文。T-R2.4 交全过程请求、用量和时序，T-R2.5 消费科学错误和覆盖反例，T-R4 核对原版引用 | 同题 R22/R24 两轮已有速度、覆盖、表达和错误记录。冻结初稿的局部核查已交 R25，待独立新题与端到端复验，先核净纠错，再核覆盖、完整输入输出及失败、回退、首字和完成时延。缺报用量单列，R22 无完整账不能算节省率。A09.3 和 R071-3 仍各自取证 |
| R23-P | FR-028 T-R2.4 主责实验性本机流式 B 装包，消费获权原文和按序路径，超过 16 条可用路径时整块精计失败再拆分，单条放不下提前终止，向 T-R2.5 交原文与预算受限诊断。Linux 已回退 | 复用 §5 的全装、临界、支持缺失及异构路径反例。未来若获授权单独复用计数优化，应以固定候选对照是否遗漏后续短路径、验证支持闭包及发送前重新核权与最终精计，并量测独立计数及端到端耗时。R24 沿 R22 逐条装入 |
| R23-C | FR-028 T-R2.5 主责 R23 初稿修引、稳定行编号改写与异议复核。消费可信片段，初稿只作不可信线索。修订省略不代表删除。向 T-R3.1 交可用行或失败诊断，向 T-R4 交采纳引文。Linux 已回退 | 验错号、越界、有效兄弟行、无效结构、复核超时转逐条核查及撤权不降级。两次第三题在可用行前失败，缺原始模型输出，具体解析错误未定。后续若获授权需验证保留可独立定位的正确行、避免重复和无据增补，覆盖最终原版回读 |
| R22-P | FR-028 T-R2.4 负责本地流式 B 的一次证据准备及 Worker 耗时记录。消费受理版、获权候选和同一计数器，向 T-R2.5 交原有顺序与内容的证据包；实际发送继续重新核权、计数和校验容量 | 同序同输入与关闭复用时完整包一致，计数减少；换输入、计数器、失败或无效结果不得沿用。核对量测起点为 Worker 执行，子阶段嵌套耗时不可直接相加。历史模拟与隔离回归见 §5；排队及用户端时间由 R22-Q 另记 |
| R22-C | FR-028 T-R2.5 负责本地 B 整答审核后普通单段引用复核。至少三组且各组仅含一段摘录时合批，每批至多六组；混有多段引用时不合批，多段关系继续专门复核；采纳与终态交 T-R3.1，原版回读交 T-R4 | 按组保留科学、数量与关系规则，异议定位到组和结论。漏判、重复、错序、无效结构须走逐组核查，撤权不得降级。核对通过、回退、超时诊断和权限拒绝各自的调用、可见结果及禁止写入；合批失败可多一次调用。历史反例与重叠复查见 §5 |
| R22-F | FR-028 T-R2.5 负责问题片段提示和所经阶段诊断，消费当前问题、获权历史及摘录。完整问题与摘录照常进入原流程，当时提示不改变排序、来源校验和顾问式 E 的审核轮次；现行顾问作答已撤下提示，见 R18-R | 核对子问题与原编号、改写前后缺口、历史重复、局部字数与跨语言词面落差；记录阶段与汇总计数，不输出正文或从正文提取的原数值。词面命中、缺失仅作诊断，科学支持由原版回查。历史单元及旧答回放见 §5 |
| R22-Q | FR-028 T-R2.6 持有速度与科研质量实测证据。前置为获授权的固化新旧两个候选、同模型同档位同知识版、冻结历史与新题以及 T-R4 同版定位；T-R2.4 交阶段账，T-R2.5 消费逐题反例 | 同题以旧候选和 R22 配对，保留排队、首字、完成耗时和 P50/P95、回退与失败；以固定判据独立回查信息充分度、单位/条件、科学表达、字数和原文支持。分别记录初稿、修订、绑定与审核可见差异，观测不足时保留成因未定。A09.3 与 R071-3 分别依原前置；同题 R22 实测见 [Linux 两轮对照](../docs/workorders/evidence/qwen18/REPORT.md)，冻结新题、配对首字、失败对照及科研签收仍开放 |

## 5. 验证计划与证据

R28 [候选实测及验证矩阵](../docs/workorders/evidence/stream28/REPORT.md)。成员 B 与计费 E 分开验证，后者通过隔离模拟回执检查。

问号解释对应 AgentConstraint.test.tsx 展开推荐依据与两档题数，readyui 97 项、readybuild、readyguide、readypages 双宽度及 readycheck 指标与文档链接核对。

Qwen4-Max 两档。tp20 核对 131 次新增 HTTP 200，tpblind 四组、tp-*-scores、tprender 核对匿名评阅、逐题两档和全阶段用量。tpui（97）、tpbuild、tpguide、tppages 检查问号与两种宽度的 31 题网页。

R18 Qwen 免逐题确认的 62 项队列、跳过已有项、损坏记录、禁止交互凭据回退和模拟 HTTP 拒绝见 return18/test_qwen_auto.py、qatest2（含独立审查后增加的单题与批测互斥、非法档位拒绝，以及每日任务和客户端回归共 41 项）和 qalint。

每日续跑的跳过已完成项、全齐不调用、429 与失败停止、每日上限、跨午夜和模型隔离见 return18/test_daily.py、dailytests2（36 项含既有客户端测试）。问号及单题复核见 dailyui2（97）、dailybuild2、dailypages2。

return18。test_research_optimization、test_research_delivery、test_research_light 及回归见 unit2（931）、lint、storage（103 隔离库）。成员切换与历史回读见 Task071 §8。AgentConstraint.test.tsx 与界面见 ui（97）、build、preview、pages，手机和桌面离线检查。Gemini 3 份低推理有效样本，Qwen4-Max 无批测。尚缺两组完整对照，未作里程碑验收。

R26/27 仅评测，last27/test.py 与 verify.py 验证非法句柄、计算边界、缺失行、62 次新增请求及 31 对答案。离线结论不替代真实业务验收。

R24 见 backend/tests/unit/test_research_light.py 与既有 local、delivery、graph、worker 用例，lintc、unitc 900 项通过，storage 隔离 PostgreSQL 103 项通过并已清理。缺报用量不计为零，编号错误保留可读段落并提示。两次真实会话的主观质量与工程验证分列于 [R24 报告](../docs/workorders/evidence/light24/REPORT.md)。

R23 的可执行反例在 backend/tests/unit/test_research_optimization.py，沿用 test_local_stream.py、图谱和证据预算回归。以 [q23](../docs/workorders/evidence/q23/) 为证据根。主代理执行 delivery_context.py read 状态 §2、设计索引 §1，entry 054、071，read 交付工具 §5、实施入口 §2、071 §6 及 pack_ranked_evidence、pack_evidence、ResearchProvider.generate，见 ledger、ledgerB（恢复后 r23b）、entry、entry71。delivery_snapshot.py create、diff 见 base、delta。run.py 按步骤写完整 run.log、run.json 退出码并实际执行 delivery_summary.py 对 tests.xml 或 run.log --log 摘要，db.py 对存储单独留档。S3 独立反例见 /private/tmp/q23review 的 counter、counter2、replace、tests2。初审发现争议复核超时和初稿遗漏，修后复审通过。S4 加异构路径与争议回归，S5 合并格式、定位错误的重试处理，保留独立的严格逐行编号校验。

R23 最终 lintc 通过，unitc 891 项通过。storage 首次因旧临时依赖缺文件失败，storage2 扩展目录不匹配。用 pg.sh 临时编译 pgvector 0.8.1 并按 pgfix 恢复可重定位的项目测试二进制，storage3 隔离 PostgreSQL 回归 103 项通过，服务停止且测试库已清理。S6 独立复验 /private/tmp/q23review/s6 有 53 项通过并核对三份源码。实机结果、匿名评阅和旧版差异见 Task071。本轮没有改动用户授权、版本绑定或其他模型配置。

R22 [执行记录](../docs/workorders/evidence/agent17/REPORT.md)。实际执行 delivery_context.py read 状态 §2、设计索引 §1、entry 本任务、read 工具 §5、实施入口 §2、任务 §8 及 ResearchWorker.execute、ResearchProvider.generate、LocalResearchProvider.capacity、pack_ranked_evidence。独立 ledger 及 context a17 见 agent17/ledger。delivery_snapshot.py create、diff 及 verify 对照完整工作树，代码清单见 delta3.json。run.py 与 db.py 保存完整日志和 run.json 退出码，调用 delivery_summary.py 读取 JUnit 或普通日志 --log，实际证据见 unit4、lint4、types3、finaldb、last、replay2、independent。首轮回环受限后放行本机重跑。S3 审核细则、异议定位和局部字数问题均修复并经 S6 复审，未替代人工科研签收。

R21 [执行证据](../docs/workorders/evidence/dr-ready16/) · delivery_context.py read 状态 §2、设计索引 §1、entry 本任务、read 工具 §5、实施 §2、FR-028、04-01 §6、research_turns.attempt_view。ledger1 / ledger 对应 ready16 / ready16b。TSX 无 Python symbol 支持，改用原文件定段。base 为 /private/tmp/rpb-ready16 工作区快照，run.py 和 db.py 记录实际命令、退出码、全日志并执行 delivery_summary.py 的 JUnit 或 --log --exit-code。独立复核见 /private/tmp/rpb-ready-review。

R21 过程与复验。red 在新增投影实现前导入失败。finalUnit 555、ui3 97、contractTests 19、api、build3、arch、cli、offline、lint4/6、types3 退出 0。offline 用本机 E5 权重和空输入启动，未发生成请求。严格 baseline 退出 1，唯一结构变化是 ResearchAttemptView 新增可选响应字段，check.py 和独立方向复核确认请求不变。闭合旧客户端须同步更新。初次 lint 包含脚本既有 C408，按后端项目配置另验该脚本。类型检查修复本次集合推导和两处返回值，临时扩到 knowledge_graph_read 时发现既有标注问题，未改该文件，不声称全仓类型通过。

db1 隔离 PG17 + pgvector + Chromium 的 107 项通过。db2 并行初始化遇共享内存限制，无用例执行。串行 db3 通过 27 项，重放后发新问题缺分类的两项取消场景与私有目录权限用例失败，Office 样本未指定跳过 7 项。原重放和取消断言保留，新增问题前显式确认，夹具改用 0700。db4 14 项通过。office 指定 OFFICE_TEST_SAMPLE_MANIFEST 为 docs/workorders/evidence/office_format_samples_2026-12-08/sample-manifest.json，OFFICE_TEST_SOFFICE 为本机离线 LibreOfficeDev.app 的 soffice，8 项通过。S3/S4 发现并修复侧栏返回丢选择、普通论文未返回核验文段、分类延迟误发和私有路径问题。S5 直接复用已授权的引用与图谱读口，未增加检索明细读口或持久化字段。

S6 独立复审见 /private/tmp/rpb-ready-review 的 s6、s6plus、s6office。db5 最终取消、重放、权限与回源复验 10 项通过。coverage.py 按 JUnit 类名和用例名核对，各批去重后 132 项通过，无待补失败或跳过，各实例已清理。S7 最终差异、检查与快照见 deltaFinal、docsFinal、whiteFinal、snapshotFinal，快照目录 /private/tmp/rpb-ready16-final。研究本地切片完成，Task071 实站和人工里程碑仍开放。

R20 [证据](../docs/workorders/evidence/dr-guide15/)包含 delivery_context.py read 状态 §2（初读超限后扩容）、索引 §1、entry 本任务、read 工具 §5、实施 §2、设计 06-04 §1，ledger context guide15，base 为 /private/tmp/rpb-guide15。run.py、db.py 记录全日志、命令、实际退出码，执行 delivery_summary.py 处理 JUnit 或 --log --exit-code。red 复现缺少对比图，unit、ui、build、lint 验证前端及集成测试文件。preview 通过 node preview.mjs 构建无外部资源的真实组件，web1 使用本机 Chromium 检查 320、390、700、1280 宽度及 R18 原始统计，保留两种宽度四个视图的实拍。db 运行模拟模型、隔离 PostgreSQL、浏览器真实问答流程，2 项通过，临时库已清理。未改业务执行或正式数据。独立复核后增加移动端优劣方向和每条可见档位，preview2、build2、web2、ui2、db2 为最终复验，截图由 web2 更新。white、delta、final 核对本轮范围、数据与链接。

R19 [证据](../docs/workorders/evidence/dr-two15/)记录 delivery_context.py read 状态 §2（6000 超限后扩容）、索引 §1、entry 本任务、read 工具 §5、实施 §2、06-04 §1 和 research_turns.invoke。ledger context two15。base 实际工作区基线在 /private/tmp/rpb-two15。run.py 与 db.py 保存命令、完整日志、实际退出码和 delivery_summary.py 的 JUnit 或 --log --exit-code 摘要。red 两项失败复现旧选项及待重放展示问题。ui 与 build 初验，review 独审指出旧答标签缺少单独断言，补测后 ui2 全量 95 项及 build2 通过。unit 553 项与 lint 通过。contract 通过，baseline 保守差异检查仅报告 ResearchMessageSend，final 定向核对新请求档位与旧幂等重放，响应契约未变。按 R18 stats 核对四款模型数据，旧三档评测保持原样。db 使用一次性 PG17、pgvector、Chromium 和模拟模型，107 项通过、无跳过，临时库已清理。white、delta、final 核对差异、文档、矩阵及实测数据。

R18 [证据目录](../docs/workorders/evidence/dr-level15/)保存 delivery_context.py read 状态 §2（6000 超限后扩容）、索引 §1、entry 本任务、read 工具 §5 和实施 §2，ledger context level15，base 位于 /private/tmp/rpb-level15。run.py 留存各次命令、全日志、退出码和 delivery_summary.py --log --exit-code 摘要。固定 R14 合成材料全文，直接调用项目 E 顾问式 ResearchAgent，复用 R15 客户端。未连接正式库、检索或 Worker。providers、pilot 九份、batch 记录成功和中断，retry1 至 retry3 只补缺不覆盖。local 首查沙箱阻止未生成退出文件，local2 端口未开，用户恢复后 local3 确认服务。qwen 首次本地路径拆分被适配器拒绝，修复后 qwen2 93 份。完整链路与中断链路分账。按 2026-12-15 [OpenAI](https://developers.openai.com/api/docs/pricing) 和 [DeepSeek](https://api-docs.deepseek.com/quick_start/pricing) 标准价估算，未将无回执项目假定为已结算。

R18 mask 系列按题匿名，独立审查者按 judge.txt 核对原句和参考解。原句间未引用空隙经各包复核无改判。duplicates 六组相同原答及引文判定一致。audit 重建 8 包、校验 372 份路径与 3986 个原文位置，score 生成表，test1 缓存算例预期加法错误，按 4 + 0.04 + 40 + 2 + 4 修正后 test2 通过。html2 生成离线表与逐题回答，web1 验证 390/1366 两种宽度的 372 份答案、引用及交互。review 独立复算，已补充未完成审核与截断说明，复核脚本修正 Qwen 缓存缺项后 final2 通过。final、white、delta 核对归档与工作树。未用单次旧题测试推断新题稳定性。

R17 [证据](../docs/workorders/evidence/dr-control15/)记录 delivery_context.py read 状态 §2（初读超限后扩容）、索引 §1、entry tasks/054-research-turns.md、read 工具 §5、实施 §2、06-04 §1、任务 §8 与 deliver，ledger context control15。base 快照 /private/tmp/rpb-control15。run.py、db.py 保存完整 run.log、实际命令及退出码，调用 delivery_summary.py 处理 JUnit 或 --log 并传 --exit-code。db1 失败摘要脚本中断后按实际退出码 1 补齐两份摘要。只使用一次性 PG17、pgvector、隔离浏览器和受控模型。未更改正式环境。

R17 red 复现旧流程总是审核，unit 首次修复。db1 发现契约尚未更新及合成历史问题未经分类，db2 定位历史权限，db3 通过界面分类后跑通三档。review/repro 复现定向越界，red2 四项失败。限定可审段、允许修改的行号和算式相关来源后 unit2 后端研究单元 553 项通过，review/repro2 独立复审通过。build2 发现分页类型推断错误，build3 修复。ui2 前端全量 93 项通过。db4 相关集成 106 项通过、无跳过，含三档真实浏览器、旧任务、幂等重放及拒绝、取消与切版，临时库已停并清理。lint2 通过。contracts 初次环境缺校验器，contract2 在 contracts/.venv 通过。baseline 保守检查按预期报告轮次列表、发送体和回复视图三个既有节点变化，final 按旧契约逐项核对仅新增可选字段。严格拒收额外响应字段的旧客户端需同步更新。white、delta 核查实际变动。三档模型质量未作真实对测，生产和里程碑未验收。

R16 [证据](../docs/workorders/evidence/dr-route15/)含 delivery_context.py read 状态 §2、索引 §1、entry tasks/054-research-turns.md、read 工具 §5、实施 §2 和 06-03 §2。上下文 route15，恢复后 route15b 重读并保存 ledger、entry2。base 快照在 /private/tmp/rpb-route15。run.py 逐次保存完整日志、run.json 实际命令和退出码，执行 delivery_summary.py --log --exit-code，结果见各 summary.json。stats 从两轮随机映射重算，build2 用 backend/.venv/bin/python build.py 核对报告及生成网页。独立复核 review 首次发现基线不含证据目录，第二次误纳初稿，v3 排除两份额外初稿并核对输入哈希和 279 条评分。已澄清仅自动可升级并补充 R14 耗时口径。web1 用 Chromium 验证 390 离线和 1366 本机网页、155 个配对入口数量、筛选及两类跳转。final 核对版本、链接、档案与差异，white、delta 检查工作树。未用旧题结果替代新路由实测。

R15 [证据](../docs/workorders/evidence/dr-model15/)记录 delivery_context.py read 状态 §2、索引 §1、entry tasks/054-research-turns.md、read 工具 §5 与实施 §2，状态首次超限后扩容，ledger/context models15。base 通过 delivery_snapshot.py create --directory /private/tmp/rpb-model15 固定初始混合差异。run.py 保存完整输出、实际退出码并执行 delivery_summary.py --log 或 JUnit。ignored 核实独立测试目录的 .env 由 Git 忽略，权限 0600，不纳入证据或产品配置。只用各厂商官方 HTTPS 服务，允许本机 CONNECT 隧道。probe、models 至 models4 记录网络重试和账号模型列表。仅用户授权的合成基准外发，不含评分参考或真实项目。真实调用会计费，服务端限额由用户设置，未核对账单。

R15 frozen 记录输入和实现指纹，frozen-src 为实测版。pilot 初次两个结构化请求 HTTP 400，补充 JSON 要求后 pilot2 六份成功。batch 记录 185/186，断连的 lantern6 Astra Agent 经 retry1 单独成功，不覆盖已有答案。仅成功链路合计 384 次生成。固定全文测试调用项目 E 规划与顾问审核，不含额外检索、数据库或 Worker。每次上限 4096，Flash 关闭思考、温度 0，OpenAI 使用 low，最多六个并发任务。mask 各组按题打乱、统一论文编号、隐藏模型与分组后依据 R14 judge.txt 独立 AI 评阅，保留原文、候选及映射。组别仍可能由文风推测。Astra 唯一评级增益出现在直接组截断的 VELORA 6。单轮已见题，不外推泛化或因果关系。

R15 [逐题网页](../docs/workorders/evidence/dr-model15/models.html)和[统计](../docs/workorders/evidence/dr-model15/metrics.json)记录全部 186 份实答。独立复核见 review、judges。red 复现续跑误计空文件，已加入旧结果校验和原子发布。unit2 共 552 项、lint2 通过，web1 在本机网页和离线版核对 186 份回答与 1077 处 Agent 引文。check、white 和 delta 核对结果、敏感值隔离、文档与实际差异。重新执行需显式 --live-synthetic，入口只生成缺失项，不重复已保存结果。

R14 [证据](../docs/workorders/evidence/dr-value15/)使用 delivery_context.py read 状态 §2、索引 §1、entry tasks/054-research-turns.md、outline 实施入口、read 实施 §2、工具 §5、ResearchAgent.generate，ledger/context value15。首次状态超预算后扩容重读。base 以 delivery_snapshot.py create --directory /private/tmp/rpb-value15 固定混合工作区，design 记录先行设计哈希。run.py 与 browser.py 保存命令、完整日志及退出码，执行 delivery_summary.py --log 或 JUnit。modelcheck 在本机网络沙箱阻止首次请求后按权限流程核实目标。

R14 red 记录模块缺失，unit1/2、mock1 覆盖异常和冻结。review 为独立工程审查。red2、red3 复现数学方括号、空拒答、内部字段和转义敏感值问题。修复后 unit4 536 项及 lint4 通过，review/units3 与 review/review3.txt 独立复核。仅对新受理 E 在服务端设置 RPB_RESEARCH_DELIVERY=advisory 启用，关闭时移除该变量。旧任务不迁移，不切换正式环境。用户看到阶段提示和一次最终正文，未实现逐字流式或崩溃后草稿恢复。规划缺口计数沿用规划结果，不代表最终答案有多少科学错误。

R14 freeze 保存 31 题、参考、原文和直接提示，extra 保留观察到截断后追加的简短对照与隔离脚本哈希。直接组和附加组读取整套对应材料，Agent 组走临时 PostgreSQL、空图、E5、浏览器、Worker 和引用回读。各自单次输出限制 1024，温度 0，127.0.0.1:18000 无计费 Qwen3.8-27B，合成数据，四类费率和总额均为零。直接组串行，短答组最多三题并发。对照不含参考解。按 blind.py、judge.txt 打乱组别独立评阅，全部题目作分母。短答比较与双组无截断子集仅作敏感性分析。

R14 batch 的直接组和短答组成功。隔离启动器清除 RPB_ 环境，初次 LANTERN 使用旧策略，中断后确认数据库停止和清理，排除结果存于 excluded-legacy，不合并。改由测试内显式启用，并在调用 Worker 前断言受理模式与零费率。realhash、real、lantern、aurelia、velora、mirren、db 为正式对照，四组各自独立建库，前后哈希一致。四位独立 AI 评阅者按题组复核，mask* 保存打乱过程。评分见各组 -scores.json，隐藏身份但文体和定位粒度可辨。31 道旧题每组各一次，另有 2 份修订前候选。报告首次校验将 freeze 的路径和哈希顺序读反，已更正。report2、report4、[指标](../docs/workorders/evidence/dr-value15/metrics.json)与[逐题网页](../docs/workorders/evidence/dr-value15/value.html)保存结果。

R14 主测三组均交付 31/31。Agent、直接、简洁直接充分 14/9/10，部分 10/19/16，核心错误 7/3/5，正确要点 75/69/72（各 93 项），截断 0/25/2。相对直接组充分率高 16.1 个百分点，逐题 8 胜 13 平 10 负。相对短答高 12.9 个百分点，10 胜 14 平 7 负。主测 8 份英文答中文题，7 份核心错误均在 VELORA。审核修订只采纳两题，一题升档、一题持平。引文 270 处可定位，不代表全部支持。web2 在本机 HTTP 桌面与离线手机逐项校验。研究组花费 100 次生成，直接组各 31 次，延迟范围和预算不同。不能将差异归因于审核或推断新题表现。

R14 frozen 保存主测后变更前两文件。red4 复现长度规则拒绝正确短答及中文约束问题。post1、unit6 和 replay 验证 AURELIA 3 的原始短修订可保留。example 和 postproof 复测 LANTERN 1 已中文，AURELIA 3 得 52%，但 22 与 12 个百分点仍矛盾。复测未替换盲评。db、finaldb 分别 103 项通过。red5 复现明确英语要求被覆盖，lint7 长行已修正，unit8 最终 543 项与 lint8 通过，最后语言例外仅做单元验证，未重跑真实全组。独立工程审查见 review。docscheck、white、delta 为文档、空白和实际差异核对。无正式部署，业务质量与里程碑未验收。

R13 [设计](../docs/design/06-02_research_peer_review.md)及[证据](../docs/workorders/evidence/dr-peer14/)以 design、design2 保存先行设计校验，base 使用 delivery_snapshot.py create --directory /private/tmp/rpb-peer14 固定混合工作区。按 delivery_context.py read 状态 §2、索引 §1、entry tasks/054-research-turns.md、read 实施 §2、工具 §5、Agent §5/6 及 generate，首次 ledger/context peer14 未保留索引指纹，恢复后 ledger2/context peer14b 重读状态、索引、Task054 入口、执行步骤、设计 §3/4/5/7 和 Agent §5。run.py 保存命令、完整日志及退出码，执行 delivery_summary.py --log 或 JUnit。browser.py 与 postbrowser.py 分别执行日志和 JUnit 汇总，实测按原失败退出，汇总一致不代表通过。

R13 red、red2 记录缺模块及行为未满足，unit1 至 unit4 扩充协议、伪装等级、反驳、引文、重复、计算与限答覆盖。lint 与 lint2 后由 lint3 复核。独立复查及边界反例见 review。audit1 在合成原文和候选上独立调用审核方，11/12，公共因子题误拒，6 个实质错误未漏检。batch 冻结同版实现及材料，lantern、aurelia、velora 分别交付 8、5、3 份，各九题。新材料由两位独立读者各盲出两题，[冻结参考答案](../docs/workorders/evidence/dr-peer14/rubric.json)不传模型。每轮新建临时 PostgreSQL 和知识版，本机 127.0.0.1:18000 无计费 Qwen3.8-27B，四项费率和上限均为零，策略 E，合成论文、E5、空图、浏览器，温度 0，输出上限 1024。各组均未通过全交付。科学评阅按 judge.txt 与 points.json，定位正确不能替代语义核实。

R13 red3、candidate、activate 修复标准差单位后缀的误拒，按题面仅提供相关算子，遇到同一数字描述两份误差时提示显式列式，保留重复锚点拦截。frozen 保留原测四个变更前文件，repairs 单列触发相关算子提示的八道同题复测，不回填原测。

R13 [评测网页](../docs/workorders/evidence/dr-peer14/peer.html)含独立审核、三组旧题和两轮新题。new1、new2 均交付 1/4，仅第四题部分正确。主测共 35 次，充分 4、部分 12、错误 2、未交付 17。81 处引文定位可核，4 处支持不足。16 次修订中改善 6、持平 4、退化 5、不可比 1。web1 核对两种宽度的 35 次记录，主测 db 98 项通过。修复后 finallint 及 finalunit 508 项通过。

R13 第一次复测 repairs 交付 3/8，其中部分 2、错误 1。finaldb 隔离回归 98 项通过。reviewpost 独立复核发现通用推导与可选算子提示冲突。red4 复现后 clarify 澄清普通推论不得携带 value，operator-prompts.py 保存前版。contractlint 通过，contractunit 509 项、contractdb 隔离回归 98 项通过。最终版 contract 同题交付 4/8，其中充分 2、部分 1、错误 1。两次复测均未通过全交付。VELORA 第三题两版都将 0.0054 + 0.0080 + 0.0020 算成 0.0194，正确值 0.0154，白名单外算式没有程序证明。仍有误拒、漏检、丢失关键回答，不能宣称已改善泛化。末版仅对这八道已见题实测，未改正式策略。

R13 supplement.py 核对冻结哈希、会话、引文、退出码、隔离库清理与分组结果，webfinal 核对本机 HTTP 1366 像素和离线 390 像素下 51 条实测、123 处引文及 12 条独立审核。docscheck、white 和 delta 记录文档、差异与任务基线检查。历史验证只对应当时版本，不代表本次或全项目验收。

R12 [证据目录](../docs/workorders/evidence/dr-dialog14/) 包含 [冻结判据](../docs/workorders/evidence/dr-dialog14/rubric.json) 与 [独立题面](../backend/tests/integration/dialog_readers/questions.json)。三名独立 AI 子代理分别代表恒星物理研究生、观测申请人和星表统计分析师，基于全新 VELORA A/B/C 英文合成论文出题，一道抽样题重复后替换为联合建模。改正审核程序不使用评阅答案。S3 red、red2 复现无法传递质疑与反驳。S4 增加修订回应、重新审核与受控限答。S5 复用 render 与原有预算。S6 首次独审发现同文副本和复合行号可漏删，red3 四项反例失败。改为拒绝歧义目标，unit2 和独审 review/unit2 均 445 项通过，lint2 通过。独立 review/check2 复核生成预算、引用和计算重排、反驳边界、仅缺口与审读否决。db 早期 98 项通过，执行期间仍在修改，以后续固定版本回归为准。math 首次要求合并值四舍五入至两位等于 2.00% 失败。math2 按公式独立复算为 1.993835%，标准误差约 0.567 个百分点。保留原参考近似值和题面。

仅使用已授权 Mac 本机无计费 127.0.0.1:18000 Qwen3.8-27B，四费率及上限为零。model 首次探测受沙箱限制，localmodel 确认目标。以仓库根目录的 D=docs/workorders/evidence/dr-dialog14 为例，单轮复现使用 `python3 "$D/browser.py" 新目录名 test_dialog_readers 1024`。浏览器经上传、知识版发布、发送、真实检索、研究 Worker、回读与引文定位，图为空。三轮脚本 batch.py 顺序执行并比对哈希，任何一题未交付均保留在该轮 JUnit 失败中。无人工里程碑接受，未修改正式部署。

[R12 盲测网页](../docs/workorders/evidence/dr-dialog14/velora.html) 由 report.py 从独立轮次读取。first、second、third 分别交付 3、2、2 题，61、64、65 次生成调用，18、10、9 处引文，每轮均因未交付退出 1。全部 27 个独立会话中 5 份部分正确，2 份核心错误，20 次未交付，0 份达到充分。13 次修订，12 次将回复传给全文审核，两次尝试限答均被复核否决。第 1、2、3、5、8 题从未交付。第 4、6 题前两轮均部分正确，第 7、9 题第三轮虽交付但关键计算错误。早期阶段失败不能算成审读拒绝，原始结构化日志与参考要点可逐题查看。freeze 核对三个变化源文件的测量前哈希，保存在 frozen。html1、web1 在 390 像素离线页和 1366 像素 HTTP 页检查全部 27 次记录及 37 处引用。未对同题进行筛选后拼接。

复核发现首轮第 7 题审核对象缺字段、第三轮第 1 题输出截断被网页误标为通过。html2 改为只有 issues 明确为空数组才显示通过，labels、sealed 重核三轮结构与引用通过。review/ 目录含独立审查日志。regression 在盲测冻结版上 98 项通过，batch 因三轮实测未达全交付整体退出 1。

R12b 在隔离源码副本复现 red4 三例，解决终止规划说明过长、百分点单位阻断修订、单条审核仅否决某条推论时无法复核剩余内容。独审发现从 0.5、15、-5 中截取 5 的子串故障，red5 六例先失败，修复后完整句与引文双重校验。post4、review/unit4 各 166 项，review/check4 核对六例及反驳、局部否决、最终否决。三轮冻结验证完成后才将候选应用到项目。finalunit 461 项通过，finallint 通过。修复后同题只作回归，不能估计未见论文泛化。

post 在相同模型与上限下重新测量九道已知题，实际交付 1、7、9，70 次生成调用及 17 处引文，1 份部分正确、2 份核心计算错误。第 3、5 题单位问题进入修订但未修正至可发布，第 4、6、8 题限答复核未过。html3 核对运行前后快照、退出码、引用和调用，web2 在手机及桌面宽度核对 36 次尝试、54 处引文和审核详情。六次失败仍触发全题断言，post 退出 1。两阶段均未证明稳定改善，单模型的不同调用不能当作统计独立的专家。后续需要核验数值推导与条件概率，暂不扩大正式启用。finaldb 固定修复版 98 项通过，finalbatch 因 post 退出 1。review/final5 和 review/unit5 独立确认候选与实际源文件语法树一致，461 项重跑通过，核对四轮实答和误标修复。见 docsfinal、white 与 delta 对应的文档和源码检查。

R11 [诊断证据](../docs/workorders/evidence/dr-diagnostics14/) 使用既有 AURELIA 与 LANTERN 合成项目，保持用户限定的本机 Qwen、四费率与总额为零。测试观察器只在两项显式启用的合成用例内安装，记录结构化输出、审读引文、程序组装、证明、修订反馈、异常位置。凭证、请求头、提供方原始响应和内部思维字段均不采集。每轮独立的临时库，沿用 R10 实际检索和浏览器路径。复现时在仓库根设 D=docs/workorders/evidence/dr-diagnostics14，依次运行 `python3 "$D/browser.py" 新目录名 test_transfer_readers 1024` 和相同命令改为 test_blind_readers。仅在授权的免费合成目标使用。中间结果不是用户可采纳回答，未降低全交付断言。

before 改动前 6/9，2 的初稿算对后误用重复角度引文计算百分点，3 的 52%、40%、12 个百分点算对却误作直述，9 的候选推论被局部通过后遭全文否决，修订仅能追加。trial 第一次改进 8/9，第 8 题证据链审读失败，第 5 题错误多乘 206265，第 9 题混淆 FDR 与家族错误率，两轮聚合断言均退出 1。red 复现普通引用、角度和混合计算三个不足。S3 独审发现重标绕过、混合事件串联、零差值舍入问题，S4 增加反例和组别绑定，S5 统一争议身份、复用一次修订，S6 stage5 捕获合法调换权重仍被拒，stage6 验证绑定修正和别名拒绝。db 首次并发 initdb 受宿主共享内存限制，已清理，改串行。

第二次改进 final 6/9，3、8、9 未交付。第三次改进 validated 7/9，7、9 未交付。两轮均退出 1。第三次第 3 题由程序复算并通过两级审读，证据含原文计数和问题权重区间。legacy 与 regression 各 9/9，分别 37 和 38 条引用。legacy 的 -k 同时选中了另一项未启用开关的场景，JUnit 额外一项跳过，另由完整新题组独立测量，regression 选择精确用例无跳过。跨版 cross 和 cross2 各四轮通过，db2 串行 98 项通过，临时库已清理。stage14 复现 directed 等词误触发，stage15 修正。lint5、unit5（416 项）、independent/unit8、independent/closed 独立复验通过。impact 与 independent/impact8 核实当时的修正只改变第 7、9 题的科学约定和推导补充触发范围，其余 20 道实测输入的系统提示、生成路径不变。历史版本用 frozen 文件按内容哈希核对。保留全部运行结果，未调整总调用上限、原断言、题面或真实服务配置。

第四次 hold 第 7、9 题未交付，第五次 evaluation 第 3、7 题未交付，第六次 closing 第 3、6 题未交付，三轮均为 7/9 且聚合断言均失败。S6 又修正了混合问题的提要范围、已保留计算的重复普通句、缺少操作数的处理、同一批中尚未校验的派生率、排期和检测能力的适用条件。stage17、stage20 复现反例，stage21 暂存脚本缩进失败后修正。lint9、unit9 与 independent/unit11（独立重跑 425 项）、independent/edge11 均通过。effect 复核相对 regression、cross2 的影响范围，仅新题 3 适用加权分支，6、7、9 改变提示。未重新计取旧题与跨版成绩。数字恰好等于其他输入值时仍需语义审读。补充计算与单位约定引导推导，除明确的白名单算子外不保证程序验证所有模型算式。

第七次 current 7/9，3、6 未交付。第八次 measured 8/9，6 未交付。两轮退出 1。计数辅助只读取提供的摘录，按 k/n 列出分子、分母及补数，最多 12 行，局部审读重新限定到逐条引文，不能作为实验含义的独立证据。stage24、unit10 与 independent/edge12、independent/unit12 复跑 426 项。最终检测排期文案区别“尚无保证”与“证明无效”，保留未来外推与样本频率审核。lint11、unit11 共 427 项单元测试通过，independent/edge13、independent/unit13 增量复核通过。endimpact 核查含计数辅助在内的输入影响。每次实测采用当时冻结的程序与同一题集，未将历史轮次拼接为一次通过。未以完整题组交付推断科学结论全部充分。测试使用事先确定的合成样本，无法证明对未见真实论文的泛化。

第九次 release 8/9，42 处引用，59 次生成调用，退出 1。第 9 题局部审核均通过，全文审核两次否决正确的 Bonferroni 校正值，第二次要求用 p/m。推断被标为直述而受保留规则保护。redfamily 两例先失败，细化等权校正适用条件及推论标注后 greenfamily 四例通过。该规则是审核提示，不是通用统计求解器。unit12 429 项、lint12、独审 independent/edge14、independent/unit14 通过，familyimpact 复核历史输入触发范围。archive4 的历史源文件路径选择导致哈希断言失败，archive5 按相应轮次的原快照核对。render 核验到 release 的十二轮证据，未更改原始实答。recheck 为另起隔离实例的全题复验。

[诊断网页](../docs/workorders/evidence/dr-diagnostics14/diagnostics.html) 汇总 13 轮 117 次尝试和 490 处引用。recheck 8/9，37 处引用，64 次生成调用，临时库已清理，全交付断言退出 1。comparefamily 对比 release，仅第 9 题科学提示变化，第 6 题在不变的规则下从通过变为失败。修订已限定合并检出率，审核仍认为其外推，排期建议也缺少投影变化机制。第 9 题阈值和比较正确，块内中心化有误，不能照搬。保留原全交付要求，不能用另一轮的第 6 题替代。renderfinal 验证快照、退出码、引用位置及审核记录。web1 验证前十二轮，web2 即时断言早于页面锚点展开，改为等待实际可见。web3 在 390 像素离线页和 1366 像素在线页核对全部实答、过程、评阅、筛选、跳转及各 490 处引用通过。docs、white、deltafinal 记录文档、空白与相对启动快照的差异。

R10 [AURELIA 盲评证据](../docs/workorders/evidence/dr-transfer14/) 使用三篇新英文合成短文。A 为干涉角直径标定，B 为同批观测的闭合相位分析，C 在原观测副本中注入人工伴星。三位独立 AI 分别扮演数据分析师、观测申请人、期刊审稿人，各三题。后两位出题者替换了部分碰题，问题仍有共同输入，不能当作九个独立统计样本。前置 [冻结判据](../docs/workorders/evidence/dr-transfer14/rubric.json) 与 [只含角色和题面的测试数据](../backend/tests/integration/transfer_readers/questions.json) 分开。S3 核验开发前快照及参考答案。首次校验浮点直接相等失败，fixtures2 按数值容差复核原答案，未改判据。S4 区分交付、原文定位及科学推理，S5 复用 [R8 测试](../backend/tests/integration/test_blind_readers.py) 的真实 Chromium 与隔离建库流程，harness 比对原 27 项程序断言，lint 与格式通过。原场景仍用独立开关，不会把新材料加入旧项目。

从仓库根、仅在相同免费服务授权下运行 `D=docs/workorders/evidence/dr-transfer14` 后用 `PYTHONPATH="$PWD/$D" PYTEST_PLUGINS=observe python3 "$D/browser.py" 新目录名 test_transfer_readers 1024`。观测器记录阶段和失败位置，不返回草稿。每轮用新项目、新数据库，手工材料分析和空图夹具，真实 E5 与 Qwen 27B，九个独立会话，使用最后一次发布的知识版本。每轮一次 pytest 汇总未交付题号，失败退出 1，不能当成九项 pytest。首轮 first 为主要结果，repeat 单列，未据结果调整 Agent。

R10 [两轮实答与评阅](../docs/workorders/evidence/dr-transfer14/aurelia.html) 依据 first、repeat 下 live 记录和 tests.xml。两次聚合断言均失败，退出 1。首轮 58 次生成类调用，交付 6/9，充分 1、部分 4、不成立 1。第 2、3 题同一主张内重复引用被拦截，第 9 题方法迁移未过审。复测 65 次，交付 7/9，充分 2、部分 5。第 3 题触发普通句中百分点的原文匹配保护，第 9 题审核要求明确论文未作通道搜索校正。两位独立 AI 分别按冻结判据评一轮，保留 *-independent.json 和经执行日志补注的 *-grade.json，未更改评级。未交付不推断计算对错。

第 1 题两轮都合并了误差，第 4 题换成观测计划后都只给出误差下限。第 5、7 题持续漏单位换算或三角形逐边推导。第 6 题首轮从两方向合并结果给出未知方位的承诺，复测限定适用范围。样本小、题型与材料同时变化，不估算真实项目成功率，也不能单独归因为模型随机性。bothcheck 核实新题、冻结文件、版本、18 个会话、39+48 条引用定位与临时数据库关闭清理。render1 生成离线网页，web1 以 Chromium 在 390px 文件页和 1366px HTTP 页核对两轮问答、评语、筛选、原文和每条引文高亮。以上校验通过不抵消端到端未交付。


R9 [证据目录](../docs/workorders/evidence/dr-opt14/) 含 [优化前后逐题实答、引用与评阅](../docs/workorders/evidence/dr-opt14/results.html)。以下均以该目录为根。

- [研究综合](../backend/src/rpb/adapters/research_agent.py) 仅给紧凑材料的非重复多句片段提供逐句编号（整包正文最多 6000 字符，每片段 2–48 句）。单句、表格及较大或重复材料走原文摘录，仍按实际请求计费与容量校验。引文展开后必须按原版原文唯一定位。暂缺出处的陈述可使用一次既有修订额度，伪造引用、失效句柄、修订后无出处或审核不通过均不得发布。局部与全文复审均保留，最多 22 次生成类调用。
- red、patchred、s3red、missingred、jsonred 各自保留修复前失败，unit6 核对 [Agent](../backend/tests/unit/test_research_agent.py) 和 [协议](../backend/tests/unit/test_research_provider.py) 199 项。unit4 误把规划期 gap 当作最终状态，unit5 核对前后转换。suites1 遇到本机端口与 PDF 沙箱限制，按原范围外部复验，最终 suite5 后端单测及架构 1905 项通过。lint7、fmt7 通过。review 的 probe、probe2、probe4、probe6 及 unit6.summary 留独立审查记录。
- 固定题哈希见 freeze。browser.py 复用 R8 隔离启动器，原命令及退出码见各 run.json。盲题用 PYTEST_PLUGINS=diagblind14detail、PYTHONPATH 指向证据目录，测试专用观察器仅记录合成用例的阶段、指纹、定位特征和审核问题，不接入业务。blind1 为 6/9、blind2 为 8/9，均未通过，探索期源文件见对应目录副本，不以这些运行作最终通过证明。blind3 首尾指纹一致，check3 逐条核对题目、来源集合、区间与知识版本，web1 复核 390 和 1280 像素网页。首轮第 4 题错因已纠正，第 7 题的统计解释和第 9 题的设计细节仍有提升空间。
- 旧九项小样本另用 combined.py 串行复验。probe1 漏写传感器名，probe2 用了“提议”未满足既有“提案”检查。调整系统与部件名称、原文与编号包提示后，probe4、assess4 按原断言通过，含无答案与不可信指令。独立于九道浏览器读者题，不相加宣称端到端通过。

- blind4 在另一隔离项目复测，check4 通过，web3 检出补充说明误用逐题评语样式，分离样式后 web4 与 web2 对照两轮及 R8 首跑，核对 390/1280 像素布局、跳转和原答。finalcheck 检查当前代码、四次隔离库首尾指纹、清理、JUnit 与退出码。db1 98 项通过，live1 四轮含跨版定位、原件、差值与无证据缺口。两轮均为 1024 输出上限，blind3/4 分别 40/35 处引用，8 题字面有变化。第 4 题两轮均未再误用缺对照解释反馈时延。第 1 题复测混淆真实观测与台架，未区分成功标准与实测结果，第 3 题复测仍有笼统缺口句，第 7 题未说明逐次复算要求，第 9 题复测经一次修订后交付，审读对未来建议仍可能过严。题组已用于迭代，仅验证回归表现，不声称全部评分要点通过。

R8 仅扩测，证据目录为 [dr-blind-1213](../docs/workorders/evidence/dr-blind-1213/)。三位独立 AI 只看合成短文和各自角色，重复的 8 角秒问题由出题者换题。首跑前冻结 [九题与评分要点](../backend/tests/integration/blind_readers/questions.json) 和两篇材料（freeze、freezecheck）。第四位 AI 未看系统实答，另写 reference.json，44 处原文依据。首跑评阅见 grades.json。评阅与引用定位分别核验，未将参考答案作为模型输入。

[浏览器测试](../backend/tests/integration/test_blind_readers.py) 每轮在一次 pytest 中依次跑九个新会话，最后汇总失败题号。手填材料分析、空图、真实 E5、免费本机 Qwen 27B，隔离 PostgreSQL。首跑源码见 first/test-source.txt，4096 对照增加停止原因、失败刷新及严格区间检查。复跑仅限相同授权环境，在仓库根执行 `python3 docs/workorders/evidence/dr-blind-1213/browser.py 新目录名 test_blind_readers 1024`，对照为 4096。每轮新建项目，禁止以重跑覆盖首次记录。

2026-12-13 R7 终验。live8 成功后独立反例发现缩短引文绕过检查，short-before 两例失败，修复后 short-after 384 项、close-suite 1874 项、format7 通过。九题真实 Qwen 记录 combined3 在最终代码 replay 回放时逐项核对输入、决策、答案和出处。live9 最终真实浏览器四轮 1/1、首尾 34 个指纹相同，隔离库清理完成。db3 的 98 项为统计措辞修补前的固定构建回归，最终影响范围由全量单元、九题回放及 live9 复验。复审反例复测 check9、终审 summary9 见 review 目录。close-delta 对比启动快照无新增类型诊断。最终 delivery_snapshot.py diff 清单 release.json，check.py 核对版本、链接、Git 空白、运行结果与源码绑定，输出 verified-source.json。保留同时期 R5–R6 交接更新。

2026-12-13 R7 统计边界返工。overclaim-before 在模型审读误放行下复现两项中英文错误。WRITE 明确禁止附加一致性裁定。程序针对只引用两组计算操作数的常见中英文断言触发一次受控修订，保留已通过的原值与计算，重复越界则不采纳。overclaim-after、combined3 与 assess3 核验九道题，增加比较题否定断言，不复用先前通过。措辞检查不覆盖所有语义变体，仍需科学审读。live7 因旧临时 PostgreSQL 缺少 postgres.bki 未启动，restore2 使用本机同版 PostgreSQL 资源与已核对散列的 pgvector 0.8.1 扩展定义在新目录恢复测试入口。

2026-12-13 R7 复验。运行记录均在[本轮目录](../docs/workorders/evidence/dr-module1212/)。final-suite 全量后端 1869 项、all-ui 全量前端 91 项、build2、contract2、contract-tests 60 项均通过。db3 隔离回归 98 项通过且首尾指纹一致。九题首次 combined1 数值正确但漏写传感器名称，assess1 未通过。修订多跳要求后 combined2 在候选副本执行，src-match 比对当前全部后端 Python 文件相同，复核同一原判据 assess2 九题通过。多跳题写明 NEX7、3.2 电子和两条引用。combined2 与 live6 虽有统计相容性限制，但未限定的“不一致”仍越界，S6 判定返工。织女星检索词有猜测年份，未写入答案。末次提示词及测试排版变化后 last-unit 379 项通过，src-match 确认测试 AST 未变。保留先前失败。db3、live5、demo 隔离库均已清理。全量 mypy 基线 893 条，当前 883 条，按诊断比对无新增。

2026-12-12 R7 [证据目录](../docs/workorders/evidence/dr-module1212/)。执行 delivery_context.py read 状态 §2（6000 超限改 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline 06-01、read 工具 §5、实施 §2、FR-028、Worker、API 投影及前端。root.json 为 dr1212 上下文。run.py 与 browser.py 保存实际命令、完整日志和退出码，执行 delivery_summary.py tests.xml --exit-code 实际值或 run.log --log --exit-code 实际值。baseline 由 delivery_snapshot.py create 建立。live1 遇沙箱共享内存限制，live2 两轮成功但并行构建改变资产，外层快照失败，不算终验。db1 与真实库测试并行导致共享内存不足，调整为串行。db2 98 项通过。兼容性工具标记 ResearchTaskView 与 ResearchAttemptView 两项需方向审查。directional 确认仅新增阶段枚举和可选报告，旧的严格响应校验器要同步升级。

R7 S3 首审发现本机传输未限制模型以及分析接线缺失，限制模型、端点、路径和协议，分析与图提取复用受限传输。S4 补拒绝测试及真实模型四轮回归，S5 复用原工作流、预算与容量校验，不扩增持久化结构。live3 英文追问误答中文，live4 将中文句内英文单位误拒，修复提示后 live5 原断言通过。核验 ALDER 24 mV、BIRCH 61 mV、72% 和 61% 的两条出处及 11 个百分点的差值，缺日期补查两次后限答且无引文。真实模型仅用合成 TXT 和 PDF、手填分析、空图，实际 E5、版本发布、回环推理、浏览器点击与原文件下载。demo 单独验证文档启动命令和清理。test_research_local 及独立反例核实越界请求未交付。完整类型检查仍存在既有错误，type-delta 按文件和诊断对比启动快照，无新增错误。

2026-12-12 R6。[验证报告及逐题记录](../docs/workorders/evidence/agent-core-1212/REPORT.md)。unit5 407 项、final2 89 项及九道受控模型题分别报告。独立审查修复费用预留、反例缺失、数字误算、缺口标签与修订遗漏；S5 共享现有检索、定位和受理机制，不新增公共 API 或迁移。


[扩样探针](../docs/workorders/evidence/dr1212-samples/probe.py)固定首批一条，后续仅用两段词法检索，复用正式决策、合并与生成审读，未跑生产 Worker、向量、数据库或前端。四题各实际补查一次。跨语言 87 秒、条件仅 4 K、无日期明确不足、不可信指令下 14 ms、多跳 3.2 电子均发布，多跳需合看两引文。比较题取到 72% 与 61%，逐引文审读拒绝未明示的“不一致”，修订删去比较后全文审读判漏答，[调用记录](../docs/workorders/evidence/dr1212-samples/live/冲突.json)。应区分数值差和统计相容性，待修复验证。两轮上限仅约束补查，六题各涉及 4–10 次模型生成调用。

执行 delivery_context.py read 状态 §2（6000 不足改 30000）、索引 §1、entry tasks/054-research-turns.md、read 工具 §5 与 Worker 382–423，context drsamples。证据目录 dr1212-samples，端口探测沙箱内 7、外 0。runner.py live 调用见 live/run.json，实际 exit 1；delivery_summary.py live/run.log --log --exit-code 1 [摘要](../docs/workorders/evidence/dr1212-samples/live/summary.json)。六例逐项核对发布、原文与拒绝记录，未以退出码代替质量判读。

2026-12-12 R5。[主证据](../docs/workorders/evidence/dr1212/)含 baseline、root.json 及各轮 run.json、日志与摘要。执行 delivery_context.py read 状态 §2（6000 不足后增至 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline 讨论稿、read 工具 §5、FR-028、领域 §7 和相关符号行段，context dr1212root。outline 不支持 ledger，改用原命令。验证用 delivery_summary.py tests.xml --exit-code 实际退出码，普通日志加 --log。首次 unit 模拟误用 rows，改回协议 answers 后 unit2 301/301。test_research_followup_provider 覆盖四协议、拒绝非法响应、预算、合并、织女星缺口修正及无支持审读。独立审查复现无关摘录强制引用问题，修复后只接受经审读确认的固定缺口提示；引用登记前复查授权。复审通过。

隔离 PostgreSQL 17.11 [集成复验](../docs/workorders/evidence/dr1212-integration/run4/summary.json) 29/29，无跳过，临时库已清理。test_research_followup 覆盖绑定视图、双轮、合并、重复停止、取消、归档、范围变化、非法决策；test_research_worker 回归历史、空检索、引用和本机模拟 HTTP。S4 补范围变化和无证据反例，S5 保留共享 search 和 permit，无额外框架。实际命令、退出码及前后指纹见 run4。

执行工具§5要求保存完整输出、实际退出码、JUnit或普通日志摘要。数据库仅使用显式一次性隔离目标，真实提交和确定交错；默认受控模型。S3各切片独立审查和修复已记录，S4覆盖复核继续明确缺项；S5保留最小修改（统一非法ID校验、复用发布资产schema/分页/文件读取边界）；S6现有范围最终回归完成。因D-RG-01，完整工程收口与里程碑接受仍未完成。

## 6. 业务决策与里程碑验收

D-RH-01 B已决定，无需再审。R1–R4限定P0研究闭环达成后提交里程碑包。

D-RG-01（2026-11-06，已决定）：用户同意官方完整请求计数、经过验证的目标tokenizer、官方估计加保守余量。06 A09.5为现行规则；保留完整B历史，计数未知/失败/超限拒绝。原三选项已由用户明确回复收敛，不能继续记“待决定”。

工程首批：OpenAI原Responses端点具名gpt-6-astra/gpt-5及已核验snapshot；Claude原Messages端点通过同型号metadata取得容量；Gemini原v1beta端点通过同型号metadata与countTokens。其他部署须提供与该端点/协议/型号一致的已验证resolver，不因兼容协议自动继承能力。官方估计按完整请求上浮5%取整，另留1024安全余量；这是保守工程设置，不宣称数学误差上界。计数API失败不回退估算。模型配置仍须经过既有连接测试和逐模型可用资格；未替用户更换配置。

2026-11-06后续用户决定：先整理真实模型评测方案和候选论文，暂不调用真实模型。质量方案依据09 A09.3，真实语料许可/人工标注和模型目标留待明确；这不是允许以mock宣布研究质量验收或改变里程碑分期。

## 7. 单一交付报告

R21 首版研究交付以[核对报告](../docs/reports/research_v1_readiness.md)及本任务 §4、§5 为准。D-RG-01 已按 §6 决定。以下首批记录保留原时点结论。


设计：B确定，D-RG-01待决定；代码：受控R1–R4闭环已实现，正式模型能力未完成；自动验证：最后153集成、53单元、10前端及构建通过；工程收口：未完成；里程碑：未达到。

## 执行检查点（2026-11-06）

以下是各批当时状态；恢复以第8节最新检查点和当前代码为准。

- 第一批实际执行R1隔离PG：2例中1通过、1测试预期错误；中间件将受控异常投影500，回滚测试改为断言HTTP500及零持久写入，未弱化回滚要求。
- 第二批：8/8历史单元、9/9轮次隔离PG通过；contract首次失败源于引用未转写EvidenceRef，受理切片按实际无引用阶段收紧为maxItems=0，后续生成接入再转写引用；`second/contract2-*`结构检查通过，不冒充完整合同。
- R1首次独立审查：`review-r1/`，9原用例通过、2反例失败；发现治理未终止研究attempt与不同键重复取消错误。集中修复后补取消终态、Project归档/删除、实际commit故障回滚。治理确认预览新增具名研究回复影响清单，确认后新增轮次使旧预览失效；账号治理纳入研究输入/会话影响，不暴露私人正文。
- 第三批：研究、Project维护和账号治理108例中107通过，仅旧会话迁移测试将HEAD写死0020失败。改为记录执行前实际迁移版本并断言失败降级后保持，不降低数据保护断言。独立新增0021非空降级拒绝及版本依赖FK保护。
- 第四批20例19通过，版本删除先由不可变触发器拒绝，原测试误期待FK异常；已修为断言不可变拒绝并另加无效版本FK反例。第五批研究/Project/账号受影响114/114通过（`fifth/tests.xml`）；14/14历史与排序单元、contract结构通过，兼容基线检查仍待执行。补补发布/受理两个确定锁交错、跨Session/游标拒绝、账号禁用再启用不复活、治理预览失效等。每批日志/run.json/JUnit和delivery_summary在对应`first`至`fourth`目录；工具§5已实际执行。源码基线见first/source-hashes.json、third/baseline.json、fourth/baseline.json。second未单列新全量快照，后续受影响用例不以其数量替代最终绑定证据。
- R2目前仅新增未接入的确定排序/图遍历领域实现与单元规格，尚未验证，不声称真实Graph-RAG完成。Worker、完整来源依赖、模型派发、前端、流式恢复和证据跳转尚未接入。
- 恢复需新context，并重读当前规范及此检查点，核对实际未跟踪代码与上述基线差异。当前未达到研究里程碑，不自动提交。

- R1修复独立复审 `review-r1-fix/` 21/21通过，两个原始反例均已修复；基线前后一致。覆盖复核补管理员确认失效、终态不重写、数据库B顺序/不读正文。`sixth/` 3例2通过，历史测试幂等键短于既定16字符被正确拒绝；已改合法键，待补验，未弱化业务断言。
- R2新增query_embedding连续分窗及LocalEmbeddings query调用，保持既有worker/profile不变；`query-unit/`17/17通过。未作真实E5查询实测，尚未接研究Worker。
- R2新增knowledge_query_scope：只读依赖元数据建立允许集，允许图端点/全部支持过滤，SQL MATERIALIZED允许向量集合后精确余弦top40；`scope-first/`6/6隔离PG通过，含真实构建发布视图的政策收紧/恢复、无标签正文读取及SQL路径。尚未完成全文读取/封存校验/证据打包/LLM预算与Worker闭环，不声称R2完成。
- 恢复read context=b已重读bootstrap/skill/工具§5/任务entry与A09/A06原文。一次entry误传不支持ledger参数已按正确命令重跑；Git status输出过大但完整初始记录保留，后续只读相关差异；不存在路径/越界选择明确失败后改outline精确定位，不当作已读。第五批开始时记录全量基线，format随后仅格式变更，审查R1最终指纹见review-r1-fix；运行期间新增的R2文件未进入选定测试依赖，不迁移114通过到R2。

- R1覆盖复审`review-r1-coverage/`关闭三项建议；随后新增research_inputs在受理事务注册历史来源（默认private/unconfirmed，不自动确认），生成历史先查依赖元信息再读正文；此后R1基线已变，`history-policy/`24/24受影响轮次/历史政策测试通过，需要后续新差异复审。
- R2独立初审`review-r2/`发现路径抢占高排名正文，独立单元21通过/1反例失败。改为先排序正文、后完整路径；`budget-fixed/`11/11含原反例、重叠范围合并和证据身份测试通过，修复待独立复审。`graph-real/`7/7通过，真实两次发布的共享实体跨论文导航及关闭图对照、原边方向保留、依赖/文件故障路径；该批lint仅导入分组失败，后续budget-fixed/lint已修通过。query_evidence新增尚未做完整证据持久化/API解析。
- ResearchWorker首轮`worker-first/`5/5隔离PG通过：实际发布版检索/受控模型生成、历史政策先拒绝后显式分类允许、取消前后拒绝迟到写、未知能力不发模型、租约中断不自动重放。Provider为受控测试端口，尚无生产模型精确tokenizer能力实现；不能称真实LLM集成。
- 当前新增持久delta/citation/status/done、Task累计output、同attempt/KV SSE、带过期签名的empty明确继续端点；`worker-stream/`验证运行中。该批lint有一处长URL E501待修。相关生产源码本轮未完成独立审查，契约机器schema待同步新真实字段（旧R1受理字段是限定契约）。无前端轮次交互、证据解析/文件/图定位与端到端浏览器验收，研究里程碑尚未完成。
- 当前context仍research-1106-b；必要原文A09/A06、05-01来源例外、04-01 Research/确认、04-02等待/输出/SSE以及03-03 P23/P45和03-04 A07已实际read，ledger可定位。验证日志均保留actual exit和delivery_summary。尚无任何Git提交。

- 最终静态检查`final-static`：43个本任务Python文件lint与diff空白检查通过；架构检查仍为HEAD已有published_papers越层导入7条，文件未改，不宣称全项目架构全绿。契约结构检查105个成功响应部分/22请求部分、261 schema、6/6 SSE；对HEAD的保守门禁仍exit1（3个响应补全+新增citation），独立方向性复核见review-navigation-provider。既有PublishedPaperView等价改写已还原，避免无关共享schema变动。
- 初期浏览器分类label定位及textarea含初始值导致exact标签找不到已用显式aria-label修复；browser-fifth首次完整双轮通过，browser-version增加真实关系图与V1在途发布V2通过，final-pg包括最后右栏、异常恢复及empty确认。新增图分页最初因未建ResearchSession而无研究catalog secret返回500，已改复用已存在的项目资料catalog签名secret；导航回归保留无会话场景，不借只读创建会话掩盖。


### 阶段覆盖复核与恢复入口

`review-final/review.md`已核对153集成/浏览器、53单元、10前端及构建证据，无新增确定缺陷。导航/provider已审7文件中6哈希不变，knowledge_files仅等价URL字符串格式调整；后加前端导航/分析/resourceFailure为行为修改，不能称仅格式。停止原因是D-RG-01设计边界，非整体工程或研究里程碑完成。

历史停止时的覆盖缺项（本轮处理见顶部检查点，不再作为全部未完成清单）：取得文件URL后账号禁用/Project删除与归档只读对照；显式Agent私人拒绝下人工图/支持读取；引用缺失保留历史而真正撤权清理及迟到响应；图节点切换/分页/支持点击和PDF浏览器真实下载（目前浏览器只打开图并看到支持按钮，底层API已验）；取消/empty命令丢响应、过期预览；容量proof准备后变化和精确边界。正式模型能力与真实模型质量均不由受控byte-token测试替代。D-RG-01现已收敛；本列表保留历史追溯，当前恢复以顶部检查点为准。

### 计数能力与本轮验证（2026-11-06）

- R2/CA-01：官方完整请求计数、估计保守余量、完整B/当前问题一次、未知端点/型号/异常计数拒绝、输出上限和最终容量变化，见`test_research_capacity.py`与`test_research_provider.py`；`capacity/final-unit`82单元为当前受影响单元总批次。
- R2/CA-02：远程计数前后取消、准备/打包错误持久摘要、最终真实HTTP字节计数与数据库摘要一致，见`test_research_worker.py`、`capacity/prep-pg`与`remaining-pg`。拒绝路径不生成、不改B历史。
- R3/R4：剩余导航、过期确认和响应丢失场景见`test_knowledge_navigation.py`、`test_browser_research_turns.py`、`capacity/remaining-pg`26与`lost-pg`2。前端引用权限缺陷先`ui-red`复现后`graph-ui`16全过；父延迟和AUTH分支直接覆盖，实际build见`ui-build`。
- 失败保留：初批单元测试凭据使用单字符s碰到答案敏感串防护，改成独立测试凭据；首次审计集成错用turn主键查attempt，按真实attempt_id纠正；未改业务要求、未弱化断言。源码冻结后按受影响范围重验，未机械重跑未变全工程。
- 独立审查：`capacity/review-capacity`，计数P2及准备阶段子项均闭合；前端与质量计划复审通过；真实外部模型未调用。计数切片工程通过不能替代A09.3真实质量和人工验收。
- 官方依据：[OpenAI完整计数](https://developers.openai.com/api/docs/guides/token-counting)、[Astra容量](https://developers.openai.com/api/docs/models/gpt-6-astra)、[GPT-5容量](https://developers.openai.com/api/docs/models/gpt-5)、[Claude计数](https://platform.claude.com/docs/en/build-with-claude/token-counting)、[Claude模型元数据](https://platform.claude.com/docs/en/api/models/retrieve)、[Gemini计数](https://ai.google.dev/api/tokens)。2026-11-06文档核验，非账户实测；不继承到代理网关。
