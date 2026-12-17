# mini-watchall — 서버·네트워크 통합 모니터링 미니 프로젝트

> 서버 자원과 네트워크 상태를 수집하고, 임계치 초과를 알림·웹 대시보드로 전달하는 학습용 모니터링 프로젝트입니다.
> 사용자가 지정한 와치텍의 모니터링·관제 관련 직무를 참고해 분석·기획·요구사항·ERD·순서도·발표자료를 함께 정리했습니다.
> 사용자가 제공한 2026-12-09 와치텍 IT 엔지니어 채용안내 기준으로 지원 자료를 정리했습니다. 안내서에는 2026-12-11~21 접수와 교육기관을 통한 이메일 제출이 적혀 있지만, 직접 수신 이메일 주소는 표시되지 않습니다. 최종 접수 주소와 제출물은 교육기관 안내로 확인해야 합니다.
> 공식 네트워크 모니터링 소개: [와치텍 네트워크 모니터링](https://watchtek.co.kr/product/infra/network). 프로젝트는 TCP·HTTP·DNS 상태 점검을 제공하며, 공식 페이지의 토폴로지·트래픽 분석 기능은 구현하지 않았습니다.

| 문서 | 내용 |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | 요구사항 질문지, 환경 점검 체크리스트, 설치·초기 설정, 인수 점검 |
| [docs/TRAINING.md](docs/TRAINING.md) | 고객 인수·교육 30분 진행안(계획이며 실제 교육 기록이 아님) |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | 장애 3종 재현·원인 분석·대응 절차서 |
| [docs/CUSTOMER_GUIDE.md](docs/CUSTOMER_GUIDE.md) | 비전문가용 대시보드 사용 안내 |
| [docs/RESUME_SUMMARY.md](docs/RESUME_SUMMARY.md) | 이력서·면접용 요약 |
| [docs/portfolio/](docs/portfolio/) | **제출용 포트폴리오(PDF·PPTX·HWPX)**. `python tools/build_portfolio.py <캡처.png> <커밋> <CI주소> <작업수>` 로 재생성(자세한 인자는 파일 머리말) |
| ※ 아래 `20261216_watchtek` 문서는 이상 탐지·감사 반영 이전(커밋 `731e2de`) 기준이라 수치(테스트 23개)와 기능 목록이 현재와 다릅니다. 제출용은 위 `docs/portfolio/` 입니다. | |
| [docs/deliverables/20261216_watchtek/](docs/deliverables/20261216_watchtek/) | 최신 통합 프로젝트 문서(PDF·HWPX), 18장 발표자료(PPTX·PDF), 생성 코드와 다이어그램. HWPX는 한글 편집용 표준 문서이며 구형 HWP 바이너리는 포함하지 않음 |
| [docs/deliverables/](docs/deliverables/) | 이전 문서 버전: PDF·PPTX 각 7종 |


## 1. 무엇을 하는가

| 기능 | 설명 |
|---|---|
| 서버 자원 수집 | CPU / 메모리 / 디스크 사용률 (psutil) |
| 네트워크 점검 | TCP 포트 연결 + 지연(ms), HTTP 상태코드 + 응답시간, DNS 조회 시간 |
| 임계치 알림 | "연속 N회 위반 시 FIRING → 정상 복귀 시 RESOLVED" 상태 기계, 중복 알림 억제 |
| 웹 대시보드 | 대상별 UP/DOWN 카드, 추이 그래프, 최근 알림 목록 (외부 CDN 없이 오프라인 동작) |
| 알림 통지(선택) | 웹훅(Slack/Teams 호환 JSON). URL 은 환경변수로만 주입 |
| 이력 저장 | SQLite, 보관기간(retention) 지난 측정값·알림·점검 이력 자동 삭제 |
| IT 자산·예방점검 | 감시 대상을 assets 테이블에 등록, `precheck.py --save-db <DB경로>` 로 점검 이력 저장 후 대시보드에 표시 |
| 이상 탐지(선택) | 최근 값의 평균·표준편차 대비 z-score 를 `<지표>_zscore` 로 만들어 기존 알림 규칙으로 평가. **머신러닝이 아닌 기초 통계**이며 와치텍 AIOps 의 예측·자동 대응은 구현하지 않음 |
| 점검 시간대 알림 억제 | `maintenance` 설정(`start`/`end` = `YYYY-MM-DD HH:MM` 서버 로컬 시각, 선택 `target_prefix`) 동안 해당 대상의 알림 평가를 멈춤. 측정값 저장·화면은 그대로이고, 가용률에는 점검 중 다운타임이 포함됨 |
| 추가 서버 지표 | `local` 대상에 `swap_percent`(스왑 사용률), `uptime_sec`(부팅 후 경과 초) 추가 |
| 웹 서버 보호 | 소켓 타임아웃 10초 + 동시 연결 64개 상한(초과 시 503). 응답 없는 연결 다수로 스레드가 쌓이는 것을 완화 |
| 프로세스 감시 | 이름으로 프로세스 실행 여부·개수 확인(`type: process`) → `proc:<이름>` 대상의 `up`, `proc_count` |
| 로그 감시 | 로그 파일에 새로 추가된 줄 중 정규식에 맞는 줄 수(`log_matches`)를 세어 알림(`type: log`). 첫 주기는 과거 내용 건너뜀, 회전 처리 |
| 서비스 가용률(SLA 연습) | `up` 지표로 대상별 가용률·장애 횟수·다운타임·평균 복구 시간을 계산(`GET /api/sla`, 대시보드 표). 표본 기반 추정치 |
| Prometheus 형식 노출 | `GET /metrics` 가 최신 지표를 Prometheus 텍스트 형식으로 제공. 형식만 따랐고 Prometheus 서버와 연동해 보지는 않음 |
| 실행 설정 보호 | 수집 주기·보관 기간의 0·음수·NaN·무한대 등 잘못된 값을 시작 전에 거부 |

## 2. 구조도

```
 ┌────────────── python -m miniwatch ──────────────┐
 │                                                 │
 │  [수집 스레드]  매 N초                           │      [웹 서버 스레드]
 │   collectors.py ─ 서버 자원(psutil)              │       webapp.py
 │                 ─ TCP / HTTP / DNS 점검          │       GET /api/latest
 │        │ Sample(target, name, value)            │       GET /api/series
 │        ▼                                        │       GET /api/alerts
 │                                                 │       GET /api/assets, /api/inspections
 │                                                 │       GET /api/sla, /metrics
 │   storage.py ──► SQLite(metrics, alerts) ◄──────┼────── GET /  (static/index.html)
 │        │                                        │               │
 │        ▼                                        │               ▼
 │   alerts.py  규칙 평가(상태 기계)                │          브라우저 대시보드
 │        │ FIRING / RESOLVED                      │          (5초마다 폴링)
 │        ├─► alerts 테이블 기록 + 콘솔 로그        │
 │        └─► (선택) 웹훅 전송                      │
 └─────────────────────────────────────────────────┘
```

| 파일 | 역할 |
|---|---|
| `miniwatch/collectors.py` | 측정(서버·네트워크). 실패도 `up=0` 으로 기록 |
| `miniwatch/alerts.py` | 임계치 규칙 + 상태 기계 + 웹훅 |
| `miniwatch/anomaly.py` | 통계 기반 이상 탐지(이동 윈도우 z-score), `config.json` 의 `anomaly` 로 켜고 끔 |
| `miniwatch/storage.py` | SQLite 저장/조회 |
| `miniwatch/webapp.py` | 읽기 전용 JSON API + 대시보드 서빙 |
| `miniwatch/__main__.py` | 수집 루프와 웹 서버 결합, 진입점 |
| `config.json` | 점검 대상과 알림 규칙 (비밀값 없음) |
| `scripts/precheck.py` | 설치 전 고객 환경 사전 점검(Python·OS·메모리·디스크·포트·대상 도달) |
| `scripts/demo_service.py` | 장애 재현용 가짜 서비스(중단/복구 반복) |
| `scripts/fault_inject.py` | 장애 주입(CPU 부하 / 응답 지연 / 서비스 중단) |
| `scripts/linux/server_check.sh` | **Bash** 리눅스 서버 점검(부하·메모리·디스크·TCP·DNS·설정파일 권한·root 실행 여부) |
| `scripts/linux/k8s_diag.sh` | **Bash + kubectl** 쿠버네티스 장애 진단 수집(읽기 전용) |
| `k8s/*.yaml` | **YAML** 쿠버네티스 배포 매니페스트(미배포 검증) |
| `tests/test_all.py`, `tests/test_k8s.py` | 자동 테스트 (K8s YAML은 구조 검사, Bash 문법은 로컬 Bash가 있을 때 검사. 실제 CI 검증 범위는 아래 표 참고) |

## 3. 실행 방법 (Windows, Docker 불필요)

필요: Python 3.10+ (Windows 11 + 3.14 에서 개발, **GitHub Actions 의 Ubuntu 에서 3.10·3.11·3.12·3.13·3.14 모두 테스트 통과**. Windows 에서의 다른 버전, macOS 는 미검증)

> **사용 언어와 이유** (직무 기준은 사용자가 제공한 2026-12-09 신입 IT 엔지니어 채용안내입니다. 아래는 프로젝트에서 실제 사용한 기술이며, 회사 내부 기술 스택을 뜻하지 않습니다.)
>
> | 요구 분야 | 사용한 언어 | 어디에 |
> |---|---|---|
> | 서버·네트워크 | Python, **Bash** | 수집기·알림·대시보드 서버 / 리눅스 서버 점검 스크립트 |
> | 쿠버네티스 | **YAML**(+ Dockerfile) | `k8s/` 매니페스트 |
> | 보안 | 위 코드 전반 | 비 root 실행, 읽기 전용 파일시스템, 입력 검증, NetworkPolicy, Secret 분리 |
> | 데이터 | SQL | SQLite 스키마·조회 |

```powershell
pip install -r requirements.txt
python -m miniwatch --config config.json
```

브라우저에서 http://127.0.0.1:8000 을 엽니다.

**장애 재현 데모** (터미널 2개)

```powershell
# 터미널 A: 가짜 서비스 (40초 정상 → 40초 중단 반복)
python scripts/demo_service.py
# 터미널 B: 모니터링 실행
python -m miniwatch --config config.json
```

`127.0.0.1:8080` 서비스가 멈추면 약 20초(2회 연속 실패) 뒤 `service-down` 이 **FIRING**,
서비스가 되살아나면 **RESOLVED** 가 대시보드에 나타납니다. (`config.json` 의 `127.0.0.1:59999` 는 처음부터 닫혀 있는 포트라 항상 DOWN 으로 보이는 "예시용 장애 대상"입니다. 실제 사용 시 지우세요.)

**웹훅 알림(선택)**: URL 은 코드/설정에 넣지 않고 환경변수로만 전달합니다.

```powershell
$env:MINIWATCH_WEBHOOK_URL = "https://hooks.example.com/..."   # 본인 URL
python -m miniwatch --config config.json
```

**대시보드 인증(선택)**: 외부에 공개할 때만 `MINIWATCH_AUTH=아이디:비밀번호` 환경변수를 설정해 실행하면 Basic 인증이 켜집니다(`/healthz` 는 헬스체크용이라 제외). Basic 은 HTTPS 가 아니면 평문과 같으므로 TLS 를 제공하는 프록시 뒤에서만 쓰세요. 기본(미설정)은 인증 없는 로컬 전용입니다.

**Docker(선택)**: `docker compose up --build`. 이 PC 에는 Docker CLI 만 설치돼 있고 Docker 엔진이 실행 중이 아니어서 로컬에서는 못 돌렸지만, **GitHub Actions 에서 `Dockerfile` 빌드 → 컨테이너 실행 → `/healthz` 응답 → 사용자 UID 1000(비 root) 확인까지 통과했습니다.** `docker-compose.yml` 자체는 CI 에서 실행하지 않았습니다(미검증). 컨테이너 안에서는 호스트가 아닌 컨테이너 자원이 측정됩니다.


### 쿠버네티스 배포 (kind 클러스터 배포 확인 · 운영 클러스터는 미검증)

> 이 PC 에는 `kind` 가 없고 Docker 엔진이 실행 중이 아니어서(`kubectl` 과 Docker CLI 는 설치돼 있음) 로컬 클러스터 배포는 못 돌렸습니다. 대신 **GitHub Actions 가 임시 kind 클러스터를 만들어 `kubectl apply -k k8s` 로 배포하고**, Pod 가 Ready(재시작 0회)가 되는지, `/healthz` 와 앱의 TCP·HTTP·DNS 자체 점검이 모두 up=1 인지, `k8s_diag.sh` 가 실행되는지 확인했습니다. 이 과정에서 `command` 누락으로 Pod 가 기동하지 못하는 **실제 오류를 찾아 고쳤습니다**(YAML 구조 테스트로는 잡히지 않던 오류).
> **NetworkPolicy 도 실제로 확인했습니다**: ① 같은 네임스페이스 Pod → 앱은 응답(허용) ② 다른 네임스페이스 Pod → 앱은 시간 초과(차단) ③ 앱 Pod 안에서 DNS 이름 해석은 되지만 API 서버 443 포트 접속은 시간 초과(egress 차단) ④ **정책을 지우면 ②③이 모두 열리고, 다시 적용하면 다시 막힘**(차단이 정책 때문임을 대조로 증명).
> **미검증:** 운영용 클러스터(EKS/GKE 등)·Ingress·영구 저장소, kind 기본 네트워크 플러그인(kindnet) 외 CNI(Calico 등)에서의 정책 동작.

```powershell
docker build -t mini-watchall:1.0 .              # 이미지 빌드
kind load docker-image mini-watchall:1.0         # kind 클러스터에 이미지 넣기(kind 사용 시)
kubectl apply -k k8s/                            # 네임스페이스·ConfigMap·Deployment·Service·NetworkPolicy 한 번에 적용
kubectl -n miniwatch port-forward svc/miniwatch 8000:8000   # → http://127.0.0.1:8000
bash scripts/linux/k8s_diag.sh                   # 장애 시 상태·이벤트·로그 한 번에 수집
```

| 파일 | 내용 |
|---|---|
| `k8s/10-configmap.yaml` | 점검 설정(클러스터 DNS 점검 포함), 비밀값 없음 |
| `k8s/20-deployment.yaml` | 비 root·읽기 전용 파일시스템·권한 제거·probe(`/healthz`)·자원 제한, replicas 1(SQLite 단일 쓰기) |
| `k8s/30-service.yaml` | ClusterIP(외부 비노출, port-forward 로 접속) |
| `k8s/40-networkpolicy.yaml` | 같은 네임스페이스에서 8000 만 허용, 나가는 통신은 DNS 만(웹훅 사용 시 규칙 추가 필요) |
| `k8s/secret.example.yaml` | 웹훅 Secret **예시**(자리표시자, 실제 값은 명령으로 생성) |

## 4. 검증 방법

```powershell
python -m unittest discover -s tests -t . -v
```

- 알림 엔진: 연속 N회 미만은 미발생, FIRING/RESOLVED 각 1회(중복 억제), 대상 필터, 허용되지 않은 연산자 거부
- 수집기: **실제 로컬 TCP/HTTP 서버를 띄워** 열림/닫힘·200/500 을 측정(모킹 최소화), `file://` 스킴 거부
- 통합: 포트 닫힘 2회 → FIRING → 포트 열림 → RESOLVED
- 웹 API: 응답 JSON, 필수 파라미터 누락 400, 경로 조작 404, `/api/sla`·`/metrics`(형식·이스케이프·인증)
- 이상 탐지: 충분히 쌓이기 전 무출력, 급등만 큰 z, 대상별 분리, 설정 거부, NaN 무시
- 프로세스·로그 감시: 실제 프로세스·임시 로그 파일로 확인(과거 줄 건너뜀, 미완성 줄 보류, 회전, 파일 없음)
- 가용률 계산: 정상 4·다운 3·정상 3 표본에서 가용률 70%, 장애 1회, 다운타임 30초
- 설정 검증: 잘못된 규칙·이상 탐지·점검 항목은 **시작 전에** 거부, 점검 하나가 실패해도 나머지 결과는 저장
- 보안 회귀: `server_check.sh -p` 인자에 셸 명령을 넣어도 실행되지 않음(수정 전에는 실행됨을 확인)

로컬 Windows Python 3.14 에서 테스트 55개를 실행해 모두 통과했습니다(실행 시점의 결과이며 최신 커밋의 CI 는 Actions 탭에서 확인하세요). 쿠버네티스 테스트는 YAML 구조 검사이며 PyYAML 이 없으면 건너뜁니다. 장애 재현은 localhost 기준입니다. 자세한 절차는 [RUNBOOK](docs/RUNBOOK.md)을 참고하세요.

## 5. 핵심 설계 이유 (면접 대비)

1. **연속 N회 위반 후 알림 (`for_count`)** — 일시적 스파이크마다 알리면 알림 피로가 생겨 진짜 장애를 놓칩니다. Prometheus 의 `for:` 와 같은 발상입니다.
2. **상태 기계로 중복 억제** — 장애가 길어도 FIRING 은 1번, 복구 RESOLVED 도 1번만 통지합니다.
3. **ICMP ping 대신 TCP connect** — ping 은 관리자 권한이 필요하고 방화벽에서 막히는 경우가 많습니다. 실제 서비스 포트가 열려 있는지가 더 의미 있는 가용성 지표입니다. (한계: 포트가 열려도 앱이 정상이라는 보장은 없어 HTTP 점검을 함께 둠)
4. **실패도 데이터** — 대상이 죽어도 예외로 끝내지 않고 `up=0` 을 저장해 그래프·알림·사후 분석이 가능합니다.
5. **수집·저장·알림 분리** — 각 모듈이 `Sample` 만 주고받아 단위 테스트가 쉽고 수집 대상 추가(예: SNMP, 프로세스 감시)가 쉽습니다.
6. **SQLite + 표준 라이브러리 위주** — 설치 부담이 없어 누구나 재현 가능. 규모가 커지면 Prometheus/TSDB 로 교체할 지점이 `storage.py` 한 곳입니다.
7. **보안** — 기본 127.0.0.1 바인딩, 읽기 전용 API, 정적 파일 화이트리스트(경로 조작 차단), SQL `?` 바인딩, 비교 연산자 화이트리스트(`eval` 미사용), 프런트 `textContent`(XSS 방지), CSP/nosniff 헤더, URL 스킴 검증(`file://` 거부), 비밀값(웹훅)은 환경변수로만, Docker 는 비 root 실행.

## 6. 트러블슈팅 (실제로 겪은 문제)

| 문제 | 원인 | 해결 |
|---|---|---|
| `python -m unittest discover -s tests` 가 "Start directory is not importable" | `tests/` 에 `__init__.py` 가 없고 top-level 지정이 없음 | `tests/__init__.py` 추가, `-t .` 옵션 사용 |
| 테스트 중 `ResourceWarning: Implicitly cleaning up HTTPError` | `urllib` 의 `HTTPError` 는 응답 소켓을 들고 있어 닫아야 함 | `check_http` 에서 `e.close()`, 테스트에서도 서버 `server_close()` 호출 |
| `psutil.cpu_percent()` 첫 호출이 항상 0% | interval 없이 호출하면 비교 기준 시점이 없음 | `interval=0.2` 로 짧게 관찰해 측정 |
| 서비스가 멈추면 `slow-response` 알림이 영원히 FIRING 으로 남음 | 다운된 대상은 `latency_ms` 가 측정되지 않아 "정상값 복귀" 순간이 없음 | 대상은 확인됐는데 지표만 없으면 RESOLVED 처리 + 테스트 추가 ([RUNBOOK](docs/RUNBOOK.md) 참고) |
| Windows 에서 닫힌 로컬 포트 점검이 즉시 실패하지 않고 약 2초 걸림(`TimeoutError`) | Windows 는 localhost 연결 거부 시 재시도를 하는 동작이 있음 | 점검 timeout 을 넉넉히(1~2초 이상) 설정, 수집 주기보다 길지 않게 관리 |
| 수집 스레드와 웹 스레드가 같은 SQLite 접근 | 연결 공유 시 스레드 오류/쓰기 충돌 | 호출마다 새 연결 + 쓰기 Lock |
| 테스트 포트 충돌 우려 | 고정 포트 사용 시 다른 프로그램과 충돌 | `bind(("127.0.0.1", 0))` 로 OS 가 빈 포트 배정 |
| 일시 오류로 수집 루프 전체 종료 위험 | 점검/웹훅 예외 전파 | 루프 안 try/except 로 로그만 남기고 다음 주기 재시도 |

## 7. 모니터링·관제 분야와 프로젝트의 연결

직무 연결은 사용자가 제공한 2026-12-09 IT 엔지니어 채용안내의 신입 업무·기술 항목을 기준으로 작성했습니다. 안내서상 접수기간은 2026-12-11~21이며 교육기관을 통한 이메일 접수입니다. 직접 수신 주소는 안내서에 없으므로 제출 전에 교육기관 안내로 확인해야 합니다.

| 공식 제품 소개 영역 | 프로젝트에 포함된 기능 | 한계 |
|---|---|---|
| 네트워크 서비스 상태 확인 | TCP·HTTP·DNS 점검, 지연·상태 저장 | 토폴로지·트래픽 분석 미구현 |
| 운영 상태 파악 | 대시보드, 시계열, 알림 이력, 자산 목록 | 단일 프로세스·SQLite 기반 |
| 사전 점검·반복 작업 | 사전 환경 점검 스크립트, 장애 재현 절차 | 실제 고객 장비·고객망 미검증 |

참고: [와치텍 네트워크 모니터링 제품 소개](https://watchtek.co.kr/product/infra/network)는 자동 구성 맵, 트래픽 조회·분석, 물리·가상 네트워크 통합, 장비 점검·운영 자동화를 소개합니다. mini-watchall은 그중 일부와 유사한 기본 모니터링 흐름을 연습하는 학습용 구현입니다.

### 저장소에서 확인할 수 있는 기술 영역

| 분야 | 구현 증거 | 검증 범위 |
|---|---|---|
| 서버 | CPU·메모리·디스크 지표, 임계치, 보관기간 | 로컬 수집 및 테스트 |
| 네트워크 | TCP 연결·지연, HTTP 상태, DNS 조회 | 로컬 서비스 중심 |
| 보안 | 기본 로컬 바인딩, 입력 검증, SQL 바인딩, XSS·경로 조작 방어, 비밀값 분리 | 기본 보호 수준; TLS·권한 계정 미구현 |
| 컨테이너·Kubernetes | Dockerfile, Deployment·Service·ConfigMap·NetworkPolicy | CI kind 환경에서 확인; 운영 클러스터 미검증 |

### 면접 준비 메모

- 알림에 `for_count`를 두는 이유, TCP connect와 HTTP 점검의 차이, 지표가 사라질 때 복구 처리, SQLite의 규모 한계를 코드와 테스트를 근거로 설명하세요.
- 협업 경험, 현장 경험, 학력·자격증, 본인 기여 기간, AI 도구 활용 내역은 개인 자료와 실제 경험을 확인한 뒤 별도 이력서·자기소개서에 기재해야 합니다.

### 면접 예상 질문 한 줄 답변
- *왜 for_count 가 필요한가요?* → 일시 스파이크로 인한 알림 피로를 줄이기 위해서입니다.
- *에이전트 방식 vs 에이전트리스(SNMP/원격 수집)?* → 이 프로젝트는 에이전트형(로컬 psutil)+원격 점검(TCP/HTTP) 혼합입니다. 다수 서버로 확장하려면 각 서버 에이전트가 중앙으로 push 하거나 SNMP 로 pull 하는 구조가 필요합니다.
- *확장한다면?* → SNMP 수집, Docker 컨테이너 점검, 인증 + HTTPS, 다중 서버 에이전트.

## 원격 검증 (CI)

개발 PC(Windows)에 없는 환경을 보완하려고 [`.github/workflows/ci.yml`](.github/workflows/ci.yml) 이 push 때마다 GitHub 의 리눅스 서버에서 아래를 실행합니다. 결과는 저장소의 **Actions** 탭에서 볼 수 있습니다.

기준 커밋 [`731e2de`](https://github.com/mycom0216/mini-watchall/commit/731e2de8df95b269bc4a520c6e5b16870f3efbe9)의 [CI 실행](https://github.com/mycom0216/mini-watchall/actions/runs/49664436874)은 `completed/success`로 확인했습니다. 테스트·컨테이너·kind 환경에서 통과한 작업만 증거로 보고, CI는 실제 고객 운영 검증과 구분합니다. 이 기준 커밋 시점의 로컬 테스트는 23개였고, 이후 기능 추가·감사 반영으로 현재는 55개입니다(위 4장 참고).

| 작업 | 실제로 하는 일 |
|---|---|
| tests (3.10~3.14) | unittest 전체를 Python 5개 버전에서 실행 |
| bash | `shellcheck` 정적 분석 + `server_check.sh` 를 리눅스에서 실행(메모리·부하·DNS·열린/닫힌 포트) |
| docker | 이미지 빌드 → 실행 → `/healthz` → UID 1000 확인 → `MINIWATCH_AUTH` 로 401/200 확인 |
| kubernetes | kind 클러스터 생성 → `kubectl apply -k k8s` → Ready·헬스체크·자체 점검 up=1·보안 설정·재시작 0회 → NetworkPolicy 허용/차단(정책 삭제 대조) → `k8s_diag.sh` 실행 |

> CI 가 "통과"여도 **일회용 테스트 서버에서 확인된 것**일 뿐, 실제 고객 환경의 보장은 아닙니다.

## 8. 한계
- 가용률은 수집 표본(`up`)에서 추정한 값이고 SLA 계약 산정용이 아닙니다. 로그 감시는 한 주기에 최대 1 MiB 만 읽고, 정규식은 신뢰할 수 있는 설정 파일에서만 받습니다. 프로세스는 이름만 비교합니다(명령줄 불일치 구분 못 함). Docker 컨테이너 상태 점검(이 PC 의 Docker 엔진이 꺼져 있어 검증할 수 없어 만들지 않음), SNMP, 통합 로그 수집(SIEM)은 구현하지 않았습니다. 점검 시간대 억제 중에는 이미 FIRING 인 알림이 조용히 유지되다 점검이 끝난 뒤 정상이면 그때 RESOLVED 가 납니다.
- 단일 호스트·단일 프로세스 구조(고가용성/다중 서버 수집 없음). 대시보드 인증은 **선택 기능**(환경변수 `MINIWATCH_AUTH=아이디:비밀번호` 로 Basic 인증)이며 기본은 로컬 전용(127.0.0.1)입니다. Basic 인증은 HTTPS 가 아니면 평문과 같아 **HTTPS(리버스 프록시·Ingress TLS)는 직접 구현하지 않았습니다**. 사용자 계정·권한 구분도 없습니다.
- 이상 탐지는 이동 윈도우 z-score 뿐이며 재시작하면 기준이 초기화됩니다. 이상값은 기준에 학습하지 않아 영구적인 수준 변화는 계속 알림이 납니다. 예측·자동 대응(AIOps)은 없습니다.
- 시계열 저장은 SQLite 라 대규모에는 부적합.
- Docker·쿠버네티스·리눅스 Bash 는 개발 PC 가 아니라 **GitHub Actions 의 Ubuntu 러너(일회용 가상 서버)에서 검증**했습니다. 실제 현장 서버·운영 클러스터에서 돌려 본 것은 아닙니다.
- 장애 재현은 localhost 환경 기준이며, 실제 고객망(방화벽·프록시·다중 서버)에서의 검증은 하지 못했습니다.

## 9. 제출용 문서(PDF·PPTX) 다시 만들기

`docs/deliverables/` 의 7종 문서(PDF·PPTX)는 `tools/` 의 스크립트로 생성합니다(내용: `tools/content.py`, 그림: `tools/diagrams.py`).

```powershell
pip install -r tools/requirements-docs.txt
python tools/build_docs.py
```

생성 후 PDF 페이지와 PPTX 텍스트·도형 경계를 검토합니다. 제출용 이력서·자기소개서는 지원자 사실자료를 확인한 다음 별도로 작성해야 합니다.
