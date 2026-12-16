"""Validate the submitted file bundle without changing the project source.

This checker verifies format structure, required facts, generated page counts,
and reproducible-script syntax. It does not claim that a document was opened in
Hancom Office or that the monitoring project was tested on a customer system.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pptx import Presentation
from pypdf import PdfReader


HERE = Path(__file__).resolve().parent
# During local assembly the package is nested under repo-package; after commit,
# this same validator sits directly beside the published deliverables.
NESTED_PACKAGE = HERE / "repo-package" / "docs" / "deliverables" / "20261216_watchtek"
ROOT = NESTED_PACKAGE if NESTED_PACKAGE.is_dir() else HERE


def main() -> None:
    """Check the formats and facts most likely to break at delivery time."""
    detailed_pdf = ROOT / "mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.pdf"
    slide_pdf = ROOT / "mini-watchall_와치텍_IT엔지니어_발표자료.pdf"
    deck = ROOT / "mini-watchall_와치텍_IT엔지니어_발표자료.pptx"
    hwpx = ROOT / "mini-watchall_와치텍_IT엔지니어_통합프로젝트문서.hwpx"

    # Extract text from the dossier PDF so the date, ERD relationship, states,
    # and missing personal facts are present in the actual published PDF.
    pdf_reader = PdfReader(str(detailed_pdf))
    dossier_text = "\n".join(page.extract_text() or "" for page in pdf_reader.pages)
    must_appear = ["2026년 12월 21일", "1:N", "FOREIGN KEY", "FIRING", "RESOLVED", "확인 후 기입"]
    absent = [phrase for phrase in must_appear if phrase not in dossier_text]
    if absent:
        raise AssertionError(f"Required dossier PDF text is missing: {absent}")

    # PPTX is the editable presentation source; verify both package validity and
    # the expected slide count instead of trusting its filename or file size.
    presentation = Presentation(str(deck))
    if len(presentation.slides) != 18:
        raise AssertionError(f"Expected 18 PPTX slides; found {len(presentation.slides)}")

    # HWPX is an XML/ZIP document. Check ZIP integrity, first uncompressed
    # mimetype convention, all XML well-formedness, and body text markers.
    with zipfile.ZipFile(hwpx) as archive:
        if archive.testzip() is not None:
            raise AssertionError("HWPX package contains a broken ZIP member")
        names = archive.namelist()
        if names[0] != "mimetype" or archive.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
            raise AssertionError("HWPX mimetype is not stored first as required")
        for name in names:
            if name.endswith((".xml", ".hpf", ".rdf")):
                ElementTree.fromstring(archive.read(name))
        body = ElementTree.fromstring(archive.read("Contents/section0.xml"))
        hwpx_text = "".join(node.text or "" for node in body.iter() if node.tag.endswith("}t"))
        for phrase in ("요구사항 명세서", "1:N", "FOREIGN KEY", "RESOLVED", "수집 주기 순서도"):
            if phrase not in hwpx_text:
                raise AssertionError(f"Required HWPX body text is missing: {phrase}")

    # Verify the two PDFs are page-complete and all reproducible scripts parse.
    if len(pdf_reader.pages) != 18 or len(PdfReader(str(slide_pdf)).pages) != 18:
        raise AssertionError("Expected both PDF outputs to contain 18 pages")
    for name in ("generate_docs.py", "validate_submission.py"):
        source_path = ROOT / name
        compile(source_path.read_text(encoding="utf-8"), str(source_path), "exec")

    report = {
        "detailed_pdf_pages": len(pdf_reader.pages),
        "presentation_pdf_pages": len(PdfReader(str(slide_pdf)).pages),
        "presentation_pptx_slides": len(presentation.slides),
        "hwpx_zip_xml_and_content": "valid",
        "required_dossier_facts": must_appear,
        "builder_script_syntax": "valid",
        "legacy_hwp_binary": "not generated; HWPX supplied",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

