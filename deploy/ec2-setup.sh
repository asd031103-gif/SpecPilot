#!/usr/bin/env bash
# EC2(Ubuntu 24.04) 서버를 처음 한 번 준비한다. 맥에서 `deploy/specpilot-aws.sh setup` 이 서버에 올려 실행한다.
#  - Docker + compose 설치
#  - 메모리 4GB 에서 빌드가 멈추지 않게 스왑 2GB
#  - ~/specpilot/.env (DB 비밀번호·사이트 쿠키 값 무작위 생성, 웹 포트 80)
#    사이트 비밀번호는 꺼 둔다. 켜려면 서버 .env 의 SITE_AUTH=SpecPilot, SITE_GATE=<무작위> 로 바꾸고 frontend 를 다시 띄운다.
set -euo pipefail

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
sudo systemctl enable --now docker

if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

mkdir -p ~/specpilot/ai-backend ~/specpilot-auth
if [ ! -f ~/specpilot/.env ]; then
  (
    umask 077
    printf 'POSTGRES_PASSWORD=%s\nWEB_PORT=80\nSITE_AUTH=off\nSITE_GATE=\nSITE_AUTH_DIR=%s\n' \
      "$(openssl rand -hex 16)" "$HOME/specpilot-auth" > ~/specpilot/.env
  )
fi

echo "서버 준비 끝. 이제 맥에서 deploy/specpilot-aws.sh deploy 를 실행하세요."
