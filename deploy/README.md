# AWS(EC2) 배포 · 켜고 끄기

서버 한 대(EC2)에 `docker compose` 로 4개(frontend · backend · ai-backend · postgres)를 띄운다.
맥에 있는 지금 코드를 그대로 서버로 복사해 빌드하므로 GitHub 접근 설정은 필요 없다.

| 할 일 | 명령 (맥, 프로젝트 폴더에서) |
|---|---|
| 서버 켜기 | `deploy/specpilot-aws.sh start` |
| 서버 끄기 | `deploy/specpilot-aws.sh stop` |
| 상태 · 접속 주소 | `deploy/specpilot-aws.sh status` |
| 코드 바뀐 것 올리기 | `deploy/specpilot-aws.sh deploy` |
| 서버 로그 | `deploy/specpilot-aws.sh logs` |

서버를 켜면 1~2분 뒤 SpecPilot 이 저절로 뜬다(`restart: unless-stopped`). DB · 코드 지도 · 분석 결과는 서버 디스크에 남아서 껐다 켜도 그대로다.

## 비용 (서울, t4g.medium)

- 켜 둔 시간만: 시간당 약 $0.042 (24시간 내내면 월 약 $30)
- 꺼 둬도 나감: 디스크 30GB 월 약 $3, 고정 IP 를 붙이면 월 약 $3.6
- Claude API 비용은 별도 (작은 기획서 전체 실행 약 $0.3)

## 처음 한 번 준비

### 1. 맥에 AWS CLI

```bash
brew install awscli
aws configure      # IAM 사용자의 Access Key, 리전 ap-northeast-2
```

IAM 사용자에게는 `ec2:StartInstances`, `ec2:StopInstances`, `ec2:DescribeInstances` 만 있으면 켜고 끄기가 된다.

### 2. EC2 만들기 (AWS 콘솔 → EC2 → 인스턴스 시작)

- 리전: **아시아 태평양(서울)**
- AMI: **Ubuntu Server 24.04 LTS, 64비트(Arm)**
- 인스턴스 유형: **t4g.medium** (메모리 4GB. 2GB 는 빌드가 멈춘다)
- 키 페어: 새로 만들어 `.pem` 을 받고 `~/.ssh/` 에 두고 `chmod 400 ~/.ssh/specpilot.pem`
- 스토리지: **30GB gp3**
- 보안 그룹: SSH(22) 는 **내 IP** 만, HTTP(80) 는 쓰는 사람 IP 또는 전체

켤 때마다 주소가 바뀌는 게 싫으면 **탄력적 IP** 를 하나 받아 인스턴스에 연결한다.

### 3. 설정 파일

```bash
cp deploy/aws.env.example deploy/aws.env    # 인스턴스 ID, 키 파일 경로를 채운다 (git 에 안 올라감)
```

### 4. 서버 준비와 첫 배포

```bash
deploy/specpilot-aws.sh setup     # Docker 설치, 스왑 2GB, DB 비밀번호 무작위 생성
deploy/specpilot-aws.sh deploy    # 첫 빌드는 5~10분
```

끝나면 출력된 `http://<주소>` 로 들어가 회원가입한다. 서버 DB 는 로컬과 별개라 계정 · 프로젝트를 새로 만든다.

## 올라가는 것 · 안 올라가는 것

- 올라감: 소스 코드, Dockerfile, `ai-backend/.env` (API 키 · 본인만 읽기 권한으로 따로 복사)
- 안 올라감: `.git`, `node_modules`, `.venv`, 빌드 산출물, `ai-backend/data` · `output` · `sample`(회사 자료), `*.docx`, `*.db`, 로컬 `.env`
- 서버의 DB 비밀번호는 서버의 `~/specpilot/.env` 에만 있다.

## 주의

- **HTTP 만** 설정돼 있다(HTTPS 아님). 팀 내부 시연용으로 쓰고, 다른 곳에서 쓰는 비밀번호로 가입하지 않는다. 오래 쓸 거면 도메인 + HTTPS 를 붙인다.
- 다 쓰면 `stop`. 켜 둔 채 잊으면 월 약 $30 이 나간다.
