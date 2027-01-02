"""Extract numbered provisions from the four bundled legal PDFs."""

import re
import subprocess
import sys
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


INSTALL = {
    "win32": "On Windows, run: winget install oschwartz10612.Poppler",
    "darwin": "On macOS, run: brew install poppler",
}
LINUX = """On Ubuntu or Debian, run: sudo apt install poppler-utils
On Fedora, run: sudo dnf install poppler-utils"""


class PopplerMissing(RuntimeError):
    def __init__(self):
        super().__init__(
            "Folio can't read the PDFs, because the program pdftotext was not found.\n"
            "It is part of Poppler.\n\n"
            f"{INSTALL.get(sys.platform, LINUX)}\n\n"
            "Then open a new terminal and start Folio again. "
            "To check the installation, run: pdftotext -v"
        )


def extract(args):
    try:
        return subprocess.run(
            args, capture_output=True, timeout=30, check=True
        ).stdout.decode()
    except FileNotFoundError as error:
        raise PopplerMissing from error
    except subprocess.CalledProcessError as error:
        # Without the note, the traceback has only the exit status.
        error.add_note(error.stderr.decode(errors="replace").strip())
        raise


def parse(path, key=""):
    path = Path(path)
    args = ["pdftotext", "-layout"]
    if key == "DPDP":
        args += ["-x", "115", "-y", "84", "-W", "369", "-H", "735"]
    raw = extract(args + [str(path), "-"])
    if key == "IT":
        start = raw.rfind("1. Short title, extent")
        raw = "\f" * raw[:start].count("\f") + raw[start:]
    if key == "DPR":
        start = raw.index("1. Short title and commencement")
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
                rows[num] = [title, page, s]
            elif current:
                rows[current][2] += " " + s
    return rows


if __name__ == "__main__":
    total = 0
    for k in TITLES:
        try:
            rows = parse("corpus/" + k + ".pdf", k)
        except PopplerMissing as error:
            sys.exit(str(error))
        total += len(rows)
        print(k, len(rows))
    print("Total provisions:", total)
