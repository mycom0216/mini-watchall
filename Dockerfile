# (선택) 컨테이너로 실행하고 싶을 때만 사용. Docker 없이도 python -m miniwatch 로 실행 가능하다.
# [Docker 용어] 이미지 = 실행 환경을 통째로 담은 설계도(이 파일로 만든다), 컨테이너 = 그 이미지를 실제로 실행한 격리된 프로세스.
# 위에서부터 한 줄(명령)씩 실행되어 "층(layer)"이 쌓이고, 바뀌지 않은 층은 캐시되어 다시 빌드할 때 빨라진다.

# 기반 이미지: 파이썬 3.12 가 설치된 가벼운(slim) 리눅스. slim = 불필요한 도구를 뺀 작은 버전(다운로드/보안 면적 감소).
FROM python:3.12-slim
# 이후 명령이 실행될 작업 폴더(컨테이너 안). 없으면 자동 생성된다.
WORKDIR /app
# 의존성 파일을 소스보다 "먼저" 복사하는 이유: 소스만 바뀌었을 때 아래 pip 설치 층을 캐시로 재사용해 빌드를 빠르게 하기 위함.
COPY requirements.txt .
# --no-cache-dir: pip 다운로드 캐시를 이미지에 남기지 않아 이미지 크기를 줄인다.
RUN pip install --no-cache-dir -r requirements.txt
# 프로그램 소스(miniwatch 폴더)를 이미지 안으로 복사. 설정(config.json)과 DB 는 이미지에 넣지 않고 밖에서 연결한다(compose 참고).
COPY miniwatch ./miniwatch
# 보안: root 가 아닌 일반 사용자로 실행
# (root 로 실행하면 프로그램이 뚫렸을 때 컨테이너 안에서 모든 권한을 갖게 된다 → 최소 권한 원칙)
# -u 1000: 사용자 번호(UID)를 1000 으로 고정 → k8s/20-deployment.yaml 의 runAsUser: 1000 과 일치시키기 위함.
# /data = 설정 파일 마운트 위치, /db = DB 저장 위치. chown 으로 일반 사용자(app)가 쓸 수 있게 소유권을 넘긴다.
RUN useradd -m -u 1000 app && mkdir /data /db && chown app /data /db
# 이 줄부터의 명령(및 컨테이너 실행)은 app 사용자 권한으로 수행된다.
USER app
# 컨테이너 안에서는 0.0.0.0 으로 열고, 외부 노출은 compose 의 포트 매핑(127.0.0.1)에서 제한한다.
# (0.0.0.0 = "모든 네트워크 인터페이스에서 접속 허용". 컨테이너 안에서 127.0.0.1 로만 열면 컨테이너 밖에서 접근할 수 없어서 필요하다.)
# CMD = 컨테이너가 시작될 때 실행할 기본 명령. 대괄호 배열 형식은 셸을 거치지 않고 직접 실행해 종료 신호(Ctrl+C 등)를 잘 받는다.
CMD ["python", "-m", "miniwatch", "--config", "/data/config.json", "--db", "/db/miniwatch.db", "--host", "0.0.0.0"]
