"""Extract numbered provisions from the four bundled legal PDFs."""

import re
import subprocess
from pathlib import Path

TITLES = {
    "IT": "Information Technology Act, 2000 · historical copy",
    "DPDP": "Digital Personal Data Protection Act, 2023",
    "DPR": "Digital Personal Data Protection Rules, 2025",
    "ITR": "Intermediary Guidelines and Digital Media Ethics Code Rules, 2021 · Feb 2026",
}
MARGINS = (
    "Short title and commencement|Definitions|Application|Grounds for processing personal data|Notice|Consent|Certain legitimate uses|General obligations of Data Fiduciary|Processing of personal data of children|Additional obligations of Significant Data Fiduciary|Right to access information about personal data|Right to correction and erasure|Right of grievance redressal|Right to nominate|Duties of Data Principal|Processing outside India|Exemptions|Establishment of Board|Composition of Board|Salary and tenure|Disqualifications|Resignation and vacancies|Proceedings of Board|Officers and employees|Public servants|Powers of Chairperson|Powers and functions of Board|Procedure of Board|Appeal to Appellate Tribunal|Execution of Tribunal orders|Alternate dispute resolution|Voluntary undertaking|Penalties|Crediting sums to Consolidated Fund|Good faith protection|Power to call for information|Power to issue directions|Consistency with other laws|Bar of jurisdiction|Power to make rules|Laying of rules|Removal of difficulties|Amendments"
).split("|")


def rows_from_pages(pages, key=""):
    """Build provision rows from extracted page texts.

    Each row is ``[title, start_page, body, page_spans]`` where a span is
    ``[start, end, page]`` for the half-open body range taken from that PDF
    page.  Keeping the spans lets an excerpt be mapped back to its exact
    first and last pages later (see ``pages.py``); the body text itself is
    built exactly as before.
    """
    rows = {}
    current = None
    for page, text in enumerate(pages, 1):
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
                if (
                    key
                    and int(re.match(r"\d+", num)[0])
                    > dict(IT=94, ITR=19, DPDP=43, DPR=23)[key]
                ):
                    continue
                if key and num in rows:
                    continue
                current = num
                title = re.split(r"\.[ —–-]|[—–]|:", rest)[0][:120]
                if key == "DPDP":
                    title = MARGINS[int(num) - 1]
                rows[num] = [title, page, s, [[0, len(s), page]]]
            elif current:
                body = rows[current][2]
                start = len(body) + 1
                rows[current][2] = body + " " + s
                spans = rows[current][3]
                if spans and spans[-1][2] == page:
                    spans[-1][1] = start + len(s)
                else:
                    spans.append([start, start + len(s), page])
    return rows


def parse(path, key=""):
    path = Path(path)
    args = ["pdftotext", "-layout"]
    if key == "DPDP":
        args += ["-x", "115", "-y", "84", "-W", "369", "-H", "735"]
    raw = subprocess.run(
        args + [str(path), "-"], capture_output=True, timeout=30, check=True
    ).stdout.decode()
    if key == "IT":
        start = raw.rfind("1. Short title, extent")
        raw = "\f" * raw[:start].count("\f") + raw[start:]
    if key == "DPR":
        start = raw.index("1. Short title and commencement")
        raw = "\f" * raw[:start].count("\f") + raw[start:]
    return rows_from_pages(raw.split("\f"), key)


if __name__ == "__main__":
    total = 0
    for k in TITLES:
        rows = parse("corpus/" + k + ".pdf", k)
        total += len(rows)
        print(k, len(rows))
    print("Total provisions:", total)
