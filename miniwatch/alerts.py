"""알림 엔진: 임계치 규칙을 평가해 FIRING / RESOLVED 이벤트를 만든다.

[이 파일이 하는 일] 측정값(Sample)을 규칙(Rule)과 비교해 "상태가 바뀐 순간"만 Event 로 만든다.
[입력] Rule 목록(config.json 의 rules), 주기마다 Sample 목록
[출력] Event 목록(FIRING/RESOLVED). 저장·웹훅 전송은 이 파일의 evaluate 가 아니라 __main__.py 가 한다
[연결되는 파일] collectors.py(Sample), __main__.py(호출·기록), tests/test_all.py(동작 검증)
[임계치 값의 이유] config.example.json 의 rules 참고 — CPU 85%/메모리 90%/디스크 90%는 "장애 직전
  여유"를 남기는 일반적 기준이며 고객 환경에 맞게 조정한다. for_count=3 은 일시 스파이크 제거용.

핵심 설계 (면접 포인트)
----------------------
1) 연속 N회 위반(for_count) 후에만 발생(FIRING)
   → CPU 가 한 번 튀었다고 바로 알리면 "알림 피로(alert fatigue)"가 생긴다.
2) 상태 기계(OK → FIRING → RESOLVED)로 같은 장애에 알림이 중복 발송되지 않게 한다.
   FIRING 은 상태가 바뀌는 순간 1번만, 복구(RESOLVED)도 1번만 통지한다.
3) 순수 로직(AlertEngine.evaluate)과 부수효과(저장·웹훅 전송)를 분리해 테스트하기 쉽게 했다.
"""
from __future__ import annotations

import json
import logging
import operator
import urllib.request
from dataclasses import dataclass

from .collectors import Sample

log = logging.getLogger("miniwatch.alerts")

# 설정 파일에서 쓰는 비교 연산자 → 실제 함수. eval() 을 쓰지 않고 화이트리스트로 제한한다(보안).
_OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "==": operator.eq}


@dataclass(frozen=True)
class Rule:
    name: str            # 규칙 이름 (예: "high-cpu")
    metric: str          # 지표 이름 (cpu_percent, up, latency_ms ...)
    op: str              # 비교 연산자
    threshold: float     # 임계값
    for_count: int = 3   # 연속 몇 번 위반해야 발생시킬지
    severity: str = "warning"
    target_prefix: str = ""  # 대상 필터 (예: "tcp:" 는 TCP 점검에만 적용). 빈 문자열이면 전체

    def violated(self, value: float) -> bool:
        """측정값이 규칙을 위반하는지(True). 연산자는 _OPS 화이트리스트에 있는 것만 가능."""
        return _OPS[self.op](value, self.threshold)


@dataclass(frozen=True)
class Event:
    """상태 변화 이벤트. state 는 FIRING 또는 RESOLVED."""

    rule: str
    target: str
    state: str
    severity: str
    message: str


class AlertEngine:
    """규칙 평가 상태를 기억하는 엔진. 프로세스 메모리에만 상태를 두므로 재시작하면 상태가 초기화된다(한계)."""

    def __init__(self, rules: list[Rule]):
        for r in rules:
            if r.op not in _OPS:
                raise ValueError(f"지원하지 않는 연산자: {r.op}")
        self.rules = rules
        # (규칙, 대상) → 연속 위반 횟수
        self._streak: dict[tuple[str, str], int] = {}
        # 현재 FIRING 상태인 (규칙, 대상) 집합
        self._firing: set[tuple[str, str]] = set()

    def evaluate(self, samples: list[Sample]) -> list[Event]:
        """이번 수집 주기의 측정값으로 규칙을 평가하고, 상태가 바뀐 것만 이벤트로 반환."""
        events: list[Event] = []
        batch_targets = {s.target for s in samples}  # 이번 주기에 응답이 있었던 대상들
        for rule in self.rules:
            seen: set[tuple[str, str]] = set()  # 이번 주기에 이 규칙의 지표가 실제로 측정된 (규칙, 대상)
            for s in samples:
                if s.name != rule.metric or not s.target.startswith(rule.target_prefix):
                    continue
                key = (rule.name, s.target)
                seen.add(key)
                if rule.violated(s.value):
                    self._streak[key] = self._streak.get(key, 0) + 1
                    # 임계 횟수에 처음 도달한 순간에만 FIRING (이미 FIRING 이면 조용히 유지)
                    if self._streak[key] >= rule.for_count and key not in self._firing:
                        self._firing.add(key)
                        events.append(Event(
                            rule.name, s.target, "FIRING", rule.severity,
                            f"{s.target} {rule.metric}={s.value:g} ({rule.op} {rule.threshold:g}) "
                            f"{rule.for_count}회 연속",
                        ))
                else:
                    self._streak[key] = 0
                    if key in self._firing:  # 정상으로 돌아온 첫 순간에만 RESOLVED
                        self._firing.discard(key)
                        events.append(Event(
                            rule.name, s.target, "RESOLVED", "info",
                            f"{s.target} {rule.metric}={s.value:g} 정상 복구",
                        ))
            # 지표 소실 처리: 대상이 다운되면 latency_ms 같은 지표는 더 이상 측정되지 않는다.
            # 이를 방치하면 느림(slow-response) 알림이 영원히 FIRING 으로 남는 "유령 알림"이 된다.
            # (대상 다운 자체는 up 규칙이 따로 알린다.) 대상은 이번 주기에 확인되었는데 지표만 없으면 해제한다.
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
    """
    if not url.lower().startswith(("http://", "https://")):
        log.warning("웹훅 URL 스킴이 올바르지 않아 전송하지 않음")
        return
    body = json.dumps({"text": f"[{event.state}] {event.rule}: {event.message}"}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=timeout).close()  # noqa: S310 (스킴 검증 완료)
    except Exception as e:  # noqa: BLE001
        log.warning("웹훅 전송 실패: %s", type(e).__name__)  # URL(비밀)이 로그에 남지 않도록 예외 종류만 기록


def rules_from_config(config: dict) -> list[Rule]:
    return [Rule(**r) for r in config.get("rules", [])]
