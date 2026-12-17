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

import http.client  # HTTPException(BadStatusLine 등)을 잡아 up=0 으로 기록하려고 쓴다.
import logging  # 점검 하나가 실패해도 나머지를 계속 돌리려고, 실패 원인을 로그로 남긴다.
import os  # 로그 파일 크기를 확인한다(os.path.getsize).
import re  # 로그 감시의 정규식 패턴 매칭
import socket  # 네트워크 연결(소켓)을 직접 다루는 저수준 모듈. TCP 연결 시도와 DNS 조회에 쓴다.
import time  # 시간 측정용. time.perf_counter 로 응답 시간(지연)을 잰다.
import urllib.error  # urllib 이 던지는 예외(HTTPError, URLError)들. HTTP 실패 종류를 구분하려고 쓴다.
import urllib.request  # 표준 라이브러리 HTTP 클라이언트. 외부 패키지 없이 웹 요청을 보내려고 쓴다.
from dataclasses import dataclass  # 값 묶음 클래스를 자동 생성해 주는 데코레이터

from functools import lru_cache  # 같은 정규식을 주기마다 다시 컴파일하지 않으려고 캐시한다.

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
    """이 PC(서버)의 CPU/메모리/디스크 사용률(+스왑 사용률, 부팅 후 경과 초)을 측정한다.

    무엇을: *_percent 지표는 0~100(%), uptime_sec 는 초 단위로 반환한다.  왜: 서버 자원 고갈은 장애의 가장 흔한 원인이라 기본 감시 대상이다.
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

    samples = [
        # interval=0.2: 0.2초 동안 관찰해서 평균을 낸다 (None 이면 첫 호출이 0% 로 나오는 문제가 있음)
        # 0.2초인 이유: CPU 사용률은 "구간 평균"이라 관찰 시간이 필요한데, 너무 길면 수집 주기를 잡아먹고
        # 너무 짧으면 값이 들쭉날쭉하다. 0.2초는 그 절충값이다.
        Sample(target, "cpu_percent", psutil.cpu_percent(interval=0.2)),
        Sample(target, "mem_percent", psutil.virtual_memory().percent),
        Sample(target, "disk_percent", psutil.disk_usage(disk_path).percent),
    ]
    # 추가 지표: 스왑 사용률(메모리가 모자라 디스크를 메모리처럼 쓰는 정도)과 부팅 후 경과 시간(초, 갑작스러운 재부팅 확인용).
    # 스왑이 아예 없는 시스템이면 0% 로 나온다. OS 가 값을 주지 않으면 그 지표만 건너뛴다(기본 세 지표는 영향 없음).
    try:
        samples.append(Sample(target, "swap_percent", psutil.swap_memory().percent))
    except (OSError, RuntimeError, AttributeError):
        pass
    try:
        samples.append(Sample(target, "uptime_sec", round(max(0.0, time.time() - psutil.boot_time()), 1)))
    except (OSError, RuntimeError, AttributeError):
        pass
    return samples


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
    except (OSError, UnicodeError):  # 연결 거부·타임아웃·이름 해석 실패(OSError), 63자 넘는 도메인 라벨 등 잘못된 이름(UnicodeError)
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
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        # URLError: 연결·DNS 실패 / OSError: 소켓 오류·타임아웃 / ValueError(UnicodeError 포함): 위의 스킴 거부·잘못된 이름
        # HTTPException: HTTP 가 아닌 응답(BadStatusLine)·URL 에 공백/제어문자(InvalidURL) → 예외로 새면 up=0 이 기록되지 않는다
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


# ---- 프로세스·로그 감시 (와치올의 서버 관리·통합 로그 관리 영역을 작게 연습한 것) ----
log = logging.getLogger("miniwatch.collectors")
# 로그 파일별로 "어디까지 읽었는지": (파일 식별자 st_ino, 바이트 위치). 메모리에만 있어 재시작하면 초기화된다.
# st_ino 가 바뀌면 파일이 교체(회전)된 것으로 보고 처음부터 읽는다(새 파일이 이전 위치보다 커도 앞부분을 놓치지 않게).
_LOG_OFFSETS: dict[str, tuple[int | None, int]] = {}
_LOG_READ_LIMIT = 1024 * 1024        # 한 주기에 읽는 최대 크기(1 MiB). 로그가 폭증해도 수집 루프가 오래 멈추지 않게 한다.


@lru_cache(maxsize=64)
def _compile(pattern: str) -> "re.Pattern[str]":
    return re.compile(pattern)


def check_process(name: str) -> list[Sample]:
    """이름이 같은 프로세스가 실행 중인지 확인한다. up(1=실행 중/0=없음)과 proc_count(개수)를 돌려준다.

    이름 비교는 대소문자를 구분하지 않고, Windows 의 ".exe" 는 붙여도 되고 안 붙여도 된다.
    psutil.process_iter 중 프로세스가 사라지거나 권한이 없으면 그 항목만 건너뛴다.
    """
    want = name.lower()
    count = 0
    for proc in psutil.process_iter(["name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if pname == want or pname == want + ".exe":
            count += 1
    target = f"proc:{name}"
    return [Sample(target, "up", 1.0 if count else 0.0), Sample(target, "proc_count", float(count))]


def check_log(path: str, pattern: str) -> list[Sample]:
    """로그 파일에 "새로 추가된 줄" 중 패턴(정규식)에 맞는 줄 수(log_matches)를 센다. 읽을 수 있으면 log_readable=1.

    - 첫 주기에는 기존 내용을 건너뛰고 현재 끝 위치만 기억한다(과거 오류로 바로 알림이 나지 않게).
    - 파일이 이전보다 작아졌으면 회전·삭제 후 재생성으로 보고 처음부터 읽는다.
    - 아직 줄바꿈이 오지 않은 마지막 줄은 다음 주기로 미룬다(한 줄이 두 번 세어지는 것을 막는다).
    - 파일이 없거나 읽을 수 없으면 log_readable=0 만 돌려준다.
    """
    target = f"log:{path}"
    rx = _compile(pattern)   # 잘못된 정규식이면 읽은 위치를 옮기기 전에 실패시킨다(읽은 줄이 사라지지 않게)
    try:
        st = os.stat(path)
    except OSError:
        _LOG_OFFSETS[path] = (None, 0)   # 사라진 파일: 다시 생기면 새 파일이므로 처음부터 읽는다
        return [Sample(target, "log_readable", 0.0)]
    size, ino = st.st_size, st.st_ino
    prev = _LOG_OFFSETS.get(path)
    if prev is None:   # 이 프로세스에서 처음 보는 파일: 기존 내용은 건너뛰고 현재 끝만 기억한다
        _LOG_OFFSETS[path] = (ino, size)
        return [Sample(target, "log_readable", 1.0), Sample(target, "log_matches", 0.0)]
    prev_ino, offset = prev
    if prev_ino != ino or size < offset:   # 파일 교체(회전) 또는 잘림 → 처음부터
        offset = 0
    start = max(offset, size - _LOG_READ_LIMIT)
    try:
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read(size - start)
    except OSError:
        return [Sample(target, "log_readable", 0.0)]
    cut = data.rfind(b"\n")
    complete = data[:cut + 1] if cut >= 0 else b""
    _LOG_OFFSETS[path] = (ino, start + len(complete))
    matches = sum(1 for line in complete.decode("utf-8", errors="replace").splitlines() if rx.search(line))
    return [Sample(target, "log_readable", 1.0), Sample(target, "log_matches", float(matches))]


# 점검 종류별 필수 키. validate_checks 와 run_checks 가 같은 기준을 쓴다.
_REQUIRED = {"tcp": ("host", "port"), "http": ("url",), "dns": ("host",), "process": ("name",), "log": ("path", "pattern")}


def validate_checks(config: dict) -> None:
    """checks 설정을 시작하기 전에 검사한다. 잘못되면 어느 항목이 왜 틀렸는지 ValueError 로 알린다.

    이 검사가 없으면 오타 하나가 수집 주기마다 예외를 일으켜 아무 데이터도 저장되지 않는데도
    대시보드는 정상처럼 떠 있게 된다(감사에서 재현된 문제).
    """
    if not isinstance(config, dict):
        raise ValueError("설정 파일의 최상위는 JSON 객체({...})여야 합니다.")
    checks = config.get("checks", [])
    if not isinstance(checks, list):
        raise ValueError("checks 는 목록이어야 합니다.")
    seen_logs: set[str] = set()
    seen_targets: set[tuple] = set()   # 같은 대상을 두 번 점검하면 /metrics 에 같은 시리즈가 중복되고 알림 연속 횟수가 이중으로 센다
    for i, c in enumerate(checks, start=1):
        if not isinstance(c, dict) or c.get("type") not in _REQUIRED:
            raise ValueError(f"checks[{i}] 의 type 은 {', '.join(_REQUIRED)} 중 하나여야 합니다.")
        kind = c["type"]
        for key in _REQUIRED[kind]:
            v = c.get(key)
            # port 만 숫자(또는 숫자 문자열) 허용, 나머지(host/url/name/path/pattern)는 문자열이어야 한다(숫자를 넣으면 매 주기 실패했다)
            types = (str, int) if key == "port" else (str,)
            if isinstance(v, bool) or not isinstance(v, types) or v == "":
                raise ValueError(f"checks[{i}]({kind}) 에 '{key}' 값이 필요합니다.")
        if kind == "tcp":
            try:
                ok = 1 <= int(c["port"]) <= 65535
            except (TypeError, ValueError):
                ok = False
            if not ok:
                raise ValueError(f"checks[{i}](tcp) 의 port 는 1~65535 정수여야 합니다.")
        ident = {"tcp": lambda: (c["host"], int(c["port"])), "http": lambda: c["url"],
                 "dns": lambda: c["host"], "process": lambda: c["name"]}.get(kind)
        if ident is not None:
            key = (kind, ident())
            if key in seen_targets:
                raise ValueError(f"checks[{i}]({kind}) 가 앞선 항목과 같은 대상입니다. 중복 점검은 지표가 겹치므로 하나만 두세요.")
            seen_targets.add(key)
        if "timeout" in c:
            t = c["timeout"]
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not (0 < t < 3600):
                raise ValueError(f"checks[{i}] 의 timeout 은 0보다 큰 숫자여야 합니다.")
        if kind == "http" and "expect_status" in c:
            try:
                int(c["expect_status"])
            except (TypeError, ValueError, OverflowError):   # OverflowError: JSON 1e999 → inf
                raise ValueError(f"checks[{i}](http) 의 expect_status 는 정수여야 합니다.") from None
        if kind == "log":
            try:
                re.compile(c["pattern"])
            except re.error as exc:
                raise ValueError(f"checks[{i}](log) 의 pattern 이 올바른 정규식이 아닙니다: {exc}") from None
            if c["path"] in seen_logs:   # 같은 파일을 두 항목이 읽으면 대상 이름(log:<경로>)과 읽은 위치가 겹쳐 한쪽 결과가 사라진다
                raise ValueError(f"checks[{i}](log) 의 path 가 다른 항목과 같습니다. 패턴이 여러 개면 정규식 | 로 합치세요.")
            seen_logs.add(c["path"])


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
        elif c["type"] == "process":
            assets.append((f"proc:{c['name']}", "process", f"프로세스 {c['name']}"))
        elif c["type"] == "log":
            assets.append((f"log:{c['path']}", "log", f"로그 감시 {c['path']} (패턴 {c['pattern']})"))
    return assets


def run_checks(config: dict) -> list[Sample]:
    """설정(config)에 적힌 모든 점검을 한 번 수행해 Sample 목록을 돌려준다.

    __main__.py 의 수집 루프가 주기마다 호출한다. 알 수 없는 type 은 설정 오타이므로 ValueError 로 알린다.
    """
    samples: list[Sample] = []
    if config.get("server", {}).get("enabled", True):
        samples += collect_server()  # list += list : 오른쪽 리스트의 원소를 뒤에 이어 붙인다
    for c in config.get("checks", []):
        try:
            kind = c["type"]
            if kind == "tcp":
                samples += check_tcp(c["host"], int(c["port"]), c.get("timeout", 2.0))
            elif kind == "http":
                samples += check_http(c["url"], c.get("timeout", 3.0), int(c.get("expect_status", 200)))
            elif kind == "dns":
                samples += check_dns(c["host"])
            elif kind == "process":
                samples += check_process(c["name"])
            elif kind == "log":
                samples += check_log(c["path"], c["pattern"])
            else:
                raise ValueError(f"알 수 없는 점검 종류: {kind}")
        except Exception:  # noqa: BLE001  점검 하나의 오류가 나머지 점검 결과까지 버리지 않게 한다
            log.exception("점검 실패(이 항목만 건너뜀): %r", c)
    return samples
