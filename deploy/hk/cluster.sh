#!/usr/bin/env bash
# Bootstrap a fresh Ubuntu Hong Kong ECS. Run as root on the target.
set -euo pipefail
umask 077
: "${HOTEL_HOST:?Set the public DNS name for this ECS}"
[[ $EUID == 0 ]] || { echo 'Run as root on the new Hong Kong ECS.' >&2; exit 1; }
[[ $HOTEL_HOST =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ && $HOTEL_HOST == *.* ]] ||
    { echo 'HOTEL_HOST must be a DNS hostname.' >&2; exit 1; }

fullchain=${TLS_CERT:-/etc/letsencrypt/live/$HOTEL_HOST/fullchain.pem}
privkey=${TLS_KEY:-/etc/letsencrypt/live/$HOTEL_HOST/privkey.pem}
if [[ ! -s $fullchain || ! -s $privkey ]]; then
    if [[ -n ${TLS_CERT:-} || -n ${TLS_KEY:-} ]]; then
        echo 'Check both supplied certificate paths.' >&2; exit 1
    fi
    if [[ -n $(ss -H -ltn 'sport = :80') ]]; then
        echo 'HTTP port 80 is in use. Supply an existing certificate or use an Ingress ACME solver.' >&2; exit 1
    fi
    getent ahostsv4 "$HOTEL_HOST" >/dev/null || { echo 'Public DNS is not ready.' >&2; exit 1; }
    if ! command -v certbot >/dev/null; then
        apt-get -o DPkg::Lock::Timeout=180 update -qq
        DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=180 install -y --no-install-recommends certbot
    fi
    certbot certonly --standalone --preferred-challenges http --non-interactive --agree-tos \
        --register-unsafely-without-email --keep-until-expiring --cert-name "$HOTEL_HOST" -d "$HOTEL_HOST"
fi
openssl x509 -in "$fullchain" -noout -checkhost "$HOTEL_HOST" -checkend 0 >/dev/null

tmp=$(mktemp -d)
trap 'rm -f "$tmp/install-k3s" "$tmp/install-helm"; rmdir "$tmp"' EXIT
if ! systemctl is-active --quiet k3s; then
    if [[ -f /etc/rancher/k3s/k3s.yaml ]]; then
        systemctl start k3s
    else
        curl -fsSL --retry 3 https://get.k3s.io -o "$tmp/install-k3s"
        INSTALL_K3S_CHANNEL=stable sh "$tmp/install-k3s" server --secrets-encryption --write-kubeconfig-mode=600
    fi
fi
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
# A new server may be active before its kubelet has registered a Node.
registration_deadline=$((SECONDS + 180))
until [[ -n $(kubectl get nodes -o name --request-timeout=5s 2>/dev/null) ]]; do
    if (( SECONDS >= registration_deadline )); then
        echo 'No Kubernetes node registered within 180 seconds.' >&2; exit 1
    fi
    sleep 2
done
kubectl wait --for=condition=Ready node --all --timeout=240s
if ! command -v helm >/dev/null; then
    curl -fsSL --retry 3 https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 -o "$tmp/install-helm"
    USE_SUDO=false VERIFY_CHECKSUM=true bash "$tmp/install-helm"
fi
helm version --short
k3s --version
kubectl -n kube-system wait --for=create deployment/traefik --timeout=300s
kubectl -n kube-system rollout status deployment/traefik --timeout=300s
kubectl get storageclass local-path
