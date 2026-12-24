# DeepSeek Flash 与 Qwen 同稿审核

版本 v1.0　2026-12-22

[逐条对照及原始文件](index.html) · [Qwen 原案例](../replay31/REPORT.md) · [DeepSeek 调用记录](trial/run.log)

在同一个光学干涉案例中，DeepSeek 正常结束了两次审核，但对相同星等证据给出了相反结论。建议保留原文和审核意见供用户判断。单个案例无法给出模型的总体错误率，也无法区分模型与服务端约束解码对这次差异的贡献。

| 任务 | 输入 token | 输出 token | 请求秒数 | 结果 |
| --- | ---: | ---: | ---: | --- |
| Qwen 写作 | 5082 | 387 | 8.18 | 4 段 |
| Qwen 审 Qwen 稿 | 4618 | 8192 | 173.26 | 截断，未完成第一条意见 |
| DeepSeek 审 Qwen 稿 | 4404 | 564 | 4.724 | 4 条 |
| DeepSeek 写作 | 4858 | 481 | 4.392 | 5 段 |
| DeepSeek 审 DeepSeek 稿 | 4578 | 679 | 5.378 | 5 条 |

## 对照边界

复用 [replay31](../replay31/index.html) 的写作和审核消息，含两份材料的 79 段原文。固定组审核的是上轮回放草稿。自写组用同样的写作输入，按 V29 的 assessment_context 重新组装自审输入。使用既有接口名 deepseek-flash，项目展示名 deepseek-flash-1214。服务返回 deepseek-flash，未提供可独立核实的版本号。原模型用 reasoning_effort=none，DeepSeek 用 thinking.type=disabled。两侧均设置温度 0、JSON object、流式输出和 8192 上限。分别采用供应商的 token 统计。每项只调用一次。Qwen 时间取上轮本机服务日志，DeepSeek 计外部网络请求到接收流结束，含连接时间。自写组共 9.77 秒，不含检索、存储和界面操作。

[同稿审核](fixed/output.txt)的第一条称星等数值小于 10 对应更暗，与 P18 法文中 les plus brillants 相反。[自审](self/output.txt)却正确建议写成“亮于 10 等（星等数值小于 10）”。[生成稿](write/output.txt)已写明光子噪声，自审仍误报这一点。自审也发现第 2 段把技术使观测成为可能改写成仪器使技术成为可能，值得修订。意见数量不能代表纠错数量。

## 验证

[实验脚本](experiment.py)使用已有的凭据读取器，不保存密钥和鉴权头。请求和回复均保留在 fixed、write、self。校验覆盖原始消息、原文一致性、写作与审核结构、引用标签是否存在、[SSE 拼接及用量](report/run.log)。没有重跑检索或写入项目，不代表完整应用验收。S3 独立复核的本机记录在 /private/tmp/flash32ind。逐条评语是对本例材料的复核，不是科研签收。
