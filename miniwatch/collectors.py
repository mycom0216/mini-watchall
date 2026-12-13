"""수집기(Collector) 모듈.

[이 파일이 하는 일] 서버 자원과 네트워크 상태를 "한 번" 측정해 Sample 목록으로 돌려준다.
[입력] config 딕셔너리(run_checks) 또는 호스트/포트/URL 같은 개별 인자
[출력] list[Sample]  (target, name, value) — 숫자만 담아 저장·알림이 단순해진다
[연결되는 파일]
  - __main__.py : 주기마다 run_checks() 를 호출한다
  - storage.py  : 반환된 Sample 을 DB 에 저장한다
  - alerts.py   : 같은 Sample 로 임계치 규칙을 평가한다
  - config.json : checks 항목이 어떤 점검을 할지 정한다

하는 일
-------
1) 서버 자원 수집  : CPU / 메모리 / 디스크 사용률 (psutil)
2) 네트워크 점검   : TCP 포트 연결, HTTP 응답, DNS 조회 (표준 라이브러리만 사용)

설계 포인트
-----------
- 모든 수집 함수는 "Sample(측정값) 목록"을 돌려준다. 저장/알림은 이 모듈이 모른다.
  → 수집·저장·알림이 분리되어 있어 단위 테스트가 쉽다.
- 점검 대상이 죽어 있어도 예외를 던지지 않는다. "실패"도 정상적인 측정 결과
  (up=0)로 기록해야 장애를 그래프/알림으로 볼 수 있기 때문이다.

지표(metric) 이름 약속
---------------------
- up           : 1.0 = 정상, 0.0 = 비정상(연결 실패 등). 불리언 대신 숫자로 두면 DB/그래프에 그대로 넣을 수 있다.
- latency_ms   : 응답 지연 시간(밀리초, 1ms = 0.001초). 길수록 느리다.
- http_status  : HTTP 상태코드(200=성공, 404=없음, 500=서버 오류 등). 연결 자체가 실패하면 0.
- cpu_percent / mem_percent / disk_percent : 각각 CPU/메모리/디스크 사용률(%).
"""
# 타입 힌트를 문자열처럼 미뤄 해석. 덕분에 "str | None" 같은 최신 표기를 오래된 파이썬에서도 쓸 수 있다.
from __future__ import annotations

import socket  # 네트워크 연결(소켓)을 직접 다루는 저수준 모듈. TCP 연결 시도와 DNS 조회에 쓴다.
import time  # 시간 측정용. time.perf_counter 로 응답 시간(지연)을 잰다.
import urllib.error  # urllib 이 던지는 예외(HTTPError, URLError)들. HTTP 실패 종류를 구분하려고 쓴다.
import urllib.request  # 표준 라이브러리 HTTP 클라이언트. 외부 패키지 없이 웹 요청을 보내려고 쓴다.
from dataclasses import dataclass  # 값 묶음 클래스를 자동 생성해 주는 데코레이터

import psutil  # 외부 패키지: CPU/메모리/디스크 같은 시스템 자원 정보를 OS 에 상관없이 읽어 준다(pip install psutil)


# 데이터클래스(@dataclass) = "필드 선언만 하면 __init__ 등을 자동으로 만들어 주는" 클래스.
# frozen=True = 한번 만들면 수정 불가(불변). 수집된 측정값이 중간에 바뀌지 않음을 보장한다.
@dataclass(frozen=True)
class Sample:
    """측정값 1건.

    target : 무엇을 측정했는가 (예: "local", "tcp:127.0.0.1:8080")
    name   : 지표 이름 (예: "cpu_percent", "up", "latency_ms")
    value  : 숫자 값
    """

    target: str
    name: str
    value: float


# ---------------------------------------------------------------------------
# 1) 서버 자원 수집
# ---------------------------------------------------------------------------
def collect_server(target: str = "local", disk_path: str | None = None) -> list[Sample]:
    """이 PC(서버)의 CPU/메모리/디스크 사용률을 측정한다.

    무엇을: 세 지표를 0~100(%) 로 반환한다.  왜: 서버 자원 고갈은 장애의 가장 흔한 원인이라 기본 감시 대상이다.
    주의: cpu_percent 는 0.2초 관찰 때문에 호출에 최소 0.2초가 걸린다.

    target   : 결과에 붙일 이름표(기본 "local" = 이 PC 자신).
    disk_path: 디스크 사용률을 잴 경로. None 이면 아래에서 OS 에 맞는 기본값을 고른다.
    disk_path 를 생략하면 OS 기본 루트(Windows: 시스템 드라이브, Linux: "/")를 쓴다.
    """
    if disk_path is None:
        # Windows 는 SystemDrive(보통 C:\), 그 외 OS 는 "/"
        import os  # 운영체제 정보(os.name, 환경변수)를 읽는 모듈. 이 분기에서만 필요해 여기서 불러온다.

        # os.name == "nt" 는 Windows 를 뜻한다. "A if 조건 else B" 는 한 줄짜리 if-else(삼항 표현식)이다.
        disk_path = os.environ.get("SystemDrive", "") + "\\" if os.name == "nt" else "/"
        if disk_path == "\\":  # SystemDrive 환경변수가 없는 경우의 안전장치
            disk_path = "C:\\"

    return [
        # interval=0.2: 0.2초 동안 관찰해서 평균을 낸다 (None 이면 첫 호출이 0% 로 나오는 문제가 있음)
        # 0.2초인 이유: CPU 사용률은 "구간 평균"이라 관찰 시간이 필요한데, 너무 길면 수집 주기를 잡아먹고
        # 너무 짧으면 값이 들쭉날쭉하다. 0.2초는 그 절충값이다.
        Sample(target, "cpu_percent", psutil.cpu_percent(interval=0.2)),
        Sample(target, "mem_percent", psutil.virtual_memory().percent),
        Sample(target, "disk_percent", psutil.disk_usage(disk_path).percent),
    ]


# ---------------------------------------------------------------------------
# 2) 네트워크 점검
# ---------------------------------------------------------------------------
def check_tcp(host: str, port: int, timeout: float = 2.0) -> list[Sample]:
    """TCP 포트 연결이 되는지 + 연결에 걸린 시간(ms)을 잰다.

    TCP = 데이터를 순서대로·유실 없이 주고받기 위해 먼저 "연결(3-way 핸드셰이크)"을 맺는 통신 규약.
    연결이 맺어지면 그 포트에서 서비스가 듣고(listen) 있다는 뜻이다.
    host: 접속할 주소(IP 또는 도메인). port: 포트 번호(예: 웹 80, HTTPS 443, 이 앱 8000).

    timeout 기본 2초: 너무 길면 수집 주기를 잡아먹고, 너무 짧으면 느린 망에서 오탐이 난다.
    (타임아웃 = 이 시간 안에 응답이 없으면 포기하는 대기 한도. 오탐 = 정상인데 장애로 잘못 판단하는 것.)
    주의: Windows 는 닫힌 로컬 포트도 즉시 거부되지 않고 약 2초 걸릴 수 있다(README 트러블슈팅).
    실패 시 latency_ms 는 기록하지 않는다 → alerts.py 의 "지표 소실 처리"와 연결된다.

    ICMP ping 은 관리자 권한이 필요하고 방화벽에서 막히는 경우가 많아,
    "서비스 포트가 실제로 열려 있는가"를 보는 TCP connect 방식을 쓴다.
    (실무 모니터링 제품의 포트 감시와 같은 원리)
    """
    target = f"tcp:{host}:{port}"
    # perf_counter: 짧은 시간 간격을 정밀하게 재는 시계(time.time 보다 정확하고 시스템 시각 변경에 영향받지 않음)
    start = time.perf_counter()
    try:
        # with 문(컨텍스트 매니저) = 블록이 끝나면 소켓을 자동으로 닫아 준다. 연결만 확인하면 되므로 본문은 pass.
        with socket.create_connection((host, port), timeout=timeout):
            pass
        latency = (time.perf_counter() - start) * 1000  # 초 → 밀리초(×1000)
        return [Sample(target, "up", 1.0), Sample(target, "latency_ms", round(latency, 2))]
    except OSError:  # 연결 거부, 타임아웃, 이름 해석 실패 모두 OSError 계열
        return [Sample(target, "up", 0.0)]


def check_http(url: str, timeout: float = 3.0, expect_status: int = 200) -> list[Sample]:
    """HTTP GET 으로 응답 코드와 응답 시간을 잰다.

    HTTP = 웹 브라우저와 서버가 쓰는 요청/응답 규약. GET 은 "이 주소의 내용을 달라"는 요청 방식이다.
    상태코드: 2xx 성공(200 OK), 3xx 이동(리다이렉트), 4xx 클라이언트 잘못(404 없음), 5xx 서버 잘못(500 내부 오류).

    url: 점검할 주소. timeout: 최대 대기 초. expect_status: "정상"으로 볼 상태코드(기본 200).

    timeout 기본 3초: 사람이 "먹통"으로 느끼는 시간 안에서 응답 지연(latency)과 완전 무응답을 구분하기 위함.
    주의: 리다이렉트(3xx)는 urllib 이 자동으로 따라가므로 최종 응답 코드가 기준이다.

    기대한 상태코드(expect_status)와 같을 때만 up=1.
    4xx/5xx 도 "서버가 응답은 한 것"이라 http_status 값은 남겨 원인 분석에 쓴다.
    """
    target = f"http:{url}"
    start = time.perf_counter()
    status = 0  # 응답을 못 받으면 0 으로 남는다(0 = "상태코드 없음")
    try:
        # 보안: 설정 파일의 URL 만 호출하며, http/https 이외 스킴(file:// 등)은 거부한다.
        # (스킴 검사를 안 하면 file:///... 같은 주소로 이 PC 의 내부 파일을 읽으려는 시도에 설정값이 악용될 수 있다.)
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("http/https URL 만 허용")
        # User-Agent: 요청자가 누구인지 서버에 알리는 헤더. 기본값(Python-urllib)은 일부 서버가 막아서 직접 지정한다.
        req = urllib.request.Request(url, headers={"User-Agent": "mini-watchall/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (스킴 검증 완료)
            status = resp.status
    except urllib.error.HTTPError as e:  # 4xx/5xx: 응답은 받았음
        status = e.code
        e.close()  # 연결/소켓 누수 방지
    except (urllib.error.URLError, OSError, ValueError):
        # URLError: 연결·DNS 실패 / OSError: 소켓 오류·타임아웃 / ValueError: 위의 스킴 거부
        return [Sample(target, "up", 0.0), Sample(target, "http_status", 0.0)]

    latency = (time.perf_counter() - start) * 1000
    up = 1.0 if status == expect_status else 0.0
    return [
        Sample(target, "up", up),
        Sample(target, "http_status", float(status)),
        Sample(target, "latency_ms", round(latency, 2)),
    ]


def check_dns(hostname: str) -> list[Sample]:
    """도메인 이름을 IP 로 바꾸는 데 걸린 시간(ms)을 잰다. (DNS 장애 탐지용)

    DNS = "example.com" 같은 이름을 "93.184.216.34" 같은 IP 주소로 바꿔 주는 전화번호부 같은 시스템.
    DNS 가 죽으면 서버가 살아 있어도 이름으로는 접속할 수 없어서 별도로 감시한다.
    getaddrinfo 가 이름을 못 찾으면 socket.gaierror(주소 해석 오류)가 발생한다.
    """
    target = f"dns:{hostname}"
    start = time.perf_counter()
    try:
        socket.getaddrinfo(hostname, None)
        latency = (time.perf_counter() - start) * 1000
        return [Sample(target, "up", 1.0), Sample(target, "latency_ms", round(latency, 2))]
    except (socket.gaierror, UnicodeError):
        # UnicodeError: 도메인 글자가 규칙에 맞지 않을 때(예: 한 단어가 63자 초과)도 "조회 실패"로 기록한다.
        return [Sample(target, "up", 0.0)]


def list_assets(config: dict) -> list[tuple[str, str, str]]:
    """설정(config)에서 감시 대상 "자산(asset)" 목록을 만든다. 반환: (target, kind, 설명) 목록.

    WatchAll 의 'IT 자산 관리'를 작게 흉내 낸 것이다. target 문자열 규칙은 위 점검 함수들과 반드시 같아야
    metrics.target 과 assets.target 으로 서로 연결(조인)할 수 있다.
    (조인 = 두 테이블을 같은 값(target)으로 이어 붙여 함께 조회하는 SQL 기능)
    """
    assets: list[tuple[str, str, str]] = []
    # config.get("server", {}).get("enabled", True): 키가 없으면 빈 dict/기본 True 로 안전하게 읽는다(KeyError 방지).
    if config.get("server", {}).get("enabled", True):
        assets.append(("local", "server", "모니터링 서버 자체(CPU/메모리/디스크)"))
    for c in config.get("checks", []):
        if c["type"] == "tcp":
            assets.append((f"tcp:{c['host']}:{int(c['port'])}", "tcp", f"TCP 포트 {c['host']}:{c['port']}"))
        elif c["type"] == "http":
            assets.append((f"http:{c['url']}", "http", f"HTTP 서비스 {c['url']}"))
        elif c["type"] == "dns":
            assets.append((f"dns:{c['host']}", "dns", f"DNS 조회 {c['host']}"))
    return assets


def run_checks(config: dict) -> list[Sample]:
    """설정(config)에 적힌 모든 점검을 한 번 수행해 Sample 목록을 돌려준다.

    __main__.py 의 수집 루프가 주기마다 호출한다. 알 수 없는 type 은 설정 오타이므로 ValueError 로 알린다.
    """
    samples: list[Sample] = []
    if config.get("server", {}).get("enabled", True):
        samples += collect_server()  # list += list : 오른쪽 리스트의 원소를 뒤에 이어 붙인다
    for c in config.get("checks", []):
        kind = c["type"]
        # c.get("timeout", 2.0): 설정에 timeout 이 없으면 각 점검 함수의 기본값과 같은 값을 쓴다.
        if kind == "tcp":
            samples += check_tcp(c["host"], int(c["port"]), c.get("timeout", 2.0))
        elif kind == "http":
            samples += check_http(c["url"], c.get("timeout", 3.0), int(c.get("expect_status", 200)))
        elif kind == "dns":
            samples += check_dns(c["host"])
        else:
            raise ValueError(f"알 수 없는 점검 종류: {kind}")
    return samples
