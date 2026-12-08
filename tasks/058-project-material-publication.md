# K3 项目资料发布与综述回源

版本 v1.39，2026-12-08。

## 8. 交付检查点

YAML/YML 接续 PP-G02d。格式、跨后缀判重与历史回源证据见 [task062](062-construction-format-retrieval-publication.md#8-顺序交付检查点)。

### Python 源文件静态读取、发布与回源（2026-12-08）

S1 · 用户验收 Notebook 并要求继续。Notebook 切片已提交 `03465514`，复用原隔离联验和独立复审，核对 18 项候选指纹、实际 60 路径提交树和空暂存区。提交时 04-01 限定为两段范围描述及版本，验证了实际提交候选的契约。 [提交核验](../docs/workorders/evidence/task058_material/accept-notebook-dec08/commit-local.summary.json) · [暂存契约](../docs/workorders/evidence/task058_material/accept-notebook-dec08/staged-contract.summary.json)

本轮按 PP-G02g 接入 `.py` 源文件。验收范围为上传、静态准备、人工确认、版本发布、显式重导和综述历史引用。 [定向读取](../docs/workorders/evidence/task058_material/python-dec08/root-reader.json)

| 需求 | 场景与用例 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 接收与准备 | `test_material_python.py`、`test_supplement_upload.py`、`test_python_material.py` 覆盖 UTF-8/BOM、编码声明、非法编码、非文本、空正文、整份 CSV/TSV 伪装、上传限额及失败无登记，核对幂等回执与原件鉴权。 |
| T-K3.3 / FR-022、023 · 资料身份 | 同标题异源码须改名，Python 和 TXT 同名可独立确认。同批重复只发布一个成员。 |
| T-K3.4 / FR-024、025 · 静态正文及分析 | 保留换行、缩进、注释和字符范围。`test_browser_txt_analysis_draft_and_publication[py]` 核对模型替身收到的源码，源码保持未执行。 |
| T-K3.5–6 / FR-026、033 · 发布及按版回源 | `test_browser_material_publication_review[py]` 覆盖源文件确认、版本发布、移除、显式重导、历史综述引用、同字节原件及错版和缺件反馈。 |

S2 · 234 项后端定向单测、前端生产构建、契约检查与 18 项契约单测通过。静态解码使用 Python 标准库的文件头识别，原件保留上传字节。 [后端回归](../docs/workorders/evidence/task058_material/python-dec08/unit-first.summary.json) · [生产构建](../docs/workorders/evidence/task058_material/python-dec08/frontend-build.summary.json) · [契约](../docs/workorders/evidence/task058_material/python-dec08/contracts.summary.json)

S3–S5 · 独立审查发现，整表识别会误拒由元组赋值、函数调用和注释构成的合法源码。修复后仅在整表形态重叠时有限读取前部完整行，按静态语法证据判断，裸逗号字段仍返回 415。编码校验排除了 IDNA 与转义转换编码，保留声明编码、换行及原附件字节。 [初始反例](../docs/workorders/evidence/task058_material/python-dec08/independent/probe.summary.json) · [编码复核](../docs/workorders/evidence/task058_material/python-dec08/independent/codec-probe.summary.json) · [独立探针复验](../docs/workorders/evidence/task058_material/python-dec08/independent/final-probes.summary.json)

S6 · 完整受影响资料链路隔离回归 58/58。修复 Python 专属的编码与形态分支后，244 项定向单测与 3 项 Python 隔离 PostgreSQL／Chromium 专项通过，临时数据库已关闭清理。前端单测 82/82、生产构建、相关模块类型检查、契约检查与 18 项契约单测通过。全仓架构检查的 8 项既有违规在 `03465514` 复现。 [资料链路回归](../docs/workorders/evidence/task058_material/python-dec08/storage-regression.summary.json) · [最终定向单测](../docs/workorders/evidence/task058_material/python-dec08/unit-final.summary.json) · [Python 专项隔离联验](../docs/workorders/evidence/task058_material/python-dec08/storage-final.summary.json) · [最终静态及契约检查](../docs/workorders/evidence/task058_material/python-dec08/static-final.summary.json) · [架构基线对照](../docs/workorders/evidence/task058_material/python-dec08/architecture-delta.summary.json)

最终独立复审通过 88 项单测、3 项隔离联验和专项探针，13 个文件的指纹与交付候选及工作区一致。独立测试数据库已关闭清理，无待修发现。 [独立联验](../docs/workorders/evidence/task058_material/python-dec08/independent/integration-final.summary.json) · [独立单测](../docs/workorders/evidence/task058_material/python-dec08/independent/units-final.summary.json) · [独立收尾核验](../docs/workorders/evidence/task058_material/python-dec08/independent/closeout-review.summary.json)

S7 · Python 源文件工程收口。2026-12-08 用户确认“可以，通过验收并进行git提交”。验收场景为上传含编码声明、注释和缩进的源码，确认静态正文及资料分析后发布并从综述打开引文。移除与显式重导后，旧综述仍可按其资料版本定位引文及下载原附件。歧义识别按 04-02 限定在前 16,384 字符内的完整行。 [最终候选](../docs/workorders/evidence/task058_material/python-dec08/source-delivery.json)

### Jupyter Notebook 资料静态读取、发布与回源（2026-12-08）

S1 · 用户验收 JSON 与 TOML 并要求提交后继续实现项目。已创建本地提交 `6b30a500`，核对 18 个已审产物指纹、80 个暂存路径及实际提交树，暂存区为空。04-01 混合文档只提交两段已验收规范并核对暂存契约。复用先前独立审查和业务回归。 [本地提交核验](../docs/workorders/evidence/task058_material/accept-structured-dec08/commit-local.summary.json) · [暂存契约](../docs/workorders/evidence/task058_material/accept-structured-dec08/staged-contract.summary.json)

本轮独立交付 PP-G02f。接入 Jupyter Notebook 4.x 的 `.ipynb`，验收实际上传、可用静态正文、人工分析确认、发布、显式重导及历史综述回源。其他格式仍按 PP-G02 跟踪。 [本轮定向读取](../docs/workorders/evidence/task058_material/notebook-dec08/root-reader.json)

| 需求 | 场景与用例 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 接收及准备 | `test_material_notebook.py`、`test_supplement_upload.py`、`test_notebook_material.py` 覆盖 UTF-8/BOM、字节限额、JSON 深度与结构预算、不合结构/编码、CSV/TSV 伪装、失败无登记、幂等及暂存附件鉴权。仅含图片或空单元格的有效 Notebook 在准备阶段失败。 |
| T-K3.3 / FR-022、023 · 资料身份 | 同一 Notebook 格式组判重。同标题不同正文拒绝确认；同标题的 JSON 与 Notebook 独立确认。同批重复只发布一个成员。 |
| T-K3.4 / FR-024、025 · 静态提取与人工分析 | 按单元格顺序保留 Markdown、代码和原始文本，逐项标注已保存的文本输出及未执行状态，省略富媒体与附件并明确提示。`test_browser_txt_analysis_draft_and_publication[ipynb]` 核对模型替身收到的正文及人工分析确认。 |
| T-K3.5–6 / FR-026、033 · 发布与历史回源 | `test_browser_material_publication_review[ipynb]` 核对固定文件、内部单元格范围与公开 `text_range`、旧版引用及同字节附件、错版与缺件反馈、移除和显式重导。 |

S2 · 后端定向单测 208 项、Notebook 专项隔离 3 项、前端单测 82 项、契约 18 项通过。测试库在临时 Unix socket 上运行并清理。 [后端定向回归](../docs/workorders/evidence/task058_material/notebook-dec08/unit-first.summary.json) · [Notebook 专项](../docs/workorders/evidence/task058_material/notebook-dec08/storage-candidate.summary.json) · [前端构建](../docs/workorders/evidence/task058_material/notebook-dec08/frontend-build.summary.json)

S3–S5 · 独立探针发现合法的超长元数据整数和自定义流名称被拒、小数误作正文，以及空错误通过合成冒号变成可用正文。修复后数字保持非字符串标记，具名文本流照常保留，只有实际有可打印字符的错误字段才生成分隔标点。省略说明单列为准备提示。浏览器复验两份仅因省略附件不同的同名 Notebook 仍判重，内部单元格范围保存在资料修订、由公开读取过滤。 [初次结构反例](../docs/workorders/evidence/task058_material/notebook-dec08/independent/typed-output.summary.json) · [最终独立反例复验](../docs/workorders/evidence/task058_material/notebook-dec08/independent/final-probes.summary.json)

S6 · 受影响资料链路隔离回归 55/55。结构修复后另跑 JSON、TOML 与 Notebook 的隔离回归 9/9，最终 Notebook 边界补单元回归 216/216。前端单测 82/82、Playwright 2/2、生产构建和契约 18/18 均通过。新解析模块的类型检查通过。两处既有集成适配器的 12 项严格类型报错与全仓架构的 8 项违规在 `6b30a500` 复现。 [资料链路回归](../docs/workorders/evidence/task058_material/notebook-dec08/storage-regression.summary.json) · [结构化资料复验](../docs/workorders/evidence/task058_material/notebook-dec08/storage-structured-final.summary.json) · [最终后端单测](../docs/workorders/evidence/task058_material/notebook-dec08/unit-verified.summary.json) · [类型基线对照](../docs/workorders/evidence/task058_material/notebook-dec08/baseline-types-compare.summary.json) · [架构基线对照](../docs/workorders/evidence/task058_material/notebook-dec08/architecture-delta.summary.json)

S6 · 最终候选的 3 项 Notebook 隔离 PostgreSQL／Chromium 联验通过，独立复审另有 3 项隔离用例、117 项单测和四项独立探针通过。两批数据库均已关闭并清理。18 个文件的指纹与独立复审及工作区一致，复审无待修问题。 [最终联验](../docs/workorders/evidence/task058_material/notebook-dec08/storage-notebook-final.summary.json) · [独立联验](../docs/workorders/evidence/task058_material/notebook-dec08/independent/storage-final.summary.json) · [独立单测](../docs/workorders/evidence/task058_material/notebook-dec08/independent/units-final.summary.json) · [候选指纹一致性](../docs/workorders/evidence/task058_material/notebook-dec08/verified-files.summary.json)

S7 · Notebook 4.x 工程收口。2026-12-08 用户在核对代码单元的入库和引用后确认“ok，通过验收，继续”。验收场景在隔离 Project 上传含 Markdown、代码、已保存输出和富媒体附件的 `.ipynb`，核对静态正文与省略提示，人工确认分析后发布并从综述打开原引用。移除并显式重导后，旧综述仍可按版本定位相同原句、下载同字节附件。模型和嵌入使用测试替身。 [最终候选指纹](../docs/workorders/evidence/task058_material/notebook-dec08/source-delivery.json) · [收尾定向读取](../docs/workorders/evidence/task058_material/notebook-dec08/closeout-reader.json)

### TOML 资料校验、发布与回源（2026-12-08）

S1 · 本轮用户指令“继续推进K3”。按 PP-G02e 接入 `.toml`，沿用 K3 资料发布与历史回源的逐格式里程碑。JSON 仍待人工验收，入场工作区的 14 个文件均匹配最终 JSON 指纹，并单独封存。 [JSON 基线核验](../docs/workorders/evidence/task058_material/toml-dec08/json-baseline-final.summary.json) · [JSON 独立候选指纹](../docs/workorders/evidence/task058_material/json-dec05/source-delivery.json) · [任务入口](../docs/workorders/evidence/task058_material/toml-dec08/root-entry.json) · [定向阅读记录](../docs/workorders/evidence/task058_material/toml-dec08/root-reader.json)

| 需求 | 验证场景与入口 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 受理与准备 | `test_material_toml.py`、`test_supplement_upload.py`、`test_toml_material.py` 覆盖 TOML 表和键值、BOM、无可用正文、错误语法和编码、结构及传输限额、表格伪装、失败无登记、鉴权和幂等。 |
| T-K3.3 / FR-022、023 · 资料身份 | 同批同标题同正文仅发布一个资产。同格式异正文须改名，TOML 与 TXT、JSON 同名可独立确认。 |
| T-K3.4 / FR-024、025 · 固定正文与轻量分析 | 保留键值写法、注释、换行、Unicode 字符范围及字节，路径和 URL 按字面读取。`test_browser_txt_analysis_draft_and_publication[toml]` 验证模型替身取得原文，分析可编辑并经人工确认才可发布。 |
| T-K3.5–6 / FR-026、033 · 发布、重导与回源 | `test_browser_material_publication_review[toml]` 验证初次入版、移除后显式重导、旧版引用范围及同一附件、错误版本和缺件反馈。 |

S2 · 接入 Python 标准库的 TOML 静态校验，先限制点分键、嵌套和结构符号数量。保留原始字节，以解码后的原文作为正文。复用暂存、确认、发布与历史原件读取。后端定向回归 192 项通过，TOML 隔离集成含 Chromium 3 项通过。原临时 PostgreSQL 目录缺失初始化文件，重建 PostgreSQL 17.11 和 pgvector 临时运行目录后完成验证。测试库仅使用临时 Unix socket，执行后停止并清理；分析和嵌入使用替身。 [后端回归](../docs/workorders/evidence/task058_material/toml-dec08/unit-regression.summary.json) · [TOML 隔离联验](../docs/workorders/evidence/task058_material/toml-dec08/storage-toml-local.summary.json) · [隔离运行日志](../docs/workorders/evidence/task058_material/toml-dec08/storage-toml-local.log)

S3、S4 · 独立审查发现超限合法 TOML 若恰好呈定列 CSV 形状，会误返回 415。结构预算异常现直接返回 422，普通语法失败再检查 CSV/TSV。补充预算内合法同形文件和超限同形文件的单元与正式 HTTP 用例，保留普通 CSV/TSV 的 415 样本。资料身份及关联删改沿当前确认和发布事务，有历史附件对照、重复来源、排队重导冲突、错版及缺失对象用例。 [独立反例](../docs/workorders/evidence/task058_material/toml-dec08/independent/probe.summary.json) · [反例修复复验](../docs/workorders/evidence/task058_material/toml-dec08/independent/probe-S6.summary.json)

S5 · 共用 JSON 与 TOML 的解码、语法校验和上传错误归类，TOML 专有的解析预算在适配器内维护。现有文件存储与知识版本事务直接复用，源码和测试通过格式与类型检查。

S6 · 最终独立复审报告无待修发现，94 项定向单元及 3 项隔离集成通过，文件与网络访问禁用时也可静态解析引用字段。18 个文件与工作区和交付指纹一致。主代理最终单元 193 项、前端单元 82 项、Playwright 2 项、契约单测 18 项全部通过。OpenAPI 仅在两处响应枚举加入 `toml`，另有两处相应描述更新；封闭枚举客户端需要识别新值。全仓架构检查仍报告基线的八项 `published_papers.py` 违规。 [独立阅读规程](../docs/workorders/evidence/task058_material/toml-dec08/independent/recipe.json) · [独立复验](../docs/workorders/evidence/task058_material/toml-dec08/independent/storage-S6.summary.json) · [定向单元](../docs/workorders/evidence/task058_material/toml-dec08/unit-verified.summary.json) · [生产构建](../docs/workorders/evidence/task058_material/toml-dec08/frontend-build.summary.json) · [契约差分](../docs/workorders/evidence/task058_material/toml-dec08/contract-delta.summary.json) · [审查指纹一致性](../docs/workorders/evidence/task058_material/toml-dec08/reviewed-baseline.summary.json)

S6 · 最终受影响格式隔离回归 52/52。日志确认临时 PostgreSQL 已停止且目录已清理。JUnit 和完整日志由 `delivery_summary.py` 通过实际退出码汇总。 [隔离回归摘要](../docs/workorders/evidence/task058_material/toml-dec08/storage-final.summary.json) · [完整运行日志](../docs/workorders/evidence/task058_material/toml-dec08/storage-final.log) · [架构基线对照](../docs/workorders/evidence/task058_material/toml-dec08/architecture-final.summary.json)

S7 · TOML 工程收口。验收场景为在隔离项目选择 `.toml` 上传，确认资料及分析后发布，从综述引用跳回该版原句和原附件，再移除并显式重导，核对旧引用与新资料修订同时可用。TOML 和 JSON 的候选边界与证据分别固定。完整 K3 格式、真实资料 Provider 及既有 `/capabilities` 运行缺项继续开放。 [最终候选指纹](../docs/workorders/evidence/task058_material/toml-dec08/source-delivery.json)

2026-12-08 人工验收 · 用户回复“ok，通过验收，进行git提交，然后继续实现项目”，并明确补充“JSON 和 TOML 一并验收，提交两个切片”。接受 PP-G02 的 JSON 与 TOML 两个格式路径。复用与原审查基线一致的独立复验和隔离业务证据。提交前通过精确范围核对保留混合工作区的其他任务。 [提交前候选核验](../docs/workorders/evidence/task058_material/accept-structured-dec08/candidate-proof.summary.json)

### JSON 资料校验、发布与回源（2026-12-05）

S1 · 用户验收 HTML/HTM 并要求先提交，再继续推进 K3。已提交 `10f39a4f`，核对 28 个候选指纹、原有验证和独立审查，按 77 个限定路径核对暂存树和提交结果。本轮按 PP-G02、06 A08.4 与 04-02 §4.2 接入 UTF-8 JSON，验收从结构校验到正文分析、发布、移除后重导和历史综述回源。[HTML/HTM 暂存核验](../docs/workorders/evidence/task058_material/json-dec05/html-staged.summary.json) · [HTML/HTM 契约核验](../docs/workorders/evidence/task058_material/json-dec05/html-contract.summary.json) · [本轮定向阅读](../docs/workorders/evidence/task058_material/json-dec05/root-reader.json)。

| 需求 | 可观察结果与验证入口 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 受理与准备 | `test_material_json.py` 与 `test_json_material.py` 覆盖对象、数组和顶层标量、BOM、换行、控制字符、坏语法、深度上限、CSV/TSV 伪装、失败无登记、幂等和越权。上传文件及整体流的大小限制由 multipart 用例覆盖。 |
| T-K3.3 / FR-022、023 · 同组去重 | 同标题同 JSON 正文只发布一个资产，同组异正文须改名，JSON 与 TXT 同名仍可独立确认。 |
| T-K3.4 / FR-024、025 · 固定正文和分析 | 原文保留数字写法、键顺序、重复键及字符偏移，外部引用保持原样。浏览器分析以替身观察收到的精确正文，并核对人工修改和确认门槛。 |
| T-K3.5–6 / FR-026、033 · 发布、移除和引用 | `test_browser_material_publication_review[json]` 覆盖发布、显式重导、历史原件、知识版本绑定、字面回源与附件头。 |

S2、S4–S5 · 使用标准库校验语法及数字词法，深度固定为 256 层。上传、准备、分析输入和入库沿固定原文验证。独立探针发现 JSON 字符串中合法的原样 DEL 与 C1 按原文本组的二进制规则被误拒，已调整为按 JSON 自身语法校验，并用原样 Unicode 反例、准备正文和原件附件回归。跨格式幂等使用两种格式都能接收的相同字节，单独验证 TXT 仍按既有规则拒绝对应控制字符。JSON 无新增运行依赖。

S3、S6 独立复验 · 最终候选 14 个文件逐一匹配，解析及 multipart 104/104，阻断文件与网络访问的外部引用探针 1/1，隔离 PostgreSQL 与 Chromium 4/4。涵盖大数字、重复键、原样 Unicode、同名跨格式组、标量重导和旧版附件。数据库已停止并清理，无待修发现。[独立阅读规程](../docs/workorders/evidence/task058_material/json-dec05/independent-recipe.json) · [独立解析与接收](../docs/workorders/evidence/task058_material/json-dec05/independent-unit.summary.json) · [独立隔离集成](../docs/workorders/evidence/task058_material/json-dec05/independent-storage-final.summary.json)。

S6 · 最终隔离 PostgreSQL 17.11、pgvector 和 Chromium 49/49，后端定向单测 177/177、前端单测 82/82、Playwright 2/2，前端生产构建、Ruff、相关模块 mypy 和契约检查通过。实际退出码由 `delivery_summary.py` 汇总，隔离数据库已停机并清理。分析与嵌入使用替身。全仓架构检查在当前候选和基线 `10f39a4f` 都报告 `published_papers.py` 的 8 项既有违规，输出逐字一致。[隔离集成](../docs/workorders/evidence/task058_material/json-dec05/storage-final.summary.json) · [后端定向单测](../docs/workorders/evidence/task058_material/json-dec05/unit-first.summary.json) · [契约定向检查](../docs/workorders/evidence/task058_material/json-dec05/contract-final.summary.json) · [架构对照](../docs/workorders/evidence/task058_material/json-dec05/arch-same.summary.json) · [最终源码指纹](../docs/workorders/evidence/task058_material/json-dec05/source-delivery.json)。

S7 · 工程收口。2026-12-08 用户明确将本 JSON 切片与 TOML 一并验收。其余资料格式由 PP-G02 跟踪。

### HTML 资料静态提取、发布与回源（2026-12-05）

S1 · 用户验收 RST 并要求先提交、继续推进 K3。已将 RST 切片提交为 `b89089dd`，核对 13 个候选交付指纹、有效原验证和暂存契约，按范围选择性暂存 58 个文件并核对提交树及空暂存区。此次按 PP-G02、06 A08.4 与 04-02 §4.2 接入 `.html` 和 `.htm`。验收范围是静态正文提取、以固定正文分析和发布、按历史版本回源及下载原始附件。[RST 暂存核验](../docs/workorders/evidence/task058_material/html-dec05/rst-staged.summary.json) · [RST 暂存契约](../docs/workorders/evidence/task058_material/html-dec05/rst-contract.summary.json) · [本轮阅读规程](../docs/workorders/evidence/task058_material/html-dec05/root-recipe.json)。

| 需求 | 可观察结果与验证入口 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 受理与准备 | `test_html_material.py` 覆盖扩展名大小写、UTF-8、伪装 CSV/TSV 或 SVG、坏数据、无副作用、幂等、原件和越权。上传合规但无可见正文时准备失败。 |
| T-K3.3 / FR-022、023 · 同组去重 | HTML/HTM 同组。同标题同提取正文只发布一次，异正文必须改名，与静态纯文本组同名可并存。自动重导按组，显式选择保留原确认规则。 |
| T-K3.4 / FR-024、025 · 静态正文和分析 | `test_material_html.py` 验证 HTML5 省略标签、实体、可见段落、关闭的对话框和折叠内容、无脚本或资源访问以及固定文本范围。分析浏览器测试检验送往替身模型的精确正文及人工确认。 |
| T-K3.5–6 / FR-026、033 · 发布、移除和回源 | 浏览器验证 HTML 原件安全下载、不同扩展名重导、历史成员和原始字节、引用偏移和缺件失败。 |

S2、S4–S5 · 采用 `tinyhtml5` 解析 HTML5 树，固定 UTF-8 输入流并保留原件字节。只记录提取正文的偏移，样式表、外链和嵌入资源均不加载。HTML/HTM 同组，布局标记不同而提取正文相同的样本判重。上传鉴权和格式检查仍在登记前完成，通过组成层注入解析检查，避免 HTTP 层依赖适配器。已清除资料上传入口在 RST 基线中的越层依赖；全仓架构检查仍报告 `published_papers.py` 的 8 项既有依赖违规。[架构差异](../docs/workorders/evidence/task058_material/html-dec05/arch-comparison.summary.json)。

S3 独立审查 · 初审复现全文件 CSV 含 HTML 字段绕过，以及隐式结束标签、折叠和根隐藏误判。修复后按最终 28 个候选指纹独立复验，解析、multipart 与离线 Chromium 对照 86/86，隔离持久化探针 3/3。覆盖 HTML/HTM 同组、与 TXT 同名独立存储、按组匹配已移除资料以及版本和安全附件；无待修发现。[独立读取规程](../docs/workorders/evidence/task058_material/html-dec05/independent-recipe.json) · [独立可见性与接收](../docs/workorders/evidence/task058_material/html-dec05/independent-unit-final.summary.json) · [独立持久化](../docs/workorders/evidence/task058_material/html-dec05/independent-storage-final.summary.json)。

S6 · 隔离 PostgreSQL 17.11、pgvector 和 Chromium 主批 46/46，最终源码的 HTML/HTM 专项集成 8/8；后端定向单测 147/147、前端单测 82/82、Playwright 2/2、前端构建、Ruff、相关模块 mypy 和契约检查通过。各批完整输出及实际退出码由 `delivery_summary.py` 汇总。数据库停机并清理，分析与嵌入使用替身。[主批集成](../docs/workorders/evidence/task058_material/html-dec05/storage-first.summary.json) · [最终 HTML/HTM 复验](../docs/workorders/evidence/task058_material/html-dec05/storage-html-final.summary.json) · [单测](../docs/workorders/evidence/task058_material/html-dec05/unit-final.summary.json) · [契约定向检查](../docs/workorders/evidence/task058_material/html-dec05/contract-first.summary.json) · [源码指纹](../docs/workorders/evidence/task058_material/html-dec05/source-candidate.json)。

S7 · 工程收口。2026-12-05 用户明确验收「可以，HTML/HTM 资料切片验收通过。先做 Git 提交，再继续推进 K3。」提交前核对最终 28 个候选指纹、46 项隔离回归、8 项最终集成复验和独立审查证据。 其余资料格式由 PP-G02 跟踪。

### reStructuredText 资料接收、发布与回源（2026-12-05）

S1 · 用户验收 Markdown 并要求先提交再推进 K3。Markdown 已本地提交 `faa7c985`，提交前比对源码快照、相关回归和审查证据，验证暂存树契约，提交后核对树及空暂存区。本轮以该提交为基线，接通 PP-G02、06 A08.4 和 04-02 §4.2 的 `.rst` 静态文本。验收范围包括从上传到浏览器综述回源，再经移除和显式重导核对旧版。

| 需求 | 可观察结果与验证入口 |
| --- | --- |
| T-K3.1–2 / FR-021、023 · 受理与准备 | `test_static_markup_registration_has_distinct_idempotency_and_exact_bytes` 的 RST 用例覆盖大小写扩展名、坏编码和二进制 422、同形 CSV/TSV 和未接通格式 415、失败不登记、幂等、同键跨格式冲突、暂存原件字节和越权拒绝。`test_supplement_upload.py` 核对文件和请求流超限、论文类型拒绝及下放格式检查。 |
| T-K3.3 / FR-022、023 · 正式候选 | 同标题同正文的 RST/TXT 只纳入一个候选并登记来源，同标题异正文拒绝确认。上述 API 用例和 `test_browser_material_publication_review[rst]` 覆盖两条路径。 |
| T-K3.4 / FR-024、025 · 处理与分析 | `test_browser_txt_analysis_draft_and_publication[rst]` 核对 BOM/CRLF 输入的确定正文、包含指令字面保留、模型草稿可调整和人工确认门槛；`test_browser_material_run_no_readable_text[rst]` 核对空正文失败。 |
| T-K3.5–6 / FR-026、033 · 版本与引用 | `test_browser_material_publication_review[rst]` 核对真实数据库版本成员、移除与重导、跨格式重导、历史原件、段落偏移和安全下载。外链资源与原始 HTML 保持字面文本，浏览器不请求外链资源。 |
| FR-023、026 · 文件分类与入库权限 | `text-material-classification.spec.ts` 固定延迟第二份资料详情及分类读取，验证旧分类在切换时消失，保存仍绑定第二份原件及其修订。隔离数据库浏览器用例逐件断言分类结果为公开，核对实际入库确认响应。 |

S2、S4–S5 · 使用 `delivery_context.py entry` 和独立 context `k3-dec05-rst-final-root` 读取 DELIVERY_TOOLS 第 5 节、06 A08.4、04-02 §4.2。沿用固定字节、处理和发布事务，扩展既有格式映射及两个响应枚举。暂存及发布原件采用 `text/x-rst`。以覆盖矩阵复核旧格式回执、排除规则和跨格式重导。隔离复验发现浏览器切换附件后会短暂保留旧分类表单，导致本应公开的合成附件按默认私人保存，在入库确认收到 409。分类表单已绑定原件路径及当前账号，在切换期间隐藏。回归通过延迟详情及分类读取，已在 `faa7c985` 临时副本复现并在修复版通过。[阅读证据](../docs/workorders/evidence/task058_material/rst-dec05/root-reader.json) · [基线复现](../docs/workorders/evidence/task058_material/rst-dec05/browser-baseline.summary.json) · [修复复验](../docs/workorders/evidence/task058_material/rst-dec05/browser-delivery.summary.json)。

S6 · 隔离 PostgreSQL 17.11、pgvector 和 Chromium 38/38，后端定向单测 113/113，前端单测 82/82，Playwright 2/2，构建、Ruff、OpenAPI 结构及定向差异检查均通过。分析与嵌入使用替身；用实际退出码生成 `delivery_summary.py` 摘要。[隔离集成](../docs/workorders/evidence/task058_material/rst-dec05/storage-delivery.summary.json) · [契约差异](../docs/workorders/evidence/task058_material/rst-dec05/contract-directional.summary.json) · [后端单测](../docs/workorders/evidence/task058_material/rst-dec05/unit-rst.summary.json) · [前端单测](../docs/workorders/evidence/task058_material/rst-dec05/frontend-delivery.summary.json) · [源码指纹](../docs/workorders/evidence/task058_material/rst-dec05/source-delivery.json)。

S3、S6 独立复审 · 首轮隔离集成 14/14、上传单测 43/43。分类修复后重新比对 13 个候选文件，生产前端构建、Chromium 重复回归 4/4、三格式真实存储及浏览器复验 6/6 通过，无待修发现。[独立阅读规程](../docs/workorders/evidence/task058_material/rst-dec05/independent-recipe.json) · [独立存储复验](../docs/workorders/evidence/task058_material/rst-dec05/independent-s6-storage.summary.json) · [独立浏览器复验](../docs/workorders/evidence/task058_material/rst-dec05/independent-s6-browser.summary.json)。

S7 · 工程收口。TXT、Markdown、reStructuredText 静态文本组已接通；本轮 reStructuredText 切片待人工验收，工作区保留实现和证据。其余资料格式仍由 PP-G02 跟踪。

2026-12-05 用户明确验收「可以，RST 资料切片验收通过。先做 Git 提交，再继续推进 K3。」本地提交核对 13 个交付指纹、独立复审、有效执行摘要及精确暂存树。[Markdown 提交核验](../docs/workorders/evidence/task058_material/rst-dec05/markdown-commit.json)。

### Markdown 资料接收、发布与回源（2026-12-05）

用户验收 TXT AI 轻量分析并要求先提交，再继续 K3。上一切片已本地提交 `636c0a41`。提交前比较验收源码指纹、46 项隔离回归及 42 项独立证据，核对暂存树契约及业务相关文档投影；提交后校验提交树和空暂存区。本轮沿 PP-G02、06 A08.4 与 04-02 §4.2 接入 Markdown（`.md`），验收场景是从上传，经手动构建和模型替身生成分析草稿，发布后从综述回原段并下载原始附件。运行支持仍限 TXT 和 Markdown 文本资料。

| 需求 | 可观察结果与证据 |
| --- | --- |
| FR-021/023 受理、分期与静态安全 | 公开上传入口按 UTF-8 解码与基础识别，区分原始资料格式；拒绝整份同形 CSV/TSV、无效 UTF-8、二进制与超限数据。Markdown 链接及标记保持字面值。 |
| FR-022/023 组内去重及幂等 | TXT 和 Markdown 同属文本组，同标题同正文只发布一个候选，异正文要求改名。同键不同格式拒绝，已有 TXT 回执兼容。 |
| FR-024/025/026 固定正文、确认和发布 | 保留原文及定位，模型替身只收到冻结正文和经确认的主题，人工确认后发布 Markdown 修订。浏览器及 API 核对暂存和已发布下载类型、原字节及安全响应头。 |
| FR-033 历史证据与权限 | 从 Chromium 综述按版读原段、下载原件，正文链接未产生浏览器请求；跨项目和错版访问拒绝。移除及重导后旧引用仍绑定旧修订。 |

S2、S4–S6 完成。使用 `delivery_context.py entry` 并定向读取 DELIVERY_TOOLS 第 5 节及 06 A08.4。隔离 PostgreSQL 和 Chromium 34/34、后端定向单测 109/109、前端单测 82/82，另核对改名浏览器回归、构建和 Ruff。真实退出码由 `delivery_summary.py` 汇总。兼容性定向检查验证旧 TXT 格式仍在允许域，Markdown 加入两个格式枚举，冻结资料项的既有重导依据已补可选 schema。04-02 日期和对应指纹同步后重验机器契约。[隔离验证](../docs/workorders/evidence/task058_material/markdown-dec05/storage-verified.summary.json) · [后端单测](../docs/workorders/evidence/task058_material/markdown-dec05/unit-final.summary.json) · [前端单测](../docs/workorders/evidence/task058_material/markdown-dec05/frontend-final.summary.json) · [改名浏览器](../docs/workorders/evidence/task058_material/markdown-dec05/browser-rename.summary.json) · [契约检查](../docs/workorders/evidence/task058_material/markdown-dec05/contract-verified.summary.json)。

S3 独立复审 15/15，通过 Markdown → 移除 → TXT 重导、历史原件和 MIME、取消及 TXT 凭证兼容；主批另复验含字面链接的原句定位和无浏览器外链请求。模型和嵌入使用替身。整份内容符合已裁决的 CSV/TSV 形态时，即使扩展名为 `.md` 仍返回 415。S7 已收口，2026-12-05 用户明确验收「可以，Markdown 资料切片验收通过。先做 Git 提交，再继续推进 K3。」提交比较 `636c0a41`、验收源码指纹、34 项隔离回归和独立审查，其他格式沿 PP-G02 跟踪。[独立验证](../docs/workorders/evidence/task058_material/markdown-dec05/independent.summary.json) · [源码快照](../docs/workorders/evidence/task058_material/markdown-dec05/source-delivery.json)。

### TXT 的 AI 轻量分析（2026-12-05）

用户接受显式重导并要求先提交后继续 K3。重导本地提交 `3f2e1a94`。提交前核对验收指纹、40 项隔离回归及独立证据，按精确投影检查暂存树的规范和契约，提交后核对工作树与空暂存区。复用此前有效验证。

本轮授权切片为 **T-K3.4 / FR-025**。目标是在已确认的 TXT 原文上生成重要摘要、项目相关性要点与可选标签，人可以拒绝覆盖、修改、重新生成、确认并发布。同一份草稿在授权撤销、生成失败、超时或取消后保持原有有效内容。此切片保留手工分析与既有发布确认；Agent 元数据生成、其它格式和自动运行仍由原任务跟踪。

| 需求 | 验证场景 |
| --- | --- |
| FR-024/025 绑定确认原文与权限 | 确认处理前拒绝；模型仅收到冻结 TXT 主文件的解码正文和项目主题，上传与当前来源修订在受理、读、派发及提交时核验；隔离探针验证正文错配、授权撤回及并发。 |
| FR-025 结构、可选字段与任务状态 | 四模型协议共用现有传输和预算限制；资料返回必需摘要、相关性数组及可选标签。缺字段、额外标题或业务类型、非法标签与不完整输出不得提交；可重试或人工补全。 |
| FR-017/025 草稿、人工修改与再生成 | 浏览器先查看待确认草稿，编辑后拒绝覆盖并保留人工稿；同一候选忙时不能并发编辑。失败/取消/迟到时保留原分析；替换须绑定候选当前修订和确认范围。 |
| FR-025/026 人工确认、可见状态及发布 | 草稿阶段没有正式知识成员；确认后仍须独立确认入库。发布详情可查看实际版本上的摘要、要点和标签。旧 TXT 手工分析及论文分析回归须通过。 |

S2、S4–S6 已完成。执行 `delivery_context.py entry`、DELIVERY_TOOLS 第 5 节和 FR-025 的定向读取，记录[最终实现快照](../docs/workorders/evidence/task058_material/ai-analysis-dec05/source-final.json)。用 `delivery_summary.py` 按真实退出码汇总隔离 PostgreSQL 与 Chromium 46/46、后端定向单测 107/107、前端单测 82/82。前端构建、静态检查和契约定向兼容核对通过；已有响应新增的分析字段均为可选。[隔离验证](../docs/workorders/evidence/task058_material/ai-analysis-dec05/storage-final.summary.json) · [后端单测](../docs/workorders/evidence/task058_material/ai-analysis-dec05/unit-final.summary.json) · [前端单测](../docs/workorders/evidence/task058_material/ai-analysis-dec05/frontend-first.summary.json) · [契约兼容](../docs/workorders/evidence/task058_material/ai-analysis-dec05/contract-directional.summary.json)。

S3 独立批 42/42。额外反例验证派发后撤权、确认后到发布前撤权、晚到的取消结果及畸形重新生成，确认无旧稿覆盖或越权发布。补验当前发布资料详情的 TypeScript 检查及源码指纹。S7 已收口，2026-12-05 用户明确接受「可以，TXT AI 轻量分析验收通过。先做 Git 提交，再继续推进 K3。」提交前核对 `3f2e1a94`、源码指纹、46 项隔离回归及独立证据。LLM 和嵌入使用测试替身。之前记录的表格生命周期基线失败本轮未重跑。[独立验证](../docs/workorders/evidence/task058_material/ai-analysis-dec05/independent.summary.json) · [资料详情类型检查](../docs/workorders/evidence/task058_material/ai-analysis-dec05/independent-ui-contract.summary.json)。

### 已移除 TXT 的显式重新导入（2026-12-05）

用户明确验收 TXT 关联移除并要求先提交、再实施显式重导。移除于 `22a52ce8` 本地提交。提交前核对暂存区为空、11 个运行时代码及契约文件和验收指纹一致、38 项隔离验证及独立审查有效；运行暂存树的契约与兼容性检查，提交后校验树和暂存区。混合状态文档只提交该里程碑对应段，其他工作区改动保留。旧业务验证按相同指纹复用。

重导以 `22a52ce8` 为基线，沿 FR-023、FR-026、FR-033 和 02-02 §3.3。独立里程碑场景为成功移除后重新上传、提示旧资料、明确确认重导并重新确认处理及分析，发布同一资料身份的新修订，最后按旧版回查原句与附件。对同格式组同归一标题提示已移除资料，改标题时可从成功移除记录显式选择。使用原补充确认投影和移除记录分页。

| 需求 | 可观察结果与证据 |
| --- | --- |
| FR-023 只重导已成功移除的同项目资料 | Chromium 从历史移除列表选择已移除项，按标题自动提示或显式绑定旧身份；分页过滤使用独立游标。无确认、跨项目、伪造目标和旧令牌拒绝。 |
| FR-023 明示同意及争用 | 令牌固定本次上传修订与原移除记录。否决同批互相冲突的重导；排队后先发布的构建获胜，另一 Run 失败，界面可清除已失效的历史选择后重新核对。独立探针覆盖再次移除以后仍拒绝旧排队确认。 |
| FR-026 重建正式内容 | 纯补充构建重新确认处理、分析与入库。新版本复用资料 ID，新建修订、正文、附件与索引；显式改标题仍可保留逻辑身份。 |
| FR-033 历史综述与文件闭包 | 移除时的空版不含该资料；新稿原件只能从新版本下载，旧引文和旧附件按历史版本读取并逐字节相符。 |

定向读取已执行 `delivery_context.py entry`、DELIVERY_TOOLS 第 5 节和 02-02 §3.3，保存原文指纹及[最终实现快照](../docs/workorders/evidence/task058_material/reimport-dec05/source-final.json)。隔离 PostgreSQL 和 Chromium 40/40，后端定向单测 84/84，前端单测 82/82，构建和静态检查通过。契约检查器标记已有端点及 schema 变化，经定向复核只新增可选筛选参数和对应的可选投影，默认请求和响应继续沿用旧形状。[隔离联验](../docs/workorders/evidence/task058_material/reimport-dec05/storage-final.summary.json) · [后端单测](../docs/workorders/evidence/task058_material/reimport-dec05/unit-final.summary.json) · [前端单测](../docs/workorders/evidence/task058_material/reimport-dec05/frontend-final.summary.json) · [构建](../docs/workorders/evidence/task058_material/reimport-dec05/build-final.summary.json) · [契约定向复核](../docs/workorders/evidence/task058_material/reimport-dec05/contract-directional.summary.json)。

S3 独立复审通过。独立隔离 PostgreSQL 批次 11/11，包含显式选择、过期确认、跨项目目标、两次移除之间竞争和历史附件证据；前端侧修复失效选择可清除以及草稿标题独立保存。S4–S7 覆盖复核、简化、最终验证、工程交接完成，2026-12-05 用户确认「可以，TXT 显式重导验收通过。先做 Git 提交，再继续推进 K3。」提交核对基线 `22a52ce8`、最终源码指纹与独立证据。模型和嵌入使用测试替身，旧切片已接受范围仍对应其独立提交。[独立验证](../docs/workorders/evidence/task058_material/reimport-dec05/independent.summary.json)。

### TXT 已发布关联移除（2026-12-05）

用户授权「继续推进K3」。上一聊天验收的 TXT 追加与综述回源已提交 `60659584`。本轮沿 FR-023、FR-026、FR-033、02-02 §3.3 与 04-01 §4.2 推进已发布 TXT 的显式关联移除。验收场景是在混合版本选择一份 TXT，核对范围后确认，成功发布移除版本，再从历史综述读原句和下载原附件。资料重导需要独立的历史排除提示、明确重新纳入与逻辑身份保留。

| 需求 | 执行位置与应验结果 |
| --- | --- |
| FR-023 单条、批量、分类与全部移除 | 版本绑定列表及预览公开入口按类型和修订固定目标，已发布内容等移除发布后才从当前版消失。验收从 Chromium 选择 TXT，并经 API 清除剩余资料及全部知识成员。 |
| FR-023 已知冲突、权限与重复 | 预览说明已列明的冲突构建及其未入库上传清理范围，旧预览遇新冲突须重做。混合场景验证确认后冲突构建取消、暂存资料移除、旧令牌重放返回原 Run。继承纸类移除的越权、篡改、并发和取消回归。 |
| FR-026 原子发布与保留闭包 | 保留项的修订、正文、原附件、向量和图谱闭包随新版本封存；保留文件缺失时失败，默认指针不动。被移除项不得为本次构建打开，移除全部后发布空版本。 |
| FR-033 历史综述与资料版本 | 原版引用仍定位原句及原始附件，移除后的版本拒绝读取已移除附件。资料列表游标在默认版本变化后仍继续原版本，指定不同版本须拒绝。 |

定向读取实际执行 `delivery_context.py entry tasks/058-project-material-publication.md`、`read docs/DELIVERY_TOOLS.md --section '5. 启动执行与交接必做步骤'` 以及 FR-026 和 02-02 §3.3 的原文读取。验收基线为 `60659584` 加本轮变更，见[源码指纹](../docs/workorders/evidence/task058_material/removal-dec05/source-final.json)。资料列表本次覆盖版本选择、签名分页和移除所需资料摘要，全文搜索、附加筛选、通用资产投影及其他格式继续跟踪。模型、提供方和嵌入使用可控替身。

S2、S4–S6 完成。用 `delivery_summary.py --exit-code` 汇总[隔离 PostgreSQL 和 Chromium 最终回归](../docs/workorders/evidence/task058_material/removal-dec05/storage-final.summary.json) 38/38、[前端单测](../docs/workorders/evidence/task058_material/removal-dec05/frontend-tests.summary.json) 82/82、[构建](../docs/workorders/evidence/task058_material/removal-dec05/build-final.summary.json)、[API 契约与兼容性](../docs/workorders/evidence/task058_material/removal-dec05/contract-final.summary.json)及[改动静态检查](../docs/workorders/evidence/task058_material/removal-dec05/lint-final.summary.json)。扩大批次的 8 项表格生命周期用例在 `60659584` 上产生同样的失败，相关表格场景仍待核验。[基线对照](../docs/workorders/evidence/task058_material/removal-dec05/table-comparison.summary.json)。

S3 独立审查通过。独立浏览器与隔离数据库验证列明冲突之前的旧预览会被拒绝，刷新并确认后取消冲突追加、清理其暂存资料，且保留资料原修订与附件；独立论文移除回归 10/10。复用原预览、确认、Construction 槽以及封存提交；列表只投影当前分页。两组独立验证的源码指纹前后一致。[浏览器反例](../docs/workorders/evidence/task058_material/removal-dec05/independent-browser.summary.json) · [论文回归](../docs/workorders/evidence/task058_material/removal-dec05/independent-papers.summary.json)。

S7 完成。2026-12-05 用户明确接受「可以，TXT 关联移除验收通过。先做 Git 提交，再继续实现移除后的显式重新导入。」范围为已发布 TXT 的关联移除及历史回源。提交基于 `60659584`，运行时与验收指纹一致，复用原验证和独立审查。显式重导另行交付。

2026-12-05 用户确认“可以，这个里程碑验收通过。进行git提交”。提交前 HEAD 为 94f9a5fa，原暂存区为空；按 K3 路径及共享文档的对应段落构造提交，保留其他工作区修改。复用最终隔离回归 28 项、独立复核和前端构建证据，提交时复核契约及证据引用。

**首个 TXT 发布与综述回源场景已通过自动联验，待人工验收。** 在无已发布版本的 Project 中，从浏览器上传含 BOM 的合成 TXT，确认文件分类、资料标题、处理、轻量分析和入库。实际 Construction worker 构建并封存正文、附件、向量和图谱，提交知识版本。实际 Review worker 生成有引用的章节，浏览器从章节打开原句并下载与原上传完全相同的字节；测试随后移除隔离目录中的原件，读取同一引用返回 410。模型、图谱提取及嵌入使用测试替身。入口和验证规程使用 delivery_context.py entry 以及 read DELIVERY_TOOLS §5；使用 delivery_summary.py 按实际退出码生成[正式发布、取消、浏览器回源最终验证](../docs/workorders/evidence/task058_material/material-release-final.summary.json)、[发布与导航受影响回归](../docs/workorders/evidence/task058_material/material-publication-regression.summary.json)、[引用组装单测](../docs/workorders/evidence/task058_material/material-query.summary.json)。验证范围限首个 TXT 版本，含备选来源单独记录的同批重复用例。

**备用上传终态已裁决并实现。** 成功构建将同批备用上传与版本外来源线索一起提交，备用上传显示“重复，已记录来源”，从可选列表移出。迁移 0035 按既有成功构建记录、项目、补充 ID 和输入修订回填旧记录。公开受理及取得槽时检查当前版的标题与格式组，显式重新导入已有资料会提示先移除，并幂等保存该上传的版本外来源线索，资料详情可查询。本动作不创建新构建或改写版本成员。排队请求取得槽时先核对已受理的修订，过期请求返回修订冲突，且不会登记新修订的来源。

**已有知识版本追加资料里程碑已于 2026-12-05 人工验收通过。** 复用封存基线的成员、原件、正文、向量和图谱，核验来源权限、依赖和构建配置；版本提交保留旧资料修订并固定本轮新增成员。Chromium 经过资料首版、追加论文、再追加资料，校验旧版综述原句与附件、新附件不能从旧版读取、原件缺失时追加失败且默认版本不变。受影响回归与迁移测试共 28 项通过。读取使用 delivery_context.py entry 及 DELIVERY_TOOLS 第 5 节，JUnit 与普通日志通过 delivery_summary.py 使用真实退出码汇总。[隔离回归](../docs/workorders/evidence/task058_material/material-append-final.summary.json) · [前端构建](../docs/workorders/evidence/task058_material/material-append-build.summary.json) · [契约一致性](../docs/workorders/evidence/task058_material/material-append-contract.summary.json)。模型、图谱提取和嵌入使用测试替身。

2026-12-05，构建内同格式同归一标题的上传已按组生成候选，人工分析可保存摘要和相关性要点，确认绑定主文件和处理修订。过期编辑被拒绝，入库预览显示候选与失败来源。正式发布入口仍受保护。已添加资料修订、版本固定关系的迁移和按版读取代码，发布写入、已入库匹配、检索产出资料引用及综述回源仍待联验。定向读取使用 delivery_context.py entry 和 DELIVERY_TOOLS 第 5 节；delivery_summary.py 按实际退出码汇总[候选及受影响回归 20 项](../docs/workorders/evidence/task058_material/material-candidate-final.summary.json)、[加入迁移后的隔离回归 11 项](../docs/workorders/evidence/task058_material/material-schema.summary.json)与[前端构建](../docs/workorders/evidence/task058_material/material-analysis-build.summary.json)。两组回归有重叠。未达首个里程碑。

2026-12-05 浏览器工作台已接入 TXT 上传、分页、冲突提示、改名及重新确认。未保存标题在切换对象时提示保留或放弃。构建取得槽时，冻结资料须与持久受理请求完全一致。定向读取使用 delivery_context.py entry、DELIVERY_TOOLS 第 5 节和 06 第 235–241 行。delivery_summary.py 按实际退出码汇总[前端构建](../docs/workorders/evidence/task058_material/browser-rename-build.summary.json)、[浏览器交互](../docs/workorders/evidence/task058_material/browser-rename.summary.json)及[隔离数据库冻结与受影响回归](../docs/workorders/evidence/task058_material/request-pins.summary.json)。[真实 Chromium、HTTP 与隔离 PostgreSQL 联验](../docs/workorders/evidence/task058_material/browser-txt-postgres.summary.json)通过上传两份异正文、确认首份、拒绝第二份、改名后确认、刷新读回两份标题；测试主动执行准备 worker。独立复核含完整 10 项关联移除回归。

**D-K3-04 已裁决（取消）**。取消构建清除本次选中且未入库的 TXT 及其上传记录，下次须重新上传。基于持久请求筛选本项目、本 Run 冻结或未分配的暂存项，在取消事务内一并删除文件、文本、准备任务、文件访问依据、确认记录。幂等键仅留去重凭证，迟到重放不得重新创建资料。失败不触发取消清理。执行 delivery_context.py entry 与定向读取 DELIVERY_TOOLS §5；使用 delivery_summary.py 汇总[隔离 PostgreSQL 回归](../docs/workorders/evidence/task058_material/cancel-txt.summary.json)。验证包含回滚、排队与取得槽后取消、旧下载返回 404、重传得到新 ID、其他已占用或未选资料受保护。

**T-K3.3a 公开启动及处理确认已接入**。沿用项目独占执行槽。新入口接受已确认的补充 ID，受理时绑定确认修订，取得槽后重验并冻结；修订变化、取消后资料已删除均不得以其他文件替代。revision_only 不派发检索，不写正式知识。工作台可加载可选资料、启动、查看冻结结果、确认处理或取消。无可用正文允许省略模型；人工确认失败清单后 Run 失败并释放槽。可用正文转入资料分析阶段；正式候选去重、资料分析、发布和综述回源仍开放。

核验使用 delivery_context.py entry 及定向读取 DELIVERY_TOOLS §5；原资料流程与关联移除回归、跨项目调度、公开 HTTP 与 Chromium 走工作台均使用隔离 PostgreSQL。delivery_summary.py 按实际退出码汇总[回归](../docs/workorders/evidence/task058_material/public-final.summary.json)、[构建](../docs/workorders/evidence/task058_material/public-start-build.summary.json)和[契约检查](../docs/workorders/evidence/task058_material/public-start-contract.summary.json)。独立复核无模型的处理确认、无可用正文时失败收尾、跨项目调度与快照形状。

2026-12-04 已实现项目资料分页读取和 Run 取得执行槽后的事务冻结。隔离 PostgreSQL 定向回归 8 项通过，独立复审另跑 2 项通过。公开启动入口尚未接入资料，发布与综述回源仍待验证。读取使用 delivery_context.py entry tasks/058-project-material-publication.md 和 read docs/DELIVERY_TOOLS.md --section '5. 启动执行与交接必做步骤'；执行摘要由 delivery_summary.py 读取 run-bind.xml 并传入实际退出码 0，见 [测试摘要](../docs/workorders/evidence/task058_material/run-bind.summary.json)。

D-K3-03 已裁决。同项目同组内，格式化标题相同、正文不同须在入库前提示用户改名。见 [T-K3.3c](#同标题异正文入库冲突)。

用户授权「可以，进入K3」。首个里程碑是在隔离 Project 上传一份 TXT 资料，经手动 Construction 确认、发布后，从综述回到该版原句并下载同一附件。模型使用沿用资料政策，测试默认模拟。任务覆盖 FR-021 至 FR-026 的资料分支和 FR-033 原版读取。完整格式矩阵独立跟踪。

当前已验证正式 TXT 上传、准备、暂存原件下载、元数据修正确认、分页及内部槽内冻结。D-K3-02 已落实到领域判定，公开启动和正式候选接线仍开放。整个 K3 的工程收口与人工验收仍开放。

## 验证与决定

FR-022 精确键覆盖大小写、空白、已知后缀、非后缀和标点。用户已裁决相似标题的摘要重叠阈值，见 FR-022 v1.73。不得直接套用论文身份或从历史备份搬入阈值。

启动使用 delivery_context.py read 读取项目状态第2节、设计索引第1节、DELIVERY_TOOLS 第5节；执行证据见 docs/workorders/evidence/task058_material。

已实现 FR-022 资料标题键。backend/.venv/bin/python -m pytest backend/tests/unit/test_material_identity.py 输出 title.xml 和 title.log；delivery_summary.py title.xml --exit-code 0 摘要为 8/8。尚未接入 Run。

2026-12-03：判定函数接收已限定 Project、格式组的候选对及重叠百分比；严格边界、空值及非法输入检查，pytest 与 delivery_summary 实际结果为 21/21、退出 0（decision.xml、decision.summary.json）。尚无候选调用点。摘要重叠计算口径待定，会影响长短摘要的实际判定。

2026-12-03 IoU 裁决取代上一检查点的计算口径待定项。FR-022 v1.74。分类函数接收摘要原文；工程取词按 NFKC 与大小写归一，汉字逐字，其余连续字母数字成词，去重后计算交并比。任一摘要无有效元素时保留人工选择。运行 entry、read（iou-ledger.json、iou-recipe.json），backend/.venv/bin/python -m pytest backend/tests/unit/test_material_identity.py --junitxml=docs/workorders/evidence/task058_material/iou.xml，退出 0；delivery_summary.py iou.xml --exit-code 0 得到 iou.summary.json，22/22。当前 S2，尚未接入候选流程。

### TXT 与 multipart 接收组件

2026-12-03。文件按 Project、尝试、文档和 SHA-256 固定读取。UTF-8（含 BOM）按码点保留正文与换行；不可用正文拒绝，原始字节仍可复读。multipart 单文件与总体积按实际流量分别限额，字段数量与重复项逐项校验。接收组件仅拆表单，不赋予项目权限。

S3 独立审查发现纯不可见内容及截断表单资源清理两处问题，均已修复。S4/S6 将实际临时文件关闭纳入仓内回归。入口与验证规程读取见 txt-entry.json、txt-recipe.json、txt-ledger.json。运行 backend/.venv/bin/python -m pytest backend/tests/unit/test_{supplement_upload,material_identity,material_txt}.py，保存 upload-final.xml、完整日志；delivery_summary.py upload-final.xml --exit-code 0 输出 42/42。独立复审已有 38/38 与文件关闭 4/4；ruff 限定检查修复后退出 0。证据均在 docs/workorders/evidence/task058_material。

K3 仍在 S2 集成阶段。正式业务 app 写中间件当前要求 JSON；Run.start_input 拒绝非空 supplement_ids，入库确认及发布 worker 也校验空补充集合。下次从认证上传、幂等登记和可查询的异步准备任务接入；保留当前保护，增加合法资料分支及隔离事务回归后才能纳入发布。真实浏览器、已发布附件回源、业务里程碑尚未验证。

### 正式受理前的文件类型判定

2026-12-03。用户要求推进至未设计、冲突或实现里程碑。已将 04-02 §4.2 的声明格式白名单接入 multipart 读取（paper 仅 PDF）；它仅完成扩展名校验。入口及规则指纹见 upload-contract-entry.json、upload-contract-ledger.json。按 upload-contract-recipe.json 执行三组 pytest（upload-format.xml，退出 0；delivery_summary.py 输出 49/49）和 Ruff（upload-format-lint.log，退出 0；普通日志摘要）。均位于本任务证据目录。

**D-K3-01 等待人工决定。** FR-021/023 将普通 TXT 与 CSV/TSV 分期，04-02 §4.2 要求文件改名不能绕过分期。原生 TXT 的制表符观测记录与同内容 TSV 改名后可提交完全相同的请求。已用同名、同媒体类型、同字节分别经过 multipart 和固定文件读取，见 txt-tsv-observation.log 与对应摘要。现行规范没有规定兼容两种解释时采用哪种内容规则。建议把整份按同一逗号或制表符可解析为至少两条非空记录、固定至少两列的文件认定为表格，P0 返回 415；正文夹带表格片段可按 TXT。另一选项是优先接收相同内容的 TXT，需明确允许这类双重可读文本通过。暂不开放正式上传、登记任务或声称端到端通过。

限定 S3 独立复核 49/49，通过扩展名切片；复核者也未找到同字节歧义的裁决。摘要 upload-format-independent.summary.json。权限与可靠登记本身不依赖此决定。

## 9. 首个 TXT 里程碑的交接与验收

以下细拆沿用用户已授权的首个 TXT 范围。P0 其余格式逐项由 PP-G02／K3 格式矩阵跟踪；CSV/TSV 按原 P1 分期，D-K3-01 于 2026-12-04 采纳整份表格规则。资料 Provider 运行接入沿 CFG-05；论文身份、分析及发布沿 task042/046/048/049。

| 子条目 | 写入所有者、前置与输出 | 完成条件和缺失证据 |
| --- | --- | --- |
| T-K3.1 FR-021 分期约束、FR-023 格式受理 | Construction 上传 API 与类型检查；项目内授权上传的扩展名、媒体类型与固定字节 → 可受理的 TXT 或拒绝。同形内容依已确认的 D-K3-01。 | 已验证扩展名、限额、截断及临时资源清理；同形内容裁决的验证见下文。未通过不得登记可处理附件。 |
| T-K3.2 FR-023 认证登记、准备与确认 | Construction API、应用事务与暂存存储；消耗 T-K3.1 的固定字节、当前权限及幂等键，写补充、附件及可查询任务。准备生成文本、定位和状态；缺标题待补齐或确认 Agent 草稿。元数据确认绑定当前补充修订，Run 选入及冻结交 T-K3.3a。 | 受理、同键并发、异参冲突、跨 Project、回滚、重放、缺标题、准备失败及旧确认见下述隔离证据。资料登记和元数据确认只写暂存与补充状态；正式纳入与发布场景另验。 |
| T-K3.3 FR-022/023 Run 纳入、去重与筛选 | Construction 公共启动、候选及确认事务，从已确认补充到选定并通过筛选确认的固定候选，边界见 [T-K3.3a–d](#10-run-纳入去重与筛选交接2026-12-05)。 | 现有分页、槽内冻结及领域判定属于阶段证据；公开启动、正式候选路径、来源隔离、并发与入下游门禁仍需联验。 |
| T-K3.4 FR-024/025 TXT 准备、轻量分析与确认 | Construction 处理 Worker、人工确认事务；T-K3.3d 放行的候选和固定原文件 → 可复查正文、已确认处理结果、轻量重要摘要与相关性要点及人工确认后的资料修订。 | TXT 读取已有组件证据；补状态衔接、处理与分析分别确认、解析或分析失败、有限重试、文件错配、来源可追溯、过期确认和人工内容保护。作者等可选字段缺失不阻塞；Agent 元数据保持草稿。PP-G02、PA-G01 提供共用要求。 |
| T-K3.5 FR-026 入版和失败补偿 | Construction 发布 Worker 与提交事务消费 T-K3.4；锁定资料修订和基线 → 在主文本、必要向量/图谱与索引就绪后原子提交版本、成员、文件闭包和默认指针。 | 复用 PUB-G05 和正式发布协议；验证首版、基线 CAS、重复/迟到 Worker、失败不切默认指针、版本成员与文件固定、回收不破坏历史。尚缺正式持久化和隔离执行证据。 |
| T-K3.6 FR-033 原版段落与附件 | Knowledge 授权读取提供原文与原文件，Review 的 T-V2.5 消费；依赖 T-K3.5 已发布资料及已登记引用。仅只读。 | 隔离 Chromium 从综述回原句并下载同一附件，核对版本、资料修订、定位、字节及撤权/缺失反馈；历史引用不可回退新文件。已有 Review 资料路由，待实际文件联验及人工接受。 |

TRACK-008a 由 T-K3.1–4 补类型、任务与处理状态，TRACK-008b 由 T-K3.2/5 补登记持久化与发布闭包，TRACK-008c 由 T-K3.4–6 补解析同步与回源验收。完整格式矩阵、TRACK-012a/e 的逐条用例与执行证据继续开放。

2026-12-04，用户确认 D-K3-01 采用整份规则表格返回 415；覆盖整份 CSV/TSV、引号内分隔符与跨行、空行、超长字段、局部表格、不等列与混用分隔符。正式 HTTP 受理和发布里程碑尚未验收。执行 entry 及定向读取记录见 table-entry.json、table-recipe.json 和 table-ledger.json。

S4–S6：字符解码与整份扫描在工作线程执行。只有空白字段的记录不计入记录数。专项 pytest 覆盖 multipart、TXT、资料判重，退出 0，delivery_summary.py table-repaired.xml --exit-code 0 报告 66/66。


### 2026-12-04 正式 TXT 登记、准备与元数据确认

授权延续至里程碑、未设计或冲突。正式业务 API 新增 TXT 上传、补充详情、文件访问/下载、修正和元数据确认。迁移 0033 使用同一 PostgreSQL 事务暂存固定字节、摘要、补充和可查询任务；准备 worker 核对资格和文件摘要，再保存文本、修订与码点定位；管理撤销终止任务。工作台计数可反映真实待纳入请求。附件和修订确认使用当前项目权限。文件准备失败且元数据已解决时可单独确认元数据；只有处理可用才能生成准备正文。没有写正式知识版本。

- 受理、并发同键、异参冲突、写后回滚、原件读回、跨项目拒绝；任务队列、成功、失败、管理撤销、过期资格、降级迁移保护；缺标题、修正、旧凭据、超时、同键重放、再编辑解除有效确认均有受影响测试。
- entry、规程读取记录为 registration-entry.json、registration-recipe.json、registration-ledger.json。使用 scripts/run_storage_tests.py 配合 /tmp/brief-pg-runtime/bin 和 --pgvector 运行显式隔离 PostgreSQL。registration-terminal.log 保存完整执行与清理，pytest 退出 0，delivery_summary.py registration-terminal.xml --exit-code 0 得 9/9。独立 PostgreSQL 复审 5/5，独立过期、权限与修订探针 4/4，见 registration-independent-*。单元及关联契约 73/73，见 registration-final-unit.summary.json，类型及 Ruff 见 registration-types 与 registration-final-lint。API 校验使用 contracts/.venv，校正已批准的 D-K3-01 文档指纹与旧 request-only 测试样本。证据均在 docs/workorders/evidence/task058_material。
- T-K3.2 的补充修订已可确认；显式 Run 纳入、完整比较摘要来源、跨 Run 防重、发布、浏览器综述回源与整体验收仍开放。本轮没有调用模型、使用业务数据库或发布。
- D-K3-02 历史提案（已被下述裁决取代）：当时的 FR-022 定义了完全一致标题与摘要 IoU 阈值；调用者尚无法从两个不同标题计算 titles_similar。建议归一化标题后使用字符 Levenshtein 相似度 1−编辑距离/较长标题长度，≥0.80 进入摘要比较。此为待选方案；另一选项是同格式组全部非完全一致标题都比较摘要，会扩大判重集合。人工裁决前不把算法设为产品默认。

契约验证另发现既有 Admin.TestSystemSource 在覆盖登记中列为 request-only，而 OpenAPI 已含 202 响应；该跨模块差异待核对，未改动管理员接口或范围分类。

### D-K3-02 已裁决（2026-12-04）

用户决定“标题只看格式化后是否完全一致”。沿用同 Project、同格式组及既有标题归一化；非空键相同为重复，非空键不同为非重，空键待核实。此项裁决取代早先标题相似度、摘要 IoU 的提议与实现。当前调用核查仅发现领域单测调用；Run 候选接线待实施。已执行 entry、定向读取验证规程（exact-entry.json、exact-ledger.json），三个 pytest 专项退出 0，delivery_summary.py exact.xml --exit-code 0 报告 58/58；Ruff 与文档 diff 空白检查通过。


## 10. Run 纳入、去重与筛选交接（2026-12-05）

本节细化既有首个 TXT 授权的交接。其他格式、真实 Provider、自动 Run 和完整人工纠错矩阵沿原规划。2026-12-04 登记段“完整比较摘要来源”是裁决前的记录；D-K3-02 取消摘要身份比较，T-K3.4 的轻量分析摘要仍是独立产物。

| 子条目 | 所有者、前置与产物 | 验收规格与缺口 |
| --- | --- | --- |
| T-K3.3a FR-023 补充选择、公开受理与槽内冻结 | Construction 启动及持久事务。T-K3.2 已确认补充与显式所选 ID → Run 持久化带补充修订、准备依据和文件摘要的冻结输入。现有文件为 `api/search_terms.py`、`adapters/txt_supplements.py`、`adapters/runs.py`；公开启动接续 `modules/construction/domain/runs.py`。 | 分页和槽内冻结已有隔离用例；补公开启动到事务的联验，核对首个 TXT 的纯补充启动在无已确认选项时拒绝、重复 ID、未确认、跨 Project/撤权、陈旧或编辑竞争、两个 Run 争同一补充、批量拒绝或回滚后无部分占用、取消/失败时的已选状态及重放。只冻结显式选择的补充，入槽结果不产生候选决定或正式资产。联验须核对确认、输入、文件及文本修订和 CandidateWriteScope，复用静态结果不继承处理或分析确认。 |
| T-K3.3b FR-022 Project 内身份与已入库匹配（DD-G05） | Construction 候选所有者消费 T-K3.3a 冻结输入及该 Project 的已有 ProjectMaterial。使用 `material_identity.py` 的非空标题键精确判定，候选接线文件和决策载荷待落实。以冻结的确认修订、输入修订与文件摘要保留来源；准备失败只给可追溯诊断，不生成可分析文本。产出独立资料候选与匹配依据，命中已有资料时只记版本外 `candidate_sources`。 | 领域函数已有专项；正式验证大小写/空白/已知扩展名、格式组隔离、异键、空键、跨 Project、同批分组及并发重放。手动补充命中已有资料时提示先移除关联再新导入，保持元数据、文件、正式来源、向量与图版本稳定；完整误合并撤销与各统计归 DD-G05。 |
| T-K3.3c 同标题异正文 | TXT 确认时比较项目内已确认资料的标题键与解码正文，冲突返回 409 并提示改名。 | 已验证并发、失败后修订保持、改名重试、同正文含 BOM。正式发布链路待联验。 |
| T-K3.3d FR-022 有效性、筛选确认及侧栏（DD-G06 资料分支） | Construction 筛选所有者消费 T-K3.3b 的可筛选候选，只有受 T-K3.3c 影响的组需要其结果。当前候选、适用的有效性判断、人工调整与确认 → 可处理范围；UI 投影当前 Run 的计数和跳转。 | 缺筛选端口、载荷和隔离测试。适用评分的路径验证理由与阈值；纯补充/纯修订无检索时不造检索或评分结果，保留适用人工确认。验证排除与失败诊断、调整后本轮统计、旧确认/越权拒绝、重放及未确认不得进入所需正式处理；正式 Project/KV 统计仅在成功发布时更新。 |

### 同标题异正文入库冲突

D-K3-03（2026-12-05）：同标题异正文必须提示用户修改标题后重新确认。已实现 TXT 确认入口。定向读取 delivery_context.py entry 及 DELIVERY_TOOLS §5，隔离 PostgreSQL 执行日志与 delivery_summary.py 的实际退出码摘要见[回归证据](../docs/workorders/evidence/task058_material/title-final.summary.json)。

### 证据边界

[分页专项](../docs/workorders/evidence/task058_material/run-selection.summary.json) 6/6，[槽内冻结回归](../docs/workorders/evidence/task058_material/run-bind.summary.json) 8/8，两批有重叠。后者用真实隔离数据库创建 queued Run，再从内部取得执行槽并调用持久化；公共启动校验当前仍拒绝非空 `supplement_ids`。D-K3-02 的历史领域专项只证明标题判定，不覆盖候选写入。12-05 整理未发现 K3 人工验收记录，也未重新运行应用测试。既有 Admin.TestSystemSource 清单与响应分级差异交 TRACK-004，测试映射见 TRACK-012a。
