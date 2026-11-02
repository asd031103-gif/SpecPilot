#!/usr/bin/env bash
# 맥에서 EC2 의 SpecPilot 서버를 켜고 끄고 배포한다. 설정은 deploy/aws.env (aws.env.example 참고).
#
#   start   서버 켜기 (1~2분 뒤 SpecPilot 이 자동으로 뜬다)
#   stop    서버 끄기 (끈 동안 서버비 0, 디스크·고정 IP 비용만)
#   status  켜져 있는지, 접속 주소
#   setup   처음 한 번: 서버에 Docker 설치, 사이트 비밀번호 설정 (deploy/site-password.txt)
#   deploy  지금 맥의 코드를 서버로 올리고 다시 빌드·실행
#   logs    서버 로그 보기
#   ssh     서버 접속
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$DIR")"
[ -f "$DIR/aws.env" ] || { echo "deploy/aws.env 가 없습니다. deploy/aws.env.example 을 복사해 채우세요." >&2; exit 1; }
# shellcheck disable=SC1091
source "$DIR/aws.env"
: "${INSTANCE_ID:?}" "${AWS_REGION:?}" "${KEY_FILE:?}"
SSH_USER="${SSH_USER:-ubuntu}"
export AWS_REGION

state() { aws ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].State.Name' --output text; }
ip() { aws ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text; }
remote() { ssh -i "$KEY_FILE" -o StrictHostKeyChecking=accept-new "$SSH_USER@$(ip)" "$@"; }

case "${1:-status}" in
  start)
    aws ec2 start-instances --instance-ids "$INSTANCE_ID" >/dev/null
    echo "켜는 중..."
    aws ec2 wait instance-running --instance-ids "$INSTANCE_ID"
    echo "켜졌습니다. 1~2분 뒤 접속: http://$(ip)"
    ;;
  stop)
    aws ec2 stop-instances --instance-ids "$INSTANCE_ID" >/dev/null
    echo "끄는 중..."
    aws ec2 wait instance-stopped --instance-ids "$INSTANCE_ID"
    echo "꺼졌습니다."
    ;;
  status)
    s="$(state)"
    echo "상태: $s"
    if [ "$s" = running ]; then echo "주소: http://$(ip)"; fi
    ;;
  setup)
    remote 'bash -s' < "$DIR/ec2-setup.sh"
    # 사이트 비밀번호: 맥의 deploy/site-password.txt (없으면 새로 만든다)를 서버 htpasswd 로. nginx 가 읽도록 644 (해시만 들어 있음)
    [ -f "$DIR/site-password.txt" ] || (umask 077; openssl rand -base64 12 | tr -d '/+=' > "$DIR/site-password.txt")
    remote 'read -r p && printf "specpilot:%s\n" "$(openssl passwd -apr1 "$p")" > ~/specpilot-auth/htpasswd && chmod 644 ~/specpilot-auth/htpasswd' < "$DIR/site-password.txt"
    echo "사이트 로그인: 아이디 specpilot / 비밀번호는 deploy/site-password.txt"
    ;;
  deploy)
    # 회사 자료(data, output, sample)와 빌드 산출물은 올리지 않는다. 서버의 .env(DB 비밀번호)는 건드리지 않는다.
    rsync -az --delete -e "ssh -i $KEY_FILE -o StrictHostKeyChecking=accept-new" \
      --exclude .git --exclude node_modules --exclude .venv --exclude dist --exclude build --exclude .gradle \
      --exclude __pycache__ --exclude .pytest_cache --exclude .DS_Store --exclude '*.docx' --exclude '*.db' \
      --exclude .claude --exclude .vscode --exclude backend/bin \
      --exclude ai-backend/data --exclude ai-backend/output --exclude ai-backend/sample \
      --exclude /.env --exclude ai-backend/.env --exclude deploy/aws.env --exclude deploy/site-password.txt \
      "$ROOT/" "$SSH_USER@$(ip):specpilot/"
    # API 키는 따로, 본인만 읽을 수 있게 올린다
    remote 'umask 077; cat > specpilot/ai-backend/.env' < "$ROOT/ai-backend/.env"
    remote 'cd specpilot && docker compose up --build -d && docker image prune -f >/dev/null'
    echo "배포 끝: http://$(ip)"
    ;;
  logs)
    remote 'cd specpilot && docker compose logs --tail 100 -f'
    ;;
  ssh)
    shift
    remote "$@"
    ;;
  *)
    sed -n '2,10p' "$0"
    exit 1
    ;;
esac
