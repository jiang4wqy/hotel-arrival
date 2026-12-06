# 香港 ECS 单节点部署

操作目录为项目根目录。服务器采用 Ubuntu 24.04，K3s 自带 containerd、Traefik、local-path 存储和 metrics-server。购买页的自动释放时间由阿里云管理。

## 首次启动集群

在新 ECS 上以 root 身份操作。给项目域名设置指向该 ECS 公网 IP 的 A 记录，开放公网 TCP 80、443。SSH 可仅向运维端开放。集群管理用本机 kubeconfig。

```bash
export HOTEL_HOST='替换为香港项目域名'
bash deploy/hk/cluster.sh
```

脚本先通过 Let's Encrypt 的 HTTP-01 验证签发本站证书，再启动 K3s。已有证书时，将 `TLS_CERT` 和 `TLS_KEY` 分别设为完整证书链与私钥路径。重复执行会复用现有证书和集群。独立模式签发的证书覆盖本次演示期；若延长服务器使用期限，需要把续签改为经 Ingress 验证并同步 `hotel-tls`。安装器来源见 [K3s 文档](https://docs.k3s.io/quick-start) 和 [Helm 3 文档](https://helm.sh/docs/v3/intro/install/)。

## 发布、迁移、开放网页

先在 ACR 准备三个镜像 `hotel-profile`、`hotel-datasets` 和 `hotel-analysis`，自行构建时可赋同一新标签。12 月 6 日香港终验使用下列分服务版本。把 ACR 拉取账号的 Docker 配置单独保存在服务器上的受保护文件中，配置的 `auths` 仅包含这一个仓库域名。登录信息、证书私钥与数据库密码都放在源码包之外。

```bash
export ACR_REGISTRY='替换为 ACR 公网登录域名'
export ACR_NAMESPACE='替换为项目命名空间'
export IMAGE_TAG='hk-staff-planning-20261206-v1'
export PROFILE_IMAGE_TAG="$IMAGE_TAG"
export DATASETS_IMAGE_TAG="$IMAGE_TAG"
export ANALYSIS_IMAGE_TAG="$IMAGE_TAG"
export ACR_CONFIG_JSON='/root/hotel-secrets/acr-pull.json'
# DEMO_USER、DEMO_PASSWORD 从受保护的环境读取；交互运行时也可按提示输入。
# 运行线上智能体时，从受保护的环境注入 HOTELARRIVAL_DEEPSEEK_API_KEY。
# 三个服务共享随机 HOTEL_SESSION_KEY，以便网页会话在滚动更新后继续有效。
bash deploy/hk/release.sh prepare

# 先按 DEPLOY.md 的迁移步骤生成自己的三份 SQLite 快照。
export SNAPSHOT_DIR="/path/to/your/snapshots"
bash deploy/hk/release.sh migrate
bash deploy/hk/release.sh publish
bash deploy/hk/release.sh status
```

`prepare` 首次安装时保留内部入口，等待 MySQL、持久卷和三个业务服务准备就绪。在已经发布过的环境，它保留原 Ingress。`migrate` 将三个快照分别传给其所属服务，由现有迁移程序逐条验证，重复运行会核对已存在记录；输出保留每个服务的 `verified` 和 `inserted` 数量。`publish` 将证书导入系统并开启 HTTPS Ingress。

展示时将 `status` 的三组镜像名称和 digest 与 ACR 控制台对照，记录 PVC 的 Bound 状态及 Ingress 域名，再从外网读取同一批次和已保存报告。请将真实终端输出与网页截图保存在证据目录，截图前遮住凭据。

## 实测 HPA

本组测试从 ECS 的回环地址经 Traefik 和 TLS 进入分析服务，观察 `hotel-arrival` 命名空间。这个路径可以验证应用扩缩容，公网带宽和校外访问时延需另行测量。

1. 在网站上传 [data/demo.csv](../../data/demo.csv)。在已登录的浏览器打开 `/api/datasets`，从文件名和行数确认这批 656 笔预订，记录其批次 ID。16 笔课堂 CSV 用于操作演练，本项固定校验 656 笔。
2. 在该 ECS 使用可查看该命名空间 HPA、Deployment、Pod、事件与 Pod CPU 指标的 Kubernetes 身份。确认 Ingress 监听本机 443、站点证书有效，analysis 为 1 个就绪副本。设置 `HOTEL_INGRESS_HOST` 为 Ingress 主机名，`HOTEL_BATCH_ID` 为上一步 ID。将本次课堂登录的 `DEMO_USER` 与 `DEMO_PASSWORD` 经受保护的环境提供给进程。
3. 从项目根目录执行 `python3 tools/verify_hk_hpa.py ./hpa-run-01`，结果写入新目录。脚本只读取已有批次的经营指标，最多 8 个并发工作线程，限速逐级提升至每秒 10 个请求。停止流量后继续观察缩容。错误率或延迟超过脚本条件时自动停测。
4. `trace.csv` 按时间记录完成请求数、CPU 占申请值百分比、期望及就绪副本数。`summary.json` 汇总测试结果。以 `02-ready-*.txt` 和 `04-returned-to-one.txt` 的真实集群输出分别确认扩容和恢复。
