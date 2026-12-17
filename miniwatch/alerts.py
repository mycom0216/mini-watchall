"""알림 엔진: 임계치 규칙을 평가해 FIRING / RESOLVED 이벤트를 만든다.

[이 파일이 하는 일] 측정값(Sample)을 규칙(Rule)과 비교해 "상태가 바뀐 순간"만 Event 로 만든다.
[입력] Rule 목록(config.json 의 rules), 주기마다 Sample 목록
[출력] Event 목록(FIRING/RESOLVED). 저장·웹훅 전송은 이 파일의 evaluate 가 아니라 __main__.py 가 한다
[연결되는 파일] collectors.py(Sample), __main__.py(호출·기록), tests/test_all.py(동작 검증)
[임계치 값에 대하여] config.example.json 의 rules 참고 — CPU 85%/메모리 90%/디스크 90% 는 표준 규격이 아니라
  이 프로젝트가 "예시로 정한 값"이다(여유를 조금 남기고 알리려는 의도). 고객 환경에 맞게 조정해야 한다.
  for_count=3 은 일시적인 스파이크 1~2번에는 알리지 않으려는 선택이다.

용어 풀이
---------
- 임계치(threshold): "이 값을 넘으면 문제"라고 정한 경계선. 예: CPU 사용률 85%.
- FIRING: 알림이 "발생해 지금 울리고 있는" 상태. RESOLVED: 문제가 사라져 "복구된" 상태.
  (Prometheus/Alertmanager 같은 모니터링 도구에서 쓰는 표준 용어를 따랐다.)
- 심각도(severity): info < warning < critical 처럼 얼마나 급한지 나타내는 등급.

핵심 설계 (면접 포인트)
----------------------
1) 연속 N회 위반(for_count) 후에만 발생(FIRING)
   → CPU 가 한 번 튀었다고 바로 알리면 "알림 피로(alert fatigue)"가 생긴다.
2) 상태 기계(OK → FIRING → RESOLVED)로 같은 장애에 알림이 중복 발송되지 않게 한다.
   FIRING 은 상태가 바뀌는 순간 1번만, 복구(RESOLVED)도 1번만 통지한다.
3) 순수 로직(AlertEngine.evaluate)과 부수효과(저장·웹훅 전송)를 분리해 테스트하기 쉽게 했다.
"""
# 타입 힌트를 문자열처럼 미뤄 해석(순환 참조 방지, 최신 힌트 문법 사용). __main__.py 의 같은 줄 설명 참고.
from __future__ import annotations

import json  # 웹훅으로 보낼 데이터를 JSON 문자열로 만드는 모듈(dumps). 상대 서버가 이해하는 공통 형식이다.
import logging  # 경고/오류를 로그로 남기는 모듈. 웹훅 실패 같은 상황을 print 대신 기록한다.
import time  # 점검 시간대(maintenance)의 시각 문자열을 epoch 초로 바꾼다.
import operator  # ">" 같은 비교 연산을 함수(operator.gt 등)로 제공. 문자열 ">" 를 실제 비교로 바꾸는 데 쓴다.
import urllib.request  # 표준 라이브러리 HTTP 클라이언트. 외부 패키지(requests) 없이 웹훅을 보내려고 쓴다.
from dataclasses import dataclass  # 값을 담는 클래스(__init__ 등)를 자동으로 만들어 주는 데코레이터

from .collectors import Sample  # 측정값 1건(target, name, value)을 나타내는 타입

log = logging.getLogger("miniwatch.alerts")

# 설정 파일에서 쓰는 비교 연산자 → 실제 함수. eval() 을 쓰지 않고 화이트리스트로 제한한다(보안).
# 화이트리스트 = "허용한 것만 통과시키는 목록". eval("..") 로 설정 문자열을 실행하면 악성 코드가 실행될 수
# 있으므로(코드 인젝션), 미리 정한 5개 연산자만 딕셔너리로 매핑해 둔다. 예: operator.gt(a, b) 는 a > b 와 같다.
_OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "==": operator.eq}


# @dataclass: 아래 필드 선언만으로 __init__/__repr__/__eq__ 를 자동 생성한다(반복 코드 제거).
# frozen=True: 만든 뒤에는 값을 바꿀 수 없다(불변). 규칙이 실행 중에 몰래 바뀌는 버그를 막고, dict 키로도 쓸 수 있다.
@dataclass(frozen=True)
class Rule:
    """알림 규칙 1개. 예: "cpu_percent 가 85 보다 크면(>) 3번 연속일 때 warning"."""

    name: str            # 규칙 이름 (예: "high-cpu")
    metric: str          # 지표 이름 (cpu_percent, up, latency_ms ...)
    op: str              # 비교 연산자
    threshold: float     # 임계값
    for_count: int = 3   # 연속 몇 번 위반해야 발생시킬지 (3 = 10초 주기에서 약 30초 지속, 일시 스파이크 무시)
    severity: str = "warning"
    target_prefix: str = ""  # 대상 필터 (예: "tcp:" 는 TCP 점검에만 적용). 빈 문자열이면 전체

    def __post_init__(self):
        """규칙 값을 만들 때 검사한다. 잘못된 값은 알림 평가 중이 아니라 시작 직후 오류로 드러나게 한다."""
        for field in ("name", "metric", "op", "severity", "target_prefix"):
            if not isinstance(getattr(self, field), str):   # null 등이 통과하면 평가 때마다 TypeError 로 알림 전체가 멈춘다
                raise ValueError(f"규칙 {self.name!r}: {field} 는 문자열이어야 합니다.")
        if isinstance(self.for_count, bool) or not isinstance(self.for_count, int) or self.for_count < 1:
            raise ValueError(f"규칙 {self.name!r}: for_count 는 1 이상의 정수여야 합니다.")
        if isinstance(self.threshold, bool) or not isinstance(self.threshold, (int, float)) or self.threshold != self.threshold:
            raise ValueError(f"규칙 {self.name!r}: threshold 는 숫자여야 합니다.")

    def violated(self, value: float) -> bool:
        """측정값이 규칙을 위반하는지(True). 연산자는 _OPS 화이트리스트에 있는 것만 가능."""
        return _OPS[self.op](value, self.threshold)


@dataclass(frozen=True)
class Event:
    """상태 변화 이벤트. state 는 FIRING 또는 RESOLVED."""

    rule: str      # 어떤 규칙에서 났는가
    target: str    # 어떤 대상(예: "tcp:127.0.0.1:8080")인가
    state: str     # "FIRING"(발생) 또는 "RESOLVED"(복구)
    severity: str  # 심각도(복구 이벤트는 항상 "info")
    message: str   # 사람이 읽는 설명 문장


class AlertEngine:
    """규칙 평가 상태를 기억하는 엔진. 프로세스 메모리에만 상태를 두므로 재시작하면 상태가 초기화된다(한계)."""

    def __init__(self, rules: list[Rule]):
        """규칙 목록을 받아 검증하고, 연속 위반 횟수(_streak)와 현재 FIRING 집합(_firing)을 빈 상태로 시작한다."""
        # 잘못된 연산자는 "실행 중 한참 뒤"가 아니라 "시작하자마자" 실패하게 해서 설정 실수를 빨리 발견한다.
        names: set[str] = set()
        for r in rules:
            if r.op not in _OPS:
                raise ValueError(f"지원하지 않는 연산자: {r.op}")
            # 상태가 (규칙 이름, 대상)으로 관리되므로 이름이 같은 규칙 둘이 연속 횟수와 FIRING 상태를 공유해 오동작한다.
            if r.name in names:
                raise ValueError(f"규칙 이름이 중복됩니다: {r.name!r}")
            names.add(r.name)
        self.rules = rules
        # (규칙, 대상) → 연속 위반 횟수.  튜플(규칙이름, 대상) 한 쌍이 딕셔너리의 키가 된다.
        self._streak: dict[tuple[str, str], int] = {}
        # 현재 FIRING 상태인 (규칙, 대상) 집합. 집합(set)은 "있는지 없는지"를 빠르게 확인하고 중복을 자동으로 막는다.
        self._firing: set[tuple[str, str]] = set()

    def reset_streaks(self, targets: set[str]) -> None:
        """평가에서 빠진 대상(예: 점검 시간대)의 '연속 위반' 횟수를 0 으로 되돌린다. FIRING 상태는 건드리지 않는다.

        빼지 않으면 점검 전의 위반과 점검 후의 위반이 이어 붙어, 점검이 끝난 직후 위반 1번만으로 'N회 연속' 알림이 날 수 있다.
        """
        for key in [k for k in self._streak if k[1] in targets]:
            self._streak[key] = 0

    def evaluate(self, samples: list[Sample]) -> list[Event]:
        """이번 수집 주기의 측정값으로 규칙을 평가하고, 상태가 바뀐 것만 이벤트로 반환.

        samples: 이번 주기에 수집한 Sample 목록.  반환: 새로 발생(FIRING)/복구(RESOLVED)한 Event 목록
        (바뀐 게 없으면 빈 리스트). 호출할 때마다 내부 카운터(_streak/_firing)가 갱신되는 점에 주의.
        """
        events: list[Event] = []
        # { ... for ... } = 집합 컴프리헨션: 반복문으로 값을 모아 집합을 한 줄로 만드는 문법.
        batch_targets = {s.target for s in samples}  # 이번 주기에 응답이 있었던 대상들
        for rule in self.rules:
            seen: set[tuple[str, str]] = set()  # 이번 주기에 이 규칙의 지표가 실제로 측정된 (규칙, 대상)
            for s in samples:
                # 지표 이름이 다르거나 대상 접두사가 안 맞으면 이 규칙과 무관한 측정값이므로 건너뛴다.
                # startswith("") 는 항상 True 라서 접두사를 비워 두면 모든 대상에 적용된다.
                if s.name != rule.metric or not s.target.startswith(rule.target_prefix):
                    continue
                key = (rule.name, s.target)
                seen.add(key)
                if rule.violated(s.value):
                    # dict.get(키, 0): 키가 없으면 0 으로 보고 +1 (처음 위반이면 1이 된다)
                    self._streak[key] = self._streak.get(key, 0) + 1
                    # 임계 횟수에 처음 도달한 순간에만 FIRING (이미 FIRING 이면 조용히 유지)
                    if self._streak[key] >= rule.for_count and key not in self._firing:
                        self._firing.add(key)
                        events.append(Event(
                            rule.name, s.target, "FIRING", rule.severity,
                            # f-문자열: {값:g} 는 불필요한 소수점 0 을 없애 "85.0" 대신 "85" 로 보여 준다.
                            f"{s.target} {rule.metric}={s.value:g} ({rule.op} {rule.threshold:g}) "
                            f"{rule.for_count}회 연속",
                        ))
                else:
                    # 정상 값이 한 번이라도 나오면 "연속"이 끊기므로 카운터를 0 으로 되돌린다.
                    self._streak[key] = 0
                    if key in self._firing:  # 정상으로 돌아온 첫 순간에만 RESOLVED
                        self._firing.discard(key)  # discard: 없어도 에러가 나지 않는 안전한 삭제
                        events.append(Event(
                            rule.name, s.target, "RESOLVED", "info",
                            f"{s.target} {rule.metric}={s.value:g} 정상 복구",
                        ))
            # 연속 카운트 정리: 대상은 이번 주기에 확인됐는데 이 규칙의 지표만 없으면 "연속"이 끊긴 것이다.
            # (이걸 안 하면 위반 2번 → 지표 소실 → 위반 1번이 '3번 연속'으로 잘못 합쳐져 FIRING 이 나올 수 있다.)
            for key in [k for k, n in self._streak.items()
                        if k[0] == rule.name and n and k not in seen and k[1] in batch_targets]:
                self._streak[key] = 0
            # 지표 소실 처리: 대상이 다운되면 latency_ms 같은 지표는 더 이상 측정되지 않는다.
            # 이를 방치하면 느림(slow-response) 알림이 영원히 FIRING 으로 남는 "유령 알림"이 된다.
            # (대상 다운 자체는 up 규칙이 따로 알린다.) 대상은 이번 주기에 확인되었는데 지표만 없으면 해제한다.
            # 리스트 컴프리헨션 [k for k in ... if 조건]: 조건에 맞는 것만 모은 새 리스트.
            # 복사본(리스트)을 만들어 순회하는 이유: 반복 중에 _firing 집합을 직접 수정하면 오류가 나기 때문이다.
            for key in [k for k in self._firing if k[0] == rule.name and k not in seen]:
                if key[1] in batch_targets:
                    self._firing.discard(key)
                    self._streak[key] = 0
                    events.append(Event(
                        rule.name, key[1], "RESOLVED", "info",
                        f"{key[1]} {rule.metric} 측정값 없음 → 알림 해제 (대상 다운 여부는 up 규칙 참고)",
                    ))
        return events


def send_webhook(url: str, event: Event, timeout: float = 5.0) -> None:
    """(선택) 웹훅으로 알림 전송. Slack/Teams/Discord 의 Incoming Webhook 형식과 호환되는 단순 JSON.

    URL 은 코드/설정 파일에 넣지 않고 환경변수 MINIWATCH_WEBHOOK_URL 로만 받는다(비밀값 보호).
    전송 실패가 수집 루프를 멈추면 안 되므로 예외는 로그만 남기고 삼킨다.

    url: 알림을 받을 주소.  event: 보낼 이벤트.
    timeout: 5초 = 상대 서버가 먹통이어도 수집 루프가 오래 멈추지 않도록 거는 대기 상한.
    """
    # 스킴(scheme) = URL 맨 앞의 프로토콜 부분("https://"). file:// 같은 위험한 스킴(로컬 파일 읽기)을 막으려 검사한다.
    if not url.lower().startswith(("http://", "https://")):
        log.warning("웹훅 URL 스킴이 올바르지 않아 전송하지 않음")
        return
    # json.dumps: 딕셔너리 → JSON 문자열. .encode(): 문자열 → 바이트(네트워크로 보낼 수 있는 형태).
    body = json.dumps({"text": f"[{event.state}] {event.rule}: {event.message}"}).encode()
    # data 를 넣으면 urllib 이 자동으로 POST(데이터 제출) 요청으로 보낸다.
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=timeout).close()  # noqa: S310 (스킴 검증 완료)
    except Exception as e:  # noqa: BLE001
        log.warning("웹훅 전송 실패: %s", type(e).__name__)  # URL(비밀)이 로그에 남지 않도록 예외 종류만 기록


@dataclass(frozen=True)
class MaintenanceWindow:
    """점검 시간대 1개. 이 시간 동안 해당 대상의 알림 평가를 멈춘다(새 알림도 복구 알림도 내지 않는다).

    start/end 는 서버 로컬 시각의 epoch 초(start <= 지금 < end). target_prefix 가 비어 있으면 모든 대상, 아니면 그 접두사로
    시작하는 대상만(예: "tcp:10.0.0.5" ). 측정값 저장과 대시보드 표시는 그대로이므로, 가용률에는 점검 중 다운타임이 그대로 포함된다.
    """

    start: float
    end: float
    target_prefix: str = ""

    def covers(self, target: str, now: float) -> bool:
        """지금(now) 이 대상(target)에 적용되는 점검 시간대 안인지."""
        return self.start <= now < self.end and target.startswith(self.target_prefix)


def maintenance_from_config(config: dict) -> list[MaintenanceWindow]:
    """config 의 "maintenance" 목록을 MaintenanceWindow 로 바꾼다. 형식 예: {"start": "2026-12-20 02:00", "end": "2026-12-20 04:00"}.

    시각은 "YYYY-MM-DD HH:MM"(서버 로컬 시각). 키 오타·형식 오류·end<=start 는 시작 전에 ValueError 로 알린다.
    """
    items = config.get("maintenance", [])
    if not isinstance(items, list):
        raise ValueError("maintenance 는 목록이어야 합니다.")
    out = []
    for i, m in enumerate(items, start=1):
        if not isinstance(m, dict) or not set(m) <= {"start", "end", "target_prefix"} or not {"start", "end"} <= set(m):
            raise ValueError(f"maintenance[{i}] 는 start, end(필수)와 target_prefix(선택)만 가질 수 있습니다.")
        if not isinstance(m.get("target_prefix", ""), str):
            raise ValueError(f"maintenance[{i}] 의 target_prefix 는 문자열이어야 합니다.")
        try:
            start = time.mktime(time.strptime(m["start"], "%Y-%m-%d %H:%M"))
            end = time.mktime(time.strptime(m["end"], "%Y-%m-%d %H:%M"))
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"maintenance[{i}] 의 start/end 는 'YYYY-MM-DD HH:MM' 형식이어야 합니다.") from None
        if end <= start:
            raise ValueError(f"maintenance[{i}] 의 end 는 start 보다 뒤여야 합니다.")
        out.append(MaintenanceWindow(start, end, m.get("target_prefix", "")))
    return out


def rules_from_config(config: dict) -> list[Rule]:
    """config 의 rules 목록을 Rule 객체 리스트로 바꾼다. 규칙이 없으면 빈 리스트(알림 없음).

    Rule(**r): dict 의 키-값을 Rule 의 같은 이름 인자로 풀어 넣는 문법(예: {"name": "a"} → Rule(name="a")).
    설정에 오타가 있는 키가 있으면 TypeError 로 바로 실패한다.
    """
    return [Rule(**r) for r in config.get("rules", [])]
