"""제출 Markdown을 한국어 Word 보고서로 변환하고 제출용 폴더를 구성합니다."""

import json
from pathlib import Path
import re
import shutil

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "제출산출물"
FINAL = ROOT / "AI_Core_2차_제출용"
QA = ROOT / "tmp/word_submission_qa"
FONT = "맑은 고딕"
DOCS = ["01_요구사항정의서", "02_RAG파이프라인설계문서", "03_검증결과", "04_구현소스코드"]


def set_font(run, size=None, bold=None):
    run.font.name = FONT
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    for lang in ["ascii", "hAnsi", "eastAsia", "cs"]:
        fonts.set(qn("w:" + lang), FONT)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold


def target(link):
    for name in DOCS:
        link = link.replace(name + ".md", name + ".docx")
    return link


def hyperlink(p, label, url):
    relationship = p.part.relate_to(target(url), "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), relationship)
    r = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    font = OxmlElement("w:rFonts")
    font.set(qn("w:eastAsia"), FONT)
    props.append(font)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1F4E79")
    props.append(color)
    r.append(props)
    t = OxmlElement("w:t")
    t.text = target(label)
    r.append(t)
    h.append(r)
    p._p.append(h)


def inline(p, value, size=None, bold=False):
    pattern = r"(\*\*.*?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))"
    for part in re.split(pattern, value):
        if not part:
            continue
        match = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part)
        if match:
            hyperlink(p, match[1], match[2])
            continue
        is_bold = bold or part.startswith("**")
        if part.startswith("**"):
            inline(p, part[2:-2], size=size, bold=True)
            continue
        if part.startswith("`"):
            part = part[1:-1]
        r = p.add_run(part)
        set_font(r, size, is_bold)


def heading(value):
    value = value.replace("**", "").replace("`", "")
    value = re.sub(r"[^\w\s가-힣]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def setup():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(1.9), Cm(1.8)
    section.left_margin, section.right_margin = Cm(1.9), Cm(1.9)
    section.footer_distance = Cm(.85)
    for name in ["Normal", "Title", "Subtitle", "Heading 1", "Heading 2", "Heading 3", "Caption", "List Bullet", "List Number"]:
        style = doc.styles[name]
        style.font.name = FONT
        style.font.color.rgb = RGBColor(0, 0, 0)
        style._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
        style.paragraph_format.line_spacing = 1.2
    normal = doc.styles["Normal"]
    normal.font.size = Pt(10)
    normal.paragraph_format.space_after = Pt(6)
    for name, size in [("Title", 24), ("Heading 1", 15), ("Heading 2", 12), ("Heading 3", 10.5)]:
        style = doc.styles[name]
        style.font.size = Pt(size)
        style.font.bold = name != "Title"
        style.paragraph_format.space_before = Pt(12 if name != "Title" else 0)
        style.paragraph_format.space_after = Pt(7)
        style.paragraph_format.keep_with_next = True
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.subject = "AI Core Project 2회차 제출 산출물"
    for element in (doc.styles.element, doc.element):
        for border in element.xpath('.//w:pBdr'):
            border.getparent().remove(border)
    return doc


def table_widths(headers):
    n = len(headers)
    if n == 4:
        if headers == ["번호", "구분", "요구사항명", "상태"]:
            return [1.8, 1.8, 7.8, 5.8]
        if headers[0] == "자체 번호":
            return [1.6, 3.2, 6.4, 6]
        if headers[0] == "테스트 모듈":
            return [4.7, 1.3, 1.6, 9.6]
        if headers[0] == "명세서 조건":
            return [3, 7.4, 3.4, 3.4]
        return [2, 2.6, 4.3, 8.3]
    if n == 3:
        if headers[0] == "설정":
            return [5.1, 3.4, 8.7]
        if headers[0] in {"요구사항", "명세서 항목"}:
            return [2.3, 4.2, 10.7]
        if headers[0].startswith("영역"):
            return [2.5, 7.1, 7.6]
        return [3.5, 6.9, 6.8]
    if n == 5:
        return [1.3, 2.2, 5.1, 6.1, 2.5]
    return [17.2 / n] * n


def add_table(doc, headers, rows):
    # 요구사항 요약은 비교 표로, 긴 구현 설명은 아래의 일반 문단으로 배치합니다.
    if len(headers) == 6 and headers[0] == "번호":
        add_table(doc, ["번호", "구분", "요구사항명", "상태"], [[r[0], r[1], r[2], r[4]] for r in rows])
        doc.add_heading("기능별 구현과 검증 근거", level=2)
        for row in rows:
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            inline(p, row[0] + " " + row[2], bold=True)
            inline(doc.add_paragraph(), row[3] + ". 구현 및 검증 근거: " + row[5] + ".")
        return
    widths = table_widths(headers)
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for column, width in zip(table.columns, widths):
        column.width = Cm(width)
    props = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for name in ["top", "bottom", "left", "right", "insideH", "insideV"]:
        border = OxmlElement("w:" + name)
        for key, value in [("val", "single"), ("sz", "5"), ("color", "D9D9D9")]:
            border.set(qn("w:" + key), value)
        borders.append(border)
    props.append(borders)
    margin = OxmlElement("w:tblCellMar")
    for side, value in [("top", "85"), ("bottom", "85"), ("left", "95"), ("right", "95")]:
        item = OxmlElement("w:" + side)
        item.set(qn("w:w"), value)
        item.set(qn("w:type"), "dxa")
        margin.append(item)
    props.append(margin)
    for row_index, values in enumerate([headers, *rows]):
        cells = table.rows[0].cells if row_index == 0 else table.add_row().cells
        trpr = cells[0]._tc.getparent().get_or_add_trPr()
        nosplit = OxmlElement("w:cantSplit")
        trpr.append(nosplit)
        if row_index == 0:
            trpr.append(OxmlElement("w:tblHeader"))
        for i, (cell, text) in enumerate(zip(cells, values)):
            cell.width = Cm(widths[i])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            shade = OxmlElement("w:shd")
            shade.set(qn("w:fill"), "35404A" if row_index == 0 else "F3F5F6" if row_index % 2 == 0 else "FFFFFF")
            cell._tc.get_or_add_tcPr().append(shade)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.12
            p.paragraph_format.keep_with_next = row_index == 0
            if row_index == 0 or (len(text) < 14 and i in {0, 1}):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            inline(p, text, size=9, bold=row_index == 0)
            if row_index == 0:
                for run in p.runs:
                    run.font.color.rgb = RGBColor(255, 255, 255)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def draw_flowchart():
    image = Image.new("RGB", (1600, 1740), "white")
    draw = ImageDraw.Draw(image)
    normal = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 27)
    bold = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 29)
    def node(box, text, store=False):
        draw.rounded_rectangle(box, radius=16, fill="#f1f4f6" if store else "white", outline="#53616c", width=3)
        x0, y0, x1, y1 = box
        lines = text.split("\n")
        font = bold if store else normal
        y = (y0+y1)/2-len(lines)*19
        for line in lines:
            w = draw.textlength(line, font=font)
            draw.text(((x0+x1-w)/2, y), line, font=font, fill="#17212a")
            y += 38
    def arrow(a, b):
        draw.line([a, b], fill="#53616c", width=4)
        x, y = b
        if b[1] > a[1]:
            draw.polygon([(x,y),(x-9,y-14),(x+9,y-14)],fill="#53616c")
        else:
            draw.polygon([(x,y),(x-14,y-9),(x-14,y+9)],fill="#53616c")
    center = ["선택 곡과 질문", "입력과 언어 검사", "프롬프트 1 검색어 추출", "위키 제목과 요약 검색", "프롬프트 2 후보 선별",
              "원문 수집  청킹  임베딩", "music_docs", "LangGraph retrieve", "LangGraph generate\n프롬프트 3 답변 생성", "근거 번호와 주장 검증", "답변과 실제 인용 근거"]
    for i, label in enumerate(center):
        top = 30 + i*150
        node((530, top, 1080, top+100), label, i == 6)
        if i:
            arrow((805,top-50),(805,top))
    node((35,30,440,130), "Genius 또는 Apple 곡 JSON")
    node((35,195,440,295), "정규화와 항목 텍스트")
    node((35,360,440,460), "song_meta", True)
    arrow((238,130),(238,195))
    arrow((238,295),(238,360))
    draw.line([(440,410),(485,410),(485,1130),(530,1130)],fill="#53616c",width=4)
    draw.polygon([(530,1130),(516,1121),(516,1139)],fill="#53616c")
    node((35,790,440,900), "공급자별 선택 곡 자체 문서\n선별 규칙보다 우선 포함")
    arrow((440,840),(530,840))
    node((1160,175,1570,305), "차트 질문\nSQLite 출처 기반 조회", True)
    arrow((1080,230),(1160,230))
    draw.line([(1365,305),(1365,1580),(1080,1580)],fill="#53616c",width=4)
    draw.polygon([(1080,1580),(1094,1571),(1094,1589)],fill="#53616c")
    path = QA / "rag-flow.png"
    image.save(path)
    return path


def convert(stem):
    md = (SOURCE / (stem + ".md")).read_text(encoding="utf-8")
    lines = md.splitlines()
    doc = setup()
    doc.core_properties.title = heading(lines[0].lstrip("# "))
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("```"):
            language = line[3:].strip()
            content = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                content.append(lines[i])
                i += 1
            if language == "mermaid":
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.keep_with_next = True
                p.add_run().add_picture(str(draw_flowchart()), width=Cm(16))
                caption = doc.add_paragraph("그림 1  곡 질의와 두 컬렉션의 처리 흐름", style="Caption")
                caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
                caption.paragraph_format.keep_with_next = False
            else:
                for code in content:
                    p = doc.add_paragraph()
                    p.paragraph_format.left_indent = Cm(.25)
                    p.paragraph_format.right_indent = Cm(.25)
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.08
                    set_font(p.add_run(code or " "), 8.8)
                doc.add_paragraph().paragraph_format.space_after = Pt(2)
            i += 1
            continue
        if line.startswith("|"):
            values = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [v.strip() for v in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", v.replace(" ", "")) for v in cells):
                    values.append(cells)
                i += 1
            add_table(doc, values[0], values[1:])
            continue
        img = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", line)
        if img:
            path = (SOURCE / img[2]).resolve()
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(str(path), width=Cm(16.8))
            shape = p._p.xpath(".//wp:docPr")
            if shape:
                shape[0].set("descr", img[1])
            caption = doc.add_paragraph(img[1], style="Caption")
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.paragraph_format.keep_with_next = False
            i += 1
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", line)
        if h:
            level = len(h[1])
            if level == 1:
                doc.add_paragraph(heading(h[2]), style="Title")
            else:
                doc.add_heading(heading(h[2]), level=level-1)
            i += 1
            continue
        if re.match(r"^\d+\.\s", line):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(.55)
            p.paragraph_format.first_line_indent = Cm(-.55)
            inline(p, line)
        elif line.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            inline(p, line[2:])
        else:
            p = doc.add_paragraph()
            while i < len(lines):
                current = lines[i].strip()
                inline(p, current)
                hard_break = lines[i].endswith("  ")
                i += 1
                if i == len(lines) or not lines[i].strip() or lines[i].lstrip().startswith(("#", "|", "```", "![", "- ")) or re.match(r"^\d+\.\s", lines[i]):
                    break
                if hard_break:
                    p.add_run().add_break()
                else:
                    p.add_run(" ")
            continue
        i += 1
    path = FINAL / (stem + ".docx")
    doc.save(path)
    return {"file": path.name, "paragraphs": len(doc.paragraphs), "tables": len(doc.tables), "images": len(doc.inline_shapes)}


def main():
    FINAL.mkdir(exist_ok=True)
    QA.mkdir(parents=True, exist_ok=True)
    results = [convert(stem) for stem in DOCS]
    readme = (SOURCE / "README.md").read_text(encoding="utf-8")
    for stem in DOCS:
        readme = readme.replace(stem + ".md", stem + ".docx")
    readme = readme.replace("이 파일 및 제출산출물/README.md", "이 파일")
    readme = readme.replace("scripts/build_submission.py   현재 상태 대조·제출 문서/소스 묶음 생성\n제출산출물/                    제출 문서·검증 증빙·소스 압축본", "scripts/build_submission.py   현재 상태 대조·제출 문서/소스 묶음 생성\nAI_Core_2차_제출용/             Word 제출 문서·검증 증빙·소스 압축본")
    readme += "\n## 이 폴더의 제출 구성\n\nREADME를 제외한 제출 문서는 Word(.docx) 4개로 제공합니다. "
    readme += "실제 구현 코드는 04_구현소스코드.zip에 있으며, 표의 소스 경로는 압축을 푼 프로젝트 기준입니다. "
    readme += "검증 로그와 집계 JSON은 증빙 폴더에 포함했습니다. 기존 체크리스트 엑셀 2개와 ZIP 1개는 제출산출물 폴더에 있으며 이번 갱신에서 수정하지 않았습니다.\n"
    (FINAL / "README.md").write_text(readme, encoding="utf-8")
    shutil.copyfile(SOURCE / "04_구현소스코드.zip", FINAL / "04_구현소스코드.zip")
    evidence = FINAL / "증빙"
    evidence.mkdir(exist_ok=True)
    for path in (SOURCE / "증빙").iterdir():
        if path.is_file() and path.suffix in {".json", ".log"}:
            shutil.copyfile(path, evidence / path.name)
    (QA / "build-report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
