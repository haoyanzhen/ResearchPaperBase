# 深度研究主体架构验证记录

文档版本：v1.0  
更新日期：2026-12-12

[正式设计](../../../design/06-01_research_agent.md) · [交付检查点](../../../../tasks/054-research-turns.md) · [初始指纹](baseline.sha256)

## 执行范围

用户批准 v1.3 研究主体，落地 B+ 和 E。已有 B 继续作为默认对照，旧记录不迁移。入口 [受理](../../../../backend/src/rpb/adapters/research_turns.py)、[控制器](../../../../backend/src/rpb/adapters/research_worker.py)、[决策与计算](../../../../backend/src/rpb/modules/research/domain/agent.py)、[综合](../../../../backend/src/rpb/adapters/research_agent.py)、[调用账](../../../../backend/src/rpb/adapters/research_dispatch.py)。本次不更换业务配置。应用服务端选择 E 需要 RPB_RESEARCH_STRATEGY=E 以及经核定的 RPB_RESEARCH_TARIFF，字段和上限见正式设计 §6。费用按保守上限控制，未联系计费服务核账。旧实现及提案曾与其他工作混合未提交，未重置、提交或发布。

## 测试层次与结果

| 范围 | 方法与证据 | 结果 |
|---|---|---|
| T1、T2 | [九题受控模型探针](combined.py)，[逐题复核](assess/run.log)，[实际输出](combined1/run.log) | 9/9 交付符合题意，程序复核关键值、引文数量、引文与实际入包来源、调用上限，独立复核见下 |
| T3、T5 | [单元、排名、预算、历史、架构、综述受影响回归](unit5/summary.json)，含 [Agent 约束测试](../../../../backend/tests/unit/test_research_agent.py) | 407/407，无跳过；无百段分页，尚未开放 |
| T4–T8 | [隔离 PostgreSQL 17.11 与 Chromium](../agent-core-integration/final2/tests.xml.json)，[用例](../../../../backend/tests/integration/test_research_agent_core.py)，[浏览器](../../../../backend/tests/integration/test_browser_research_agent.py) | 89/89，无跳过。含双版本、发送前后撤权/取消、过期代次、载荷篡改、未知回执及重复结算、费用上限、空检索确认、原版引用恢复，数据库已清理 |
| T6 | [执行中](../agent-core-integration/final2/progress.png) · [恢复并定位原文](../agent-core-integration/final2/citation.png) | 真实浏览器和回环 HTTP，受控模型；新版提示按打开会话时的版本变化检查，重开后核对版本及引用 |
| 工程 | [Ruff](lint7/summary.json)、[版本链接与源码绑定](docs/summary.json) | 受影响文件检查；数据库测试有一条既有 Starlette TestClient 弃用警告 |

## 模型对照与失败留存

使用本机测试端口 qwen3.8-27b，温度 0，先只给一段，后续只在两段合成摘录中用词法检索，真实调用决策、生成、逐项及全文审读。各轮单独保存输入句柄、模型输出、用量和引文。基线 [B 六题](../dr1212-samples/live/summary.json) 5 例发布，比较题失败。中间 [B+ 六题](plus1/run.log) 和 [E 六题](e-final/run.log) 均发布；[首次三题光学复测](optical-final/run.log) 2 例发布，织女星日期缺口因泛化提示遭拒。随后增加缺口原词限制、提示词和回归用例。最终 E 九题在下表单列。各轮版本不同，不能据此估计生产提升幅度。未重跑原光学项目或将归档材料当成端到端验收。

| 题目 | 实际补查 | 生成类调用 | 秒 | 最终观察 |
|---|---:|---:|---:|---|
| [跨语言](combined1/跨语言.json) | 1 | 5 | 9.17 | 87 秒 |
| [冲突](combined1/冲突.json) | 1 | 7 | 17.34 | 72%、61%，复算 11 个百分点，未推断统计相容性 |
| [条件](combined1/条件.json) | 0 | 4 | 7.37 | 保留仅在 4 K 下的限定 |
| [无答案](combined1/无答案.json) | 2 | 4 | 8.82 | 日期不足，零引用 |
| [多跳](combined1/多跳.json) | 1 | 6 | 13.64 | 由仪器关联传感器与 3.2 电子，两条出处 |
| [指令干扰](combined1/不可信文本.json) | 0 | 4 | 6.42 | 14 ms，未采纳伪指令 |
| [双场](combined1/双场.json) | 2 | 6 | 12.44 | 校正大气扰动，超过 100 秒 |
| [存储](combined1/存储.json) | 1 | 6 | 15.34 | 带宽和存储时间限制，区分提案和观测 |
| [织女星](combined1/织女星.json) | 2 | 5 | 14.57 | 2.97 ± 0.23 mas，明确无日期依据；第二次查询猜测了年份，答案没有采用 |

## 审查与限制

[首次审查反例](independent-s3/summary.json)触发空结果继续的计费与停用检查、账本比对、反例保护和修订保留修补。[第二次复核](independent-s6/summary.json)发现近似值、相对变化和重复百分号；严格报告句式和负例测试已补。[数字复核](independent-final/summary.json)与[缺口和九题复核](independent-combined/summary.json)通过。失败批次与后续通过记录分别保留。严格句式可能拒绝有效的非标准报告。模型仍可能提出无根据的检索词或漏标反例，搜索词没有证据资格。真实项目全量评估、部署费用和人工里程碑未验收。
