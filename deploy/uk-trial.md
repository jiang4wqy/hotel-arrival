# 英国试用版发布与回滚

项目名固定为 `hotel-uk-trial`。四个容器共用 1 核 CPU、576 MiB 内存。网关绑定 `127.0.0.1:18080`。三个应用各用自己的角色镜像和原有 SQLite 卷。

## 准备

从**本次发布目录**操作。保留上次发布目录、旧镜像及其标签，记录当前运行版本。按现有备份流程为三个 SQLite 库留存一致快照。新版本使用未占用的标签，旧标签留给回滚。

用服务器上的编辑器维护以下两个文件，设为发布账号可读、权限 `0600`。保留已有评阅账号与密码。文件放在发布目录之外。

| 文件 | 需要的变量 |
| --- | --- |
| `/opt/hotel-arrival-trial/trial.env` | `DEMO_USER`、`DEMO_PASSWORD`、当前版本的 `HOTEL_TRIAL_TAG` |
| `/opt/hotel-arrival-trial/model.env` | `HOTELARRIVAL_DEEPSEEK_API_KEY` |

仅 Analysis 的容器配置接收模型密钥。包装脚本会在更新前检查文件权限、必填变量及 Compose 配置。`check` 只显示镜像名。

## 构建与切换

在包含 `compose.yaml` 的新发布目录执行。下面的 `TAG` 换成此次发布的唯一标签。若已有经验证、包含本次代码的公共应用镜像，直接将 `BASE_IMAGE` 设为它的完整本地镜像名并跳过第一条构建。

```sh
set -eu
TAG=uk-v2
BASE_IMAGE="hotel-arrival-uk-app:$TAG"
docker build --build-arg ROLE=profile -t "$BASE_IMAGE" .
HOTEL_TRIAL_TAG="$TAG" HOTEL_TRIAL_BASE_IMAGE="$BASE_IMAGE" sh deploy/uk-trial.sh build
HOTEL_TRIAL_TAG="$TAG" sh deploy/uk-trial.sh check
HOTEL_TRIAL_TAG="$TAG" sh deploy/uk-trial.sh up
sh deploy/uk-trial.sh ps
```

包装脚本使用 `docker build` 逐一构建角色镜像。缺少 Buildx 时使用 Docker 经典构建器。三个角色镜像复用公共镜像的文件层，仅镜像配置中的默认 `ROLE` 不同。`up` 使用已构建的本地镜像，等待服务就绪后让 Nginx 重新解析上游地址。若 `up` 失败，查看 `ps` 并按下节恢复。

验收后，将 `trial.env` 的 `HOTEL_TRIAL_TAG` 更新为同一标签，再从本次发布目录安装固定入口。之后可从任意目录重建服务，评阅账号与模型密钥会从上述文件自动载入。

```sh
chmod 0755 deploy/uk-trial.sh
ln -sfnT "$(pwd -P)/deploy/uk-trial.sh" /opt/hotel-arrival-trial/uk-trial
/opt/hotel-arrival-trial/uk-trial check
/opt/hotel-arrival-trial/uk-trial up
```

## 回滚

对于已有独立角色镜像的旧版本，从旧发布目录执行 `HOTEL_TRIAL_TAG="$OLD_TAG" sh deploy/uk-trial.sh up`。验证成功后把 `trial.env` 的标签和固定入口恢复到旧版本。

第一次从单一应用镜像升级时，旧发布目录没有包装脚本。在**旧发布目录**用原标签与原 Compose 文件恢复。该旧版 Analysis 使用 `HOTELARRIVAL_DEEPSEEK_API_KEY` 作为模型配置的变量名。

```sh
set -eu
# OLD_TAG 设为切换前记录的原应用镜像标签。
export HOTEL_TRIAL_TAG="${OLD_TAG:?set previous image tag}" HOTEL_PORT=18080
old_compose() {
    docker compose -p hotel-uk-trial \
        --env-file /opt/hotel-arrival-trial/trial.env \
        --env-file /opt/hotel-arrival-trial/model.env \
        -f compose.yaml -f deploy/uk-trial.compose.yaml "$@"
}
old_compose up -d --no-build --pull never --wait
old_compose exec -T gateway nginx -s reload
old_compose ps
```

这两个回滚过程都复用现有卷，保留切换后新增的业务记录。
