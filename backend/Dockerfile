# 後端映像：FastAPI（backend/api.py）。建置指令見 docker-compose.yml（profile: app）。
# Python 版本與本機開發（3.9）一致。
FROM python:3.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先只複製 requirements，依賴沒變時可重用建置快取；pytest 只用於測試，映像內不安裝
COPY requirements.txt .
RUN grep -v '^pytest' requirements.txt > requirements.prod.txt \
    && pip install --no-cache-dir -r requirements.prod.txt

# 只複製執行需要的程式（測試、CLI 入口、建表與種子腳本不放進映像）
COPY api.py .
COPY src/ src/

# 不以 root 執行
RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000

# 健康檢查設定在 docker-compose.yml（Podman 建的 OCI 映像不支援 HEALTHCHECK 指令）
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
