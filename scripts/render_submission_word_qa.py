"""기본 렌더러에 Microsoft Word의 PDF 변환 결과를 공급해 PNG로 검증합니다."""

import importlib.util
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "tmp/word_submission_qa"
RUNTIME = Path("C:/Users/SSAFY/.cache/codex-runtimes/codex-primary-runtime/dependencies")
RENDERER = Path("C:/Users/SSAFY/.codex/plugins/cache/openai-primary-runtime/documents/26.1020.11127/skills/documents/render_docx.py")


def main():
    poppler = next((RUNTIME / "native/poppler").rglob("pdfinfo.exe")).parent
    os.environ["PATH"] = str(poppler) + os.pathsep + os.environ.get("PATH", "")
    spec = importlib.util.spec_from_file_location("canonical_docx_renderer", RENDERER)
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    def word_pdf(input_path, *args, **kwargs):
        pdf = QA / "pdf" / (Path(input_path).stem + ".pdf")
        if not pdf.exists():
            raise RuntimeError("Microsoft Word의 PDF 미리보기가 준비되지 않았습니다.")
        return str(pdf), "Microsoft Word native PDF export used; LibreOffice unavailable."
    renderer.convert_to_pdf = word_pdf
    report = []
    from pypdf import PdfReader
    for document in sorted((ROOT / "AI_Core_2차_제출용").glob("*.docx")):
        output = QA / document.stem
        dpi = renderer.calc_dpi_via_ooxml_docx(str(document), 1600, 2000)
        pages = renderer.rasterize(str(document), str(output), dpi, verbose=False, emit_pdf=False)
        pdf = PdfReader(QA / "pdf" / (document.stem + ".pdf"))
        report.append({"document": document.name, "pages": len(pages), "dpi": dpi,
                       "text_lengths": [len(page.extract_text()) for page in pdf.pages]})
    (QA / "render-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
