FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Предзагрузка nltk punkt
RUN python -c "import nltk; nltk.download('punkt')"

COPY . .

EXPOSE 5000

# Проверка здоровья
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health')" || exit 1

CMD ["python", "tovarish_major.py"]