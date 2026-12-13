# mini-watchall — 서버·네트워크 통합 모니터링 미니 프로젝트

> 주식회사 와치텍(WatchAll: 서버·네트워크·클라우드 통합 운영관리 솔루션)의 **IT엔지니어(신입)** 지원을 위해 만든 포트폴리오입니다.
> "서버와 네트워크 상태를 수집하고, 임계치를 넘으면 알리고, 웹 화면으로 보여준다"는 통합 모니터링의 핵심 흐름을 작게 직접 구현했습니다.
> 공고(교육기관 연계 채용)의 핵심은 **설치·초기 설정 → 환경 점검 → 정기점검·장애 원인 분석 → 고객 문의·교육**으로 이어지는 현장 기술지원입니다.
> 그래서 모니터링 도구 자체뿐 아니라 설치 전 점검 스크립트, 장애 분석 절차서, 고객용 매뉴얼까지 함께 만들었습니다.

| 문서 | 내용 |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | 요구사항 질문지, 환경 점검 체크리스트, 설치·초기 설정, 인수 점검 |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | 장애 3종 재현·원인 분석·대응 절차서 |
| [docs/CUSTOMER_GUIDE.md](docs/CUSTOMER_GUIDE.md) | 비전문가용 대시보드 사용 안내 |
| [docs/RESUME_SUMMARY.md](docs/RESUME_SUMMARY.md) | 이력서·면접용 요약 |
| [docs/deliverables/](docs/deliverables/) | 제출용 문서 5종 × (PDF, PPTX): 요구사항분석서(목차·개요), 요구사항명세서, 순서도, 포트폴리오, 데이터정의서(ERD) |

## 1. 무엇을 하는가

| 기능 | 설명 |
|---|---|
| 서버 자원 수집 | CPU / 메모리 / 디스크 사용률 (psutil) |
| 네트워크 점검 | TCP 포트 연결 + 지연(ms), HTTP 상태코드 + 응답시간, DNS 조회 시간 |
| 임계치 알림 | "연속 N회 위반 시 FIRING → 정상 복귀 시 RESOLVED" 상태 기계, 중복 알림 억제 |
| 웹 대시보드 | 대상별 UP/DOWN 카드, 추이 그래프, 최근 알림 목록 (외부 CDN 없이 오프라인 동작) |
| 알림 통지(선택) | 웹훅(Slack/Teams 호환 JSON). URL 은 환경변수로만 주입 |
| 이력 저장 | SQLite, 보관기간(retention) 지난 데이터 자동 삭제 |
| IT 자산·예방점검 | 감시 대상을 assets 테이블에 등록, `precheck.py --save-db` 로 점검 이력 저장 후 대시보드에 표시 (WatchAll 의 IT 자산 관리·예방점검체계 개념) |

## 2. 구조도

```
 ┌────────────── python -m miniwatch ──────────────┐
 │                                                 │
 │  [수집 스레드]  매 N초                           │      [웹 서버 스레드]
 │   collectors.py ─ 서버 자원(psutil)              │       webapp.py
 │                 ─ TCP / HTTP / DNS 점검          │       GET /api/latest
 │        │ Sample(target, name, value)            │       GET /api/series
 │        ▼                                        │       GET /api/alerts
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
| `tests/test_all.py`, `tests/test_k8s.py` | 자동 테스트 20개 (K8s·셸은 구조/문법 검사. 실제 배포·실행은 아래 "원격 검증(CI)") |

## 3. 실행 방법 (Windows, Docker 불필요)

필요: Python 3.10+ (Windows 11 + 3.14 에서 개발, **GitHub Actions 의 Ubuntu 에서 3.10·3.11·3.12·3.13·3.14 모두 테스트 통과**. Windows 에서의 다른 버전, macOS 는 미검증)

> **사용 언어와 이유** (와치텍 채용 안내문에는 프로그래밍 언어 요구가 없고, 요구 분야는 네트워크·서버·쿠버네티스·보안입니다. 회사의 내부 기술 스택은 확인하지 못했습니다.)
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

**Docker(선택)**: `docker compose up --build`. 이 PC 에는 Docker 가 없어 로컬에서는 못 돌렸지만, **GitHub Actions 에서 `Dockerfile` 빌드 → 컨테이너 실행 → `/healthz` 응답 → 사용자 UID 1000(비 root) 확인까지 통과했습니다.** `docker-compose.yml` 자체는 CI 에서 실행하지 않았습니다(미검증). 컨테이너 안에서는 호스트가 아닌 컨테이너 자원이 측정됩니다.


### 쿠버네티스 배포 (kind 클러스터 배포 확인 · 운영 클러스터는 미검증)

> 이 PC 에는 `kubectl`·`kind`·Docker 가 없어 로컬에서는 못 돌렸습니다. 대신 **GitHub Actions 가 임시 kind 클러스터를 만들어 `kubectl apply -k k8s` 로 배포하고**, Pod 가 Ready(재시작 0회)가 되는지, `/healthz` 와 앱의 TCP·HTTP·DNS 자체 점검이 모두 up=1 인지, `k8s_diag.sh` 가 실행되는지 확인했습니다. 이 과정에서 `command` 누락으로 Pod 가 기동하지 못하는 **실제 오류를 찾아 고쳤습니다**(YAML 구조 테스트로는 잡히지 않던 오류).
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
- 웹 API: 응답 JSON, 필수 파라미터 누락 400, 경로 조작 404

결과: 20개 테스트 모두 통과(쿠버네티스 테스트는 YAML 구조 검사이며 PyYAML 이 없으면 건너뜁니다: `pip install pyyaml`). 설치 전 점검은 `python scripts/precheck.py` 로 실행해 PASS/WARN 이 의도대로 나오는 것을 확인했습니다. 장애 3종(서비스 중단·응답 지연·CPU 과부하)도 `fault_inject.py` 로 실제 재현해 FIRING/RESOLVED 를 확인했습니다 → [RUNBOOK](docs/RUNBOOK.md). 또한 2초 주기 설정으로 앱+가짜 서비스를 실제 실행해, 중단 시 FIRING 2건·복구 시 RESOLVED 가 API/대시보드에 나타나는 것을 직접 확인했습니다.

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

## 7. 이 프로젝트로 보여주는 역량 ↔ 공고 요건

### 7-1. 담당 업무 5가지 기준

| 공고 담당 업무 | 이 프로젝트에서 보여주는 것 | 증거 |
|---|---|---|
| ① 고객 요구사항 분석·구축 방향 협의 | 감시 대상·임계치·알림 채널·접속 범위를 묻는 요구사항 질문지, 설정 파일로 고객별 맞춤 | [INSTALL 0장](docs/INSTALL.md), `config.example.json` |
| ② 솔루션 납품·설치·초기 설정 | 설치·초기 설정 절차, 서비스 상시 구동 방법, 인수 점검 체크리스트 | [INSTALL 2~3장](docs/INSTALL.md) |
| ③ 구축 과정의 환경 점검·기술 검토 | 사전 점검 스크립트(Python·OS·메모리·디스크·포트·대상 도달/방화벽 추정), 종료코드로 판정 | `scripts/precheck.py` |
| ④ 유지보수(정기점검, 장애 원인 분석·대응) | 임계치 알림, 이력 저장, 장애 3종 재현과 원인 좁히기 절차, 발견한 결함 수정 기록 | [RUNBOOK](docs/RUNBOOK.md), `alerts.py`, `scripts/fault_inject.py` |
| ⑤ 고객 기술 문의 대응·고객 교육 | 비전문가용 사용 매뉴얼, 문의 시 필요한 정보 안내 | [CUSTOMER_GUIDE](docs/CUSTOMER_GUIDE.md) |

### 7-2. 자격요건(네트워크·서버·쿠버네티스·보안 중 1개 이상) 기준

| 분야 | 보여주는 것 | 증거 |
|---|---|---|
| **서버** | CPU·메모리·디스크 지표 이해, 임계치 설계, 보관기간 정리 | `collectors.collect_server`, `storage.purge_older_than` |
| **네트워크** | TCP 연결 성공/지연, HTTP 상태코드, DNS 시간, ping 대신 TCP 를 쓰는 이유, 방화벽 확인 절차 | `collectors.check_*`, INSTALL 방화벽 요령 |
| **보안** | 최소 노출(로컬 바인딩), 입력 검증·인젝션·XSS·경로 조작 방어, 비밀값 분리 | `webapp.py`, `alerts.py`, `index.html` |
| 쿠버네티스 | 배포 매니페스트(Deployment·Service·ConfigMap·NetworkPolicy)와 보안 설정, 장애 진단 스크립트를 작성하고 **CI 의 kind 클러스터에 실제 배포해 기동·헬스체크 확인**(NetworkPolicy 허용·차단 효과도 정책 제거 대조까지 확인, 운영 클러스터·다른 CNI 는 미검증) | `k8s/`, `scripts/linux/k8s_diag.sh`, `tests/test_k8s.py` |

### 7-3. 기타 요건
- **고객·동료와 소통·협업**: 고객용 매뉴얼, 장애 보고 형식(RUNBOOK 공통 흐름). 단, 실제 협업 프로젝트 경험은 아님(개인 프로젝트).
- **현장 방문 근무**: 이 프로젝트로 증명되는 영역은 아닙니다. 폐쇄망·방화벽 등 고객 환경 제약을 가정한 점검 문서로 현장 대응 관점을 연습했습니다.
- **우대(자격증·전공)**: 별도 사항이므로 이력서에 따로 기재하세요.

## 7-4. AI 활용 내역 (정직하게)
공고의 "AI를 활용한 기술 이슈 해결"에 맞춰, 이 프로젝트에서 AI(Claude Code)를 어떻게 썼는지 밝힙니다.

- **사용한 부분**: 회사·공고 조사, 구조 설계 초안, 코드·테스트·문서의 초안 작성, 테스트 실패/경고 원인 분석(unittest 탐색 오류, `HTTPError` ResourceWarning 등), 장애 재현 후 로그 해석 보조.
- **직접 확인한 부분**: AI가 만든 코드를 실제로 실행해 테스트 20개와 장애 3종 재현 결과를 확인했고, 알림 해제 누락 결함도 재현 로그로 확인한 뒤 수정했습니다.
- **원칙**: AI 출력은 그대로 믿지 않고 실행 결과로 검증, 비밀값·개인정보는 AI 입력과 코드에 넣지 않음, 설명할 수 없는 코드는 쓰지 않음.
- **면접 대비**: 위 코드의 동작 원리(상태 기계, TCP connect, no-data 처리 등)는 본인이 직접 설명할 수 있어야 합니다. 코드를 읽으며 `for_count` 를 바꿔 실험해 보세요.

### 면접 예상 질문 한 줄 답변
- *왜 for_count 가 필요한가요?* → 일시 스파이크로 인한 알림 피로를 줄이기 위해서입니다.
- *에이전트 방식 vs 에이전트리스(SNMP/원격 수집)?* → 이 프로젝트는 에이전트형(로컬 psutil)+원격 점검(TCP/HTTP) 혼합입니다. 다수 서버로 확장하려면 각 서버 에이전트가 중앙으로 push 하거나 SNMP 로 pull 하는 구조가 필요합니다.
- *확장한다면?* → SNMP 수집, 프로세스/로그 감시, 알림 억제(점검 시간), 인증 + HTTPS, Prometheus exporter 형식 제공, 쿠버네티스 배포.

## 원격 검증 (CI)

개발 PC(Windows)에 없는 환경을 보완하려고 [`.github/workflows/ci.yml`](.github/workflows/ci.yml) 이 push 때마다 GitHub 의 리눅스 서버에서 아래를 실행합니다. 결과는 저장소의 **Actions** 탭에서 볼 수 있습니다.

| 작업 | 실제로 하는 일 |
|---|---|
| tests (3.10~3.14) | 단위 테스트 20개를 Python 5개 버전에서 실행 |
| bash | `shellcheck` 정적 분석 + `server_check.sh` 를 리눅스에서 실행(메모리·부하·DNS·열린/닫힌 포트) |
| docker | 이미지 빌드 → 실행 → `/healthz` → UID 1000 확인 → `MINIWATCH_AUTH` 로 401/200 확인 |
| kubernetes | kind 클러스터 생성 → `kubectl apply -k k8s` → Ready·헬스체크·자체 점검 up=1·보안 설정·재시작 0회 → NetworkPolicy 허용/차단(정책 삭제 대조) → `k8s_diag.sh` 실행 |

> CI 가 "통과"여도 **일회용 테스트 서버에서 확인된 것**일 뿐, 실제 고객 환경의 보장은 아닙니다.

## 8. 한계
- 단일 호스트·단일 프로세스 구조(고가용성/다중 서버 수집 없음). 대시보드 인증은 **선택 기능**(환경변수 `MINIWATCH_AUTH=아이디:비밀번호` 로 Basic 인증)이며 기본은 로컬 전용(127.0.0.1)입니다. Basic 인증은 HTTPS 가 아니면 평문과 같아 **HTTPS(리버스 프록시·Ingress TLS)는 직접 구현하지 않았습니다**. 사용자 계정·권한 구분도 없습니다.
- 시계열 저장은 SQLite 라 대규모에는 부적합.
- Docker·쿠버네티스·리눅스 Bash 는 개발 PC 가 아니라 **GitHub Actions 의 Ubuntu 러너(일회용 가상 서버)에서 검증**했습니다. 실제 현장 서버·운영 클러스터에서 돌려 본 것은 아닙니다.
- 장애 재현은 localhost 환경 기준이며, 실제 고객망(방화벽·프록시·다중 서버)에서의 검증은 하지 못했습니다.

## 9. 제출용 문서(PDF·PPTX) 다시 만들기

`docs/deliverables/` 의 문서는 `tools/` 의 스크립트로 생성합니다(내용: `tools/content.py`, 그림: `tools/diagrams.py`).

```powershell
pip install -r tools/requirements-docs.txt
python tools/build_docs.py
```

⚠ PDF 는 쪽 구성을 직접 확인했지만, PPTX 는 이 PC 에 PowerPoint/LibreOffice 가 없어 **슬라이드 배치를 화면으로 확인하지 못했습니다.** 제출 전 PowerPoint 에서 한 번 열어 글자 넘침을 확인하세요.
