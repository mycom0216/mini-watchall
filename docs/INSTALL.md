# 설치·초기 설정 가이드 (구축 담당자용)

고객 환경에 mini-watchall 을 납품·설치할 때의 표준 절차입니다.

## 0. 고객 요구사항 확인 (설치 전 질문지)
- [ ] 감시할 대상은? (서버 IP·서비스 포트·웹 URL 목록)
- [ ] 설치할 서버의 OS/버전, 인터넷(패키지 다운로드) 가능 여부 (폐쇄망이면 pip 패키지를 미리 반입)
- [ ] 알림을 받을 채널은? (웹훅 URL 제공 가능 여부 — URL 은 비밀값이므로 고객이 직접 환경변수로 입력)
- [ ] 임계치 기준(CPU/메모리/디스크 %, 응답시간 ms)과 "몇 회 연속이면 알릴지"
- [ ] 대시보드 접속자 범위 (기본은 로컬 전용·인증 없음. 외부 공개 시 환경변수 MINIWATCH_AUTH="아이디:비밀번호" 로 Basic 인증을 켜고, Basic 은 평문과 같으므로 HTTPS(리버스프록시·Ingress TLS)와 사내망 제한을 함께 적용)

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

## 3. 설치 후 인수 점검 체크리스트
- [ ] 대시보드가 열리고 `local` 카드에 CPU/메모리/디스크 값이 보인다
- [ ] 모든 감시 대상이 의도한 상태(UP)로 보인다 (예시 대상 `59999` 는 삭제했는가?)
- [ ] 테스트 장애(대상 서비스 잠시 중지)로 FIRING → 재기동 시 RESOLVED 가 확인된다
- [ ] 웹훅 사용 시 테스트 알림이 도착한다
- [ ] 고객 담당자에게 `docs/CUSTOMER_GUIDE.md` 로 사용법 안내를 마쳤다
