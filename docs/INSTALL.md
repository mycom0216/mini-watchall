# 설치·초기 설정 가이드 (구축 담당자용)

고객 환경에 mini-watchall 을 납품·설치할 때의 표준 절차입니다.

## 0. 고객 요구사항 확인 (설치 전 질문지)
- [ ] 감시할 대상은? (서버 IP·서비스 포트·웹 URL 목록)
- [ ] 설치할 서버의 OS/버전, 인터넷(패키지 다운로드) 가능 여부 (폐쇄망이면 pip 패키지를 미리 반입)
- [ ] 알림을 받을 채널은? (웹훅 URL 제공 가능 여부 — URL 은 비밀값이므로 고객이 직접 환경변수로 입력)
- [ ] 임계치 기준(CPU/메모리/디스크 %, 응답시간 ms)과 "몇 회 연속이면 알릴지"
- [ ] 대시보드 접속자 범위 (기본은 로컬 전용·인증 없음. 외부 공개 시 환경변수 MINIWATCH_AUTH="아이디:비밀번호" 로 Basic 인증을 켜고, Basic 은 평문과 같으므로 HTTPS(리버스프록시·Ingress TLS)와 사내망 제한을 함께 적용)

### 요구사항을 설정으로 옮기는 예 (가상 고객 시나리오 · 학습용)
> 아래 고객과 값은 **연습용으로 지어낸 예시**이며 실제 고객 사례가 아닙니다.

| 고객 답변(가정) | config.json 에 옮기는 방법 |
|---|---|
| "업무 서버 192.0.2.10 의 443 포트와 `https://intra.example.com/health` 를 봐 주세요" | `checks` 에 `{"type":"tcp","host":"192.0.2.10","port":443}` 과 `{"type":"http","url":"https://intra.example.com/health","expect_status":200}` 추가 |
| "nginx 가 꺼지면 바로 알고 싶어요" | `{"type":"process","name":"nginx"}` 추가 (기본 규칙 `service-down` 이 up=0 이 2번 연속이면 알림) |
| "앱 로그에 ERROR 가 찍히면 알려 주세요" | `{"type":"log","path":"/var/log/app/app.log","pattern":"ERROR"}` 추가 (기본 규칙 `log-errors`). 첫 주기는 기존 내용을 건너뛰고 그 이후 새로 쌓인 줄만 셈 |
| "CPU 85% 가 1분쯤 이어지면 알려 주세요" (수집 주기 10초) | `high-cpu` 규칙의 `threshold: 85`, `for_count: 6` (10초 × 6회) |
| "평소와 다르게 갑자기 튈 때도 알고 싶어요" | `anomaly` 항목(기본 켜짐)과 `cpu-anomaly` 규칙. 단, 이것은 머신러닝이 아니라 이동 평균 기반 기초 통계 |
| "월간 가용률 보고가 필요해요" | 대시보드 "서비스 가용률" 표 또는 `GET /api/sla?hours=168`(최대 7일). 표본 기반 추정치이며 계약용 정산값이 아님 |

설정이 틀리면 시작 단계에서 `잘못된 설정: ...` 메시지와 함께 종료되므로, 수정 후 한 번 실행해 오류가 없는지 확인합니다.

## 1. 사전 환경 점검 (자동)
```powershell
pip install -r requirements.txt
python scripts/precheck.py --config config.json
```
| 결과 | 의미 | 조치 |
|---|---|---|
| FAIL Python 버전 | 3.10 미만 | Python 3.10+ 설치 |
| FAIL 필수 패키지 | psutil 없음 | `pip install -r requirements.txt` (폐쇄망이면 wheel 반입) |
| FAIL 여유 메모리/디스크 | 최소 256MB / 1GB 미만 | 자원 확보 후 재점검 |
| FAIL 대시보드 포트 | 포트 사용 중 | `--port` 로 변경 |
| WARN 대상 도달 실패 | 대상 서비스 중지 또는 방화벽 차단 | 아래 "방화벽 확인" |

종료코드: FAIL 없음 → 0, 있음 → 1 (설치 자동화 스크립트에서 판정 가능)

### 방화벽 확인 요령
1. 감시 서버에서 대상으로: `Test-NetConnection <IP> -Port <포트>` (Windows) / `nc -vz <IP> <포트>` (Linux)
2. 실패하면 대상 서버에서 서비스가 LISTEN 중인지(`netstat -ano | findstr :<포트>`), 그다음 방화벽 규칙 확인
3. 대시보드를 다른 PC 에서 보려면 설치 서버의 인바운드 규칙에 해당 포트 허용 필요 (고객 보안팀 승인 사항)

## 2. 설치 및 초기 설정
1. 폴더 복사 → `config.example.json` 을 `config.json` 으로 복사 후 **고객 환경에 맞게 수정**
   - `checks`: 감시 대상 / `rules`: 임계치 / `interval_sec`: 수집 주기(권장 10~60초)
2. (선택) 웹훅: `$env:MINIWATCH_WEBHOOK_URL = "<고객이 제공한 URL>"`  ← 설정 파일에 쓰지 않음
3. 실행: `python -m miniwatch --config config.json` → http://127.0.0.1:8000
4. **서비스로 상시 구동**하려면 Windows 작업 스케줄러(로그온/시작 시 실행) 또는 Linux systemd 등록 (고객 정책에 맞춤)

## 2-0. 점검 시간대(작업 중) 알림 끄기
서버 작업이 예정돼 있으면 `config.json` 에 `maintenance` 를 적어 그 시간 동안 알림을 멈춥니다(서버 로컬 시각). 설정을 바꾼 뒤에는 프로그램을 다시 시작합니다.
```json
"maintenance": [ { "start": "2026-12-20 02:00", "end": "2026-12-20 04:00", "target_prefix": "tcp:10.0.0.5" } ]
```
`target_prefix` 를 생략하면 모든 대상에 적용됩니다. 측정값 저장과 화면 표시는 계속되므로 가용률에는 이 시간의 다운타임이 그대로 들어갑니다. 점검 전에 이미 발생한 알림은 조용히 유지되다가 점검이 끝난 뒤 정상이면 복구(RESOLVED) 알림이 납니다. 형식이 틀리면 시작할 때 `잘못된 설정` 메시지로 알려 줍니다.

## 2-1. 정기점검(예방점검) 운영 절차
`scripts/precheck.py --save-db <DB파일경로>` 는 실행할 때마다 점검 결과를 DB 의 예방점검 이력으로 저장하고, 대시보드 "예방점검 이력" 표에 나타납니다. 스스로 반복 실행하지는 않으므로 **주기 실행은 운영체제의 스케줄러에 맡깁니다.** DB 파일 경로는 본 프로그램을 실행할 때의 `--db` 값과 같아야 대시보드에 나타납니다(아래 예시는 기본값 `miniwatch.db`).

> 아래 등록 명령은 **예시이며, 이 저장소에서 실제로 등록·실행해 본 것은 아닙니다.** 경로와 계정은 환경에 맞게 바꾸세요. 등록 전에는 같은 명령을 한 번 직접 실행해 결과를 확인합니다.

```powershell
# Windows: 매주 월요일 09:00 (경로는 예시)
schtasks /Create /SC WEEKLY /D MON /ST 09:00 /TN "miniwatch-precheck" /TR "python C:\miniwatch\scripts\precheck.py --config C:\miniwatch\config.json --save-db C:\miniwatch\miniwatch.db"
```
```bash
# Linux cron: 매주 월요일 09:00 (경로는 예시)
0 9 * * 1  cd /opt/miniwatch && python3 scripts/precheck.py --config config.json --save-db miniwatch.db
```
**점검 후 판독·보고:** 대시보드 "예방점검 이력"에서 FAIL/WARN 항목을 확인하고, FAIL 은 이 문서 1장 표의 조치를 따른 뒤 재점검 결과(PASS)를 보고합니다. 종료코드(FAIL 없음 → 0)는 자동 판정에 사용할 수 있습니다.

## 3. 설치 후 인수 점검 체크리스트
- [ ] 대시보드가 열리고 `local` 카드에 CPU/메모리/디스크 값이 보인다
- [ ] 모든 감시 대상이 의도한 상태(UP)로 보인다 (예시 대상 `59999` 는 삭제했는가?)
- [ ] 테스트 장애(대상 서비스 잠시 중지)로 FIRING → 재기동 시 RESOLVED 가 확인된다
- [ ] 웹훅 사용 시 테스트 알림이 도착한다
- [ ] 고객 담당자에게 `docs/CUSTOMER_GUIDE.md` 로 사용법 안내를 마쳤다 (교육 진행안: [TRAINING.md](TRAINING.md))
