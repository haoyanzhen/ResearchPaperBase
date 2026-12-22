# 光学干涉测量综述实测

版本 v1.1　2026-12-10

课题来自 task071。使用本机一次性 PostgreSQL/pgvector、离线 multilingual-e5-base 和服务器 qwen3.8-27b。所有账号、任务与授权材料均属于本次新建的隔离项目。入口的模型身份、模板与用量匹配 3/3，见 [capacity.summary.json](capacity.summary.json) 与 [compatibility.json](compatibility.json)。项目真实检索返回 arXiv、OpenAlex 各五条，见 [official-search.json](official-search.json)。[quality-draft.md](quality-draft.md) 记录额外模型探针，与下列正式保存的稿件分别留档。

## 首版知识与稿件

[八篇摘要构建失败记录](full-corpus-failure.json) 保留图谱请求超时及失败后的空默认版本。[四篇逐字摘录](focus-sources.json) 随新构建入版，[发布标识](application-ids.json)可对应实际 Project 和 Construction Run。这个版本发布为一份 TXT 资料，书目按该资料归组，文内数字代表原句。

[真实大纲](outline.json)产生三个必需章节。各章的模型稿、自审意见、编辑确认与原文分别保存为 chapter-N-draft、chapter-N-confirmed 和 chapter-N-evidence-*。共 17 次章内引文回读，合并后为九处不同原句。本次操作者通过应用编辑入口校订了分辨率与集光面积、初期双光束调试结果的适用范围、量子方案的证据边界。三份 chapter-N-corrected.json 保留具体修订，[校订运行](editorial2.summary.json)记录重新确认。[初次汇总的下载稿](review-download.md)保留模型英文摘要及汇总书目。[正式编辑后的中文稿](v1-editorial-download.md)增加片段到原始论文的对应，[下载字节校验](v1-manuscript.summary.json)对应该次保存。以上均属于工程操作者实测，课题组成员的实际签收由用户决定。

## 第二版知识、校订和完成

Lacour 原版 PDF 通过 Construction 发布为 V2。此前的同一综述收到新版本后，正式预览、显式允许替换第一章，生成期间旧稿可读。[真实 V2 模型稿](v2-chapter-draft.json)及[生成输入与来源](v2-worker-CHAPTER.json)、[自审输入与结果](v2-worker-CHAPTER_ASSESS.json)保留生成时的原始现场。模型用了 88 个片段，自审与工程核查后，[实测编辑](v2-chapter-corrected.json)保留 14 个不同片段。V1 旧章四个定位逐项回读，原句与原版属性一致，见 [v2-history.summary.json](v2-history.summary.json)。首次全字段回读报告失败的差异为每次授权读取都会重新生成的检查时间，保留了原日志。

[受保护的重汇总](v2-final-preview.json)按当前确认的来源冻结，终审并合成中文摘要，[本次汇总](v2-aggregate.summary.json)共 20 个不同注册片段，V2 PDF 占 14 个，V1 摘录占 6 个。终稿通过正式编辑入口校订书目到原论文的对应、研究条件和证据归属，并另以署名补注链接回已核验的 V1 原文。下载文件为[光学干涉测量综述](optical-interferometry-review.md)。

[终稿 API 投影](candidate-final.json)、[完成回执](complete-receipt.json)和[完成前后读写证明](completed-download-proof.json)对应修订 e265d242-ea33-4e5e-afeb-5c818046ab85。显式完成后状态为 succeeded，写请求返回 409；完成前、完成后及拒写后所得字节均一致。SHA-256 为 71423f5d57b1fd0f6b7ad08c2a83a9f685030712a1e897ca2cc420ada8cbb390，文件大小为 5719 字节。
