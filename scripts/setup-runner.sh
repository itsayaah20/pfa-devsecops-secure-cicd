#!/usr/bin/env bash
# sudo bash scripts/setup-runner.sh https://github.com/OWNER/REPO <JETON_ENREGISTREMENT>
set -euo pipefail
V=2.339.0
SHA=f0838d46be1acab720e7d01fdb60ff7b3b5b6c763c3de9d045aadfcbbb4a1599   # notes de version GitHub
dir=/home/runner/actions-runner
sudo -u runner mkdir -p "$dir" && cd "$dir"
sudo -u runner curl -sSLfo r.tgz "https://github.com/actions/runner/releases/download/v$V/actions-runner-linux-x64-$V.tar.gz"
echo "$SHA  r.tgz" | sha256sum -c -
sudo -u runner tar xzf r.tgz && rm r.tgz
./bin/installdependencies.sh
sudo -u runner ./config.sh --unattended --url "$1" --token "$2" --labels staging-vm --name staging-vm --replace
# Podman rootless et kubectl ont besoin de ces variables dans le service
printf 'XDG_RUNTIME_DIR=/run/user/%s\nKUBECONFIG=/home/runner/.kube/config\n' "$(id -u runner)" >> .env
./svc.sh install runner
./svc.sh start
