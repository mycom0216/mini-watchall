# mini-watchall 와치텍 제출 자료

기준일: 2026-12-16  
저장소 기준 main 커밋: `731e2de8df95b269bc4a520c6e5b16870f3efbe9`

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

> **주의:** 이 폴더의 문서는 커밋 `731e2de` 기준(테스트 23개, 이상 탐지·가용률·프로세스/로그 감시 이전)입니다. 최신 코드 기준의 제출용 포트폴리오는 저장소의 `docs/portfolio/` 입니다.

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

