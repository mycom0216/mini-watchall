# (선택) 컨테이너로 실행하고 싶을 때만 사용. Docker 없이도 python -m miniwatch 로 실행 가능하다.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY miniwatch ./miniwatch
# 보안: root 가 아닌 일반 사용자로 실행
RUN useradd -m app && mkdir /data /db && chown app /data /db
USER app
# 컨테이너 안에서는 0.0.0.0 으로 열고, 외부 노출은 compose 의 포트 매핑(127.0.0.1)에서 제한한다.
CMD ["python", "-m", "miniwatch", "--config", "/data/config.json", "--db", "/db/miniwatch.db", "--host", "0.0.0.0"]
