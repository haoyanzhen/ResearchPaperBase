# 章节引用与界面独立复核

2026-12-10。审查范围为正式章节生成、审查、来源回读、共享 Markdown 扫描，以及工作台历史章节与完成稿的引用显示、证据打开与浏览器验收。源码指纹见 artifacts.sha256，本次读取依 DELIVERY_TOOLS §5，见 reader.json。验证命令在仓库根运行。

- 生产章节 Worker 将经已知 passage 白名单验证的句子映射到原版位置，按首次使用保存新编号及 citation_format。旧修订没有此字段，编辑诊断和审查读取仍按旧序号。章节处理器只接受同项目同版已登记的定位。
- 初审发现手写链接的标签及目标路径内编号会进入汇总替换。修复使用 CommonMark 内联解析器，独立核对有效/在编链接、引用式链接、定义、代码、混用 CRLF 和原文位置；未知证据仍保留诊断。
- 完成正文由服务器发生位置索引选择原文，按 JavaScript UTF-16 区间核对原文与同一论文所有证据 ID。新格式中，人工无定位的裸编号保持文本，无法点成另一条原文。旧稿使用保存修订的引用格式。初审指出返回的来源在资产 UUID 相同但类型不同时可能错开。修复会核对登记的资产类型，原版版本号固定在 evidence、paper/material、文件及图谱请求中。
- 执行 backend/.venv/bin/pytest -q backend/tests/unit/test_review_generation.py backend/tests/unit/test_final_components.py，JUnit 44 项通过。frontend 内执行 npm test -- --reporter=junit --outputFile=… src/ReviewReferences.test.tsx，17 项通过。两组均零跳过，完整日志、JUnit、真实退出码摘要在同目录。
- 对照执行方 chapter/scanner、chapter/db、ui/frontend2、ui/build2、ui/material、ui/browser 的日志与摘要，以及章节、前端和浏览器的用例断言。浏览器覆盖不单独证明真实模型内容质量；课题正式运行及来源由主交付另行核对。
