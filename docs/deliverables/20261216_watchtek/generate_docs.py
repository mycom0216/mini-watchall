"""와치텍 IT 엔지니어 지원용 mini-watchall 자료를 세 형식으로 만든다.

이 스크립트는 저장소에서 확인한 기능과 사용자가 제공한 와치텍 자료를
하나의 원본 데이터로 관리한다. 이 원본에서 상세 PDF, 한글에서 편집 가능한
HWPX, 다이어그램, 사람이 다시 읽고 수정할 수 있는 Markdown을 만든다.
발표용 PPTX는 별도 프레젠테이션 세션에서 같은 프로젝트 근거를 요약해 만든다.

주의: 기존 mini-watchall 제품 코드를 수정하거나 테스트를 실행하지 않는다.
이 파일은 제출 자료 제작용이며, 문서 내용의 근거는 README와 실제 소스 파일,
GitHub Actions 결과, 제공된 회사 소개서와 채용 안내서에 제한한다.
"""

from __future__ import annotations

import html
import json
import math
import shutil
import zipfile
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image as PdfImage,
    KeepTogether,
    LongTable,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from xml.sax.saxutils import escape


# ---------------------------------------------------------------------------
# 1. 작업 경로와 문서 기준일
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
OUT = HERE
ASSETS = HERE / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)
AS_OF = date(2026, 12, 16)
REPO_URL = "https://github.com/mycom0216/mini-watchall"
HEAD_SHA = "731e2de8df95b269bc4a520c6e5b16870f3efbe9"
CI_URL = "https://github.com/mycom0216/mini-watchall/actions/runs/49664436874"

# 맑은 고딕은 이 작업 환경에서 확인한 한글 글꼴이다. 다른 PC에서 재생성할 때
# 글꼴 위치가 다를 수 있으므로 환경변수 대신 명확한 Windows 기본 경로를 쓴다.
FONT_REGULAR = Path("C:/Windows/Fonts/malgun.ttf")
FONT_BOLD = Path("C:/Windows/Fonts/malgunbd.ttf")

NAVY = "#15324B"
BLUE = "#2477A8"
TEAL = "#199A8A"
PALE = "#EAF2F6"
INK = "#263746"
MUTED = "#5C6B78"
LINE = "#CBD7DF"
WHITE = "#FFFFFF"
AMBER = "#D18A2D"
RED = "#B54747"


# ---------------------------------------------------------------------------
# 2. 원본 사실 데이터
#    글과 표를 이곳에서만 관리하여 PDF와 HWPX 사이의 내용 불일치를 줄인다.
# ---------------------------------------------------------------------------

SECTIONS: list[dict[str, Any]] = [
    {
        "title": "1. 문서 개요와 목차",
        "paragraphs": [
            "이 통합 자료는 mini-watchall 저장소의 현재 구현을 설명하고, 사용자가 제공한 와치텍 2026 회사 소개서와 2026년 12월 IT 엔지니어 채용 안내서에 나온 직무 내용을 프로젝트 근거와 연결한다.",
            "문서의 기준일은 2026년 12월 16일이다. 저장소의 main 브랜치와 그 시점의 최신 커밋을 확인했다. 회사 소개와 채용 정보는 첨부 PDF를 우선 근거로 삼았다.",
            "지원자의 이름, 학력, 학점, 경력, 자격증, 연락처, 개인별 코드 기여 기간은 제공되지 않았다. 이 항목은 사실 확인 전까지 작성하지 않는다.",
        ],
        "table": {
            "headers": ["순서", "문서", "포함 내용"],
            "rows": [
                ["1", "프로젝트 기획서", "목표, 범위, 산출물, 단계, 위험과 후속 계획"],
                ["2", "요구사항 분석서", "개요, 목차, 이해관계자, 현황, 범위와 제약"],
                ["3", "요구사항 명세서", "기능·비기능 요구사항, 우선순위, 상태와 수용 기준"],
                ["4", "데이터 정의서와 ERD", "실제 SQLite 테이블, 열, 키와 논리 관계"],
                ["5", "순서도", "수집 주기, 알림 상태 전이, 장애 대응 절차"],
                ["6", "포트폴리오와 발표자료", "구조, 설계 이유, 검증 증거, 채용 직무 연결, 한계"],
            ],
        },
        "note": "PPTX는 위 항목을 18장 발표 자료로 요약한다. PDF와 HWPX는 각 항목의 상세 설명과 표를 담는다.",
    },
    {
        "title": "2. 와치텍 회사와 채용 안내에서 확인한 사실",
        "paragraphs": [
            "제공된 2026 회사 소개서는 와치텍을 1999년 설립된 IT 통합 운영 관리 솔루션 기업으로 소개한다. 문서에는 서버, 네트워크, 스토리지, 애플리케이션, 데이터베이스, 로그, 데이터센터 및 클라우드 관리 제품과 서비스가 실려 있다.",
            "제공된 2026년 12월 9일 IT 엔지니어 채용 안내서는 신입 직무를 고객 환경에 맞춘 솔루션 구축, 유지보수, 장애 대응과 기술지원으로 설명한다. 담당 업무에는 요구사항 분석, 설치와 초기 설정, 환경 점검, 원인 분석, 기술 문의 대응, 고객 교육이 명시돼 있다.",
            "채용 안내서의 자격 요건에는 네트워크, 서버, 쿠버네티스, 보안 중 한 분야 이상의 기초 기술, 고객 및 동료와의 소통·협업, 전국 고객사 방문이 포함된다. 관련 전공·교육과 자격증은 우대 사항이다.",
        ],
        "table": {
            "headers": ["항목", "첨부 자료에서 확인한 내용", "프로젝트 자료의 연결 근거"],
            "rows": [
                ["회사 분야", "IT 통합 운영 관리와 인프라 관리 솔루션", "서버 자원과 네트워크 상태를 한 대시보드에서 확인하는 학습용 모니터"],
                ["요구사항 협의", "고객 요구사항 분석 및 구축 방향 협의", "대상·규칙을 config로 정의하고 설치 전 점검 결과를 확인"],
                ["설치와 초기 설정", "환경에 맞춘 납품·설치 및 초기 설정", "설치 안내, Docker 설정, Kubernetes 매니페스트"],
                ["점검과 장애 대응", "정기 점검, 원인 분석, 장애 대응", "precheck, 자원·포트 점검, FIRING·RESOLVED, Runbook"],
                ["고객 문의와 교육", "기술 문의 대응 및 솔루션 고객 교육", "CUSTOMER_GUIDE와 단계별 장애 확인 절차"],
                ["지원 절차", "12월 11일~21일, 교육기관을 통한 이메일 접수", "안내서에는 직접 수신 이메일이 없음. 교육기관의 접수 주소를 확인해야 함"],
            ],
        },
        "note": "채용 안내서가 제출 요청 서류로 명시한 것은 학점을 기재한 이력서다. 포트폴리오 제출 허용 여부와 수신 이메일은 교육기관 안내로 다시 확인한다.",
        "source": "회사 소개서 pp.3, 6-11; IT 엔지니어 채용 안내서 p.1",
    },
    {
        "title": "3. 프로젝트 기획서",
        "paragraphs": [
            "mini-watchall은 단일 호스트의 CPU·메모리·디스크와 TCP·HTTP·DNS 상태를 주기적으로 측정하고, SQLite에 저장한 뒤 대시보드와 알림으로 보여 주는 학습용 모니터링 도구다.",
            "기획 목표는 설치와 재현이 쉬운 작은 환경에서 수집, 저장, 규칙 평가, 알림, 확인 절차를 하나의 흐름으로 설명하는 것이다. 와치텍의 WatchAll 제품을 복제하거나 고객사 상용 기능 전체를 구현하는 프로젝트는 아니다.",
            "현재 저장소에는 기능 코드, 설치 안내, 고객 안내, 장애 대응 절차, Docker·Kubernetes 설정과 GitHub Actions 검증 흐름이 있다. 정확한 개인 기여 범위와 작업 기간은 저장소만으로 확정할 수 없어 지원자가 확인해야 한다.",
        ],
        "table": {
            "headers": ["구분", "계획과 현재 상태"],
            "rows": [
                ["목표", "작은 환경에서 인프라 점검과 알림·복구 흐름을 재현하고 설명"],
                ["대상 사용자", "운영 담당자, 점검 대상 시스템 담당자, 프로젝트 유지관리자"],
                ["핵심 범위", "로컬 서버 자원, TCP·HTTP·DNS 점검, 저장, 알림, 대시보드, 운영 문서"],
                ["구현 범위 밖", "분산 수집, SNMP, 토폴로지 분석, 트래픽 분석, 고가용성, 상용 고객망 검증"],
                ["산출물", "코드, 설정 예시, 자동 검증, 설치·고객 안내, Runbook, 기획·요구사항·ERD·순서도·포트폴리오"],
                ["진행 단계", "요구사항 정리, 구조 설계, 기능 구현, 자동 검증, 문서화 순으로 정리. 실제 단계별 날짜는 확인된 기록이 없어 기재하지 않음"],
            ],
        },
        "subsections": [
            {
                "title": "3.1 성공 기준",
                "bullets": [
                    "정상·장애 대상에서 수집 결과가 숫자 Sample로 저장된다.",
                    "연속 위반 규칙이 한 번만 FIRING되고 정상 복귀 또는 대상 확인 중 지표 소실 시 RESOLVED된다.",
                    "대시보드와 읽기 전용 API가 최신 값, 시계열, 알림, 자산과 예방점검 이력을 제공한다.",
                    "설치·장애 대응 과정을 안내 문서와 재현 스크립트로 설명할 수 있다.",
                    "검증 범위와 미검증 환경을 사실에 맞게 구분한다.",
                ],
            },
            {
                "title": "3.2 단계별 산출물",
                "bullets": [
                    "요구사항·설계: config, Python 모듈, SQLite 스키마, API 계약을 정의한다.",
                    "기능: 수집기, 알림 상태 처리, 저장소, 웹 API와 정적 대시보드를 연결한다.",
                    "운영: 사전 점검, 장애 재현, Bash 진단, Docker·Kubernetes 설정을 제공한다.",
                    "검증: 단위·통합 검증과 CI 결과를 기록하고 실제 검증 조건을 함께 밝힌다.",
                    "제출: 이 통합 자료와 지원자가 확인한 개인 이력 사실을 별도로 준비한다.",
                ],
            },
        ],
        "source": "저장소 README.md, docs/INSTALL.md, docs/RUNBOOK.md, docs/CUSTOMER_GUIDE.md",
    },
    {
        "title": "4. 요구사항 분석서",
        "paragraphs": [
            "이 분석서는 소규모 IT 운영자가 반복 측정값을 확인하고, 장애 발생과 복구를 구분해 기술 대응에 활용하려는 상황을 전제로 한다. 고객 현장 인터뷰나 특정 회사의 내부 요구사항을 수집한 것은 아니며, 저장소 기능과 채용 안내서의 직무 설명을 바탕으로 정리했다.",
            "핵심 문제는 단발성 수동 확인만으로는 지표의 변화 추이와 장애 지속 시간, 복구 여부를 한 화면에서 이어 보기 어렵다는 점이다. 프로젝트는 주기 수집, 이력 저장, 임계치 평가, 대시보드 확인을 연결해 이 흐름을 작게 재현한다.",
        ],
        "table": {
            "headers": ["이해관계자", "필요", "프로젝트에서 제공하는 기능"],
            "rows": [
                ["운영 담당자", "상태 확인, 변화 추이, 장애 이력", "대상별 최신 상태, 시계열, 알림 목록"],
                ["대상 시스템 담당자", "문제 시작 시점과 영향 범위를 좁힐 단서", "TCP·HTTP 상태와 응답시간, CPU·메모리·디스크 지표"],
                ["설치 담당자", "환경 문제를 사전에 발견하고 초기화", "precheck, 설치 문서, 설정 검증"],
                ["유지관리자", "반복 장애의 원인과 조치 기록", "알림 이력, 장애 재현 스크립트, Runbook"],
            ],
        },
        "subsections": [
            {
                "title": "4.1 범위와 가정",
                "bullets": [
                    "기본 실행은 로컬 단일 호스트이며 기본 웹 바인딩은 127.0.0.1이다.",
                    "서버 자원은 psutil, 네트워크는 TCP 연결, HTTP 요청, DNS 조회로 점검한다.",
                    "감시 대상과 규칙은 JSON 설정으로 제공한다.",
                    "SQLite는 단일 로컬 파일에 기록한다. 대규모 수집 부하를 측정하지 않았다.",
                    "실제 고객망, 상용 장비, 운영 클러스터에서 검증하지 않았다.",
                ],
            },
            {
                "title": "4.2 사용자 시나리오",
                "bullets": [
                    "운영자는 설정을 읽고 대상·임계치·주기를 확인한 뒤 서비스를 시작한다.",
                    "수집기는 매 주기 로컬 자원과 대상 연결 상태를 측정하고 데이터베이스에 기록한다.",
                    "알림 엔진은 같은 대상의 규칙 위반 횟수를 누적해 기준 횟수 도달 시 FIRING을 기록한다.",
                    "운영자는 대시보드에서 값과 이력을 비교하고 Runbook에 따라 원인을 좁힌다.",
                    "대상 또는 지표가 정상화되면 RESOLVED 이력을 확인하고 조치 내용을 남긴다.",
                ],
            },
        ],
        "source": "저장소의 실제 구현 범위와 제공된 채용 안내서 p.1",
    },
    {
        "title": "5. 요구사항 명세서",
        "paragraphs": [
            "우선순위는 작은 학습용 모니터에서 장애 감지와 확인에 필요한 기능을 중심으로 정했다. 구현 상태는 저장소 코드와 문서에서 확인한 내용이다. '일부'는 기능의 기본 흐름은 있으나 배포·규모·환경 제약이 남아 있음을 뜻한다.",
        ],
        "table": {
            "headers": ["ID", "요구사항", "우선순위", "상태", "수용 기준"],
            "rows": [
                ["FR-01", "서버 CPU·메모리·디스크 사용률을 수집한다.", "높음", "구현", "Sample에 숫자 지표가 기록되고 범위는 0~100%다."],
                ["FR-02", "TCP 포트 연결 여부와 연결 지연을 수집한다.", "높음", "구현", "열린 포트는 up=1, 닫힌 포트는 up=0으로 남긴다."],
                ["FR-03", "HTTP 응답 상태와 응답시간을 수집한다.", "높음", "구현", "정상·오류 응답코드와 실패 상태를 측정값으로 저장한다."],
                ["FR-04", "DNS 이름 조회시간을 수집한다.", "중간", "구현", "조회 지연을 수치로 기록하고 실패를 예외로 숨기지 않는다."],
                ["FR-05", "측정값과 이벤트를 SQLite에 기록한다.", "높음", "구현", "metrics와 alerts 데이터가 재조회 가능하다."],
                ["FR-06", "규칙별 임계값과 연속 위반 횟수를 평가한다.", "높음", "구현", "기준 미만에는 발생하지 않고 기준 횟수 도달 시 발생한다."],
                ["FR-07", "장애 발생·복구 상태 전이를 기록하고 중복을 억제한다.", "높음", "구현", "FIRING과 RESOLVED는 상태 전환마다 한 번만 남는다."],
                ["FR-08", "브라우저 대시보드와 읽기 전용 JSON API를 제공한다.", "높음", "구현", "최신값, 시계열, 알림, 자산, 점검 내역을 조회한다."],
                ["FR-09", "환경변수 설정 시 웹훅 알림을 보낸다.", "중간", "일부", "비밀 URL은 설정 파일에 두지 않고 환경변수에서 읽는다."],
                ["FR-10", "감시 대상 자산 정보를 등록·조회한다.", "중간", "구현", "대상 식별자, 유형, 설명, 등록시각을 조회한다."],
                ["FR-11", "설치 전 환경 점검과 결과 저장을 지원한다.", "중간", "구현", "precheck 항목이 PASS/WARN/FAIL과 상세정보로 남는다."],
                ["FR-12", "보관기간이 지난 측정값을 정리한다.", "중간", "구현", "retention_days에 따라 metrics만 삭제한다."],
                ["FR-13", "감시 대상 수를 늘려 여러 서버를 중앙에서 관리한다.", "낮음", "미구현", "분산 에이전트, 중앙 수집기, 권한 모델이 필요하다."],
                ["FR-14", "SNMP 장비 수집과 자동 토폴로지·트래픽 분석을 제공한다.", "낮음", "미구현", "현재 저장소에 해당 장비 수집·분석 모듈이 없다."],
            ],
        },
        "subsections": [
            {
                "title": "5.1 비기능 요구사항",
                "table": {
                    "headers": ["ID", "영역", "요구사항과 확인 기준", "상태"],
                    "rows": [
                        ["NFR-01", "설치성", "Python 3.10 이상을 기준으로 안내하고 외부 DB 서버 없이 실행", "구현"],
                        ["NFR-02", "보안", "기본 로컬 바인딩, 읽기 전용 API, SQL 바인딩, 경로·입력 검증", "구현"],
                        ["NFR-03", "인증·전송 보호", "Basic 인증은 선택 기능이며 TLS는 직접 제공하지 않음", "일부"],
                        ["NFR-04", "유지보수성", "수집, 저장, 알림, 웹 제공을 모듈로 나누고 표준 인터페이스 Sample 사용", "구현"],
                        ["NFR-05", "확장성", "단일 프로세스·SQLite 기준이며 분산 수집과 고가용성은 지원하지 않음", "미구현"],
                        ["NFR-06", "검증성", "로컬 테스트와 CI에서 지원 런타임을 검증하고 환경 범위를 기록", "CI 확인"],
                    ],
                },
            },
            {
                "title": "5.2 수용 기준을 확인할 저장소 위치",
                "bullets": [
                    "테스트: tests/test_all.py, tests/test_k8s.py",
                    "수집: miniwatch/collectors.py",
                    "알림 상태: miniwatch/alerts.py",
                    "저장 및 ERD 근거: miniwatch/storage.py",
                    "API와 기본 보안: miniwatch/webapp.py",
                    "실행 주기와 연결: miniwatch/__main__.py",
                    "GitHub Actions 워크플로: .github/workflows/ci.yml",
                ],
            },
        ],
        "source": "저장소의 현재 main 브랜치 소스 및 테스트 파일",
    },
    {
        "title": "6. 시스템 구조와 순서도",
        "paragraphs": [
            "수집기, 알림 엔진, SQLite 저장소, 웹 서버는 Sample 목록과 이벤트를 주고받도록 분리돼 있다. 수집 스레드는 주기 작업을 수행하고, 웹 서버는 별도 스레드로 브라우저 요청을 처리한다.",
            "화살표는 데이터 이동과 실제 호출 순서를 설명한다. 구성도는 저장소 코드를 바탕으로 다시 그린 개념도이며, 운영 환경의 고가용성 구조나 고객사 시스템 구성을 의미하지 않는다.",
        ],
        "diagram": "architecture",
        "subsections": [
            {
                "title": "6.1 수집 주기 순서",
                "diagram": "main_flow",
                "steps": [
                    "프로세스가 설정 JSON을 읽고 런타임 값과 대상 규칙을 확인한다.",
                    "SQLite 테이블을 확인하고 감시 대상 자산을 동기화한다.",
                    "수집 스레드와 HTTP 웹 서버를 시작한다.",
                    "CPU·메모리·디스크와 TCP·HTTP·DNS를 점검한다.",
                    "Sample을 저장한 뒤 알림 규칙을 평가한다.",
                    "전환 이벤트를 기록하고 설정된 경우 웹훅을 시도한다.",
                    "주기적으로 오래된 metrics를 삭제하고 다음 실행까지 대기한다.",
                ],
            },
            {
                "title": "6.2 알림 상태 전이",
                "diagram": "alert_flow",
                "steps": [
                    "대상과 지표가 규칙 조건에 맞는지 확인한다.",
                    "위반이면 연속 횟수를 증가시키고 기준 도달 전에는 알리지 않는다.",
                    "기준 횟수 도달 후 아직 활성 상태가 아니면 FIRING 이벤트를 만든다.",
                    "문제가 정상화되면 연속 횟수를 초기화하고 활성 알림을 RESOLVED로 바꾼다.",
                    "대상은 확인됐지만 특정 지표가 사라진 경우에도 관련 유령 알림을 해제한다.",
                ],
            },
            {
                "title": "6.3 장애 대응 흐름",
                "bullets": [
                    "대시보드에서 DOWN 대상과 최근 알림을 찾는다.",
                    "알림 시각과 그래프의 변화를 비교한다.",
                    "같은 대상의 CPU·메모리·응답시간과 다른 대상 상태를 대조한다.",
                    "Runbook 순서로 서비스, 포트, 로그를 확인하고 조치한다.",
                    "RESOLVED와 그래프 정상화를 확인한 뒤 원인·조치·재발 방지를 기록한다.",
                ],
            },
        ],
        "source": "miniwatch/__main__.py, miniwatch/alerts.py, miniwatch/collectors.py",
    },
    {
        "title": "7. 데이터 정의서와 ERD",
        "paragraphs": [
            "아래 정의는 miniwatch/storage.py의 실제 CREATE TABLE 문을 기준으로 한다. REAL은 시간·실수값, TEXT는 문자열, INTEGER는 정수다. PK는 기본키이고 FK* 표시는 값 기준의 논리 관계를 나타낸다.",
            "assets 한 건에 metrics 여러 건과 alerts 여러 건이 연결되는 논리적 1:N 관계다. metrics.target과 alerts.target은 assets.target을 가리키는 업무상 식별자지만 SQLite FOREIGN KEY 제약은 설정하지 않았다. 감시 대상 설명이 바뀌거나 대상이 설정에서 빠져도 과거 측정값과 알림을 보존하려는 구조다. inspections는 다른 테이블과 연결되지 않는다.",
        ],
        "diagram": "erd",
        "table": {
            "headers": ["테이블", "열", "형식과 제약", "의미"],
            "rows": [
                ["metrics", "ts", "REAL NOT NULL", "측정 시각, epoch 초"],
                ["metrics", "target", "TEXT NOT NULL", "측정 대상 식별자"],
                ["metrics", "name", "TEXT NOT NULL", "지표 이름"],
                ["metrics", "value", "REAL NOT NULL", "지표 수치"],
                ["metrics", "idx_metrics", "INDEX(target, name, ts)", "대상·지표별 시계열 조회를 위한 인덱스"],
                ["alerts", "id", "INTEGER PRIMARY KEY AUTOINCREMENT", "알림 행 고유 번호"],
                ["alerts", "ts, rule, target", "REAL/TEXT NOT NULL", "발생 시각, 규칙명, 대상"],
                ["alerts", "state", "TEXT NOT NULL", "FIRING 또는 RESOLVED"],
                ["alerts", "severity, message", "TEXT NOT NULL", "심각도와 설명"],
                ["assets", "target", "TEXT PRIMARY KEY", "대상 고유 식별자"],
                ["assets", "kind, description", "TEXT NOT NULL", "대상 유형과 설명"],
                ["assets", "registered_ts", "REAL NOT NULL", "최초 등록 시각"],
                ["inspections", "id", "INTEGER PRIMARY KEY AUTOINCREMENT", "점검 행 고유 번호"],
                ["inspections", "ts, run_id", "REAL/TEXT NOT NULL", "점검 시각과 한 회차 식별자"],
                ["inspections", "item, level, detail", "TEXT NOT NULL", "점검 항목, PASS/WARN/FAIL, 상세"],
            ],
        },
        "note": "보관 기간 정리는 metrics에 적용한다. 현재 스키마에는 UNIQUE, CHECK 제약과 명시적 외래키가 없다.",
        "source": "miniwatch/storage.py의 _SCHEMA와 조회·삭제 메서드",
    },
    {
        "title": "8. 보안과 운영 제약",
        "paragraphs": [
            "프로젝트는 로컬 실습에서 위험을 줄이는 기본 장치를 포함하지만, 상용 운영에 필요한 전체 인증·암호화·권한 체계를 구현한 것은 아니다. 외부에 공개하기 전에 네트워크 접근, TLS, 사용자 계정, 비밀 관리와 백업을 별도로 설계해야 한다.",
        ],
        "table": {
            "headers": ["구분", "코드에서 확인되는 처리", "실무상 남은 제약"],
            "rows": [
                ["접속 범위", "기본 host=127.0.0.1, 읽기 전용 GET API", "외부 공개·다중 사용자 운영은 별도 접근제어 필요"],
                ["인증", "MINIWATCH_AUTH 환경변수로 Basic 인증을 선택적으로 사용", "TLS가 없으면 자격정보가 안전하지 않으므로 TLS 프록시 뒤에서만 사용"],
                ["SQL", "? 바인딩으로 값을 전달", "권한 분리, 감사 로그 등은 구현하지 않음"],
                ["웹 입력", "입력 검증, 정적 파일 허용목록, 프런트 textContent 사용", "인라인 스크립트를 허용하므로 CSP가 완전한 주입 방어는 아님"],
                ["웹훅 비밀", "환경변수에서 URL을 읽고 위험 스킴을 거부", "외부 알림 대상과 네트워크 허용은 운영자가 점검"],
                ["컨테이너", "Docker 비 root, Kubernetes 보안 설정과 NetworkPolicy", "운영 클러스터·다른 CNI·Ingress는 현장 확인 안 됨"],
                ["저장", "SQLite 로컬 파일과 metrics 보관기간 정리", "DB 암호화·복제·백업 자동화·보존 규칙은 미구현"],
            ],
        },
        "source": "miniwatch/webapp.py, miniwatch/storage.py, Dockerfile, k8s/",
    },
    {
        "title": "9. 검증 결과와 한계",
        "paragraphs": [
            "2026년 12월 16일 확인 시 main 브랜치 최신 커밋은 731e2de8df95b269bc4a520c6e5b16870f3efbe9이다. GitHub Actions 실행 49664436874는 해당 커밋에서 completed, success 상태였다.",
            "저장소의 CI 설명은 Python 버전별 단위·통합 테스트, Linux Bash 점검, Docker 이미지·헬스체크, 일회용 kind 클러스터의 배포·NetworkPolicy 확인을 다룬다. 이 결과는 자동화된 일회성 검증이며 고객 현장이나 상용 운영 환경의 보증은 아니다.",
            "이 문서 작성 과정에서는 저장소 코드와 GitHub 상태를 읽어 대조했다. 이 작업에서 mini-watchall 테스트 명령을 새로 실행하거나 고객 환경 테스트를 수행하지 않았다.",
        ],
        "table": {
            "headers": ["확인 항목", "상태", "해석"],
            "rows": [
                ["최신 GitHub Actions 실행", "성공", "main 최신 커밋에서 CI run 49664436874 확인"],
                ["TCP·HTTP 수집", "테스트 코드 포함", "테스트는 실제 로컬 소켓·HTTP 서버를 사용"],
                ["장애에서 복구까지", "통합 흐름 포함", "서비스 중단 후 FIRING, 복구 후 RESOLVED를 확인하는 테스트 존재"],
                ["Docker", "CI에서 확인", "개발 PC가 아니라 GitHub Actions 환경 기준"],
                ["Kubernetes", "CI kind에서 확인", "운영 클러스터·Ingress·영구 저장소는 미검증"],
                ["고객망 성능·대규모 부하", "미검증", "수집 용량·지연·장애 복구 SLA를 주장할 데이터 없음"],
            ],
        },
        "source": "GitHub Actions run 49664436874, docs/README.md, tests/",
    },
    {
        "title": "10. 포트폴리오와 직무 연결",
        "paragraphs": [
            "이 프로젝트는 신입 IT 엔지니어 직무에서 요구하는 점검·구축·장애 대응의 기초 흐름을 설명하는 학습 사례다. 특정 고객사에 설치·운영했거나 고객 요구사항을 직접 수집했다고 주장하지 않는다.",
        ],
        "table": {
            "headers": ["채용 업무", "저장소 근거", "면접에서 설명할 수 있는 내용", "범위 한계"],
            "rows": [
                ["요구사항 분석", "config, 설치 안내, 기능 명세", "대상·주기·임계치·보존기간을 기능과 데이터로 연결", "실제 고객 인터뷰는 없음"],
                ["납품·설치·초기 설정", "docs/INSTALL.md, Dockerfile, docker-compose.yml, k8s/", "단일 호스트 설치와 컨테이너·매니페스트 구성", "고객사 배포는 안 함"],
                ["환경 점검", "scripts/precheck.py, scripts/linux/server_check.sh", "OS·메모리·디스크·포트와 도달성 점검", "고객 장비에 실행하지 않음"],
                ["정기 점검·장애 분석", "alerts.py, docs/RUNBOOK.md, fault_inject.py", "서비스 DOWN, 지연, CPU 과부하에서 원인을 좁히고 복구 확인", "운영 SLA·사후 고객 보고 경험은 없음"],
                ["기술 문의·고객 교육", "docs/CUSTOMER_GUIDE.md", "비전문가용 화면 안내와 점검 순서를 정리", "실제 고객 교육을 수행하지 않음"],
                ["네트워크·서버·Kubernetes 기초", "collectors.py, Dockerfile, k8s/", "TCP·HTTP·DNS와 자원 지표, Deployment·Service·NetworkPolicy", "대규모 환경·상용 장비 미검증"],
            ],
        },
        "subsections": [
            {
                "title": "10.1 기술 선택 이유",
                "bullets": [
                    "TCP connect는 실제 서비스 포트 연결 여부를 확인한다. HTTP 점검을 함께 두어 포트 연결과 애플리케이션 응답을 구분한다.",
                    "연속 위반 횟수는 일시적인 값 튐마다 알림을 보내는 일을 줄인다.",
                    "상태 기계는 장애가 지속돼도 FIRING 중복을 막고, 복구 때 RESOLVED를 한 번 만든다.",
                    "실패를 예외로만 끝내지 않고 up=0 Sample로 저장해 이후 그래프와 알림에서 다룬다.",
                    "SQLite와 표준 라이브러리 중심 구성은 설치 부담을 낮추지만 대규모 시계열에 적합하다고 검증되지는 않았다.",
                ],
            },
            {
                "title": "10.2 면접에서 설명할 핵심 질문",
                "bullets": [
                    "왜 연속 N회 조건을 두었나요? 단발성 스파이크 알림을 줄이고 지속 장애를 구분하기 위해서입니다.",
                    "TCP와 HTTP 점검은 어떻게 다른가요? TCP는 포트 연결, HTTP는 애플리케이션 응답과 상태코드를 확인합니다.",
                    "지표가 사라지면 어떻게 되나요? 대상은 살아 있는데 해당 지표가 없어지면 연관된 알림을 해제해 유령 알림을 남기지 않도록 합니다.",
                    "다중 서버로 확장하려면 무엇이 필요한가요? 중앙 수집·시계열 저장, 에이전트 또는 SNMP, 인증·TLS, 권한·고가용성을 설계해야 합니다.",
                    "무엇을 직접 구현했나요? 실제 코드 기여와 기간은 Git 기록과 본인 작업 내역을 확인한 뒤 지원자가 구체적으로 답해야 합니다.",
                ],
            },
        ],
        "source": "채용 안내서 p.1, 저장소 코드·운영 문서",
    },
    {
        "title": "11. 개선 로드맵과 제출 확인",
        "paragraphs": [
            "아래 항목은 현재 기능으로 표시하지 않은 후속 개선 후보다. 프로젝트가 이미 구현한 범위와 학습 계획을 분리한다.",
        ],
        "table": {
            "headers": ["우선순위", "개선 후보", "필요 이유", "완료 확인 기준 예"],
            "rows": [
                ["1", "HTTPS, 사용자 인증·역할, 권한 분리", "대시보드를 외부에 공개할 때 접근 통제", "TLS와 계정별 권한을 가진 배포 환경에서 보안 검토"],
                ["2", "SNMP와 중앙 수집기 또는 에이전트 모델", "실제 네트워크 장비와 여러 서버 감시", "테스트 장비의 인터페이스 상태·카운터를 수집하고 장애 복구를 검증"],
                ["3", "Prometheus 계열 시계열 저장소와 보관 정책", "수집량과 장기 보존 확장", "데이터량·조회 지연·보존 비용을 부하 측정"],
                ["4", "토폴로지, 트래픽, 장비 구성 시각화", "와치텍 제품 자료에 설명된 운영 영역과 학습 비교", "실제 장비 데이터 출처와 표시 의미를 검증"],
                ["5", "알림 억제, 점검 창, 이벤트 묶음", "운영자의 알림 피로와 유지보수 중 오탐을 줄임", "중복·억제 규칙 테스트와 운영 절차 추가"],
            ],
        },
        "subsections": [
            {
                "title": "11.1 12월 18일 제출 전 확인",
                "bullets": [
                    "첨부 채용 안내서의 접수 마감은 2026년 12월 21일이다. 12월 18일을 내부 준비 마감으로 잡는다.",
                    "안내서가 요청한 이력서에 학점을 기재하고 본인 증빙 자료와 대조한다.",
                    "교육기관에서 지정한 이메일 수신처와 포트폴리오 첨부 허용 여부를 확인한다. 첨부 안내서에는 직접 수신 주소가 없다.",
                    "이름, 학력, 경력, 자격증, 프로젝트 본인 기여, AI 사용 범위를 실제 경험대로 최종 기입한다.",
                    "제출 파일을 직접 열어 표와 글꼴을 확인하고, 제출 전에 PDF·PPTX·HWPX 형식이 교육기관에서 허용되는지 확인한다.",
                ],
            },
            {
                "title": "11.2 개인 사실 확인란",
                "bullets": [
                    "지원자 이름, 학력과 학점, 교육 수료, 자격증, 연락처: 지원자 자료에서 확인 후 기입",
                    "프로젝트 참여 기간, 직접 작성·수정·검증한 코드, 협업 여부: Git 이력과 본인 작업 내역에서 확인",
                    "AI 보조 사용: 이번 제출 자료의 구조화와 문서 생성 코드 작성에 AI 보조를 사용했다. 실제 프로젝트 코드의 AI 사용 여부와 범위는 별도로 확인 후 설명",
                ],
            },
        ],
        "source": "첨부 채용 안내서 p.1, 작성자 확인 목록",
    },
    {
        "title": "12. 출처와 용어",
        "paragraphs": [
            "회사·직무 사실은 첨부 PDF의 발행 내용과 페이지를 표시했다. 프로젝트 구현 사실은 저장소의 main 브랜치에 있는 실제 코드·문서·CI 실행을 기준으로 했다. 문서 생성 시점 이후 저장소가 바뀌면 최신 GitHub에서 다시 확인해야 한다.",
        ],
        "bullets": [
            "와치텍 회사소개서 2026 v2.02, 발행일 2026년 6월 22일, pp.3, 6-11.",
            "와치텍 IT 엔지니어 신입 채용 안내서, 파일명에 2026-12-09 및 최종 표시, p.1.",
            f"mini-watchall 저장소 README와 miniwatch/collectors.py, alerts.py, storage.py, webapp.py, __main__.py, tests/ 및 docs/ 확인 기준 커밋 {HEAD_SHA}.",
            f"GitHub Actions run 49664436874, 확인 URL: {CI_URL}.",
            f"저장소: {REPO_URL}.",
        ],
        "subsections": [
            {
                "title": "용어 풀이",
                "bullets": [
                    "Sample: 대상, 지표명, 수치를 묶은 측정값 한 건.",
                    "FIRING: 규칙 위반이 연속 기준을 만족해 활성화된 알림 상태.",
                    "RESOLVED: 활성 알림의 조건이 해소됐음을 기록한 상태.",
                    "시계열: 같은 지표를 시간 순서대로 쌓은 값.",
                    "ERD: 데이터베이스 테이블과 관계를 나타내는 개체·관계 다이어그램.",
                    "논리 외래키: 같은 식별자 값으로 연결하지만 DB가 참조 무결성을 강제하지 않는 관계.",
                ],
            },
        ],
    },
]


# 각 표의 내용은 보고서 안에서 일관되게 재사용한다. ASCII 화살표는 순서도 이미지에만
# 나타내고, 문장과 제목은 간결한 한국어로 작성한다.


def safe_font(path: Path, size: int, fallback: ImageFont.ImageFont) -> ImageFont.ImageFont:
    """이미지 생성에 쓸 한글 글꼴을 연다. 글꼴 파일이 없으면 Pillow 기본 글꼴로 대체한다."""
    try:
        return ImageFont.truetype(str(path), size=size)
    except OSError:
        return fallback


def make_diagram(name: str, title: str, rows: list[str], output: Path) -> Path:
    """둥근 사각형과 연결선을 이용해 읽기 쉬운 PNG 흐름 그림을 그린다.

    이 함수는 matplotlib에 의존하지 않는다. 저장소 문서 빌드 런타임에 그림 패키지가
    없더라도 표준 Pillow와 Windows 한글 글꼴만 있으면 같은 크기의 도형 그림을 만든다.
    """
    width, height = 1800, max(600, 180 * len(rows) + 150)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    default_font = ImageFont.load_default()
    title_font = safe_font(FONT_BOLD, 38, default_font)
    body_font = safe_font(FONT_REGULAR, 29, default_font)
    draw.text((70, 40), title, font=title_font, fill=NAVY)

    # 각 단계의 박스 크기를 일정하게 두고 중앙에 배치해 선이 상자 안을 통과하지 않게 한다.
    left, right = 180, width - 180
    top = 125
    box_h = 96
    gap = 74
    for index, label in enumerate(rows):
        y = top + index * (box_h + gap)
        color = PALE if index % 2 == 0 else "#F5F8FA"
        draw.rounded_rectangle((left, y, right, y + box_h), radius=24, fill=color, outline=BLUE, width=4)
        # 긴 한국어 문장이 박스 밖으로 나가지 않게 너비에 맞춰 두 줄로 나눈다.
        words = label.split(" ")
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if draw.textbbox((0, 0), candidate, font=body_font)[2] <= right - left - 100:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        line_h = 40
        y_text = y + max(8, (box_h - line_h * len(lines)) // 2)
        for line in lines[:2]:
            box = draw.textbbox((0, 0), line, font=body_font)
            x = (width - (box[2] - box[0])) // 2
            draw.text((x, y_text), line, font=body_font, fill=INK)
            y_text += line_h
        if index < len(rows) - 1:
            x_mid = width // 2
            y1 = y + box_h + 8
            y2 = y + box_h + gap - 12
            draw.line((x_mid, y1, x_mid, y2 - 14), fill=TEAL, width=5)
            draw.polygon([(x_mid - 13, y2 - 22), (x_mid + 13, y2 - 22), (x_mid, y2)], fill=TEAL)

    image.save(output, format="PNG", optimize=True)
    return output


def make_erd(output: Path) -> Path:
    """실제 저장소의 네 테이블과 논리 관계를 ERD 그림으로 그린다."""
    width, height = 1800, 1050
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font = safe_font(FONT_BOLD, 38, ImageFont.load_default())
    body_font = safe_font(FONT_REGULAR, 25, ImageFont.load_default())
    small_font = safe_font(FONT_REGULAR, 21, ImageFont.load_default())
    draw.text((70, 35), "mini-watchall SQLite ERD", font=title_font, fill=NAVY)

    boxes = {
        "assets": (100, 140, 760, 470, "assets  감시 대상", ["PK target TEXT", "kind TEXT", "description TEXT", "registered_ts REAL"]),
        "metrics": (1000, 140, 1660, 470, "metrics  측정값", ["ts REAL", "FK* target TEXT", "name TEXT", "value REAL", "INDEX target, name, ts"]),
        "alerts": (100, 600, 760, 930, "alerts  알림 이력", ["PK id INTEGER AUTOINCREMENT", "ts REAL", "rule TEXT", "FK* target TEXT", "state, severity, message TEXT"]),
        "inspections": (1000, 600, 1660, 930, "inspections  예방점검", ["PK id INTEGER AUTOINCREMENT", "ts REAL", "run_id TEXT", "item TEXT", "level TEXT", "detail TEXT"]),
    }
    for _, (x1, y1, x2, y2, header, fields) in boxes.items():
        draw.rounded_rectangle((x1, y1, x2, y2), radius=18, fill="#FFFFFF", outline=BLUE, width=4)
        draw.rounded_rectangle((x1, y1, x2, y1 + 72), radius=18, fill=PALE, outline=BLUE, width=4)
        draw.rectangle((x1, y1 + 50, x2, y1 + 74), fill=PALE)
        draw.text((x1 + 24, y1 + 18), header, font=title_font, fill=NAVY)
        y = y1 + 105
        for field in fields:
            draw.text((x1 + 28, y), field, font=body_font, fill=INK)
            y += 50

    # assets 하나에 여러 측정값이 쌓이며, 알림도 같은 target 값으로 논리 연결된다.
    draw.line((760, 280, 1000, 280), fill=TEAL, width=6)
    draw.polygon([(985, 265), (1000, 280), (985, 295)], fill=TEAL)
    draw.text((790, 230), "1  to  N", font=body_font, fill=TEAL)
    draw.line((430, 470, 430, 600), fill=TEAL, width=6)
    draw.polygon([(415, 585), (430, 600), (445, 585)], fill=TEAL)
    draw.text((450, 510), "1  to  N", font=body_font, fill=TEAL)

    draw.text((100, 975), "FK*는 같은 target 값을 쓰는 논리 관계이며, SQLite FOREIGN KEY 제약은 설정하지 않았다.", font=small_font, fill=MUTED)
    draw.text((1000, 975), "inspections는 현재 다른 테이블과 연결하지 않는다.", font=small_font, fill=MUTED)
    image.save(output, format="PNG", optimize=True)
    return output


def build_diagrams() -> dict[str, Path]:
    """PDF 그림을 한 곳에서 만들어 PDF 본문과 로컬 자료에서 다시 쓸 수 있게 한다."""
    paths = {
        "architecture": ASSETS / "architecture.png",
        "main_flow": ASSETS / "main_flow.png",
        "alert_flow": ASSETS / "alert_flow.png",
        "erd": ASSETS / "erd.png",
    }
    make_diagram("architecture", "시스템 구조", [
        "수집기: CPU, 메모리, 디스크, TCP, HTTP, DNS",
        "알림 엔진: 규칙 비교와 연속 위반 횟수",
        "SQLite: 지표, 알림, 자산, 예방점검 이력",
        "웹 API와 브라우저 대시보드, 선택형 웹훅",
    ], paths["architecture"])
    make_diagram("main_flow", "수집 주기 흐름", [
        "설정 검증, 데이터베이스 초기화, 자산 동기화",
        "수집기와 웹 서버를 시작",
        "서버 자원과 TCP, HTTP, DNS를 점검",
        "측정값을 저장하고 알림 규칙을 평가",
        "상태 전환 기록, 선택형 웹훅, 보관기간 정리",
        "남은 주기를 기다린 뒤 다음 측정을 반복",
    ], paths["main_flow"])
    make_diagram("alert_flow", "알림 상태 흐름", [
        "규칙에 맞는 대상과 지표를 찾는다",
        "위반 값이면 연속 횟수를 증가",
        "기준 횟수 도달 시 FIRING을 한 번 기록",
        "정상 복귀 또는 지표 소실을 확인",
        "활성 알림을 RESOLVED로 바꾸고 다음 값을 처리",
    ], paths["alert_flow"])
    make_erd(paths["erd"])
    return paths


def rich_text(text: str) -> str:
    """ReportLab Paragraph에서 XML 특수문자를 안전하게 표시한다."""
    return escape(text).replace("\n", "<br/>")


def make_pdf_styles() -> dict[str, ParagraphStyle]:
    """한국어 TTF 글꼴과 보고서에 필요한 단락 스타일을 등록한다."""
    if not FONT_REGULAR.exists() or not FONT_BOLD.exists():
        raise FileNotFoundError("PDF에 한글을 포함하려면 C:/Windows/Fonts/malgun.ttf와 malgunbd.ttf가 필요합니다.")
    pdfmetrics.registerFont(TTFont("Malgun", str(FONT_REGULAR)))
    pdfmetrics.registerFont(TTFont("Malgun-Bold", str(FONT_BOLD)))
    pdfmetrics.registerFontFamily("Malgun", normal="Malgun", bold="Malgun-Bold", italic="Malgun", boldItalic="Malgun-Bold")
    base = getSampleStyleSheet()
    return {
        "cover": ParagraphStyle("CoverTitle", parent=base["Title"], fontName="Malgun-Bold", fontSize=25, leading=34, textColor=colors.HexColor(NAVY), alignment=TA_LEFT, spaceAfter=12),
        "subcover": ParagraphStyle("CoverSub", parent=base["Normal"], fontName="Malgun", fontSize=12, leading=18, textColor=colors.HexColor(MUTED), spaceAfter=7),
        "h1": ParagraphStyle("SectionH1", parent=base["Heading1"], fontName="Malgun-Bold", fontSize=15, leading=21, textColor=colors.HexColor(NAVY), keepWithNext=True, spaceBefore=5, spaceAfter=7),
        "h2": ParagraphStyle("SectionH2", parent=base["Heading2"], fontName="Malgun-Bold", fontSize=11, leading=16, textColor=colors.HexColor(BLUE), keepWithNext=True, spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("BodyKo", parent=base["BodyText"], fontName="Malgun", fontSize=9.3, leading=14.4, textColor=colors.HexColor(INK), alignment=TA_LEFT, spaceAfter=6, wordWrap="CJK"),
        "bullet": ParagraphStyle("BulletKo", parent=base["BodyText"], fontName="Malgun", fontSize=9.2, leading=14, textColor=colors.HexColor(INK), leftIndent=14, firstLineIndent=-8, spaceAfter=3, wordWrap="CJK"),
        "caption": ParagraphStyle("CaptionKo", parent=base["BodyText"], fontName="Malgun", fontSize=8, leading=11, textColor=colors.HexColor(MUTED), spaceBefore=3, spaceAfter=8, wordWrap="CJK"),
        "table": ParagraphStyle("TableKo", parent=base["BodyText"], fontName="Malgun", fontSize=7.5, leading=10.5, textColor=colors.HexColor(INK), wordWrap="CJK"),
        "table_head": ParagraphStyle("TableHeadKo", parent=base["BodyText"], fontName="Malgun-Bold", fontSize=7.5, leading=10.5, textColor=colors.white, wordWrap="CJK"),
    }


def table_flowable(table_data: dict[str, Any], styles: dict[str, ParagraphStyle]) -> LongTable:
    """가로 폭에 맞는 반복 머리글 표를 만들고 셀의 한국어가 자동 줄바꿈 되게 한다."""
    raw = [table_data["headers"], *table_data["rows"]]
    rows = []
    for row_no, row in enumerate(raw):
        style = styles["table_head"] if row_no == 0 else styles["table"]
        rows.append([Paragraph(rich_text(str(cell)), style) for cell in row])
    col_count = len(table_data["headers"])
    width = A4[0] - 34 * mm
    # 같은 비율의 열을 먼저 주고, 긴 설명은 Paragraph가 여러 줄로 감싸도록 한다.
    weights = [1.0] * col_count
    if col_count == 5:
        weights = [0.55, 1.35, 0.75, 0.7, 2.2]
    elif col_count == 4:
        weights = [0.75, 1.0, 2.5, 0.8]
    elif col_count == 3:
        weights = [0.65, 1.4, 2.4]
    elif col_count == 2:
        weights = [0.9, 3.1]
    total = sum(weights)
    widths = [width * w / total for w in weights]
    table = LongTable(rows, colWidths=widths, repeatRows=1, hAlign="LEFT", splitByRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7F9")]),
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor(LINE)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def pdf_page(canvas: Any, doc: BaseDocTemplate) -> None:
    """표지와 본문 페이지에 일관된 머리글·페이지 번호를 그린다."""
    canvas.saveState()
    w, h = A4
    if doc.page == 1:
        canvas.setFillColor(colors.HexColor("#F0F6F8"))
        canvas.rect(0, 0, w, h, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor(NAVY))
        canvas.rect(0, h - 18 * mm, w, 18 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor(TEAL))
        canvas.circle(w - 32 * mm, h - 45 * mm, 18 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor(BLUE))
        canvas.circle(w - 50 * mm, h - 62 * mm, 7 * mm, fill=1, stroke=0)
        canvas.setStrokeColor(colors.HexColor(TEAL))
        canvas.setLineWidth(1.5)
        canvas.line(w - 50 * mm, h - 62 * mm, w - 34 * mm, h - 47 * mm)
    else:
        canvas.setStrokeColor(colors.HexColor(LINE))
        canvas.setLineWidth(0.4)
        canvas.line(17 * mm, h - 15 * mm, w - 17 * mm, h - 15 * mm)
        canvas.setFont("Malgun", 7.5)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(17 * mm, h - 12 * mm, "mini-watchall 와치텍 IT 엔지니어 지원 프로젝트 자료")
        canvas.drawRightString(w - 17 * mm, 10 * mm, f"{doc.page}")
    canvas.restoreState()


def build_pdf(diagrams: dict[str, Path]) -> Path:
    """상세 문서의 표·설명·그림을 A4 PDF로 출력한다."""
    output = OUT / "mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.pdf"
    styles = make_pdf_styles()
    doc = BaseDocTemplate(str(output), pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=22 * mm, bottomMargin=17 * mm, title="mini-watchall 와치텍 IT 엔지니어 지원 프로젝트 문서", author="mini-watchall project")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="normal", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="all", frames=frame, onPage=pdf_page)])
    story: list[Any] = []

    # 표지의 주제와 문서 목적을 짧게 제시한다. 이름 같은 미확인 개인 정보는 넣지 않는다.
    story.extend([
        Spacer(1, 22 * mm),
        Paragraph("mini-watchall 프로젝트", styles["cover"]),
        Paragraph("와치텍 IT 엔지니어 지원 자료", styles["cover"]),
        Spacer(1, 4 * mm),
        Paragraph("기획서, 요구사항 분석서, 요구사항 명세서, 데이터 정의서와 ERD, 순서도, 포트폴리오", styles["subcover"]),
        Spacer(1, 7 * mm),
        Paragraph("기준일 2026년 12월 16일", styles["subcover"]),
        Paragraph(f"저장소 기준 main 커밋 {HEAD_SHA[:12]}", styles["subcover"]),
        Paragraph("작성자와 개인 기여 사실은 지원자 자료 확인 후 기입", styles["subcover"]),
        Spacer(1, 18 * mm),
        Paragraph("이 문서는 저장소 코드와 첨부된 회사·채용 자료를 대조해 작성했습니다. 구현하지 않은 기능, 현장 미검증 범위, 확인되지 않은 개인 사실을 분리해 표시합니다.", styles["body"]),
        PageBreak(),
        Paragraph("목차", styles["h1"]),
    ])
    for section in SECTIONS:
        story.append(Paragraph(rich_text(section["title"]), styles["body"]))
    story.extend([Spacer(1, 5 * mm), Paragraph("자료 기준", styles["h2"]), Paragraph("와치텍 회사소개서 2026 v2.02, 2026년 6월 22일 발행; IT 엔지니어 채용 안내서 p.1; mini-watchall main 커밋 " + HEAD_SHA, styles["body"]), PageBreak()])

    for section_index, section in enumerate(SECTIONS):
        if section_index:
            story.append(PageBreak())
        story.append(Paragraph(rich_text(section["title"]), styles["h1"]))
        for paragraph in section.get("paragraphs", []):
            story.append(Paragraph(rich_text(paragraph), styles["body"]))
        if section.get("bullets"):
            for item in section["bullets"]:
                story.append(Paragraph("- " + rich_text(item), styles["bullet"]))
        if section.get("table"):
            story.append(Spacer(1, 2 * mm))
            story.append(table_flowable(section["table"], styles))
            story.append(Spacer(1, 3 * mm))
        if section.get("diagram"):
            diagram_path = diagrams[section["diagram"]]
            img = Image.open(diagram_path)
            source_w, source_h = img.size
            target_w = doc.width
            target_h = min(148 * mm, target_w * source_h / source_w)
            story.append(Spacer(1, 2 * mm))
            story.append(PdfImage(str(diagram_path), width=target_w, height=target_h, kind="proportional"))
            story.append(Paragraph("그림. 저장소 코드의 구조와 순서를 문서용으로 다시 표현", styles["caption"]))
        if section.get("steps"):
            for step_no, item in enumerate(section["steps"], start=1):
                story.append(Paragraph(f"{step_no}. " + rich_text(item), styles["bullet"]))
        if section.get("note"):
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph("참고. " + rich_text(section["note"]), styles["caption"]))
        if section.get("source"):
            story.append(Paragraph("근거. " + rich_text(section["source"]), styles["caption"]))
        for subsection in section.get("subsections", []):
            story.append(Paragraph(rich_text(subsection["title"]), styles["h2"]))
            for paragraph in subsection.get("paragraphs", []):
                story.append(Paragraph(rich_text(paragraph), styles["body"]))
            for item in subsection.get("bullets", []):
                story.append(Paragraph("- " + rich_text(item), styles["bullet"]))
            if subsection.get("steps"):
                for step_no, item in enumerate(subsection["steps"], start=1):
                    story.append(Paragraph(f"{step_no}. " + rich_text(item), styles["bullet"]))
            if subsection.get("table"):
                story.append(table_flowable(subsection["table"], styles))
                story.append(Spacer(1, 3 * mm))
            if subsection.get("diagram"):
                diagram_path = diagrams[subsection["diagram"]]
                img = Image.open(diagram_path)
                source_w, source_h = img.size
                target_w = doc.width
                target_h = min(148 * mm, target_w * source_h / source_w)
                story.append(PdfImage(str(diagram_path), width=target_w, height=target_h, kind="proportional"))
                story.append(Paragraph("그림. 코드의 처리 흐름을 요약", styles["caption"]))
    doc.build(story)
    return output


def plain_blocks() -> list[tuple[str, str]]:
    """HWPX와 Markdown에서 공통으로 사용할 순서 있는 제목·본문 문자열을 만든다."""
    blocks: list[tuple[str, str]] = [
        ("title", "mini-watchall 프로젝트"),
        ("subtitle", "와치텍 IT 엔지니어 지원 자료"),
        ("body", "기획서, 요구사항 분석서, 요구사항 명세서, 데이터 정의서와 ERD, 순서도, 포트폴리오"),
        ("body", f"기준일 2026-12-16, main 커밋 {HEAD_SHA}, 작성자·개인 기여 정보는 지원자 확인 후 기입"),
        ("heading", "목차"),
    ]
    for section in SECTIONS:
        blocks.append(("bullet", section["title"]))
    for section in SECTIONS:
        blocks.append(("heading", section["title"]))
        for paragraph in section.get("paragraphs", []):
            blocks.append(("body", paragraph))
        if section.get("table"):
            table = section["table"]
            blocks.append(("subheading", "표: " + " / ".join(table["headers"])))
            for row in table["rows"]:
                # 텍스트 문서에서도 열 간 관계를 알 수 있게 머리글과 셀 값을 차례로 쓴다.
                parts = [f"{header}: {cell}" for header, cell in zip(table["headers"], row)]
                blocks.append(("body", "    ".join(parts)))
        for item in section.get("bullets", []):
            blocks.append(("bullet", item))
        if section.get("steps"):
            for i, item in enumerate(section["steps"], start=1):
                blocks.append(("bullet", f"{i}. {item}"))
        if section.get("diagram") == "erd":
            blocks.extend([
                ("subheading", "ERD 관계 요약"),
                ("body", "[assets] 1 ── N [metrics]  (target 값으로 연결, FOREIGN KEY 제약 없음)"),
                ("body", "[assets] 1 ── N [alerts]   (target 값으로 연결, FOREIGN KEY 제약 없음)"),
                ("body", "[inspections]        (독립 기록 테이블, 다른 테이블과 연결 없음)"),
                ("body", "assets.target 1:N metrics.target. metrics.target은 값으로 논리 연결하고 외래키 제약은 없음."),
                ("body", "assets.target 1:N alerts.target. alerts.target은 값으로 논리 연결하고 외래키 제약은 없음."),
                ("body", "inspections는 다른 테이블과 독립."),
            ])
        # HWPX에서는 도형 그림 대신 편집하기 쉬운 문자 흐름도로도 핵심
        # 연결을 기록한다. 같은 절의 PDF와 PPTX에는 이 흐름을 그림으로 담는다.
        diagram_text = {
            "architecture": (
                "구성도 텍스트 흐름",
                "python -m miniwatch → collectors → SQLite storage → alerts → webapp → 브라우저 대시보드",
                "웹 화면과 읽기 API는 저장된 상태를 조회하고, 웹훅은 설정된 경우에만 알림을 전달한다.",
            ),
            "main_flow": (
                "수집 주기 순서도 텍스트",
                "시작 → 설정·저장소 초기화 → 수집기 시작 → 호스트·TCP·HTTP·DNS 점검 → 메트릭 저장 → 규칙 평가 → 상태 기록 → 다음 주기 반복",
                "대시보드/API는 SQLite에 저장된 최신 상태와 이력을 조회한다.",
            ),
            "alert_flow": (
                "알림 순서도 텍스트",
                "측정값 확인 → 임계값 초과 여부 → 연속 위반 횟수 충족 여부 → FIRING 기록 및 선택 웹훅 → 회복 조건 확인 → RESOLVED 기록",
                "연속 횟수가 충족되기 전에는 발화하지 않고, 정상 회복 기준을 만족하면 해결 상태를 남긴다.",
            ),
        }
        if section.get("diagram") in diagram_text:
            heading, flow, note = diagram_text[section["diagram"]]
            blocks.extend([("subheading", heading), ("body", flow), ("note", note)])
        if section.get("note"):
            blocks.append(("note", "참고: " + section["note"]))
        if section.get("source"):
            blocks.append(("note", "근거: " + section["source"]))
        for subsection in section.get("subsections", []):
            blocks.append(("subheading", subsection["title"]))
            for paragraph in subsection.get("paragraphs", []):
                blocks.append(("body", paragraph))
            for item in subsection.get("bullets", []):
                blocks.append(("bullet", item))
            if subsection.get("table"):
                table = subsection["table"]
                blocks.append(("subheading", "표: " + " / ".join(table["headers"])))
                for row in table["rows"]:
                    parts = [f"{header}: {cell}" for header, cell in zip(table["headers"], row)]
                    blocks.append(("body", "    ".join(parts)))
            if subsection.get("steps"):
                for i, item in enumerate(subsection["steps"], start=1):
                    blocks.append(("bullet", f"{i}. {item}"))
            if subsection.get("diagram") in diagram_text:
                heading, flow, note = diagram_text[subsection["diagram"]]
                blocks.extend([("subheading", heading), ("body", flow), ("note", note)])
    blocks.extend([
        ("heading", "제출 전 개인 정보 확인"),
        ("bullet", "지원자 이름, 학력과 학점, 교육, 자격증, 경력, 연락처는 본인 증빙 자료를 보고 입력."),
        ("bullet", "코드 기여 범위와 기간, 협업 여부, AI 사용 범위는 본인의 실제 경험과 Git 기록을 기준으로 설명."),
        ("bullet", "채용 안내서의 수신 이메일은 교육기관을 통해 확인. 첨부 공고에 직접 이메일은 표시되지 않음."),
    ])
    return blocks


def build_markdown() -> Path:
    """출처·표·요구사항을 사람이 쉽게 수정할 수 있는 Markdown 원본으로 저장한다."""
    output = OUT / "mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.md"
    lines = [
        "# mini-watchall 프로젝트",
        "## 와치텍 IT 엔지니어 지원 자료",
        "",
        f"기준일: 2026-12-16  ",
        f"저장소 기준 main 커밋: `{HEAD_SHA}`  ",
        "작성자와 개인 기여 사실은 지원자 자료 확인 후 기입",
        "",
        "## 목차",
        "",
    ]
    for section in SECTIONS:
        lines.append(f"- {section['title']}")
    for section in SECTIONS:
        lines.extend(["", f"## {section['title']}", ""])
        lines.extend(section.get("paragraphs", []))
        lines.append("")
        if section.get("table"):
            table = section["table"]
            lines.append("| " + " | ".join(table["headers"]) + " |")
            lines.append("| " + " | ".join(["---"] * len(table["headers"])) + " |")
            for row in table["rows"]:
                lines.append("| " + " | ".join(str(x).replace("|", "&#124;") for x in row) + " |")
            lines.append("")
        for item in section.get("bullets", []):
            lines.append(f"- {item}")
        for step_no, item in enumerate(section.get("steps", []), start=1):
            lines.append(f"{step_no}. {item}")
        if section.get("diagram") == "erd":
            lines.extend(["", "```text", "assets (1) to (N) metrics", "assets (1) to (N) alerts", "inspections is independent", "```"])
        if section.get("note"):
            lines.extend(["", f"> 참고: {section['note']}"])
        if section.get("source"):
            lines.extend(["", f"근거: {section['source']}"])
        for subsection in section.get("subsections", []):
            lines.extend(["", f"### {subsection['title']}", ""])
            lines.extend(subsection.get("paragraphs", []))
            for item in subsection.get("bullets", []):
                lines.append(f"- {item}")
            for step_no, item in enumerate(subsection.get("steps", []), start=1):
                lines.append(f"{step_no}. {item}")
            if subsection.get("table"):
                table = subsection["table"]
                lines.append("| " + " | ".join(table["headers"]) + " |")
                lines.append("| " + " | ".join(["---"] * len(table["headers"])) + " |")
                for row in table["rows"]:
                    lines.append("| " + " | ".join(str(x).replace("|", "&#124;") for x in row) + " |")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def make_hwpx_paragraph(parent: ET.Element, kind: str, text: str, index: int) -> None:
    """기본 HWPX 문단 구조를 만들고 글 종류에 맞는 포함된 글자 스타일을 지정한다."""
    hp = "http://www.hancom.co.kr/hwpml/2011/paragraph"
    paragraph = ET.SubElement(parent, f"{{{hp}}}p", {
        "id": str(4000000000 + index),
        "paraPrIDRef": "0",
        "styleIDRef": "0",
        "pageBreak": "0",
        "columnBreak": "0",
        "merged": "0",
    })
    # 빈 HWPX 스켈레톤에 포함된 스타일 ID를 사용한다. 5는 큰 파란 제목, 6은 작은
    # 보조 제목, 0은 본문이다. 스타일을 새로 만들지 않아 참조 ID 불일치를 피한다.
    char_style = "5" if kind in ("title", "heading") else "6" if kind in ("subtitle", "subheading") else "0"
    run = ET.SubElement(paragraph, f"{{{hp}}}run", {"charPrIDRef": char_style})
    text_node = ET.SubElement(run, f"{{{hp}}}t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
    prefix = "- " if kind == "bullet" else ""  # 글머리 기호는 ASCII 문자라 어떤 한글 글꼴에서도 읽힌다.
    text_node.text = prefix + text
    line_array = ET.SubElement(paragraph, f"{{{hp}}}linesegarray")
    # 줄 배치 정보는 한 줄 기본값으로 넣는다. 한글 프로그램은 문서를 열 때 실제 글꼴과
    # 화면 너비에 따라 줄과 페이지를 다시 배치한다.
    ET.SubElement(line_array, f"{{{hp}}}lineseg", {
        "textpos": "0", "vertpos": "0", "vertsize": "1600" if char_style == "5" else "1000",
        "textheight": "1600" if char_style == "5" else "1000", "baseline": "850",
        "spacing": "600", "horzpos": "0", "horzsize": "42520", "flags": "393216",
    })


def build_hwpx() -> Path:
    """HWPX 표준 ZIP/XML 패키지로 본문을 저장한다.

    Windows에 Hancom HWP 자동화 서버가 설치돼 있지 않으므로 구형 바이너리 .hwp를
    생성하지 않는다. 이 출력은 HWP와 별도인 개방형 HWPX이며, 한글에서 열어 편집할 수 있다.
    """
    template = ASSETS / "hwpx_skeleton.hwpx"
    if not template.exists():
        raise FileNotFoundError("assets/hwpx_skeleton.hwpx 템플릿이 없습니다.")
    output = OUT / "mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.hwpx"
    namespaces = {
        "ha": "http://www.hancom.co.kr/hwpml/2011/app",
        "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
        "hp10": "http://www.hancom.co.kr/hwpml/2016/paragraph",
        "hs": "http://www.hancom.co.kr/hwpml/2011/section",
        "hc": "http://www.hancom.co.kr/hwpml/2011/core",
        "hh": "http://www.hancom.co.kr/hwpml/2011/head",
        "hhs": "http://www.hancom.co.kr/hwpml/2011/history",
        "hm": "http://www.hancom.co.kr/hwpml/2011/master-page",
        "hpf": "http://www.hancom.co.kr/schema/2011/hpf",
        "dc": "http://purl.org/dc/elements/1.1/",
        "opf": "http://www.idpf.org/2007/opf/",
        "ocf": "urn:oasis:names:tc:opendocument:xmlns:container",
        "odf": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
    }
    for prefix, uri in namespaces.items():
        ET.register_namespace(prefix, uri)

    with zipfile.ZipFile(template, "r") as source:
        parts = {name: source.read(name) for name in source.namelist()}
    section_name = "Contents/section0.xml"
    section_root = ET.fromstring(parts[section_name])
    # 스켈레톤 첫 문단은 페이지 설정(hp:secPr)을 보유하므로 삭제하지 않고 그 뒤에
    # 실제 본문 문단을 차례대로 붙인다.
    for index, (kind, text) in enumerate(plain_blocks(), start=1):
        make_hwpx_paragraph(section_root, kind, text, index)
    parts[section_name] = ET.tostring(section_root, encoding="utf-8", xml_declaration=True)

    hpf_name = "Contents/content.hpf"
    hpf_root = ET.fromstring(parts[hpf_name])
    opf = "{http://www.idpf.org/2007/opf/}"
    title_node = hpf_root.find(f"{opf}metadata/{opf}title")
    if title_node is not None:
        title_node.text = "mini-watchall 와치텍 IT 엔지니어 지원 프로젝트 문서"
    for meta in hpf_root.findall(f"{opf}metadata/{opf}meta"):
        if meta.attrib.get("name") == "creator":
            meta.text = "mini-watchall project"
        elif meta.attrib.get("name") == "lastsaveby":
            meta.text = "Codex assisted document generation"
        elif meta.attrib.get("name") in ("CreatedDate", "ModifiedDate"):
            meta.text = "2026-12-16T00:00:00Z"
    parts[hpf_name] = ET.tostring(hpf_root, encoding="utf-8", xml_declaration=True)
    parts["Preview/PrvText.txt"] = "mini-watchall 와치텍 IT 엔지니어 지원 프로젝트 문서\n기준일 2026-12-16\n".encode("utf-8")

    # HWPX 포맷 식별 문자열은 ZIP 파일의 첫 항목에 압축 없이 배치한다.
    with zipfile.ZipFile(output, "w") as result:
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0o600 << 16
        result.writestr(info, parts.pop("mimetype"))
        for name, payload in parts.items():
            result.writestr(name, payload, compress_type=zipfile.ZIP_DEFLATED)
    return output


def verify_outputs(pdf: Path, markdown: Path, hwpx: Path, diagrams: dict[str, Path]) -> dict[str, Any]:
    """파일 존재, HWPX ZIP/XML 무결성과 문서의 필수 사실을 확인한다."""
    if not pdf.exists() or pdf.stat().st_size < 10000:
        raise RuntimeError("PDF 출력이 없거나 예상보다 작습니다.")
    source = markdown.read_text(encoding="utf-8")
    required_phrases = ["2026년 12월 21일", "1:N", "FOREIGN KEY", "확인 후 기입", "FIRING", "RESOLVED"]
    missing = [phrase for phrase in required_phrases if phrase not in source]
    if missing:
        raise RuntimeError(f"원본 문서에서 필수 사실이 누락됐습니다: {missing}")
    with zipfile.ZipFile(hwpx, "r") as archive:
        if archive.testzip() is not None:
            raise RuntimeError("HWPX ZIP 패키지에 손상된 항목이 있습니다.")
        names = archive.namelist()
        if not names or names[0] != "mimetype":
            raise RuntimeError("HWPX mimetype은 첫 번째 항목이어야 합니다.")
        for name in names:
            if name.endswith((".xml", ".hpf", ".rdf")):
                ET.fromstring(archive.read(name))
        body_text = ET.fromstring(archive.read("Contents/section0.xml"))
        all_text = "".join(node.text or "" for node in body_text.iter() if node.tag.endswith("}t"))
        if "요구사항 명세서" not in all_text or "학점" not in all_text or "RESOLVED" not in all_text:
            raise RuntimeError("HWPX 본문에 필수 구간이 없습니다.")
    for name, path in diagrams.items():
        if not path.exists() or Image.open(path).width < 1000:
            raise RuntimeError(f"다이어그램 출력이 없습니다: {name}")
    return {
        "pdf_bytes": pdf.stat().st_size,
        "hwpx_bytes": hwpx.stat().st_size,
        "markdown_bytes": markdown.stat().st_size,
        "diagram_count": len(diagrams),
        "section_count": len(SECTIONS),
        "facts_checked": required_phrases,
        "hwpx_xml_parts_valid": True,
        "pdf_pages": "확인 도구 부재로 이 스크립트는 페이지 렌더링을 검증하지 않음",
        "hwp_binary": "미생성: 이 PC에 Hancom HWP 변환 자동화 서버가 없음",
    }


def write_build_readme(report: dict[str, Any]) -> None:
    """재생성 방법, 자료 범위, 제출 전 확인 항목을 폴더 README에 기록한다."""
    text = f"""# mini-watchall 와치텍 제출 자료

기준일: 2026-12-16  
저장소 기준 main 커밋: `{HEAD_SHA}`

## 파일

- `mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.pdf`: 상세 기획·요구사항·ERD·순서도·포트폴리오
- `mini-watchall_와치텍_IT엔지니어_발표자료.pptx`: 면접 발표용 18장 자료
- `mini-watchall_와치텍_IT엔지니어_발표자료.pdf`: PPTX 화면을 PDF로 내보낸 읽기용 자료
- `mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.hwpx`: 편집 가능한 한글 표준 문서 형식
- `mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.md`: 수정 가능한 원본
- `assets/`: 문서의 ERD·흐름도 이미지와 HWPX 빈 스켈레톤
- `generate_docs.py`: PDF·HWPX·Markdown 생성 코드
- `validate_submission.py`: PDF·PPTX·HWPX 구조와 필수 문구 검사
- `THIRD_PARTY_NOTICES.md`, `LICENSES/Apache-2.0.txt`: HWPX 빈 스켈레톤 라이선스 고지

## 사실 범위

프로젝트 기능은 mini-watchall 코드와 문서에서 확인했습니다. GitHub Actions run 49664436874는 저장소 main 커밋에서 completed/success로 표시됐습니다. CI 결과는 일회성 자동 검증이며 고객망이나 운영 클러스터 검증을 의미하지 않습니다.

와치텍 회사·직무 사실은 사용자가 제공한 2026 회사 소개서와 2026-12-09 IT 엔지니어 신입 채용 안내서에 근거합니다. 채용 안내서는 이력서에 학점을 기재하고 2026-12-21까지 교육기관을 통해 이메일로 접수하라고 안내합니다. 안내서 자체에는 직접 수신 이메일이 기재돼 있지 않습니다.

개인 학력, 학점, 경력, 자격증, 연락처, 본인 코드 기여 범위는 자료가 없어 비워 두었습니다. 제출 전에 실제 증빙으로 확인해 작성하세요.

## 재생성

Python 환경에 `reportlab`, `Pillow`가 설치되어 있고 Windows 맑은 고딕 글꼴이 있으면 아래 명령으로 PDF·HWPX·Markdown을 만듭니다. `pypdf`와 `python-pptx`를 추가 설치하면 산출물의 쪽수·슬라이드 수·필수 문구를 검사할 수 있습니다.

```powershell
python generate_docs.py
```

산출물 패키지의 형식·쪽수·필수 문구 검사는 `python validate_submission.py`로 실행합니다.

상세 PDF 18쪽은 전체 페이지를 렌더해 시각 검토했고, PPTX 18장은 전체 미리보기를 확인했습니다. 검수 결과는 `visual-review-report.json`에 기록합니다. PDF와 PPTX에는 시각형 다이어그램을 넣었고, HWPX에는 ERD와 순서 흐름을 편집 가능한 텍스트 도식으로 넣었습니다. 한글 문서 편집기에서 페이지 나눔과 글꼴을 최종 확인하세요.

## 제출 전 확인

- 교육기관이 안내한 실제 접수 이메일과 포트폴리오 첨부 허용 여부 확인
- 이력서의 학점과 개인 사실 입력
- 본인 기여 기간, 직접 작업한 코드, 협업 및 AI 보조 범위를 실제 경험대로 정리
- 제출처가 HWPX를 받지 않고 구형 `.hwp`만 요구하는지 확인. 이 패키지는 구형 바이너리 `.hwp`를 만들지 않았습니다.

PPTX는 Spaces에서 제작한 편집 가능한 18장 자료이며, 함께 제공하는 발표 PDF는 해당 슬라이드를 렌더한 읽기용 파일입니다. 이 생성 스크립트는 통합 문서 PDF·HWPX·Markdown과 다이어그램을 다시 만듭니다.

## 빌드 확인

자동 생성 검사는 `build-report.json`, PDF 페이지 렌더 및 시각 검토 기록은 `visual-review-report.json`에서 확인할 수 있습니다.
"""
    (OUT / "README.md").write_text(text, encoding="utf-8")


def main() -> None:
    """그림, 원본, PDF, HWPX와 점검 요약을 순서대로 생성한다."""
    diagrams = build_diagrams()
    markdown = build_markdown()
    pdf = build_pdf(diagrams)
    hwpx = build_hwpx()
    report = verify_outputs(pdf, markdown, hwpx, diagrams)
    (OUT / "build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_build_readme(report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

