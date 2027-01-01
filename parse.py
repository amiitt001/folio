"""Extract numbered provisions from the PDFs listed in corpus.toml."""

import re
import subprocess
import tomllib
from pathlib import Path

OPTIONS = {"name", "path", "url", "unit", "last", "start", "area", "titles"}


def load(path="corpus.toml"):
    """Read the document settings, keyed by document ID."""
    docs = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    for key, doc in docs.items():
        if not re.fullmatch(r"[\w-]+", key):
            raise ValueError(f"{path}: invalid document ID {key!r}")
        if missing := {"name", "path", "url"} - doc.keys():
            raise ValueError(f"{path}: [{key}] is missing {sorted(missing)}")
        if unknown := doc.keys() - OPTIONS:
            raise ValueError(f"{path}: [{key}] has unknown settings {sorted(unknown)}")
    return docs


DOCS = load()


def parse(path, key=""):
    doc = DOCS[key] if key else {}
    args = ["pdftotext", "-layout"]
    if "area" in doc:
        for flag, value in zip(("-x", "-y", "-W", "-H"), doc["area"], strict=True):
            args += [flag, str(value)]
    raw = subprocess.run(
        args + [str(path), "-"], capture_output=True, timeout=30, check=True
    ).stdout.decode()
    if "start" in doc:
        start = raw.rfind(doc["start"])
        if start < 0:
            raise ValueError(f"{path}: start text {doc['start']!r} not found")
        raw = "\f" * raw[:start].count("\f") + raw[start:]
    rows = {}
    current = None
    for page, text in enumerate(raw.split("\f"), 1):
        for line in text.splitlines():
            s = " ".join(line.split())
            if re.match(r"^\[?(?:THE )?(?:FIRST SCHEDULE|SCHEDULE$|APPENDIX$)", s):
                return rows
            if re.match(
                r"^(?:\[भाग|Ins\. by|Subs\. by|Omitted by|For the words|\[PART )", s
            ):
                continue
            if not s or re.match(
                r"^(?:\d+$|CHAPTER |PART [IVX]+$|.*THE GAZETTE OF INDIA|\d+\. (?:Ins\.|Subs\.|Omitted by|The word))",
                s,
            ):
                continue
            m = re.match(
                r"^(?:\d*\[)?(?:(?:Section|Rule) )?(\d+[A-Z]{0,2})(?:\.|[—–:]|\s+-)\s*(.+)",
                s,
            )
            if m:
                num, rest = m.groups()
                if "last" in doc and int(re.match(r"\d+", num)[0]) > doc["last"]:
                    continue
                if key and num in rows:
                    continue
                current = num
                title = re.split(r"\.[ —–-]|[—–]|:", rest)[0][:120]
                title = doc.get("titles", {}).get(num, title)
                rows[num] = [title, page, s]
            elif current:
                rows[current][2] += " " + s
    return rows


if __name__ == "__main__":
    total = 0
    for k, doc in DOCS.items():
        rows = parse(doc["path"], k)
        total += len(rows)
        print(k, len(rows))
    print("Total provisions:", total)
