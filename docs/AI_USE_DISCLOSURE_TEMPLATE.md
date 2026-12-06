# Group C · AI 使用披露与平台助手说明模板

适用于 BA3073 Mobile and Cloud Computing。用这一页核对报告附录和系统实现章节需要交代的内容。提交前请组员核对使用记录、实际纳入提交的版本和验证证据。

## 1. 报告附录 · AI 使用披露

每项记录写明工具、用途和受影响的提交内容。可把同一工具的相关协助合成一行。组员按实际使用补充或更正。

| 工具 | 已记录的协助 | 涉及的提交内容与核对方式 |
| --- | --- | --- |
| OpenAI Codex | 辅助项目规划、代码实现与调试。协助 CSV 上传校验、日期追问和本地回退的开发及测试。合并 MySQL 调优后校验 Helm 与数据库迁移，编写并执行 Analysis 副本恢复测试，整理验收证据和文档模板 | [项目计划](../PROJECT_PLAN.md) · [MySQL 配置与验证提交](https://github.com/jiang4wqy/hotel-arrival/commit/25e6c94938d44e0a5ad91c1f11c8a5f5502b6d09) · [Analysis 恢复证据](../evidence/hong-kong/analysis-recovery/README.md) · [组员确认模板](GROUP_C_CONTRIBUTIONS.md) |
| Anthropic Claude Code | 辅助代码审查，并协助提出 MySQL 低内存参数、导出报告的 Limitations 标题，以及 macOS/Linux 启动脚本三项修改 | [PR #8](https://github.com/jiang4wqy/hotel-arrival/pull/8) 的 MySQL 修改已合并并通过复测。[PR #9](https://github.com/jiang4wqy/hotel-arrival/pull/9) 和 [PR #10](https://github.com/jiang4wqy/hotel-arrival/pull/10) 在本模板核对时仍开放。组员按最终提交版本确认涉及哪些文件 |
| 课程指定的 AI Learning Assistant | 待组员确认是否使用。实际使用时填写协助了哪些报告小节或幻灯片 | 填小节、页码及组员复核方式 |
| 其他实际用过的 AI 工具 | 由对应组员补填真实用途 | 填影响的文件、测试、图表或校对范围 |

课程允许用生成式 AI 辅助编码、调试、规划和校对。需要用 AI 生成报告或幻灯片时，使用 take-home 作业指定的 AI Learning Assistant。业务解读和批判性评价由组员自己写。对外部生成或改编的代码，注明对应文件和来源，并说明如何验证。可用 PR、提交或测试记录作为证据。[课程作业要求，第 7、9 节](https://ispace.bnbu.edu.cn/mod/assign/view.php?id=393099)

## 2. 系统实现章节 · DeepSeek 助手

以下是可以引用的系统事实和验收结果。组员在报告中结合自己的业务问题解释其用途与局限。

**模型与流程。** 提供方是 DeepSeek，默认模型为 `deepseek-flash`，香港站已有同一模型的运行记录。系统把问题、当前筛选范围、可用日期和分组标签交给模型。模型从允许的工具中选择并返回参数。Analysis 服务核对指标、日期和筛选范围，调用后端工具计算。界面展示工具名称、数据范围及程序算出的数值。模型可围绕工具结果给出简短解读，解读须通过输出校验。[系统提示和工作流](../assistant.py) · [工具代码](../assistant_tools.py)

| 工具 | 作用 |
| --- | --- |
| `booking_summary` | 统计预订、严格取消、No-Show 或平均房价等指标 |
| `compare_groups` | 按酒店、渠道、客群等分组比较某项指标 |
| `arrival_forecast` | 计算前一晚仍有效的预订中预计到店或预计未到店的笔数 |
| `explain_limit` | 说明现有数据或筛选条件无法回答的原因 |

**数字怎么核对。**

| 香港站实测提问 | 工具与结果 | 独立核对 |
| --- | --- | --- |
| 比较该演示批次两家酒店的预订量 | `compare_groups`。城市酒店 418 笔、度假酒店 238 笔，合计 656 笔 | 对照 [656 笔公开示例 CSV](../data/demo.csv) 的酒店分组 |
| 城市酒店 2017-08-10 预计多少笔到店 | `arrival_forecast`。58 笔前夜有效预订，预计 56.94 笔到店 | Analysis 复算得到相同预测。源样例中实际到店为 57 笔，预测和观测值分别记录。[复算结果](../evidence/hong-kong/analysis-recovery/result.json) |

**失败和回退。**

- **选中的批次没有当天数据。** 在 2017 年历史批次问「今天预计多少笔不到店」，服务端先检查该日期是否在已导入批次内。找不到当天记录时，界面说明原因并给出可查的历史日期。这一轮的校验由服务端完成。
- **DeepSeek 请求超时或工具计划无效。** 对本地规则能识别的问题，平台切换到本地统计并标明来源。若工具已经完成计算但文字解读超时或校验失败，页面保留服务器算出的数字和工具证据。无法确认指标或范围时，提示用户调整问题或筛选条件。[助手测试](../tools/test_assistant.py)

## 3. 提交前核对

- 每位组员确认工具、用途及对应文件。将模板中待确认的条目补齐，再用一张短表放入附录。
- 系统实现章节引用一次 DeepSeek 工作流、一次数字核对和一个失败案例。
- 截图和日志确认与报告版本一致。评阅材料使用课程样例和经过核对的日志。

[Issue #4](https://github.com/jiang4wqy/hotel-arrival/issues/4)
