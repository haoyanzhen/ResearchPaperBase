# Task054 Research 轮次与问答闭环

文档版本：v1.13
更新日期：2026-12-12

## 8. 最新检查点

2026-12-12，Task054 R5–R6 深度研究 Agent 主体架构人工验收通过。用户在本会话明确表示“ok，人工验收通过，同步项目进度，并进行git提交”。验收包含同版补查、B+ 数值推导、E 决策与证据记忆、预算和派发保护、回答审读与引用。部署仍默认 B，未启用付费策略，未授权推送。真实项目全量质量评估及扩展阅读不在本次验收范围。

验收快照为 [final.sha256](../docs/workorders/evidence/agent-core-1212/final.sha256)，[验证报告](../docs/workorders/evidence/agent-core-1212/REPORT.md)及独立复核记录保持原样。提交前 HEAD 为 `32e3d1cc`，原暂存区为空，工作区含其他未提交任务。定向执行 delivery_context.py read 状态 §2、设计索引 §1、工具 §5、实施入口“人工接受后的Git提交”、报告测试层次与结果及 entry 本任务。12 项验收指纹及集成 32 项文件核对一致；混合文档只取研究相关段落。为排除对未提交综述改动的依赖，在 HEAD 加本次候选源码的独立目录执行 408 项测试，通过且无跳过。完整隔离数据库、浏览器与模型沿用验收结果，不重复调用。核验使用 delivery_summary.py（JUnit 或 --log，传入实际退出码），见[提交核验](../docs/workorders/evidence/agent-core-1212/acceptance/unit/summary.json)。提交范围仅包含上述交付、对应检索与审读依赖、测试和记录。

2026-12-12 用户批准覆盖旧设计并完成主体架构。正式依据为 [06-01](../docs/design/06-01_research_agent.md)，旧稿存档。S1–S7 主体实现与独立复核见 R6；交付时未启用业务配置，人工验收见上方记录。后续扩展不在本轮。运行 delivery_context.py read 状态 §2（6000 不足后 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline v1.3、read 工具 §5、决策 §3、worker/turns 原文。证据 agent-core-1212/root.json，context agentcore1212。run.py 保存实际命令、退出码和完整日志，执行 delivery_summary.py tests.xml --exit-code 0 或 run.log --log --exit-code 实际值；集成使用 agent-core-integration/browser.py final2，JUnit 与日志摘要均保留。复测前失败及修补见第 5 节。

2026-12-12 设计专项。用户授权形成完整方案并做三轮独立审计与修订。[候选设计](../docs/proposals/research_agent_design_2026-12-12.md)与[三轮意见和处置](../docs/workorders/evidence/agent-design-1212/audit.md)仅覆盖设计，未改生产代码、现行 FR 或权限，扩展决策与里程碑待定。已执行 delivery_context.py read 状态 §2（6000 不足改 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline 06、read 工具 §5 与 FR-028、06 §3.5/5、04-01 §6、02-04 §5，context agentdesign1212，原文指纹见证据目录 root.json。各版 check0–check3 使用 run.py 调 check.py，实际命令与退出码在 run.json，delivery_summary.py run.log --log --exit-code 0 摘要见各 summary.json。核对版本、链接、快照与审计增量；文档任务未运行应用或模型测试。

2026-12-12 扩样。按用户要求增加六个合成样本，实际调用 Qwen 27B，未改业务代码。5 例发布，1 例比较题未交付。独立复核确认。见第 5 节，真实项目全链路及里程碑仍待验收。

2026-12-12 恢复。用户授权开始实现并确认 FR-028 项目内只读补查边界。原问答已交付部分作为基线，本轮按 S1–S7 单独跟踪 R5。ResearchWorker 复用首检和权限检查，ResearchProvider 添加一次性决策，审读区分摘录缺口与全项目否定。未改综述、前端或存储结构。真实 Qwen 问答质量及深研里程碑未验收。

2026-12-12 早先交接（已由上项更新）。下次恢复深研时，先读[研究 Agent 框架临时讨论稿](../docs/proposals/research_agent_discussion_2026-12-12.md)，与用户讨论模型在证据不足时的自主检索与停止边界。该提案待议，本轮只收口综述。

## 4. 验收规格

| 编号 | 需求及预期 | 证据状态 |
| --- | --- | --- |
| R5 | 在途发布不换版，最多两轮，重复或充分即停，保留依赖，非法决策、权限变更、取消不重放，未解问题明确范围 | 见第 5 节补查验证 |
| R6 | B+ 与 E 受理冻结、受控计算、子问题与约束证据、拒绝路径、派发预算、版本恢复 | 见 §5 的 T1–T8 证据；分页和真实项目质量不计入通过 |

## 5. 验证计划与证据

2026-12-12 R6。[验证报告及逐题记录](../docs/workorders/evidence/agent-core-1212/REPORT.md)。unit5 407 项、final2 89 项及九道受控模型题分别报告。独立审查修复费用预留、反例缺失、数字误算、缺口标签与修订遗漏；S5 共享现有检索、定位和受理机制，不新增公共 API 或迁移。


[扩样探针](../docs/workorders/evidence/dr1212-samples/probe.py)固定首批一条，后续仅用两段词法检索，复用正式决策、合并与生成审读，未跑生产 Worker、向量、数据库或前端。四题各实际补查一次。跨语言 87 秒、条件仅 4 K、无日期明确不足、不可信指令下 14 ms、多跳 3.2 电子均发布，多跳需合看两引文。比较题取到 72% 与 61%，逐引文审读拒绝未明示的“不一致”，修订删去比较后全文审读判漏答，[调用记录](../docs/workorders/evidence/dr1212-samples/live/冲突.json)。应区分数值差和统计相容性，待修复验证。两轮上限仅约束补查，六题各涉及 4–10 次模型生成调用。

执行 delivery_context.py read 状态 §2（6000 不足改 30000）、索引 §1、entry tasks/054-research-turns.md、read 工具 §5 与 Worker 382–423，context drsamples。证据目录 dr1212-samples，端口探测沙箱内 7、外 0。runner.py live 调用见 live/run.json，实际 exit 1；delivery_summary.py live/run.log --log --exit-code 1 [摘要](../docs/workorders/evidence/dr1212-samples/live/summary.json)。六例逐项核对发布、原文与拒绝记录，未以退出码代替质量判读。

2026-12-12 R5。[主证据](../docs/workorders/evidence/dr1212/)含 baseline、root.json 及各轮 run.json、日志与摘要。执行 delivery_context.py read 状态 §2（6000 不足后增至 30000）、设计索引 §1、entry tasks/054-research-turns.md、outline 讨论稿、read 工具 §5、FR-028、领域 §7 和相关符号行段，context dr1212root。outline 不支持 ledger，改用原命令。验证用 delivery_summary.py tests.xml --exit-code 实际退出码，普通日志加 --log。首次 unit 模拟误用 rows，改回协议 answers 后 unit2 301/301。test_research_followup_provider 覆盖四协议、拒绝非法响应、预算、合并、织女星缺口修正及无支持审读。独立审查复现无关摘录强制引用问题，修复后只接受经审读确认的固定缺口提示；引用登记前复查授权。复审通过。

隔离 PostgreSQL 17.11 [集成复验](../docs/workorders/evidence/dr1212-integration/run4/summary.json) 29/29，无跳过，临时库已清理。test_research_followup 覆盖绑定视图、双轮、合并、重复停止、取消、归档、范围变化、非法决策；test_research_worker 回归历史、空检索、引用和本机模拟 HTTP。S4 补范围变化和无证据反例，S5 保留共享 search 和 permit，无额外框架。实际命令、退出码及前后指纹见 run4。
