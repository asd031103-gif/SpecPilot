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
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
