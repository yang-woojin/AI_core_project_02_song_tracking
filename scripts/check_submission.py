"""문서 링크·표·코드 블록과 실제 소스 ZIP을 검증합니다."""

import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "제출산출물"


def main():
    errors = []
    docs = [ROOT / "README.md", *OUT.glob("*.md")]
    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        fences = 0
        width = None
        for number, line in enumerate(text.splitlines(), 1):
            if line.startswith("```"):
                fences += 1
                width = None
            if fences % 2:
                continue
            if line.startswith("|"):
                cells = len(line.split("|"))
                if width is not None and cells != width:
                    errors.append(f"{doc.name}:{number} table width mismatch")
                width = cells
            else:
                width = None
        if fences % 2:
            errors.append(f"{doc.name}: unbalanced code fences")
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("https://", "http://", "#", "mailto:")):
                continue
            if not (doc.parent / link.split("#")[0]).exists():
                errors.append(f"{doc.name}: missing relative target {link}")
    manifest = json.loads((OUT / "증빙/소스파일목록.json").read_text(encoding="utf-8"))
    with zipfile.ZipFile(OUT / "04_구현소스코드.zip") as archive:
        if archive.testzip():
            errors.append("ZIP CRC check failed")
        for entry in manifest["files"]:
            data = archive.read(entry["path"])
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                errors.append(f"ZIP hash mismatch: {entry['path']}")
        for name in archive.namelist():
            path = Path(name)
            if path.name == ".env" or any(part in {".git", ".venv", "data", "__pycache__"} for part in path.parts):
                errors.append("ZIP contains an excluded path")
        members = len(archive.namelist())
    if errors:
        raise RuntimeError("\n".join(errors))
    assert manifest["secret_matches"] == 0 and not manifest["excluded_paths_present"]
    print(json.dumps({"markdown_files": len(docs), "source_zip_files": members,
                      "broken_local_links": 0, "unbalanced_fences": 0, "table_errors": 0,
                      "zip_hash_mismatches": 0, "zip_crc_error": False,
                      "secret_matches": manifest["secret_matches"], "excluded_paths_present": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
