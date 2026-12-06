# 香港部署的 SQLite 迁移样本

三个文件分别来自用户偏好、数据集、分析服务。通过平台的正常接口保存了 Resort Hotel 偏好，导入课程项目的 `data/demo.csv`，再生成 City Hotel 连续七天的到店预测。样本含 656 条预订。服务停止后使用 SQLite 备份接口导出三个文件，并通过数据库完整性检查。

[迁移前的实际报告截图](sqlite-before.png) 取自本机 SQLite 副本。打开报告后点击 **Open detailed forecast**，再点击 **Reveal actuals**，即可查看预测与实际到店数。[源数据校验记录](manifest.json) 保存了这份报告、其订单批次和偏好的内容摘要。

在香港 MySQL 完成导入后，从项目根目录运行以下命令。替换站点地址，在本机设置 `DEMO_USER` 和 `DEMO_PASSWORD`，或通过 `--env-file` 指定本机私有配置。

```sh
python tools/verify_hk_migration.py verify https://YOUR-HOTEL-HOST evidence/hk-migration-source/manifest.json
```

输出的三个 `PASS` 分别表示公网接口返回的偏好、订单及报告与 SQLite 源数据一致。打开输出末尾的报告链接，可在相同视图保存迁移后截图。验证数据库持久化时，等 MySQL Pod 重新就绪后再次运行同一命令，保留两次输出。
