#!/usr/bin/env bash
# Takes one consistent InnoDB snapshot of the three application schemas.
set -euo pipefail
umask 077
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
dir=/root/hotel-arrival-hk/backups
install -d -m 0700 "$dir"
cd "$dir"
exec 9>snapshot.lock
flock -w 40 9
name="hotel-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
tmp=$(mktemp .dump.XXXXXXXX)
trap 'rm -f "$tmp" "$tmp.sha256"' EXIT
kubectl -n hotel-arrival exec hotel-mysql-0 -- sh -ec '
    export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
    exec mysqldump --protocol=socket --user=root --single-transaction --quick --skip-lock-tables \
        --no-tablespaces --set-gtid-purged=OFF --hex-blob --databases hotel_profile hotel_datasets hotel_analysis
' | gzip -6 > "$tmp"
gzip -t "$tmp"
checksum=$(sha256sum "$tmp" | cut -d" " -f1)
printf '%s  %s\n' "$checksum" "$name" > "$tmp.sha256"
mv "$tmp.sha256" "$name.sha256"
mv "$tmp" "$name"
printf '%s\n' "$name"

