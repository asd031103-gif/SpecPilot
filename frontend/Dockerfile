FROM node:22-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
# 빈 값이면 같은 도메인의 /api 를, /ai 면 같은 도메인의 /ai 를 부른다 (nginx.conf 참고)
ARG VITE_API_URL=""
ARG VITE_AI_API_URL="/ai"
ENV VITE_API_URL=$VITE_API_URL \
    VITE_AI_API_URL=$VITE_AI_API_URL
RUN npm run build

FROM nginx:1.27-alpine
# templates/ 의 파일은 시작할 때 환경 변수를 채워 conf.d/ 로 들어간다 (사이트 비밀번호 설정)
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
