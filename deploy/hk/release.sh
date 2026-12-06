#!/usr/bin/env bash
# Run locally on the dedicated K3s server.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
ns=hotel-arrival
roles=(profile datasets analysis)
k=(kubectl --namespace "$ns")
h=(helm --namespace "$ns")
[[ -r $KUBECONFIG ]] || { echo 'Local K3s kubeconfig is unavailable.' >&2; exit 1; }

case "${1:-}" in
prepare)
    : "${ACR_REGISTRY:?Set the registry hostname}" "${ACR_NAMESPACE:?Set the ACR namespace}"
    : "${IMAGE_TAG:?Set the version pushed to ACR}" "${HOTEL_HOST:?Set the public hostname}"
    : "${ACR_CONFIG_JSON:?Set the private Docker config path}"
    python3 - "$ACR_CONFIG_JSON" "$ACR_REGISTRY" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    config = json.load(f)
auths = config.get("auths", {})
if set(auths) != {sys.argv[2]} or not auths[sys.argv[2]].get("auth"):
    raise SystemExit("Use a dedicated Docker config with only the requested registry and its pull credential.")
PY
    kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
    python3 deploy/init_secrets.py
    "${k[@]}" create secret generic hotel-acr --type=kubernetes.io/dockerconfigjson \
        --from-file=".dockerconfigjson=$ACR_CONFIG_JSON" --dry-run=client -o json |
        "${k[@]}" apply --server-side --field-manager=hotel-hk -f - >/dev/null
    # On a retry of an already published release, preserve its public ingress.
    ingress=false
    if [[ -n $("${k[@]}" get ingress "$ns" --ignore-not-found -o name) ]]; then ingress=true; fi
    values=(--set-string "ingress.host=$HOTEL_HOST" --set "ingress.enabled=$ingress" --set ingress.compressAssets=true
            --set-string 'imagePullSecrets[0].name=hotel-acr')
    if "${h[@]}" status "$ns" >/dev/null 2>&1; then values+=(--reuse-values); fi
    for role in "${roles[@]}"; do
        tag_var="${role^^}_IMAGE_TAG"
        role_tag="${!tag_var:-$IMAGE_TAG}"
        values+=(--set-string "images.$role=$ACR_REGISTRY/$ACR_NAMESPACE/hotel-$role:$role_tag")
    done
    helm lint deploy/chart --strict "${values[@]}"
    "${h[@]}" upgrade --install "$ns" deploy/chart "${values[@]}" --wait --timeout 12m
    "${k[@]}" get deploy,sts,pvc
    ;;
migrate)
    : "${SNAPSHOT_DIR:?Directory containing all three SQLite snapshot files}"
    for role in "${roles[@]}"; do
        [[ -s "$SNAPSHOT_DIR/$role.sqlite" ]] || { echo "Missing snapshot: $role" >&2; exit 1; }
    done
    # Execute in each service container so its scoped MySQL URL stays inside the cluster.
    for role in "${roles[@]}"; do
        "${k[@]}" exec -i "deployment/$role" -- sh -ec '
            umask 077
            file=$(mktemp /tmp/hotel-migrate.XXXXXX)
            trap '\''rm -f "$file"'\'' EXIT
            cat > "$file"
            python deploy/migrate.py "$file"
        ' < "$SNAPSHOT_DIR/$role.sqlite"
    done
    ;;
publish)
    : "${HOTEL_HOST:?Set the certified public hostname}"
    cert=${TLS_CERT:-/etc/letsencrypt/live/$HOTEL_HOST/fullchain.pem}
    key=${TLS_KEY:-/etc/letsencrypt/live/$HOTEL_HOST/privkey.pem}
    openssl verify -verify_hostname "$HOTEL_HOST" -untrusted "$cert" "$cert" >/dev/null
    "${k[@]}" create secret tls hotel-tls --cert="$cert" --key="$key" --dry-run=client -o json |
        "${k[@]}" apply --server-side --field-manager=hotel-hk -f - >/dev/null
    "${h[@]}" upgrade "$ns" deploy/chart --reuse-values --set ingress.enabled=true \
        --set-string "ingress.host=$HOTEL_HOST" --wait --timeout 12m
    "${k[@]}" get ingress "$ns"
    ;;
status)
    "${h[@]}" list
    "${k[@]}" get deploy,sts,svc,pvc,ingress,hpa
    "${k[@]}" get pods -o 'custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[0].ready,IMAGE:.spec.containers[0].image,IMAGE_ID:.status.containerStatuses[0].imageID'
    ;;
*) echo "Usage: bash $0 {prepare|migrate|publish|status}" >&2; exit 2 ;;
esac
