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

# 只複製執行需要的程式（測試與 CLI 入口不放進映像）
COPY api.py .
COPY src/ src/
COPY db/ db/

# 不以 root 執行
RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000

# 健康檢查：呼叫 /api/health（映像內沒有 curl，改用 Python 標準庫）
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"

CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
