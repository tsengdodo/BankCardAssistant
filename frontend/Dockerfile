# 前端映像（multi-stage）：第一階段建置靜態檔，第二階段由 nginx 提供靜態檔並轉發 /api 給後端。

# ---- 階段 1：建置 ----
FROM node:20-alpine AS build
WORKDIR /app

# 先只複製 package 檔，依賴沒變時可重用建置快取
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# ---- 階段 2：執行 ----
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
