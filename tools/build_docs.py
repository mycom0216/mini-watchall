"""문서 일괄 생성 스크립트.  실행: python tools/build_docs.py

[이 파일이 하는 일] 다이어그램 PNG 를 그리고, 문서 7종을 PDF·PPTX 로 docs/deliverables/ 에 저장한다.
[입력] tools/content.py 의 문서 내용, tools/diagrams.py 의 그림
[출력] docs/deliverables/*.pdf, *.pptx (총 10개), docs/deliverables/img/*.png
필요 패키지: reportlab, python-pptx, matplotlib, pillow (tools/requirements-docs.txt)

[전체 흐름 한눈에 보기]
  content.py (문서 내용을 dict 로 정의)  ┐
  diagrams.py (그림 5장을 PNG 로 그림)   ├→ build_docs.py 가 묶어서 → render.py 가 PDF·PPTX 로 변환
이 파일은 "지휘자"일 뿐이고 실제 내용 작성·그림 그리기·변환은 위 세 파일이 맡는다.
"""
import os  # 경로 조작·폴더 생성
import sys  # import 검색 경로(sys.path)를 다루기 위해 사용

# tools 폴더를 import 경로 맨 앞에 추가한다. 이유: 아래 "import content" 같은 구문은 파이썬이 정해진 폴더들에서
# 모듈을 찾는데, 이 스크립트를 다른 위치에서 실행해도 같은 폴더의 content.py 등을 확실히 찾게 하려는 것이다.
# __file__ = 이 파일 경로, abspath = 절대경로로 변환, dirname = 그 파일이 들어 있는 폴더.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # tools 폴더를 import 경로에 추가

# 위에서 경로를 추가한 "뒤에" import 해야 하므로 파일 맨 위가 아닌 여기에 있다. noqa: E402 = 그 위치 경고를 무시하라는 표시.
import content  # noqa: E402  # 제출 문서 7종의 내용(dict)
import diagrams  # noqa: E402  # 그림 그리기
import render  # noqa: E402  # PDF·PPTX 변환

# 결과를 저장할 폴더: tools/../docs/deliverables  (= 프로젝트 루트의 docs/deliverables)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "deliverables")


def main() -> None:
    """그림을 먼저 그리고, 문서 7종을 각각 PDF 와 PPTX 한 쌍으로 만든다."""
    os.makedirs(OUT, exist_ok=True)   # 저장 폴더가 없으면 만든다(있어도 오류 없음)
    img_dir = os.path.join(OUT, "img")
    paths = diagrams.build_all(img_dir)   # 그림 5장을 그려 {이름: 파일경로} 를 받는다
    images = {k: v for k, v in paths.items()}  # 키: arch, flow_main, flow_alert, flow_support, erd
    for doc in content.build():   # 문서 dict 5개를 차례로
        base = os.path.join(OUT, doc["file"])   # 확장자를 뺀 저장 경로
        render.render_pdf(doc, base + ".pdf", images)
        render.render_pptx(doc, base + ".pptx", images)
        print("생성:", doc["file"])   # 진행 상황 출력


# 이 파일을 직접 실행했을 때만 main() 을 호출한다(다른 파일이 import 할 때는 실행되지 않는 파이썬 관용구).
if __name__ == "__main__":
    if len(sys.argv) > 1:  # 인자를 받지 않는 도구: --help 를 쳐도 문서 파일을 덮어쓰며 빌드하지 않도록 사용법만 보이고 끝낸다
        raise SystemExit("사용법: python tools/build_docs.py  (인자 없음. docs/deliverables 의 문서를 다시 만든다)")
    main()
