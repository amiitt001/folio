"""Local MiniLM embeddings and quantized Qwen2.5 CPU inference."""

import json
import os
import shutil
import threading
import tomllib
import urllib.request
from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from pages import page_label, page_range

config = tomllib.loads(Path("settings.toml").read_text())
tok = Tokenizer.from_file("model/tokenizer.json")
tok.enable_padding()
tok.enable_truncation(max_length=256)
opts = ort.SessionOptions()
opts.intra_op_num_threads = 3
encoder = ort.InferenceSession(
    "model/model_quantized.onnx", opts, providers=["CPUExecutionProvider"]
)
lock = threading.Lock()
llm = None


def encode(texts):
    result = []
    for i in range(0, len(texts), 24):
        batch = tok.encode_batch(texts[i : i + 24])
        mask = np.array([b.attention_mask for b in batch], dtype=np.int64)
        out = encoder.run(
            None,
            dict(
                input_ids=np.array([b.ids for b in batch], dtype=np.int64),
                attention_mask=mask,
                token_type_ids=np.zeros_like(mask),
            ),
        )[0]
        pooled = (out * mask[:, :, None]).sum(1) / mask.sum(1)[:, None]
        result.append(pooled / np.linalg.norm(pooled, axis=1, keepdims=True))
    return np.vstack(result).astype("float32")


def chunk_spans(body, size=700):
    """Yield ``(start, end, text)`` chunks; offsets index into ``body``."""
    text = body.strip()
    if not text:
        return
    offset = len(body) - len(body.lstrip())
    for i in range(0, len(text), size):
        part = text[i : i + size]
        yield offset + i, offset + i + len(part), part


def chunks(body, size=700):
    for _, _, part in chunk_spans(body, size):
        yield part


def _columns(db, table):
    return {row[1] for row in db.execute(f"pragma table_info({table})")}


def index(db, doc, rows):
    # Columns added for exact excerpt pages may be absent in a database
    # indexed before they existed; index() still works there and those rows
    # simply have no exact page data (labelled as a fallback in the UI).
    section_columns = _columns(db, "sections")
    chunk_columns = _columns(db, "chunks")
    records = []
    for number, value in rows.items():
        heading, page, body = value[:3]
        spans = value[3] if len(value) > 3 else None
        if "page_spans" in section_columns:
            sid = db.execute(
                "insert into sections(doc,num,title,page,body,page_spans) "
                "values(?,?,?,?,?,?)",
                (doc, number, heading, page, body,
                 json.dumps(spans) if spans else None),
            ).lastrowid
        else:
            sid = db.execute(
                "insert into sections(doc,num,title,page,body) values(?,?,?,?,?)",
                (doc, number, heading, page, body),
            ).lastrowid
        records.extend(
            (sid, heading, start, end, t)
            for start, end, t in chunk_spans(body)
        )
    vectors = encode([h + " " + t for _, h, _, _, t in records])
    for (sid, _, start, end, t), v in zip(records, vectors):
        if {"start_offset", "end_offset"} <= chunk_columns:
            db.execute(
                "insert into chunks(sid,passage,vector,start_offset,end_offset) "
                "values(?,?,?,?,?)",
                (sid, t, v.tobytes(), start, end),
            )
        else:
            db.execute(
                "insert into chunks(sid,passage,vector) values(?,?,?)",
                (sid, t, v.tobytes()),
            )


def retrieve(db, q, scope=""):
    rows = db.execute(
        'select c.id,c.sid,c.passage,c.vector,s.doc,s.num,s.title from chunks c join sections s on c.sid=s.id where ?="" or s.doc=?',
        (scope, scope),
    ).fetchall()
    if not rows:
        return []
    vec = np.vstack([np.frombuffer(r["vector"], np.float32) for r in rows])
    sims = vec @ encode([q])[0]
    order = np.argsort(-sims)
    result = []
    seen = set()
    for i in order:
        r = rows[int(i)]
        if r["sid"] in seen:
            continue
        seen.add(r["sid"])
        result.append(
            dict(
                sid=r["sid"],
                doc=r["doc"],
                num=r["num"],
                title=r["title"],
                text=r["passage"],
                similarity=float(sims[int(i)]),
            )
        )
        if len(result) == 4:
            break
    return result


def select(q, options):
    """Select an excerpt from retrieved candidates using local Qwen2.5."""
    global llm
    prompt = (
        "Select the most relevant excerpt for the query. Output only the option digit (starting at 1).\n"
        + q
        + "\n"
    )
    prompt += "\n".join(f"{i}. {s}" for i, s in enumerate(options, 1))
    if config["endpoint"]:
        data = dict(
            model=config["model"],
            temperature=0,
            max_tokens=4,
            messages=[dict(role="user", content=prompt)],
        )
        req = urllib.request.Request(
            config["endpoint"],
            json.dumps(data).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + os.getenv("MODEL_KEY", ""),
            },
        )
        with urllib.request.urlopen(req, timeout=config["timeout"]) as res:
            return int(json.load(res)["choices"][0]["message"]["content"].strip())
    with lock:
        if llm is None:
            model_path = Path("model/qwen.gguf")
            if not model_path.exists():
                from huggingface_hub import hf_hub_download

                model_path.parent.mkdir(parents=True, exist_ok=True)
                cached = hf_hub_download(
                    "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
                    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
                )
                tmp_path = model_path.with_suffix(".gguf.tmp")
                shutil.copy2(cached, tmp_path)
                tmp_path.replace(model_path)

            from llama_cpp import Llama

            llm = Llama(
                model_path=str(model_path), n_ctx=2048, n_threads=4, verbose=False
            )
        from llama_cpp import LlamaGrammar

        choices = " | ".join(f'"{i}"' for i in range(1, len(options) + 1))
        grammar = LlamaGrammar.from_string("root ::= " + choices, verbose=False)
        output = llm(
            grammar=grammar,
            prompt="<|im_start|>user\n"
            + prompt
            + "<|im_end|>\n<|im_start|>assistant\n",
            temperature=0,
            max_tokens=1,
        )
        return int(output["choices"][0]["text"].strip())


def answer(db, q, scope=""):
    hits = retrieve(db, q, scope)
    response = dict(
        hits=hits,
        quote="",
        status="No matches found.",
        quote_page_start=None,
        quote_page_end=None,
        quote_page_label="",
        quote_exact=False,
    )
    if not hits:
        return response
    best = hits[0]
    spans_expr = (
        "page_spans" if "page_spans" in _columns(db, "sections") else "null"
    )
    source = db.execute(
        f"select body,page,{spans_expr} as page_spans from sections where id=?",
        (best["sid"],),
    ).fetchone()
    options = list(chunk_spans(source["body"], 800))[:3]
    if not options:
        return response
    try:
        n = select(q, [t[:480] for _, _, t in options])
    except Exception:
        response["status"] = "Model unavailable. Review the matches below."
        return response
    if 1 <= n <= len(options):
        start, end, quote = options[n - 1]
        exact = page_range(source["page_spans"], start, end)
        if exact:
            first, last = exact
            label = page_label(first, last)
        else:
            # Older index without page spans: link the provision's first
            # page, clearly labelled as a fallback rather than exact.
            first = last = source["page"]
            label = (
                f"provision starts on page {first} "
                "(exact excerpt page unavailable in this index)"
            )
        response.update(
            quote=quote,
            status="Source extract",
            quote_page_start=first,
            quote_page_end=last,
            quote_page_label=label,
            quote_exact=bool(exact),
        )
    return response
