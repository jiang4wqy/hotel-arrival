# Local MySQL migration check

Tested on 2 December 2026 using Docker Desktop, the project's application image, and MySQL **8.4.13**. The test created two temporary containers on a private Docker network with no published ports. It loaded the database initialization script from the rendered Helm chart. The test removed both containers, their anonymous volumes, and the test network afterwards.

| Service database | Initial import | Identical retry | Conflicting import | Large payload read-back |
| --- | --- | --- | --- | --- |
| profile | 2 inserted | 0 inserted, 2 verified | Transaction rolled back | SHA-256 matched |
| datasets | 2 inserted | 0 inserted, 2 verified | Transaction rolled back | SHA-256 matched |
| analysis | 2 inserted | 0 inserted, 2 verified | Transaction rolled back | SHA-256 matched |

Each source SQLite database contained a 96,012-byte UTF-8 JSON document and a small second record. The conflict case submitted a new ID and a conflicting existing ID together. Each target retained both original records, and the additional ID was absent. Each service account tried to read the other two initialized databases; all six reads were denied. Only generated fixture data was used.

To repeat from the project directory after building the Compose images, install Helm 3 and PyYAML in the **local test environment** and run:

```sh
python deploy/check_mysql_local.py
```

An executable outside PATH may be supplied with `--helm`. The test uses the image digest specified in the Helm chart. The live Kubernetes deployment, PVC recovery and ECS availability require their own cloud evidence.
