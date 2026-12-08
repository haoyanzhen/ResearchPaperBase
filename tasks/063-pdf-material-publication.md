# 非论文 PDF 资料发布与回源

文档版本：v1.1
更新日期：2026-12-08

## 8. 顺序交付检查点

S1 · 用户授权继续构建与知识库，并允许使用本地文档。选择 PP-G02a 非论文 PDF。采用与论文一致的隔离静态解析工具、独立的资料格式与人工确认链。增量实现覆盖手动上传、冻结、分析、版本发布和历史综述回源。 [定向读取](../docs/workorders/evidence/task063_pdf_material/root-reader.json) · [入场状态](../docs/workorders/evidence/task063_pdf_material/entry-status.txt)

S2 · 资料 PDF 经上传受理、隔离正文提取、人工处理确认、分析确认与 Construction 发布。版本固定原件和原页映射。 [PDF 联验](../docs/workorders/evidence/task063_pdf_material/pdf-acceptance-final.summary.json)

S3 · 独立审查发现图谱正文证据缺页码，且原件丢失仍可读到已核验正文。修复后，图谱与已登记的正文证据共享页映射校验，图谱正文另验证同版原附件。OpenAPI 覆盖资料正文证据的页码、方向及端点。资料与论文解析沿用同一个隔离运行器环境变量。 [缺陷复现](../docs/workorders/evidence/task063_pdf_material/graph-pdf-repro-real.summary.json) · [修复复验](../docs/workorders/evidence/task063_pdf_material/graph-pdf-green.summary.json)

S4 · 检查逐需求覆盖并补测 PDF 分析被取消及派发后撤权，迟到结果不覆盖人工稿。 [16 项 PDF 隔离联验](../docs/workorders/evidence/task063_pdf_material/pdf-acceptance-final.summary.json)

S5 · 复用现有隔离适配器、资料分析和发布入口。两路正文引用共用页映射校验，原件读取沿用同版文件访问逻辑。保留各路现有文本 pin 和摘要校验。

S6 · PDF 专项 16 项、资料隔离回归 49 项、后端单测与架构 1,681 项、前端单测 82 项及契约 19 项通过。前端生产包构建通过。独立复审检查了页映射、原件缺失、运行器配置、契约的向后兼容和新增的两项人工稿保护测试。静态类型检查与入场的同范围 23 项诊断一致。 [资料回归](../docs/workorders/evidence/task063_pdf_material/storage-material-final.summary.json) · [后端](../docs/workorders/evidence/task063_pdf_material/backend-final.summary.json) · [前端单测](../docs/workorders/evidence/task063_pdf_material/frontend-unit.summary.json) · [前端构建](../docs/workorders/evidence/task063_pdf_material/frontend.summary.json) · [契约](../docs/workorders/evidence/task063_pdf_material/contracts-final.summary.json) · [独立指纹](../docs/workorders/evidence/task063_pdf_material/independent/fingerprints-s4.json)

S7 · 入库、知识导航、Research/Review 及表格相关隔离回归 193 项通过。隔离数据库均已停止并清理。工程收口，PP-G02a 待人工验收及本地提交。 [发布回归](../docs/workorders/evidence/task063_pdf_material/storage-publication-final.summary.json) · [收口校验](../docs/workorders/evidence/task063_pdf_material/close-preflight.summary.json) · [交付快照](../docs/workorders/evidence/task063_pdf_material/final-snapshot.summary.json)

人工验收 · 2026-12-08 用户确认“PDF验收通过，可以提交”。接受 PP-G02a 资料发布、综述和图谱正文按版回源。提交沿用已验证快照及独立复审。 [验收收据](../docs/workorders/evidence/task063_pdf_material/acceptance/accepted.json)

## 1. 依据与范围

PP-G02a 里程碑覆盖非论文 PDF 从资料上传到正式知识版本发布，再从综述和图谱正文引用回到同版原页与附件。正文与页范围由原件静态派生，保留上传字节，公开引文沿用字符范围。适用平台沿既定延期决定。 [PP-G02a 格式规格](046-paper-processing-gate.md#121-非论文资料格式交接2026-12-06) · [04-02 §4.2](../docs/design/04-02_transport_task_file_contracts.md#42-基础校验与解析边界) · [06 A08.4](../docs/design/06_agent_knowledge_services.md#a084-解析能力与有限技术重试)

## 4. 验收规格

| 场景 | 预期结果 |
| --- | --- |
| 受理、原件和格式隔离 | 扩展名和 PDF 签名符合时受理资料，仿冒或纸类上载入口仍拒绝。鉴权下载原附件。 |
| 多页与失败 | 有文字页面按原页码保留范围，空白或扫描页不伪造文字；损坏、加密、全文无字和隔离解析异常有诊断，不能发布。 |
| 冻结、取消与分析 | 正文和页映射同原件身份冻结；撤权、替换及取消时拒绝迟到提交。篡改准备数据阻止分析和发布。 |
| 发布与回源 | 确认后按纸类和资料的不同身份发布，只有主资料正文参与索引。历史引文固定在对应版本的派生正文并能下载该版原件。资料正文引用校验封存页映射，缺件时返回 410。 |

## 5. 需求与验证追踪

| 需求 | 执行场景 |
| --- | --- |
| 格式、授权与原件 | `test_pdf_material_upload_seals_original_page_locations` 检查扩展名签名、论文入口拒绝、异步受理和幂等请求、跨用户下载拒绝、原件字节和媒体类型。 |
| 静态提取 | 同一用例验证正文落在原件第 1 和第 3 页。`test_pdf_material_records_failure_without_text` 检查损坏、加密、扫描无正文、隔离不可用、资源上限，均无可发布正文。真实本地 PDF 静态抽查 10 页。 |
| 并发、授权和保护人工稿 | `test_pdf_material_preparation_rechecks_authority_and_bytes` 在解析期间交错撤权、更换原字节与第二个 Worker；`test_material_analysis_preserves_human_content` 验证取消和派发后撤权保留人工稿。 |
| 冻结 | `test_pdf_material_rejects_changed_prepared_pages` 注入被更换的页映射，分别验证模型派发和发布拒绝。 |
| 版本、去重、历史和展示 | 两项 Chromium 业务用例覆盖从原件上传至草稿确认、首版和混合增量发布、重复来源、移除、显式重导、旧综述原句和原页、附件下载、映射篡改与原件丢失。 |
| 图谱按版回源和契约 | `test_pdf_material_graph_text_evidence_requires_original_file` 从正式图谱证据 ID 验证原文、原页、闭合响应契约及缺件拒绝。 |

联验使用 PostgreSQL 17 与 pgvector 临时实例、非超级用户、Unix socket 和受控模型替身。真实 PDF 与生成样本均只使用本地输入。 [隔离执行记录](../docs/workorders/evidence/task063_pdf_material/pdf-acceptance-final.run.json) · [本地 PDF 核验](../docs/workorders/evidence/task063_pdf_material/local-pdf.summary.json)

## 6. 里程碑验收

可在工作台将有可选文字的 PDF 作为资料上传，确认处理和分析后发布。用同一知识版本生成综述或打开图谱正文引用，核对原页及原件。可继续移除并重导，再用旧版综述核对附件和原句。未有可提取正文的扫描件显示准备失败。

本轮的 PDF 样本已齐备。后续格式为 DOCX/DOC 和 PPTX/PPT。开始旧版二进制格式验收时需要可脱敏的真实 `.doc` 与 `.ppt` 各一份。Windows/Linux 隔离运行的实机核验继续由 TRACK-023 跟踪。
