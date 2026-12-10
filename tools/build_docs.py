"""문서 일괄 생성 스크립트.  실행: python tools/build_docs.py

[이 파일이 하는 일] 다이어그램 PNG 를 그리고, 문서 5종을 PDF·PPTX 로 docs/deliverables/ 에 저장한다.
[입력] tools/content.py 의 문서 내용, tools/diagrams.py 의 그림
[출력] docs/deliverables/*.pdf, *.pptx (총 10개), docs/deliverables/img/*.png
필요 패키지: reportlab, python-pptx, matplotlib, pillow (tools/requirements-docs.txt)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # tools 폴더를 import 경로에 추가

import content  # noqa: E402
import diagrams  # noqa: E402
import render  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "deliverables")


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    img_dir = os.path.join(OUT, "img")
    paths = diagrams.build_all(img_dir)
    images = {k: v for k, v in paths.items()}  # 키: arch, flow_main, flow_alert, flow_support, erd
    for doc in content.build():
        base = os.path.join(OUT, doc["file"])
        render.render_pdf(doc, base + ".pdf", images)
        render.render_pptx(doc, base + ".pptx", images)
        print("생성:", doc["file"])


if __name__ == "__main__":
    main()
