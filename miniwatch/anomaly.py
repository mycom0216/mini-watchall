"""이상 탐지(통계 기반): 최근 값들의 평균에서 얼마나 벗어났는지를 새 지표로 만든다.

[이 파일이 하는 일] 지정한 지표(예: cpu_percent)의 최근 N개 값으로 평균·표준편차를 구해,
  이번 값이 평균에서 표준편차의 몇 배(z-score) 벗어났는지를 "<지표>_zscore" 라는 새 Sample 로 만든다.
  새 지표는 기존 알림 규칙으로 그대로 평가한다(예: cpu_percent_zscore > 3 이 3번 연속이면 FIRING).
[입력] 이번 주기의 Sample 목록, config.json 의 "anomaly" 설정
[출력] 추가 Sample 목록(원본 Sample 은 바꾸지 않는다)
[연결되는 파일] __main__.py(수집 루프에서 호출), alerts.py(만들어진 지표를 규칙으로 평가), tests/test_all.py

정직한 한계 (면접·제출 시 과장 금지)
------------------------------------
- 이것은 머신러닝이 아니라 **이동 윈도우 평균·표준편차(z-score)** 라는 기초 통계 기법이다.
  와치텍이 소개하는 AIOps 의 예측·자동 대응을 구현한 것이 아니라, "고정 임계치 대신 평소 패턴 대비
  이상을 잡는다"는 발상을 작게 연습한 것이다.
- 상태는 메모리에만 있어 재시작하면 학습(윈도우)이 초기화된다. min_samples 만큼 쌓이기 전에는 값을 내지 않는다.
- 이상으로 판정된 값(z >= freeze_z)은 기준(윈도우)에 넣지 않는다. 넣으면 급등이 이어질 때 기준이 끌려 올라가 둘째 값부터
  z 가 작아져 연속 위반이 성립하지 않는다. 대신 **영구적인 수준 변화는 새 정상으로 학습하지 못해** 재시작 전까지 계속 알린다.
- 값이 거의 변하지 않으면(표준편차≈0) 아주 작은 변화도 z 가 커지므로 min_std 로 바닥을 둔다.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque

from .collectors import Sample


class AnomalyDetector:
    """지표별(대상+이름) 최근 값을 기억하고 z-score 지표를 만들어 주는 탐지기."""

    def __init__(self, metrics: list[str], window: int = 30, min_samples: int = 10, min_std: float = 1.0,
                 freeze_z: float = 4.0):
        """metrics: 탐지할 지표 이름들. window: 기억할 최근 값 개수. min_samples: 이만큼 쌓여야 판단 시작.
        min_std: 표준편차 최소값(거의 일정한 지표에서 사소한 변화가 큰 z 로 부풀려지는 것을 막는 바닥값).
        freeze_z: 이 z 이상인 값은 기준에 학습하지 않는다(위 '정직한 한계' 참고)."""
        if not isinstance(window, int) or isinstance(window, bool) or window < 3:
            raise ValueError("anomaly.window 는 3 이상의 정수여야 합니다.")
        if (not isinstance(min_samples, int) or isinstance(min_samples, bool)
                or min_samples < 3 or min_samples > window):
            raise ValueError("anomaly.min_samples 는 3 이상, window 이하의 정수여야 합니다.")
        if isinstance(min_std, bool) or not isinstance(min_std, (int, float)) \
                or not math.isfinite(min_std) or min_std <= 0:
            raise ValueError("anomaly.min_std 는 0보다 큰 유한한 숫자여야 합니다.")
        self.metrics = set(metrics)
        self.min_samples = min_samples
        self.min_std = float(min_std)
        if isinstance(freeze_z, bool) or not isinstance(freeze_z, (int, float)) \
                or not math.isfinite(freeze_z) or freeze_z <= 0:
            raise ValueError("anomaly.freeze_z 는 0보다 큰 유한한 숫자여야 합니다.")
        self.freeze_z = float(freeze_z)
        # (target, name) → 최근 값 deque. maxlen 을 넘으면 가장 오래된 값이 자동으로 빠진다.
        self._hist: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=window))

    def observe(self, samples: list[Sample]) -> list[Sample]:
        """이번 주기 측정값을 보고 z-score Sample 목록을 반환한다.

        z 는 "이번 값을 윈도우에 넣기 전"의 과거 값들로 계산한다(이번 값이 기준을 끌어올려 이상이 가려지는 것을 방지).
        """
        out: list[Sample] = []
        for s in samples:
            if s.name not in self.metrics or not math.isfinite(s.value):
                continue  # NaN·무한대가 기준에 섞이면 이후 z 가 모두 NaN 이 되므로(감사에서 재현) 건너뛴다
            hist = self._hist[(s.target, s.name)]
            if len(hist) >= self.min_samples:
                mean = sum(hist) / len(hist)
                var = sum((v - mean) ** 2 for v in hist) / len(hist)
                std = max(math.sqrt(var), self.min_std)
                z = abs(s.value - mean) / std
                out.append(Sample(s.target, f"{s.name}_zscore", round(z, 3)))
                if z >= self.freeze_z:
                    continue  # 이상값은 기준에 섞지 않는다
            hist.append(s.value)
        return out


def detector_from_config(config: dict) -> AnomalyDetector | None:
    """config 의 "anomaly" 항목으로 탐지기를 만든다. 없거나 enabled 가 false 면 None(기능 꺼짐)."""
    cfg = config.get("anomaly")
    if cfg is None:
        return None
    if not isinstance(cfg, dict):
        raise ValueError("anomaly 는 객체({...})여야 합니다.")
    enabled = cfg.get("enabled", True)
    if not isinstance(enabled, bool):   # "false" 같은 문자열은 참으로 취급돼 기능이 켜지므로 거부한다
        raise ValueError("anomaly.enabled 는 true/false 여야 합니다.")
    if not enabled:
        return None
    metrics = cfg.get("metrics", [])
    if not isinstance(metrics, list) or not all(isinstance(m, str) for m in metrics) or not metrics:
        raise ValueError("anomaly.metrics 는 지표 이름 문자열의 비어 있지 않은 목록이어야 합니다.")
    return AnomalyDetector(metrics, cfg.get("window", 30), cfg.get("min_samples", 10), cfg.get("min_std", 1.0),
                           cfg.get("freeze_z", 4.0))
