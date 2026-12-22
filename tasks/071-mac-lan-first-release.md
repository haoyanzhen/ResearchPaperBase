# 课题组 Linux 服务端与 Mac 成员端试用版发布条件

文档版本：v1.20
更新日期：2026-12-22

## 8. 顺序交付检查点

2026-12-22，用户授权保留 V29、改善体验、重部署和浏览器验收。[Linux 候选与工程验收](../docs/workorders/evidence/review30/REPORT.md)按 §4 对应原项目证据。脚本、定向读取和复审记录见 [057 同轮检查点](057-review-browser-workflow.md#8-顺序交付检查点)。保留使用者科研判断及发布决定。

2026-12-20，用户授权流式、权限隔离和首版余项。[R28 联验](../docs/workorders/evidence/stream28/REPORT.md)含候选、验收证据和遗留边界。实调 delivery_context.py read 状态 §2、设计 README §1、DELIVERY_TOOLS §5、054 §8、071 §4，entry 054/071。恢复后 stream28b 独立 ledgerB 重读，前序 ledger 同目录。stream28/run.py 保存完整日志、run.json 退出码，实调 delivery_summary.py 对 JUnit 或 --log 加 --exit-code 汇总。S6 独立复核未见阻断，已修正 E 自由档审核说明。S7 以 stream28 的 consistency、finalState 和 verifyfinal 核对交付，科研签收保留给用户。

2026-12-19，Task054 授权恢复 R18 作答。[复盘](../docs/reports/research_agent_retrospective.md)。证据 return18 的 host、package、deploy、after、browser。检查空闲、备份后切换至 return18/r18，311 项清单与 R24 相比只有 research_delivery.py 内容改变，服务三项 active。Chrome 回读六份旧回答和 69 条引用，不代表新生成验收。成员 B 无选档，E 说明另在本地构建验证。工具证据见 Task054 §8。

2026-12-18 22:48，R24 承接 Task054，同一 Linux 隔离项目、Qwen 和 V2 原题。见[结果与口径](../docs/workorders/evidence/light24/REPORT.md)，工具调用证据见 Task054 §8 和 light24/ledger。gpu、host、scope、candidate、deploy、normal 记录主机、限定范围、备份、清单 58479642… 及三服务常规入口。new1q1 至 new2q3、linuxlog、timing、tokens 和 compare 记录两轮对照。browser 首次刷新仍读到前一会话，browser2 加入第二题切换等待后验证全部 69 条，preview 验证两版共 109 条。匿名复核 /private/tmp/r24audit 和 scores.json。未调用外部被测模型，未正式发布。

2026-12-18 16:34，按授权仅切换 Linux 成员隔离实例代码至 R22。见[回退与比较](../docs/workorders/evidence/back22/REPORT.md)。证据目录 back22，delivery_context.py read 状态 §2、设计索引 §1、工具 §5、本任务 §8，entry 054、071，见 ledger（rollback22）与两份 entry。run.py 保留 run.log、run.json 及 delivery_summary.py --log 摘要。快照 base、final、verify。gpu、host 核验主机与前后清单。S3 独立审查发现函数失败未继承 ERR，改用 -E；syntax2、simulation 模拟空闲检查、切换、健康检查失败与正常路径，S6 独立复核 /private/tmp/backcheck22/final.sum。switch、after、history 证明服务及历史回读，未重测推理或完成首发签收。

2026-12-18，R071-2/3 最新授权为 Task054 的 R23 隔离部署及 Qwen 原三题复测。证据根 [q23](../docs/workorders/evidence/q23/REPORT.md)，[问答与引文](../docs/workorders/evidence/q23/index.html)。执行 delivery_context.py read 状态 §2、设计索引 §1、工具 §5、实施入口 §2、本任务 §6，entry 054、071，见 ledgerB、entry、entry71。run.py 逐项保存命令、退出码、日志与 delivery_summary.py --log 摘要。快照 base、delta、final、verifyfinal。GPU 与主机记录 gpu、host，候选核对 candidate，备份切换 deploy，临时观测 scope、linuxlog，撤下后 normal 中三服务 active，R23 清单 0c274fde…，仅本机试用项目。Mac Chrome 的 browser 核对 35 条引用与两次失败。new1q3、new2q3 均因未交付退出 1，保留原始失败，其他四次通过。allcases、parse、timing、compare、preview 分别验证同题同版、阶段计数、聚合与展示，不替代科研验收。独立匿名评阅 /private/tmp/rpb-q23audit 与 scores.json，复用同日 R22 两轮。新版计数明显缩短，但两次长输出抵消收益，错误及完整性未改善。未完成科研验收和首发签收。

2026-12-18，按用户授权仅用 Linux 本机 Qwen 对照 rev4 与 R22，分别新开两次会话，重问三道光学干涉原题。R071-2/3 的[实机结果](../docs/workorders/evidence/qwen18/REPORT.md)与[匿名评阅及阶段证据](../docs/workorders/evidence/qwen18/index.html)已复核。新版 1b880eda… 留在隔离试用实例，已撤临时观测入口。5 对均交付样本总等待降 2.1%，覆盖与表达均下降。未扩大交付或完成用户科研签收。

本次工具记录在 docs/workorders/evidence/qwen18。delivery_context.py read 状态 §2、设计索引 §1、entry 本任务、read 工具 §5、实施入口 §2、任务 §6、outline run_member_research.py 及 read ResearchProvider.generate（ledger，q18）。delivery_snapshot.py create、diff、verify 绑定工作树，另核包清单。run.py 保存各命令完整日志和 run.json 实际退出码，调用 delivery_summary.py --log。old2q3 失败、host 路径和 newweb 首次断言失败保留，分别核对 trace、host2 和 newweb2。独立验包、量表核验与终审见 check.summary.json、score.summary.json、close.summary.json。

2026-12-16，按用户授权修改 Linux 本机模型超时、诊断与分块重试，在原隔离实例部署 091343d4… 并复测光学干涉。见[失败归因、用例与证据](../docs/workorders/evidence/timeout16/REPORT.md)及[逐轮原文](../docs/workorders/evidence/timeout16/index.html)。验收范围为 R071-2/3 问答和全文建图复测，R071-4 复核授权、原版引用和失败保护。科研签收仍开放。

执行记录位于 `docs/workorders/evidence/timeout16`。实际以 `python3 scripts/delivery_context.py read` 读取进度 §2、设计索引 §1、工具 §5、实施入口 §2 与任务 §6，调用 `entry tasks/071-mac-lan-first-release.md` 以及按符号读取，见 entry、entry2、ledger-initial 和 ledger（fix16、fix16b）。运行 run.py 和 db.py 记录完整日志、run.json 退出码，并调用 `python3 scripts/delivery_summary.py` 读取 JUnit 或以 `--log` 读取普通日志，传入实际退出码。unit11、storage4、deploy4 和逐题目录分别绑定回归、部署及实机结果。独立复核摘要归档在 independent。历史批次、工具等待失败及回归红例保留，未计作通过。

2026-12-16，用户授权 Linux 实际部署与指定科研验收。固定包 93444ade… 已升级原成员实例，默认策略 B。见[运行记录和限制](../docs/workorders/evidence/linux16/REPORT.md)、[实答与证据](../docs/workorders/evidence/linux16/index.html)。以下早期记录以各自日期和候选为准。科研判断和首版签收由用户决定。

2026-12-12，用户决定取消从整篇论文传给段落的图谱加分，按原文相关性排序，由 LLM 根据已选原文作答。Research 与 Review 共用原文向量与词法 RRF。图谱仅可为已命中的真实支持段落附出处；预算内已选原文决定可用路径。历史评分与引用保留。回归、独立审查与 Qwen 复测见[本次验证](../docs/workorders/evidence/text-rank-1212/REPORT.md)。

2026-12-12，用户授权对 V2 光学干涉续问开展 Qwen 实测，对照原请求、换入支持原文、换入无关原文，再验证仅增加自动英文术语的检索结果。保持图谱权重、版本权限和原有预算，仅在实验中替换证据。按实际发送的请求、原句、回答及引用判定结果；段落重排待实测后决定。[实验记录](../docs/workorders/evidence/qwen-evidence-1212/REPORT.md)

2026-12-12，用户将第一阶段的部署验收环境调整为 Linux 服务器运行项目、本地 Mac 浏览器登录。检索与证据选择策略仍按已确认设计执行。此前 Mac 服务端和反向访问的记录保留为历史实测。

本次 Linux 部署及 Mac 登录（R071-1）已实测通过。后端和静态工作台运行在 Ubuntu 上，PostgreSQL 17.12 与 pgvector 0.8.1 使用新库；所有用户、配置和项目从新实例起步。Mac Chrome 直连 `192.168.252.143:18974`，TLS 1.3 证书和目标地址验证通过。普通成员创建空项目、刷新、退出，关闭并重启浏览器后重新登录，找回同一项目；未登录读取项目返回 401。[Linux 部署](../docs/workorders/evidence/linux-member-1212/app/OPERATIONS.md) · [数据库验证](../docs/workorders/evidence/linux-member-1212/db/deployment.md) · [成员浏览器证据](../docs/workorders/evidence/linux-member-1212/mac/browser-result.json) · [独立静态文件核对](../docs/workorders/evidence/linux-member-1212/direct-final/summary.json)。执行了 task071 entry 和工具第 5 节定向读取，[本轮读账本](../docs/workorders/evidence/linux-member-1212/root-reader.json)记录上下文；各执行摘要使用 delivery_summary.py 和对应退出码。Linux 试用实例的生成 Worker、指定课题的新构建和备份恢复随对应条件另验。

2026-12-12 用户确认光学干涉综述质量通过，授权开启成员实测、定位深研续问故障并补回归修复。成员端使用隔离的专题数据；真实模型复测使用原 Qwen 端点、已授权的公开论文和课题问题。

成员试用已在 Mac 开启 HTTPS。服务器 Firefox 已通过固定目标的 SSH 转发登录、创建并重开空项目，下载稿件 SHA-256 与已验收稿一致。服务器经默认网关直连 Mac 超时。见[成员试用说明](../docs/workorders/evidence/member-1212/OPERATIONS.md)、[浏览器结果](../docs/workorders/evidence/member-1212/browser-3/project.json)和[直连实测](../docs/workorders/evidence/member-1212/direct.summary.json)。

深研普通文本引文能正确定位也可能答上一问，原有路径会跳过当前问题核验。另已复现候选短句不唯一、语义意见没有反馈给模型，以及编号重答格式无效。专项红绿回归、独立持久化复验与实际问答案例见[根因记录](../docs/workorders/evidence/research-fix-1212/implementation/findings.md)、[独立审查](../docs/workorders/evidence/research-fix-1212/member-review/findings.md)。已按项目要求执行 task071 entry 和质量里程碑核验，读取工具第 5 节并用 delivery_summary.py 处理各批退出码及 JUnit 或日志，见[读取账本](../docs/workorders/evidence/research-fix-1212/root-reader.json)。

2026-12-10 指定课题已在专用项目实测。服务器 Firefox 经 SSH 回环转发完成成员登录及只读终稿下载。arXiv、OpenAlex 各返回五条候选，TXT 和 PDF 先后入版；三章综述已编辑、显式完成、核回 20 条原句。工程操作者校订与模型直出有分别留存。深研同一会话成功跟随 V2，保留旧引用，但真实续问出现回答被拒及答前一问却标记成功。完整首版、直接局域网地址部署与科研使用签收仍开放。[综述工程检查点](057-review-browser-workflow.md#2026-12-10-综述-p0-补验与光学干涉课题) · [正式交付稿](../docs/workorders/evidence/review071/live/optical-interferometry-review.md) · [深研联测](../docs/workorders/evidence/review071/research/readout.md)

2026-12-10，用户确认先发布课题组内部试用版，指定 Mac 局域网、PDF 和纯文本、arXiv 和 OpenAlex，并给出真实课题及三个验收问题。四项发布条件已冻结。本次交付为范围决定及其记录，候选版本尚待工程验证和用户验收。

## 1. 首版承诺

管理员在 Linux 服务器的独立运行环境部署固定版本。课题组成员在本地 Mac 用浏览器直接访问服务器提供的 HTTPS 工作台，使用自己的账号完成研究。论文检索来源为 arXiv 和 OpenAlex。手动输入支持 PDF 和纯文本（UTF-8 的 `.txt`）。综述交付沿用可下载的 Markdown 终稿。

## 4. 四项发布条件

| 条件 | 候选版本的通过判据 | 验收依据 |
| --- | --- | --- |
| 1. Linux 可部署且本地 Mac 可访问 | 管理员按随版说明在干净的 Linux 部署环境中完成安装、初始化和配置，给出实际访问地址。成员从本地 Mac 浏览器打开工作台、登录并创建空项目。 | 记录版本、运行说明、Linux 实际部署结果及本地 Mac 的浏览器操作。 |
| 2. 能完成一次研究 | 成员在该项目按课题发起检索，arXiv 和 OpenAlex 均有可辨认来源的返回结果。成员能筛选论文、补充 PDF 和 TXT、确认发布知识版本，进行带引用的多轮问答，确认综述大纲、编辑章节并下载与已确认稿一致的 Markdown。 | 保留本次课题的检索来源、项目版本、问答和下载稿。用户可按说明独立完成流程。 |
| 3. 研究结果可核查 | 研究问答及综述覆盖下列三个问题。用户能从关键结论的引用定位到支持它的项目原文，能识别证据不足之处。补充资料发布新版后，同一会话的新提问使用新版，先前回答的引用仍打开当时的原文。 | 由用户沿引用核对实际论文或资料，判断三个问题是否得到有用且有依据的回答，并检查一组更新前后的引用。 |
| 4. 工作能安全保存和恢复 | 无权成员无法读取另一项目的私有资料。AI 重新生成时保留已确认或人工修改的内容，覆盖遵循已有的显式确认规则。一次构建发布失败后，上一知识版本和引用仍可用。管理员按说明在隔离环境恢复备份，能重新打开项目、已保存稿件及其引用。 | 工程验收记录越权拒绝、人工稿保护、发布失败和备份恢复的实际结果。用户只需对科研流程和产出签收。 |

### 用户的验收课题

**光学干涉测量在天文学和天体测量中的应用**

1. 光学干涉测量相对于光学直接成像，在什么观测条件下有优势，又有什么局限？
2. 光学干涉测量有哪些特点？这些特点如何影响它在天文学和天体测量中的应用？
3. 面向未来的光学天文观测，有哪些有前瞻性的光学干涉测量模式？哪些能力已经得到观测或实验支持，哪些仍属于提案或预测？

## 5. 证据与发布决定

本轮执行 delivery_context.py read 项目状态 §2、设计索引 §1、DELIVERY_TOOLS §5、实施入口 §2、任务 §6 及部署设计 §5，entry tasks/071-mac-lan-first-release.md。见 [ledger](../docs/workorders/evidence/linux16/ledger)（初读 linux16，恢复改用 linux16b，台账仅留后者）及 [entry](../docs/workorders/evidence/linux16/entry2)。[run.py](../docs/workorders/evidence/linux16/run.py) 与 [db.py](../docs/workorders/evidence/linux16/db.py) 保存日志、退出码及实际 delivery_summary.py JUnit 或 --log --exit-code 结果。失败与重跑分目录保留。独立复核见[审核结果](../docs/workorders/evidence/linux16/independent/close.json)，另见[候选变更](../docs/workorders/evidence/linux16/deltaFinal.json)和[文档检查](../docs/workorders/evidence/linux16/docsFinal/run.log)。

后续工程验收复用能对应到候选版本的既有证据，补齐受影响的验证和本版指定的实测。已有[六章综述及终稿下载](057-review-browser-workflow.md)、[研究跨版问答及原版引用](068-knowledge-publication-and-version-acceptance.md)和[知识库重建与历史保护](070-rebuild-and-retention.md)的分项记录。本地 Mac 至 Linux 服务器的实机访问、上述天文课题的完整操作和备份恢复，均须有对应候选版本的结果。

四项条件通过、用户验收指定课题后，即向课题组交付该固定版本、部署与使用说明及已知限制。新发现的问题只有能指出具体违反上述哪一条及其可观察后果，才列为首发阻塞项。其他平台、来源、输入格式和增强需求按各自分期验收。新增首发承诺须由用户明确决定。完整 MVP 继续按[功能分期](../docs/design/01_functional_requirements.md)规划。

## 6. 首发工程验收任务卡

12-22 综述候选见[本轮交接](../docs/workorders/evidence/review30/REPORT.md)。以下为 12-21 候选交接，归档为 R28 `dd2f8b76…`，同包三项服务运行。以下按第 4 节保留候选证据和余项。 [同包联验与原答](../docs/workorders/evidence/stream28/REPORT.md) · [逐条引文](../docs/workorders/evidence/stream28/index.html)。

| 既有任务 | R28 证据、使用边界和交接 |
| --- | --- |
| R071-1 | O1/O3 以候选包在既有 Linux 依赖上启动独立 PostgreSQL 17，迁移至 0036，Mac Chrome 普通成员登录建空项目后清理临时库。已向 R071-2 交成员入口。按随版说明从干净环境准备依赖的验收记录仍缺。 [干净启动记录](../docs/workorders/evidence/stream28/clean/run.log) |
| R071-2 | K1–K5/V1–V4 交同包课题链。arXiv 和 OpenAlex 各 5 条、分别留 2/3；筛选 Run 随后结束，V1 四份 TXT 摘要和 V2 新增 PDF 选页来自手动补充。三章测试编辑和完成稿下载一致，4205 字节、41 处章节证据。把课题版本和稿件交 R071-3，保留筛选路径与补充发布的区别及用户独立操作签收。 [筛选记录](../docs/workorders/evidence/stream28/screening.json) · [完成稿记录](../docs/workorders/evidence/stream28/complete/run.log) |
| R071-3 | R2–R4/V2–V3 交同会话 V1 三答与 V2 两答、50 条原版引文，另有发布期间取消的 V1 片段且未采纳。在途旧版成功完成交错由隔离数据库验证。Vega 归属、适用条件和精度仍有反例，逐条回查支持与用户科研签收开放。 |
| R071-4a | Q3/K5/V2–V4 按原规则交两账号两项目隔离、人工稿和发布保护。项目授权拒绝见恢复副本，未确认再生成 409 见候选测试稿，故障发布保留旧版见临时 PostgreSQL。原规格中的迟到结果对人工稿保护仍按现有任务及匹配证据核对。 [保护专项](../docs/workorders/evidence/stream28/protections/tests.xml.json) |
| R071-4b | O1/O3 已在独立 Unix socket 环境实恢复匹配 R28 的快照，两版文件、向量与图谱可查，五答 50 引文、稿件摘要与 41 处章节原句一致。缺件、内容变更及密钥目录权限不合预检被拒。以此次恢复点和候选为限。 [恢复](../docs/workorders/evidence/stream28/reopened/run.log) · [预检](../docs/workorders/evidence/stream28/negative/run.log) |

12-20 历史候选交接。Linux 试用实例当时归档为 R18 作答包 `b00cd62d…`，三项用户服务正常。Mac Chrome 回读原 R24 六份回答和 69 条引用，R071-2/3 当时仍需在该包取得新作答、两版同会话问答及逐题科研签收。备份存在，R071-4b 仍需实际独立恢复。R071-4a 沿原两账号／项目、人工稿及发布失败保护规格取证。R071-1 仍需最终固定候选的干净安装。当时 E 帮助预览为本地构建证据。 [回切记录](../docs/reports/research_agent_retrospective.md) · [包与入口复核](../docs/workorders/evidence/nightly_2026-12-20/bindings.json)

2026-12-16 的 R071-1 至 R071-4b 逐项结果见[本轮实机记录](../docs/workorders/evidence/linux16/REPORT.md)。下表的待办叙述为原始交接基线。

2026-12-17 整理 [首测 93444ade…](../docs/workorders/evidence/linux16/REPORT.md) 和 [复测 091343d4…](../docs/workorders/evidence/timeout16/REPORT.md) 的验收接续。按候选保留以下观察和缺口，用户科研及首版签收继续开放。

| 既有任务 | 有效证据与下一次联验输入 |
| --- | --- |
| R071-1 · O1/O3 | 两候选均有试用升级记录，复测已由 Mac Chrome 直连成员项目，三个用户服务活跃。固定验收候选仍需记录干净 Linux 环境按说明安装和初始化、Mac 普通成员登录并创建空项目，连同清单交 R071-2。 |
| R071-2 · K1–K5、V1–V4 | 首测有检索筛选、两版补充和完成稿下载。被筛选的检索 Run 已取消，两版由补充资料构建。复测 V2 两批各 3/3 交付。仍待在同一候选串联双源检索与筛选决定、补充与发布、多轮、人工稿和下载字节，并记录拒绝或失败对已保存工作的保护。独立项目的全文发布交 K3/K5，不能填入原答题项目的版本链。 |
| R071-3 · R2–R4、V2–V3 | 复测最终批在 V2 的 25 条引用可回查。已有 V1 历史引用回读及错版拒绝。待在固定候选的隔离课题项目使用相继发布的两个版本，在同一会话取得发布前后成功答案，核对历史及在途原版，逐题核对研究回答与完成稿的覆盖、单位及原文支持，确认适用的字数要求，再由用户判断科研可用性。既有问答项目保留作为历史证据。 |
| R071-4a · Q3、K5、V2–V4 | 首测记录旧版及成功引文在发布失败后可读、未经确认的再生成返回 409 且人工稿保留。当前候选已有历史引用回读，仍待按原用例补两项目授权、迟到结果及未确认再生成对人工稿的保护、发布失败保持默认版。 |
| R071-4b · O1/O3 | 首测 after16 在独立库重开两版、成果和原文，拒绝无权账号；复测升级留有备份与回退记录。当前候选需以匹配恢复点实际恢复，并检查缺件、篡改及权限错误拒绝。运行目标沿 TRACK-022。 |

12-19 候选证据交接。当时归档为 R24 清单 `58479642…`，三个用户服务恢复常规入口。R071-2/3 可引用 R24 同一 V2 两轮各三题和 Mac 逐条核对的 69 条引用；盲评含实质错误或明确无据断言为 6/6，引用定位与科学支持分开判定。先前 R23 的 4/6 交付、失败显示及回退历史回读独立保留。R071-1 仍缺最终固定候选的干净安装；R071-2 仍缺同候选双源至下载；R071-3 仍缺同会话跨版成功及科研签收；R071-4a/4b 仍需同候选保护和实际隔离恢复。见 [R24 对照](../docs/workorders/evidence/light24/REPORT.md)和 [回退证据](../docs/workorders/evidence/back22/REPORT.md)。

各卡只验证第 4 节对固定候选的承诺。既有子任务继续持有业务规则与代码，以下分工负责产出发布证据。第 2、3 项共同支撑课题组使用签收，第 1、4 项由工程侧记录。

| 卡片与归属 | 输入、验收与交接 |
| --- | --- |
| R071-1 · 条件 1 · O1/O3 · TRACK-007c/022 | 运维依据固定候选和安装说明，在独立 Linux 环境初始化。记录版本、监听地址、实际入口及本地 Mac 浏览器普通成员直接登录、创建空项目的结果。保存失败时的可诊断记录。向 R071-2 交付可直接访问的地址与成员权限。12-12 的隔离 Linux API/工作台已由 Mac Chrome 直连，成员可创建并恢复空项目；部署证据见第 8 节。12-10 经 SSH 回环的浏览器记录保留为历史。 |
| R071-2 · 条件 2 · K1–K5、V1–V4 · FR-021–026、032–035 | 以 R071-1 的地址和成员项目运行指定课题。记录 arXiv 与 OpenAlex 的来源和筛选、PDF/TXT 补充、显式发布的两版资产、实际多轮问答和综述（确认大纲、编辑、下载）。核对已确认终稿与 Markdown 下载字节。确认未完成或内容变更时，应在相应业务入口阻止无资格提交并保留已保存工作。Linux 实例上的 Worker 与课题全流程待验。向 R071-3 交付版本、问题、稿件与证据入口。 |
| R071-3 · 条件 3 · R2–R4、V2–V3 · FR-018、028、033–034 · TRACK-012b/019 | 深研和综述按指定三题保存问题、回答及回源。核对新一轮取新版、历史引用读原版，区分拒答、对题且有据、证据不足，以及跑题却标记成功。保留有可定位引文但答错上一问的回归场景，定位失败和证据类型的验收仍沿现行规则。双场漏证与织女星日期扩大保留为实际反例，量子存储有对照。Mac 合成 R7 工程证据可供定位，指定课题在 Linux 固定候选仍待实测。用户对实际科研可用性与证据签收。 |
| R071-4a · 条件 4 · Q3、K5、V2–V4 · TRACK-012c/d、018/019 | 在候选隔离环境使用两项目和有权／无权账号，核对越权读取拒绝、AI 再生成未确认或结果迟到时保留人工稿、发布失败维持上一默认版及原引用。各动作沿现行授权、确认和版本规则复验。入口的匿名 401 只记在 R071-1。固定候选仍需分别取证跨项目隔离、人工稿保护及发布失败回读。 |
| R071-4b · 条件 4 · O1/O3 · TRACK-007c/022 | 使用与候选匹配的关系库恢复点和文件、文本、向量及图谱清单，在独立环境按说明实际恢复。核对成员打开项目、已保存稿和原引用；缺件或权限对不上时，按运行规则禁止接入。记录恢复点、校验结果和失败原因。 [恢复规则](../docs/design/10_operations_deployment.md#5-备份与恢复)。已有私有临时副本仅做导出和目录核验，[原记录](../docs/workorders/evidence/review071/close-backup/summary.json)。 |

首版签收使用五张任务卡汇总为原四项条件。同一候选汇总时区分历史可复用证据与本候选实测。发布范围、适用延期和用户科研签收沿第 5 节。

### 本次文档交付记录

本轮入场 HEAD 为 `fd4b1f7e`。实际运行了 `delivery_context.py entry tasks/071-mac-lan-first-release.md` 及 `read`，上下文为 `confirmed-20261210`，见[原文读账本](../docs/workorders/evidence/task071_first_release/reader.json)。对入场时的文档逐项核对版本、链接、四项条件与三题，检查了本轮差异，运行 `delivery_summary.py --log` 记录实际退出码。[文档检查](../docs/workorders/evidence/task071_first_release/check/summary.json)与[独立审查](../docs/workorders/evidence/task071_first_release/independent/summary.json)均通过；定稿复验保存在[本轮证据目录](../docs/workorders/evidence/task071_first_release/)。
