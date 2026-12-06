# Hotel Intelligence Platform｜酒店预订经营分析

运营人员可以上传酒店预订台账，比较取消、爽约、房价和渠道。在 Staff planning 中选择一个到店日，可以分别查看提前 7 天、3 天和 1 天时的预测，用来排初班、调整支援和确认次日安排。每行代表一笔预订。AI 助手能用中文或英文查询当前批次，并将回答保存为可重开的报告。

本次演示使用[香港课堂站](https://hotel.47.243.69.145.sslip.io/)。首页可直接浏览，进入工作区后用课堂账号登录，同一浏览器可记住登录七天。香港 ECS 将于北京时间 2026 年 12 月 10 日 16:00 自动释放。

[直接演示 2017 年 8 月 11 日度假酒店排班](https://hotel.47.243.69.145.sslip.io/#/planning?example=0&date=2017-08-11)。提前 7 天预计 35.5 笔到店，提前 3 天为 32.7 笔，前一晚为 31.5 笔。点击 **Reveal actual arrivals** 可对照当天实际的 30 笔。完整酒店台账下的合计包含对后续新订房的估算；按单一渠道或客群筛选时，只显示当时已订的订单。

[本机网站](http://127.0.0.1:8765/) · [模型与数据](data/README.md) · [Docker、ECS 与 Helm 部署](DEPLOY.md) · [课程作业要求](https://ispace.bnbu.edu.cn/mod/assign/view.php?id=393099)

[首页实景](evidence/hotel-intelligence-home.png) · [经营总览](evidence/hotel-intelligence-overview.png) · [已保存报告](evidence/hotel-intelligence-briefing.png)

[作业最终文件](submission/) · [项目计划与验收](PROJECT_PLAN.md) · [香港部署证据](evidence/hong-kong/README.md) · [组员分工](docs/GROUP_C_CONTRIBUTIONS.md) · [AI 使用记录](docs/AI_USE_DISCLOSURE_TEMPLATE.md)

## 在本机打开

本机快速演示需要 Python 3.12、Flask、SQLAlchemy 和 requests。从此目录执行以下命令，再打开 [本地前台页面](http://127.0.0.1:8765)。已运行的预览可直接打开。需要新建环境时，可先安装 `requirements.txt` 中的依赖。

网页从本地加载字体和图片。大厅横幅为此项目生成的酒店场景示意图。标题及界面字体分别采用 [Cormorant Garamond](web/desk-display-OFL.txt) 和 [DM Sans](web/desk-sans-OFL.txt)。

```powershell
./tools/start_desk.ps1
```

macOS 或 Linux 在同一目录运行下面的命令。Python 不叫 `python3.12` 时，用 `PYTHON=python3 ./tools/start_desk.sh` 指定。数据保存在 `~/.local/state/HotelArrivalDesk`（设置了 `XDG_STATE_HOME` 时放在其下）。

```bash
./tools/start_desk.sh
```

启动器只监听本机回环地址，并启动三个独立服务。Windows 上偏好、批次和报告保存在当前用户的 `%LOCALAPPDATA%/HotelArrivalDesk` 中。关闭启动进程后可用同一命令重新打开。云端环境使用 HTTPS 和项目评阅账号。

## DeepSeek 本机凭据

在项目目录运行 `./tools/deepseek.ps1 Save` 可输入或轮换密钥。Windows 用当前账户加密保存到 `%LOCALAPPDATA%/HotelArrivalDesk/deepseek-key.dpapi`。运行 `./tools/deepseek.ps1 Check` 可通过 DeepSeek 官方模型列表验证凭据。准备启动本机演示或 Docker Compose 时，在同一 PowerShell 窗口运行 `./tools/deepseek.ps1 Load`，启动器会将 `DEEPSEEK_API_KEY` 传给分析服务。macOS/Linux 可在同一终端先运行 `read -rs HOTELARRIVAL_DEEPSEEK_API_KEY && export HOTELARRIVAL_DEEPSEEK_API_KEY`，输入后回车。模型服务地址为 [DeepSeek 官方 API](https://api-docs.deepseek.com/)。

## 课堂演示

1. 在首页点 **Download example CSV**，保存[16 笔企业预订示例](web/classroom-example.csv)。点 **Enter Platform** 进入工作区，在 **Import booking data** 选择该文件，点 **Import CSV**。选 **All properties** 可核对这 16 笔预订，平均房价为 €81.75。要直接浏览同一组记录，点 **Open example in dashboard**。单文件上限为 5 MiB、25,000 笔。
2. 在 **Analytics** 切换酒店、日期或市场细分，比较不同组的预订笔数、取消和未到店情况。严格取消只包含 Canceled，未正常到店包含 Canceled 与 No-Show。平均房价为所选记录 ADR 的简单平均，单位为欧元。
3. 要分析完整夏季记录，先导入 **Use official example** 的 15,885 笔预订。在 **AI Assistant** 选城市酒店，问“2017 年 8 月 10 日预计有多少笔预订到店？”。该日的 103 笔历史预订中，58 笔在前夜仍有效，模型预计 56.9 笔到店。回答附工具输出和实际筛选范围。两家酒店比较时应先选择全部酒店。
4. 在 **Reports & Data** 上传新 CSV、切换批次，或重开刚保存的报告。可下载独立 HTML，或通过打印另存 PDF。样例包含[历史预订台账](web/operations-summer.csv)和[前夜交班快照](web/city-week.csv)。原始逐笔名单只在本机或项目服务器处理。

**连续追问示例**　在夏季样例选 **Resort Hotel**，问“明天预计有多少订了房却不来的？”，再问“今天”。助手会解释当日是否有记录，提供实际有订单的日期。点 **2017-08-31**，可查看 42 笔前夜有效预订的预计未到店数和工具计算依据。预计未到店涵盖临时取消和爽约；查询当天登记为 No-Show 的订单会得到另一项统计。更换酒店或批次会开始新的对话。

### 旧版前台交班回放

从[前台回放入口](http://127.0.0.1:8765/desk.html)可沿用原来的训练样例与已保存交班单。

1. 首页点 **A week in Lisbon**。系统导入[里斯本 418 笔预订](web/city-week.csv)并打开期间分析。点日期 **10 Aug 2017** 进入单日交班，58 笔有效预订预计到店 56.9 笔。点 **Reveal actuals** 可见实际 57 笔，历史平均法预测 56.3 笔。
2. 回首页点 **The resort week**，打开[度假酒店同一周的 238 笔预订](web/resort-week.csv)。8 月 9 日模型估计 23.7 笔，基准 23.6 笔，实际 22 笔，这一天基准更接近。
3. 点 **The summer season** 打开[完整测试期的 9,357 笔预订](web/evaluation-2017.csv)，可切换酒店和月份。**Booking patterns** 按提前预订天数、过往取消记录及星期几分析当前酒店与期间。星期几用实际有记录日期的日均量，分组到店率只计算有标签的预订。
4. 从 **Open peak day** 或日期表进入交班单，点击 **Print briefing** 打印。**Saved briefings** 可重开分析。在首页展开 **Use your own bookings**，上传同格式的 CSV 即可得到自己的结果。`actual_arrival` 可省略。

平台按酒店和日期汇总**上传批次**。原作者数据来自葡萄牙两家酒店，留出的 184 个酒店日里，模型的平均绝对误差为每天 **0.722** 笔，历史平均法为 **0.917** 笔。换酒店后需用新数据重新检验。[原作者数据](https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/)

## 三个服务

| 服务 | 请求 | 保存的数据 |
| --- | --- | --- |
| 用户资料 | `GET/PUT /api/profile`，提供网页、样例下载 | 项目演示账号选择的酒店 |
| 数据管理 | `POST/GET /api/datasets` 上传或列出批次，`GET /api/datasets/<id>` 读取批次 | 批次元数据与逐笔预订，各自按批次编号保存 |
| 业务分析 | `POST /api/analysis/overview`、`/api/analysis/assistant` 和 `/api/analysis/business-reports` 用于筛选、提问和保存。通过 `GET /api/analysis/reports/<id>` 重开，加 `/export` 下载 HTML。旧版交班单仍使用 `POST /api/analysis/reports` | 预测数、分析快照、交班简报和工具依据 |

串联方式：浏览器通过同一入口访问三个服务；分析服务用已认证的内部 HTTP 请求读取批次，使用封存的逻辑回归模型预测，再写入自己的数据库。每个服务使用独立数据存储，两个跨表记录在同一个事务中保存。本地快速演示和 Compose 使用 SQLite，ECS 部署使用 Helm 管理的 MySQL。

## 验证与云端验收

```powershell
py -3.12 -B tools/verify_platform.py
py -3.12 -B tools/verify_operations.py
py -3.12 -B tools/test_assistant.py
```

此测试创建三个临时服务，真实上传样例，交叉验证有标签与无标签的预测，并重启后读回原报告。复现实验所需的原始数据、训练入口、版本与划分见 [数据说明](data/README.md)。

安装 Python Playwright 且本机有 Edge 时，可运行 `py -3.12 -B tools/verify_browser.py`。脚本在独立临时数据库中验证桌面和手机的上传、筛选、日报、助手、报告重开和下载。

本机已用三个单独构建的 Docker 镜像和 Nginx 网关完成同一批次的 HTTP 验证。复测脚本为 `tools/verify_gateway.py`，在设置项目演示账号环境变量后，以 Compose 本地地址为参数运行。[本地验收证据](evidence/local-check.md)

上 ECS 后需另行保存 ACR digest、公网 HTTPS 工作流、Helm 与 MySQL 迁移，以及 HPA 扩容和副本恢复的运行证据。**第二个公网入口**留到第一阶段验收后补：同一域名分别通过两个 IP 调出同一批次，核验后才能在课程报告中列为完成。凭据、云端配置秘密和本地运行数据库留在项目目录以外。

[服务间数据传输与工程取舍](docs/ANALYSIS_DATA_TRANSFER_NOTES.md)
