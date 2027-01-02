"""Format a saved answer and its cited provisions as Markdown."""

import re


def escape(text):
    text = re.sub(r"([\\`*_\[\]<>#|~&])", r"\\\1", text)
    text = re.sub(r"^([-+=])", r"\\\1", text)
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", text)


def quoted(text):
    # Every word stays as extracted. Indentation is dropped so that Markdown
    # does not turn provision text into code blocks.
    return "\n".join(
        ("> " + escape(line.strip())).rstrip() for line in text.strip().splitlines()
    )


def to_markdown(question, result, created, sources):
    """sources maps a section id to its name, url and page."""
    out = ["# " + escape(" ".join(question.split())), ""]
    out += [f"*Exported from Folio. Asked {created} UTC.*", "", "## Answer", ""]
    if result["quote"]:
        out += ["Source extract [1]:", "", quoted(result["quote"])]
    else:
        out.append(escape(result["status"]))
    if result["hits"]:
        out += ["", "## Cited provisions" if result["quote"] else "## Matching provisions"]
    for i, hit in enumerate(result["hits"], 1):
        source = sources[hit["sid"]]
        label = "Rule" if hit["doc"] in ("DPR", "ITR") else "§"
        out += ["", f"### [{i}] {hit['doc']} {label} {hit['num']}: {escape(hit['title'])}", ""]
        ref = f"{escape(source['name'])}, page {source['page']}"
        if source["url"]:
            ref += f" ([publisher copy](<{source['url']}>))"
        out += [ref, "", quoted(hit["text"])]
    return "\n".join(out) + "\n"
