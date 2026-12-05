# 香港站部署与验收

记录期间为北京时间 2026 年 12 月 5–6 日。正式站使用单台香港 ECS、K3s、Helm 和 Traefik。三个业务服务使用各自的镜像、Deployment、Service 和 MySQL 逻辑库。下面按作业任务查找运行证据。

| 作业任务 | 已核对的结果 | 证据 |
| --- | --- | --- |
| 1. 容器化 | 本机验证三个独立角色镜像和 Compose 网关 | [本地验收记录](../local-check.md) |
| 2. ACR | 三个镜像已推到私有 ACR，香港集群的运行镜像显示版本和摘要 | [私有仓库截图](acr/private-repositories.png) · [ACR 摘要](acr/registry-manifests.json) · [集群运行截图](acr/running-images.png) · [命令输出](acr/running-images.txt) |
| 3. Helm 与 MySQL | Helm 已发布，MySQL 的 2 GiB 持久卷为 Bound。替换 MySQL Pod 后仍挂载同一持久卷，三个逻辑库的内容摘要一致。迁移后的资料、656 笔示例预订和七日预测从公网回读通过 | [Helm 与工作负载](cluster/helm-deployments.png) · [持久卷](cluster/mysql-pvc.png) · [MySQL 恢复](cluster/mysql-recovery.txt) · [迁移回读](cluster/migration-readback.json) |
| 4. 公网 Ingress 与业务 | 课堂站通过 HTTPS 提供入口，分别路由到三个服务。实测导入 16 笔课程示例，查看图表，保存后重开报告，切换酒店偏好 | [Ingress 截图](cluster/ingress-https.png) · [导入](workflow/01-import.png) · [仪表板](workflow/02-dashboard.png) · [保存](workflow/03-saved-report.png) · [重开](workflow/04-reopen-report.png) · [偏好](workflow/05-profile.png) · [完整录像](workflow/demo.mp4) |
| 5a. HPA 扩缩容 | 实际完成 808 次经营总览请求，全部成功。副本数随负载从 1 扩至 2、3，停发流量后回到 2、1 | [时间线](hpa/timeline.png) · [原始采样](hpa/trace.csv) · [Kubernetes 伸缩事件](hpa/rescale-events.json) · [汇总](hpa/summary.json) |
| 5b. Analysis 副本恢复 | 从隔离环境删除一个就绪 Analysis Pod，5.705 秒后观测到两个副本恢复就绪。保留副本及内部 Service 各 11 次查询均正确，新 Pod 直连也通过 | [恢复方法与结果](analysis-recovery/README.md) · [采样](analysis-recovery/samples.csv) · [原始记录](analysis-recovery/result.json) |

公网录像使用 16 笔教学样例。迁移与压测使用 656 笔样例。副本恢复使用 418 笔城市酒店样例，并对其中一个日期复算。数据量对应不同实验。

HPA 实验在香港 ECS 上经过同一个 HTTPS Ingress 发起，测量后台工作负载及伸缩过程。恢复验证只覆盖应用容器替换和采样期间的查询。当前部署的主机、K3s 控制平面和数据库都位于同一台 ECS，整机故障和双 IP 入口另行验证。
