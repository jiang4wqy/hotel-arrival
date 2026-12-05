# Hotel Arrival · 部署与验收

英国课堂站已用 Caddy 提供公网 HTTPS，后台使用 Docker Compose 与 SQLite。课程完整版的部署目标是在专用 ECS 的 K3s 集群中运行三个应用和 MySQL，通过 Kubernetes Ingress 提供 HTTPS。应用分别提供 `/api/profile`、`/api/datasets`、`/api/analysis`，首页由 profile 提供。每个服务监听容器端口 8000，只访问自己的数据库。分析服务通过已认证的 HTTP 请求读取批次。课堂账号和内部评阅账号分别验证；应用自身的 `GET /health` 供容器健康探针使用。

## 1. 本地 Docker / SQLite

在项目根目录运行。需要 Docker（Linux 容器）和 Compose v2。PowerShell 中以下命令仅在当前终端设置演示凭据，密码通过隐藏输入提供。评阅账号通过私密渠道发给教师。

```powershell
$env:DEMO_USER = 'reviewer'
$env:DEMO_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Local demo password' -AsSecureString)).Password
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

在本机打开 `http://127.0.0.1:8080`，登录后选择酒店，上传 `data/demo.csv` 或点击样例入口，生成并保存交班简报。如果 8080 正被使用，启动前设置 `$env:HOTEL_PORT='18080'`，访问时改用该端口。记录所选酒店、样例日期、批次与报告编号。普通 `docker compose down` 会保留三个独立数据卷。生产环境使用 MySQL。

## 2. 云端前置条件

### 英国课堂站（公网访问）

同学用浏览器打开课堂主网址，在登录框输入单独分发的课堂账号和密码即可。本机关闭代理后已验证登录与分析。课堂成员共用示例、批次和报告，上传练习请使用公开样例。[打开英国酒店课堂站](https://hotel.86.53.181.46.sslip.io/)

备用域名指向同一台英国机和同一课堂网关。测试时，本机使用系统代理可以访问备用域名，关闭代理后连接被重置。[备用入口](https://hotel.campuspass-uk.duckdns.org/)

公网请求由 Caddy 在 443 端口按域名转发到 `127.0.0.1:18081`。课堂 Nginx 网关验证课堂账号，再使用服务器保存的内部凭据访问酒店应用。网关内存上限 32 MiB，分析助手的共享配额为每分钟 3 个请求，最多 2 个同时执行。超额时返回 429，提示 20 秒后重试。配置见[课堂网关 Compose](deploy/uk-classroom/compose.yaml) 与 [Nginx 配置](deploy/uk-classroom/nginx.conf)。

英国机上的课堂网关是独立的 Compose 项目 `hotel-uk-classroom`。第一条命令查看课堂网关状态；更新配置后用第二条命令启动该服务。

```sh
docker compose -f /opt/hotel-arrival-trial/classroom/gate/compose.yaml ps classroom
docker compose -f /opt/hotel-arrival-trial/classroom/gate/compose.yaml up -d classroom
```

### 英国评阅入口（SSH 隧道）

英国机私下试用时，网关只绑定远端回环端口 18080。在已配置 `uk-server` SSH 别名的电脑上，如需重新建立隧道，运行 `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18865:127.0.0.1:18080 uk-server`，再打开 [英国试用版](http://127.0.0.1:18865/)。隧道已开时可以直接访问。项目的试用账号单独保存在本机用户目录，未收入源码仓库。

服务器用固定入口 `/opt/hotel-arrival-trial/uk-trial up` 启动 Compose 项目 `hotel-uk-trial`，用 `/opt/hotel-arrival-trial/uk-trial ps` 查看状态。入口自动读取同目录下的 `trial.env`（评阅账号、密码和镜像标签）和 `model.env`（仅供 Analysis 使用的 DeepSeek 密钥）。三个角色各有独立镜像和 SQLite 卷，连同 Nginx 共四个容器，合计限用 1 个 CPU 核、576 MiB 内存。镜像构建、配置权限、固定入口安装和回滚步骤见[英国试用版发布与回滚](deploy/uk-trial.md)。

在英国服务器的当前发布目录运行以下命令。第一条验收上传、报告回读和连续追问。第二条导入 15,885 行夏季样本，请 DeepSeek 回答到店预测、两家酒店取消率和实际未到店笔数三个问题，核对工具结果，并保存和回读第一问的报告。

```sh
python3 tools/verify_uk_trial.py http://127.0.0.1:18080 --env-file /opt/hotel-arrival-trial/trial.env
python3 tools/verify_live_agent.py http://127.0.0.1:18080 --env-file /opt/hotel-arrival-trial/trial.env --save-report
```

三问脚本每题输出一条 JSON，包含模型名称、回答和工具结果。通过隧道登录后，在试用站点地址后加上第一条 JSON 的 `report_route`（`/#/reports/saved/<报告编号>`），即可查看已保存的预测报告。已完成的操作及结果见[项目验收记录](evidence/local-check.md)。

### 课程完整版（ECS / K3s）

英国课堂站已验证公网 HTTPS、Docker Compose、三个应用和 SQLite。课程环境仍需验证 ACR 镜像推送、K3s 上的 Helm 发布与 MySQL 迁移、PVC 绑定、Kubernetes HTTPS Ingress 和 HPA 扩缩容。

- 一台可管理的专用 Linux ECS、一个已许可使用的 ACR 命名空间和三个仓库。4 GiB 内存是此小型演示的起始建议，按实际 Pod 指标调整。数据库用 K3s 本地持久卷，系统盘要留出镜像、数据库和日志空间。
- 一套可用的单节点 K3s，启用 Traefik、local-path 存储供应器和 metrics-server；操作终端有 `kubectl`、Helm 3、Python 3。使用更换过域名或入口的旧服务器前先核对端口占用。Kubernetes 管理入口仅限管理网络，本项目的 MySQL 不开放公网端口。[K3s 安装要求](https://docs.k3s.io/installation/requirements)
- 单独的项目域名或子域名，第一阶段设 **一个 A 记录** 指向此 ECS。为该域名准备受信任的 TLS 完整证书链和私钥，可使用已有通配符证书或云证书服务签发的证书。证书私钥放在项目外。公网开放 HTTPS 443，不需要将本机 Docker 的 8080 对外开放。
- 下列云端示例使用 Bash。先用 `kubectl config current-context` 和 `kubectl get nodes -o wide` 核对目标集群。确认一个节点 Ready、`kubectl get storageclass` 存在默认存储类、`kubectl top nodes` 能读取指标。单节点无法证明整机故障时仍能提供服务。

## 3. 构建并发布 ACR 镜像

从 ACR 控制台复制**当前实例的登录域名**和已授权的命名空间。下面的变量由操作人填入，不向公开仓库存凭据。用 Docker 登录 ACR。标签取本次项目版本号，同一次演示的三个仓库使用同一标签；改代码后换新标签。跨架构构建时按 ECS 的架构指定平台。

```bash
set -e
read -rp 'ACR registry host: ' REGISTRY
read -rp 'ACR namespace: ' REGISTRY_NS
read -rp 'ACR login user: ' ACR_USER
read -rp 'Unique release tag: ' TAG
read -rsp 'ACR password: ' ACR_PASSWORD; echo
printf '%s' "$ACR_PASSWORD" | docker login "$REGISTRY" -u "$ACR_USER" --password-stdin
unset ACR_PASSWORD
for role in profile datasets analysis; do
  docker buildx build --platform linux/amd64 --build-arg "ROLE=$role" \
    -t "$REGISTRY/$REGISTRY_NS/hotel-$role:$TAG" --push .
done
```

对于 ARM64 ECS，将目标改为 `linux/arm64`。保存 ACR 镜像版本与 digest 的记录。不要截取登录界面或密钥。

## 4. 部署三个服务和数据库

先创建独立命名空间，运行初始化脚本，为三个服务各生成一个数据库凭据。脚本不输出秘密值，重复运行会复用已有 Secret。持久卷仍有数据时要保留现有数据库 Secret，并通过平台的既有备份机制保管；重新生成密码并不会同步修改已初始化的 MySQL 用户。

```bash
kubectl create namespace hotel-arrival --dry-run=client -o yaml | kubectl apply -f -
python3 deploy/init_secrets.py
read -rp 'Project domain: ' HOSTNAME_PROJECT
read -rp 'Certificate fullchain path: ' FULLCHAIN
read -rp 'Certificate private key path: ' TLS_KEY
kubectl -n hotel-arrival create secret tls hotel-tls --cert="$FULLCHAIN" --key="$TLS_KEY"
```

私有 ACR 使用对这三个仓库只有读取权限的凭据。用临时目录进行一次独立的 Docker 登录，避免把个人 Docker 配置中其他仓库的凭据交给集群。以下命令在拥有 Docker 客户端和 kubectl 的同一终端执行；如果使用公共仓库，可省略这一段和下一段中的 `imagePullSecrets` 参数。

```bash
ACR_TMP=$(mktemp -d)
read -rp 'ACR pull-only username: ' PULL_USER
read -rsp 'ACR pull-only password: ' PULL_PASSWORD; echo
printf '%s' "$PULL_PASSWORD" | docker --config "$ACR_TMP" login "$REGISTRY" -u "$PULL_USER" --password-stdin
unset PULL_PASSWORD
kubectl -n hotel-arrival create secret generic hotel-acr \
  --type=kubernetes.io/dockerconfigjson --from-file=".dockerconfigjson=$ACR_TMP/config.json"
rm -f "$ACR_TMP/config.json"
rmdir "$ACR_TMP"
```

用项目 Helm chart 一起部署 MySQL StatefulSet、持久卷、三个应用 Deployment 和 Service、Ingress 与分析 HPA。首次先关闭入口，给已有 SQLite 数据留出迁移窗口。MySQL 第一次启动时初始化三个逻辑数据库和三个专用账号；服务落库时使用 `utf8mb4`。

```bash
COMMON=(--namespace hotel-arrival
  --set-string "images.profile=$REGISTRY/$REGISTRY_NS/hotel-profile:$TAG"
  --set-string "images.datasets=$REGISTRY/$REGISTRY_NS/hotel-datasets:$TAG"
  --set-string "images.analysis=$REGISTRY/$REGISTRY_NS/hotel-analysis:$TAG"
  --set-string "ingress.host=$HOSTNAME_PROJECT"
  --set-string 'imagePullSecrets[0].name=hotel-acr')
helm lint deploy/chart "${COMMON[@]}"
helm upgrade --install hotel-arrival deploy/chart "${COMMON[@]}" --set ingress.enabled=false --wait --timeout 12m
kubectl -n hotel-arrival get deploy,sts,svc,pvc,hpa
```

### 将 SQLite 演示数据迁到云 MySQL

先在本地三个服务完成一次保存资料、上传和生成简报，之后暂时停止界面写入。用 SQLite 备份 API 取得一致快照。以下在两端皆可访问的管理终端运行（本地 Docker context、云 kube context）。快照可能包含用户上传的内容，只用匿名演示数据，不放进源码 ZIP。

```bash
SNAPDIR=$(mktemp -d)
for role in profile datasets analysis; do
  docker compose exec -T "$role" python -c "import sqlite3 as s; a=s.connect('/state/$role.sqlite'); b=s.connect('/tmp/$role.snapshot'); a.backup(b); b.close(); a.close()"
  docker compose cp "$role:/tmp/$role.snapshot" "$SNAPDIR/$role.sqlite"
  pod=$(kubectl -n hotel-arrival get pod -l "app=hotel-$role" -o jsonpath='{.items[0].metadata.name}')
  kubectl -n hotel-arrival exec -i "$pod" -- python -c "import sys;open('/tmp/$role.snapshot','wb').write(sys.stdin.buffer.read())" < "$SNAPDIR/$role.sqlite"
  kubectl -n hotel-arrival exec "$pod" -- python deploy/migrate.py "/tmp/$role.snapshot"
  kubectl -n hotel-arrival exec "$pod" -- python -c "from pathlib import Path;Path('/tmp/$role.snapshot').unlink()"
done
helm upgrade hotel-arrival deploy/chart "${COMMON[@]}" --wait --timeout 12m
```

确认三次输出中的 `verified` 行数有实际记录，保存脱敏的迁移日志，再用浏览器打开 `https://你的项目域名`，用云端评阅账号查同一批次和简报。三个服务共用一个私有演示账号；主管偏好使用固定的资料记录，管理账号口令独立保存于 Secret。脚本只插入不存在的记录，逐条核对原文。遇到同编号内容冲突会回滚本次数据事务。保留任一数据库中的已有独立记录。

用匿名样本和 Docker MySQL 实测的迁移、冲突回滚及权限隔离结果见 [本地迁移验证](evidence/mysql-local.md)。

## 5. 课程证据和恢复测试

经营分析助手在 Analysis 服务内运行。部署前可在当前进程设置 `HOTELARRIVAL_DEEPSEEK_API_KEY`，再运行已有的 `deploy/init_secrets.py`，将凭据写入项目命名空间的 `hotel-analysis-deepseek` Secret。Chart 仅向 Analysis 注入该 Secret。缺少凭据时，助手按界面提示使用本地统计工具。公网演示请在 Ingress 上用一份匿名批次验证上传、问答、保存和重开报告。应用请求只向模型发送问题和计算所需的汇总信息。

| 任务 | 实际验收 |
| --- | --- |
| 1–2 容器与 ACR | 保存本地容器、ACR 的三个独立仓库、镜像 digest、集群正在运行的 Deployment 镜像。 |
| 3 Helm 与 MySQL | 保存 Helm release、绑定的 PVC、三个迁移计数。登录同一账号重新打开云端报告，与本地快照对照。 |
| 4 三个服务与 Ingress | 用另一个网络通过 HTTPS 完成资料、上传、看板和生成报告；保存去标识化的截图和各服务名。 |
| 5 HPA 与恢复 | `kubectl -n hotel-arrival get hpa hotel-analysis -w` 和 `kubectl -n hotel-arrival get pod -l app=hotel-analysis -w` 分开观察。对自己演示环境的分析生成接口发起短时、限量的并发请求，观察副本数及 CPU；结束后等待恢复。另测试删除一个 analysis Pod，由 Deployment 自动补回；重开已有报告。保存真实时间、旧/新 Pod 名和可访问性。 |
| 6 第二入口（后续） | 第一阶段一个 ECS 入口。提交前再让两个经授权、可用的公网入口共同解析到同一域名。用 DNS 查询记录两个 IP，再分别执行 `curl --resolve "$HOSTNAME_PROJECT:443:$IP" -u "$DEMO_USER" "https://$HOSTNAME_PROJECT/api/datasets"`，交互输入口令，核对同一批次。只有两次验收都完成才标为实测。 |

CPU HPA 的目标是申请值的 65%，默认容许 1–3 个副本。短请求未触发扩容时，先核对 metrics-server、Pod 资源申请及观察时间；不把仅创建 HPA 当作扩容证据。删除一个受控副本能展示 Pod 恢复，但 MySQL、控制平面与这台 ECS 仍有单点。演示结束后按教师评阅窗口保留可访问性和最小云资源。

## 6. 清理

核对 `kubectl config current-context` 和项目命名空间后，用 `helm uninstall hotel-arrival --namespace hotel-arrival` 卸载本项目工作负载。快照、PVC、Secret、域名记录、ACR 仓库与 ECS 费用需要另外检查。仅在评阅完成、已导出应保留的资料、确认该命名空间专属本项目后，再删除该命名空间与不再使用的专属云资源。持续保留的 PVC 会继续使用磁盘。
