#!/usr/bin/env bash
# À lancer une fois sur la VM VMware : sudo bash scripts/setup-vm.sh
set -euo pipefail
[ "$EUID" -eq 0 ] || { echo "Lancer avec sudo"; exit 1; }
K3S_VERSION='v1.36.7+k3s1'

echo "== Disque : l'installateur Ubuntu n'utilise souvent que la moitié du LVM"
lv=/dev/ubuntu-vg/ubuntu-lv
if [ -e "$lv" ]; then lvextend -r -l +100%FREE "$lv" || true; fi

echo "== Swap 4 Go"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo 'vm.swappiness=10' > /etc/sysctl.d/90-swap.conf && sysctl -q --system
fi

echo "== Paquets"
apt-get update
apt-get install -y curl git jq unzip pipx podman uidmap docker.io docker-compose-v2 gh open-vm-tools
command -v az >/dev/null || curl -sL https://aka.ms/InstallAzureCLIDeb | bash

echo "== k3s + Kyverno"
install -d /var/lib/rancher/k3s/server/manifests
cat > /var/lib/rancher/k3s/server/manifests/kyverno.yaml <<'YAML'
apiVersion: helm.cattle.io/v1
kind: HelmChart
metadata: {name: kyverno, namespace: kube-system}
spec:
  repo: https://kyverno.github.io/kyverno/
  chart: kyverno
  version: 3.10.0   # Kyverno v1.20.0 (le chart 3.9.2 du guide installe la v1.19.2)
  targetNamespace: kyverno
  createNamespace: true
  valuesContent: |-
    admissionController: {replicas: 1}
    backgroundController: {enabled: false}
    cleanupController: {enabled: false}
    reportsController: {enabled: false}
YAML
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="$K3S_VERSION" sh -
until kubectl -n kyverno rollout status deploy/kyverno-admission-controller --timeout=60s 2>/dev/null; do sleep 5; done

echo "== Namespaces, politiques, mot de passe PostgreSQL"
cd "$(dirname "$0")/.."
kubectl apply -f policies/
kubectl -n staging get secret taskapp-db >/dev/null 2>&1 ||
  kubectl -n staging create secret generic taskapp-db --from-literal=password="$(openssl rand -hex 24)"

echo "== Utilisateur runner : non root, hors groupe docker, droits limités à staging"
id runner >/dev/null 2>&1 || adduser --disabled-password --gecos "" runner
loginctl enable-linger runner
kubectl apply -f - <<'YAML'
apiVersion: v1
kind: ServiceAccount
metadata: {name: ci-deployer, namespace: staging}
---
apiVersion: v1
kind: Secret
type: kubernetes.io/service-account-token
metadata:
  name: ci-deployer
  namespace: staging
  annotations: {kubernetes.io/service-account.name: ci-deployer}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ci-deployer, namespace: staging}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: edit}
subjects: [{kind: ServiceAccount, name: ci-deployer, namespace: staging}]
YAML
sleep 3
kc=/home/runner/.kube/config
install -d -o runner -g runner -m 700 /home/runner/.kube
kubectl -n staging get secret ci-deployer -o jsonpath='{.data.ca\.crt}' | base64 -d > /tmp/ca.crt
kubectl config --kubeconfig="$kc" set-cluster k3s --server=https://127.0.0.1:6443 --certificate-authority=/tmp/ca.crt --embed-certs
kubectl config --kubeconfig="$kc" set-credentials ci --token="$(kubectl -n staging get secret ci-deployer -o jsonpath='{.data.token}' | base64 -d)"
kubectl config --kubeconfig="$kc" set-context staging --cluster=k3s --user=ci --namespace=staging
kubectl config --kubeconfig="$kc" use-context staging
chown runner:runner "$kc" && chmod 600 "$kc" && rm /tmp/ca.crt
echo "Terminé. IP de la VM : $(hostname -I | cut -d' ' -f1)"
