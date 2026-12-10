# 장애 원인 분석 시나리오 & 대응 절차서 (Runbook)

아래 3개 시나리오는 `scripts/fault_inject.py` 로 **실제로 재현해서** 얻은 결과입니다.
(재현 환경: Windows 11, `interval_sec=2` 로 단축. 실제 설정은 10초 주기이므로 발생까지 시간은 더 걸립니다.)

## 공통 1차 대응 흐름
1. **어디서** — 대시보드 카드에서 빨간(DOWN) 대상 또는 최근 알림 확인
2. **언제부터** — 알림 시각, 그래프에서 지표가 꺾인 시점 확인
3. **무엇이 같이 변했나** — 같은 시각 다른 지표(CPU·메모리·응답시간) 대조 → 원인 범위 좁히기
4. **조치 → 복구 확인** — RESOLVED 알림과 그래프 정상화 확인
5. **기록** — 원인·조치·재발방지를 고객에게 보고

## 시나리오 A. 서비스 중단 (service-down)
- 재현: `python scripts/demo_service.py 8 12` (8초 정상 → 12초 중단)
- 관찰(실제 로그):
  ```
  FIRING   service-down  http://127.0.0.1:8080/healthz  up=0 (== 0) 2회 연속
  FIRING   service-down  tcp:127.0.0.1:8080             up=0 (== 0) 2회 연속
  RESOLVED service-down  http:..., tcp:...              정상 복구
  ```
- 원인 좁히기:
  | 확인 | 해석 |
  |---|---|
  | TCP·HTTP 둘 다 DOWN | 서비스 프로세스 중지 또는 서버/네트워크 단절 |
  | TCP 는 UP, HTTP 만 DOWN | 포트는 열렸으나 앱 오류(예: 500, 응답 이상) → `http_status` 값 확인 |
  | 대상 여러 개가 동시에 DOWN | 개별 서비스가 아니라 네트워크 구간/방화벽/서버 전체 문제 의심 |
  | `local` 지표는 정상 | 모니터링 서버 자체는 정상 → 대상 쪽 문제 |
- 조치: 대상 서버에서 서비스 상태·로그 확인 → 재기동 → RESOLVED 확인

## 시나리오 B. 응답 지연 (slow-response)
- 재현: `python scripts/fault_inject.py slow 14` (응답을 1초씩 지연)
- 관찰: 3회 연속 `latency_ms≈1020` 에서 `slow-response FIRING`. 서비스가 멈추면 지표가 사라져 RESOLVED.
  이때 CPU 등 `local` 지표는 정상 → **감시 서버 문제가 아니라 대상 서비스 처리 지연**
- 원인 좁히기: 지연은 TCP 연결 시간(`tcp latency_ms`)과 HTTP 시간을 비교 — TCP 는 빠르고 HTTP 만 느리면 네트워크가 아니라 **애플리케이션 처리 지연**
- 조치: 대상 앱의 부하·DB 쿼리·로그 확인

## 시나리오 C. CPU 과부하 (high-cpu)
- 재현: `python scripts/fault_inject.py cpu 20`
- 관찰:
  ```
  12:34:47 FIRING   high-cpu local cpu_percent=100 (> 85) 3회 연속
  12:34:57 RESOLVED high-cpu local cpu_percent=40.7 정상 복구   ← 부하 종료
  ```
- 원인 좁히기: 같은 시각 `local` 의 메모리·디스크는 정상, 응답 시간(latency)이 같이 느려졌는지 확인. 실제 현장에서는 `taskmgr`/`top` 으로 점유 프로세스를 찾는다.
- 조치: 점유 프로세스 확인 → 정상 업무인지(배치 작업) 이상 프로세스인지 판단 → 임계치/`for_count` 조정 또는 프로세스 조치

## 이 과정에서 발견·수정한 문제 (장애 분석 기록)
- **증상**: 시나리오 B 에서 slow-response 가 FIRING 이후 **복구되지 않고 계속 남음**
- **분석**: 서비스가 멈추면 `latency_ms` 가 측정되지 않아 "정상값으로 돌아오는 순간"이 영원히 오지 않음 (재현 후 DB 알림 이력으로 확인)
- **수정**: 대상은 이번 주기에 확인되었는데 규칙의 지표가 없으면 알림을 해제(RESOLVED). 대상 다운은 `service-down` 이 별도 통지
- **검증**: 단위 테스트 추가 + 같은 시나리오 재현 시 12:35:50 RESOLVED 확인
- **교훈**: 모니터링은 "값이 나쁠 때"뿐 아니라 "값이 사라질 때(no data)"도 설계해야 한다
