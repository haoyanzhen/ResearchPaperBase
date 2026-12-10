# 非论文 Office 资料发布与按版回源

文档版本：v1.1
更新日期：2026-12-10

## 8. 顺序交付检查点

S1 · 用户授权用四份指定样本完成 DOC、DOCX、PPT、PPTX 的入库、知识版本发布和按版回源。属于 PP-G02b、PP-G02c，四种格式共同交付。复用已确认的资料处理、分析和 Construction 发布流程。 [四份样本](../docs/workorders/evidence/task064_office_material/acceptance/sample-provenance.json) · [定向读取](../docs/workorders/evidence/task064_office_material/root-reader.json)

S2 · OOXML 读取文档正文、表格及内部幻灯片。旧二进制输入先在本机隔离转换，封存引用保留本次上传的原件。真实 DOC/DOCX 初次联验被原有未核验表格门禁阻止，追加 Word 原生行、列、单元格和标题偏移的可核验证明，绑定正文修订和原件摘要后沿现有结构表格路径发布。 [Word 拒绝复现](../docs/workorders/evidence/task064_office_material/word-publication-diagnosis.summary.json)

S3 · 独立复核覆盖 ZIP 预检与重复关系、传统 Office 加密标志、旧版转换器实际沙箱、历史 PDF 凭证及四种格式的同版文件核验。修复关系别名重复解析、Word 图谱引用缺件仍返回正文，以及上标尾注标记重复计数。 [四份原件及加密标志联验](../docs/workorders/evidence/task064_office_material/office-real-sealed.summary.json)

S4 · 复核四种格式单独发布、已有知识版本一起追加四种格式、后续移除后历史原文和原件回读、缺件拒绝，以及未核验 Word 表格仍阻止发布。覆盖两条已发布正文引用读取路径。

S5 · 复用已有资料 Worker、文本修订封存、结构表格和知识发布流水。Word 核验器绑定在来源修订，已有版本的全局构建配置继续适用。

S6 · 正式隔离联验 8/8，四份指定样本、混合追加、加密标志和未核验 Word 表格阻止发布均通过。资料回归 51/51，发布及知识读取回归 193/193，后端单测与架构 1,705/1,705，前端单测 82 项、生产构建及契约检查 19 项通过。独立复审通过，范围涵盖真实 macOS 沙箱、Word 封存与最终契约。 [Office 联验](../docs/workorders/evidence/task064_office_material/office-acceptance.summary.json) · [资料回归](../docs/workorders/evidence/task064_office_material/storage-material-final.summary.json) · [发布回归](../docs/workorders/evidence/task064_office_material/storage-publication-final.summary.json) · [后端](../docs/workorders/evidence/task064_office_material/backend-checked.summary.json) · [前端](../docs/workorders/evidence/task064_office_material/frontend-final.summary.json) · [契约](../docs/workorders/evidence/task064_office_material/contracts-checked.summary.json) · [独立审查指纹](../docs/workorders/evidence/task064_office_material/independent/fingerprints-s6.json)

S7 · 2026-12-09 四种 Office 格式工程收口。临时数据库已停止并清除。已接受的 PDF 独立本地提交 `f26db1ab`。 [交付快照](../docs/workorders/evidence/task064_office_material/final-snapshot.summary.json) · [收口核验](../docs/workorders/evidence/task064_office_material/close-preflight.summary.json)

人工验收 · 2026-12-10 用户确认“Office 四种格式验收通过，可以提交”。接受 PP-G02b/c 的四份原件入库、发布和按版回源。 [验收记录](../docs/workorders/evidence/task064_office_material/acceptance/accepted.json)

提交树复验 · 将 Word 结构待核验记录直接交给既有发布失败处理，保留诊断和人工分析。 [候选失败复现](../docs/workorders/evidence/task064_office_material/acceptance/candidate-red.summary.json) · [候选复验](../docs/workorders/evidence/task064_office_material/acceptance/candidate-green.summary.json)

## 1. 范围与验收

| 规格 | 验收结果 |
| --- | --- |
| Word 正文 | DOC 和 DOCX 保留段落与表格内正文的原顺序。 |
| 幻灯片正文 | PPT 和 PPTX 按演示顺序读取文字，保留原幻灯片号和正文字符范围。 |
| 文件边界 | 静态读取开放文档结构。旧二进制经隔离转换，保留上传原件。损坏、加密、资源超限、无正文和运行器缺失保留诊断。 |
| 构建与回源 | 四份样本各自通过人工确认、入库、发布及按原知识版本回到文字和原附件，后续版本无法替换历史引用。 |

## 5. 运行与证据

现代格式使用内置的有界 OOXML 读取。旧二进制格式本轮在 macOS 使用 LibreOffice 应用内的真正可执行文件和 Seatbelt，可通过环境变量 `RPB_OFFICE_SOFFICE` 指定应用内路径。运行器缺失时准备任务给出诊断。Windows/Linux 的旧二进制隔离转换本轮未验收。

四份真实样本的测试使用 `OFFICE_TEST_SAMPLE_MANIFEST` 指向包含本机路径的样本清单，`OFFICE_TEST_SOFFICE` 指向本机 LibreOffice。用 `scripts/run_storage_tests.py --pgvector` 创建临时 PostgreSQL 17 实例，从正常 HTTP 入口上传、确认、入库、发布、移除及回源。分析和向量及图谱模型使用受控替身。 [隔离联验入口](../backend/tests/integration/test_office_material_publication.py)

Word 只核验能从原生结构证明起止、行列和字符归属的表格。未核验候选仍阻止本次发布。旧版加密测试检查合法复合文档上的实际格式标志。
