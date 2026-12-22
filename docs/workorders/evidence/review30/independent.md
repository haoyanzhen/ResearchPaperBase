# 综述体验独立工程复审

文档版本 v1.1  
更新日期 2026-12-22

## 范围与结论

S3 对照本轮基线 `/private/tmp/rpb-review30/base/source.tar.gz` 检查 FR-032 至 FR-035 相关界面、任务顺序与取消协议，发现两项中等风险。S6 复查修复、测试和 R071-1 候选部署证据，两项均已处理。本范围未发现阻碍交付的问题。未访问服务器，未重新发起业务任务。文档、完整浏览器联验、科研质量与人工签收不在本次复审范围内。

| S3 反例 | S6 复核 |
| --- | --- |
| A 章失败，B 章运行或成功，原实现会隐藏 A 的异常 | ReviewProgress 按目标类型和 ID 分别保留最近状态。ReviewProgress.test.tsx 覆盖 B 运行、B 成功两种状态，并验证同章成功重试后保留历史、收起告警。 |
| 另一窗口更新当前章节，重复点击原大纲入口时页面只聚焦旧稿。取消并行任务也可能错过另一章的完成刷新 | ReviewRuns 两个入口统一经过离开检查、读取和显示。取消时对正在执行且无未提交改动的当前章联读运行与章节。ReviewRuns.test.tsx 验证重复打开确实重新读取。另增组件用例，模拟 A、B 同时运行，在取消 B 返回时 A 已完成且轮询尚未刷新。验证取消路径绑定当前综述、B 的修订与尝试标识正确，并断言 A 的正文已回显。 |

## 工具与证据

独立执行 `python3 scripts/delivery_context.py read` 定向读取项目状态 §2、设计索引 §1、DELIVERY_TOOLS §5、057 §8、071 §4，执行 `entry` 读取 057、071 入口。使用独立 ledger `/private/tmp/review30-independent`，上下文从 `s3` 切换到 `s6` 后重新读取。S3 对 ui 与 unit、S6 对下列目录按对应 run.json 退出码独立执行 `python3 scripts/delivery_summary.py`，普通日志加 `--log`，JUnit 使用 tests.xml。结合原始日志核对，未重复执行主代理测试。

- [ui2](ui2/run.log) 前端 102 项通过，[build2](build2/run.log) 构建成功。[unit](unit/run.log) 715 项、[storage2](storage2/run.log) 52 项、[protections](protections/run.log) 51 项通过，后两批均记录临时数据库停止和清理。
- 本地 Python 独立核对 tests.sha256、压缩包内外清单、311 个文件哈希及 repo 下对应工作区文件。完整日志 `/private/tmp/s6-independent-package.log`，退出码 0，已执行 `delivery_summary.py --log --exit-code 0`。[pack2](pack2/run.log) 和 [deploy2](deploy2/run.log) 清单均为 `f08226aeb9d87c4dbecc3e0f08628b905f39c21b1ff118caf8cab27b87e9b566`。部署记录包含备份、三项 active 和与构建一致的 index-D49EOnPL.js。
- [cleanboot2](cleanboot2/run.log) 记录空库迁移至 0036、Mac Chrome 成员登录并创建空项目、临时集群移除。

## S6 补充复审

2026-12-22 使用同一独立 ledger 和新上下文 `s6b` 再次读取上述入口及章节。新增用例通过模拟请求切换返回状态，覆盖前端取消与结果刷新交错。后端并行提交沿用 storage2。独立执行 `delivery_summary.py --log --exit-code 0`，核对 [ui3](ui3/run.log) 12 个文件、103 项通过，[build3](build3/run.log) 构建通过。本地再次核对包及清单、311 个文件和前端构建目录完整文件集合，结果与 deploy2 一致。核对日志 `/private/tmp/s6b-independent-package.log` 退出码 0，已执行同样摘要命令。
