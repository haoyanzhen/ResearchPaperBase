# 研究问答首版交付核对

文档版本：v1.4  
更新日期：2026-12-20

**成员端已部署 R28，科研可用性待用户判断。** [联验记录](../workorders/evidence/stream28/REPORT.md) · [原答与逐条引文](../workorders/evidence/stream28/index.html) · [首版四项条件](../../tasks/071-mac-lan-first-release.md#4-四项发布条件)。本轮清单 `dd2f8b76…`，覆盖旧 R18 恢复包的部署状态，继续沿用自由作答策略。

[问号说明](../workorders/evidence/return18/preview.html)仅在支持选档的 E 顾问模式展示。Qwen4-Max 严格档相对自由档，31 题中科学错误从 16 降至 13，错引从 13 降至 9，充分从 15 增至 16。严格档 12 题审读、2 题修订未通过程序校验，均有回答。建议保存脱敏的校验失败原因以便排查。[离线评测](research_agent_retrospective.md)使用固定全文，不能验证成员环境的检索、版本绑定或完整复核。Gemini 续测不影响现有首版验收范围。

## 1. 成员如何使用

1. 发布项目知识版本后，在「研究会话」创建会话。空版本可以提问，检索为空时须查看说明并明确确认才能无证据继续。没有已发布版本时不能创建。
2. 选择已测试且支持上下文计数的模型。服务端已启用顾问式 E 时可选自由或严格。提问、取消、断线重连均保留原轮次。失败或取消的片段不作为后续回答上下文。
3. 追问前，点击输入区的「去确认第 N 轮」，按实际内容确认历史问题的资料分类，包括失败和取消轮次的提问。私人问题还需项目允许 Agent 读取。分类请求失败可重读，草稿保留。重放丢失的请求回执沿用原命令。
4. 「本轮依据」默认跟随最新一轮，可切换历史轮次。向量与词项表示选入上下文的命中来源，图谱表示附有同版路径。图谱不额外给整篇论文加分。空记录不推断命中方式。点击来源核对原文、位置、原版本论文或资料，按需打开原版图谱查看节点和关系，或下载有权读取的原版文件。关闭引用后保留选中轮次。
5. 发布新版后可继续原会话。新问题用受理时的最新版。正在生成的内容与历史引用仍指向各自原版。定位校验只证明原文位置匹配，论断是否成立需结合原文判断。

## 2. Linux 成员环境的独立研究 Worker

沿用[成员站点](../workorders/evidence/linux-member-1212/app/OPERATIONS.md)的独立 Unix socket 数据库和已迁移目录。12 月 12 日的归档打包脚本只包含 Web 端文件和后端。新候选已按原相对路径装入 [Worker 脚本](../../scripts/run_member_research.py)、embedding-runtime 的 worker.py、pyproject.toml、uv.lock，以及[用户服务模板](../../deploy/rpb-member-research.service)。后端使用与工作台相同的 Python 3.14 环境。E5 使用独立的 Python 3.11 环境与已校验的本地权重，发布和问答使用相同模型与运行时指纹。

升级时已运行检查模式。使用下列命令可复查同一安装。

```sh
root="$HOME/.local/share/rpb-member-1212"
cd "$root/app/repo"
export PYTHONPATH="$PWD/backend/src"
export RPB_EMBEDDING_PYTHON="$PWD/embedding-runtime/.venv/bin/python"
export RPB_EMBEDDING_MODEL_DIR="$root/models/multilingual-e5-base"
"$root/venv/bin/python" scripts/run_member_research.py --root "$root" --database rpb_test_linux_member_1212 --mode check
```

检查模式读取当前安装的 private/db.env 和 private/llm-demo.key，检查私有目录、数据库身份、迁移、pgvector 和离线 E5。不会领取任务或请求生成模型。不要把私有文件打入交付包。服务启动前用当前站点的用户账号确认模型配置、授权与费用。一次执行用 once，会处理一项研究队列工作或过期回收，处理完成不保证回答成功。持续执行用 serve，收到停止信号后不再领取下一项。把模板安装到用户 systemd 目录前核对路径和数据库服务名，重载后启动 rpb-member-research.service。停止时使用同名用户服务的 stop 命令，不修改会话或知识版本。

API 受理时冻结策略。默认 B 保持不变，E 需要服务端有效费率、上限及显式 advisory 配置，见[选档规则](../design/06-04_research_routing.md)。本次 Linux 两个 Worker 用 RPB_MEMBER_QWEN=1 显式启用[本机 Qwen 适配](../../backend/src/rpb/adapters/research_local.py)，校验版本、模型、根目录、计数及上下文上限。独立研究 Worker 默认使用[正式计数适配](../../backend/src/rpb/adapters/research_capacity.py)。连接测试成功不保证精确计数可用。合成评测中的专用适配器和 Mac 回环地址不会自动在 Linux 生效。API 新增可选 retrieval_sources，严格拒绝未知响应字段的旧客户端应与 API 同步更新。

## 3. 研究问答联验

| 项目 | 本轮实测与边界 |
|---|---|
| [FR-028](../design/01_functional_requirements.md#fr-028-graph-rag-对话式研究) 正文 | Linux 成员 B 对有证据的自由回答按完整段落发布。Mac Chrome 首题由 209 字增至 424 字，重载后可恢复。单段可能到结尾才显示。计费 E 完成所选档位的步骤并结算回执后分段，未审核草稿不展示。 |
| 取消与权限 | 跨版取消留下 94 字未采纳片段。临时 PostgreSQL 覆盖生成中撤权、任务与输出越权、空检索确认和发布故障。见[隔离库结果](../workorders/evidence/stream28/storagefinal/tests.xml.json)。 |
| 版本与科研 | V1 提问和两次追问，V2 在同一会话续答。引用能回到受理版，也要检查原文是否真的支持结论。例如追问把 Vega 测量归给了 GRAVITY。 |

## 4. 试用版交付边界

按 [Task071](../../tasks/071-mac-lan-first-release.md) 分开核对安装、流程、原文和恢复。干净实例复用 Linux 既有运行依赖，主项目在升级后的隔离站点运行。双源检索与筛选单独验证，未另发第三版。V1 与 V2 来自同一课题的公开摘要 TXT 和 PDF 选页。实际综述校订、恢复和用户签收状态以[本轮证据](../workorders/evidence/stream28/REPORT.md)为准。

FR-029 输出偏好及 FR-030 消息编辑、删除、失败片段采纳、总结和导出属于 P1。它们不阻塞 FR-028 首版，综述完成稿下载仍按 Task071 验收。
