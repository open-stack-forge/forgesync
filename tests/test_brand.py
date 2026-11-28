from pathlib import Path


def test_sources_do_not_use_the_other_product_name():
    banned = "in" + "sync"
    root = Path(__file__).resolve().parents[1]
    skip = {".git", ".venv", "__pycache__", ".pytest_cache", "docs"}
    hits = []
    for path in root.rglob("*"):
        if not path.is_file() or any(part in skip for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".pyc", ".svg"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        if banned in text:
            hits.append(str(path.relative_to(root)))
    assert hits == []
