#!/usr/bin/env bash
# Ubuntu 24.04: installs Docker, actionlint, a Vault dev server and Jenkins. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")"

sudo apt-get update
sudo apt-get install -y python3-venv docker.io curl openssl

# actionlint (GitHub Actions validator)
if ! command -v actionlint >/dev/null; then
  curl -fsSL https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
    | sudo tar -xz -C /usr/local/bin actionlint
fi

[ -f .env ] || cp .env.example .env
chmod 600 .env
set_env() {  # set_env KEY VALUE
  sed -i "/^$1=/d" .env && echo "$1=$2" >> .env
}

sudo docker network inspect pipegen >/dev/null 2>&1 || sudo docker network create pipegen

# Vault in dev mode: demo only, data is lost when the container stops.
token=$(grep '^VAULT_TOKEN=' .env | cut -d= -f2)
[ -n "$token" ] || token=$(openssl rand -hex 16)
sudo docker rm -f vault >/dev/null 2>&1 || true
sudo docker run -d --name vault --network pipegen --cap-add IPC_LOCK -p 127.0.0.1:8200:8200 \
  -e VAULT_DEV_ROOT_TOKEN_ID="$token" hashicorp/vault:2.2
set_env VAULT_ADDR http://127.0.0.1:8200
set_env VAULT_TOKEN "$token"

sudo docker build -t pipegen-jenkins -f jenkins.Dockerfile .
sudo docker rm -f jenkins >/dev/null 2>&1 || true
# Mounting the Docker socket gives Jenkins root-level control: use a throwaway server only.
sudo docker run -d --name jenkins --network pipegen -p 127.0.0.1:8080:8080 \
  -v /var/jenkins_home:/var/jenkins_home -v /var/run/docker.sock:/var/run/docker.sock \
  --group-add "$(stat -c %g /var/run/docker.sock)" -u root pipegen-jenkins
set_env JENKINS_URL http://127.0.0.1:8080

sleep 40
echo "Jenkins unlock password:"
sudo cat /var/jenkins_home/secrets/initialAdminPassword 2>/dev/null || echo "(already set up)"
echo "Done. Next: bash run.sh"
