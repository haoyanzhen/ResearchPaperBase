# Review P0 独立核验

按 AGENTS 用独立 context review-p0-finals-a、reader.json 读状态、设计权威、task057 entry、工具 §5、FR-032–035、ReviewModel；检查实际工作树、worker、公开 API、共享模型适配、业务 runner 和最终稿证据。未发现新增 P0 实现缺项。

ReviewWorker 单独领取 Review 任务，ReviewModel 约束 capacity、review_proposal 两个操作。实际共享模型适配器以空历史发出 Review 指令、解析 JSON 并由 Review 模式校验。在主程序的演示轮询器，两个队列共享一个循环，Review 任务不要求 Research 任务或已有 Research 会话。最后两例验证章节两次 HTTP 请求为结构化生成、自审，授权内发送，仅有 system/user，失败不提交任何提案。

本次独立复跑 14 项 Worker 单测及 19 项隔离 PostgreSQL 集成与浏览器用例，无跳过。数据库用非超级用户、独立 Unix socket，退出后移除。核对已获用户质量确认的光学课题三章完成稿，5719 字节，成员浏览器下载回执 SHA 与本地同一修订一致，V1/V2 来源计数为 6 与 14。验收口径不扩为原始模型稿每项科学论断正确，或新 Linux 实例已通过完整课题和发布验收。追加对外通用导出和全版本管理列在其他期别。
