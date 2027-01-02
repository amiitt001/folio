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


class OfflineModeError(RuntimeError):
    """Raised when strict offline mode blocks or cannot complete selection."""


def _is_offline(cfg):
    offline = cfg.get("offline", False)
    if not isinstance(offline, bool):
        raise ValueError(
            f"Invalid 'offline' setting in settings.toml: expected a boolean, got {type(offline).__name__}."
        )
    return offline


config = tomllib.loads(Path("settings.toml").read_text())
_is_offline(config)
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


def chunks(body, size=700):
    text = body.strip()
    if not text:
        return
    for i in range(0, len(text), size):
        yield text[i : i + size]


def index(db, doc, rows):
    records = []
    for number, (heading, page, body) in rows.items():
        sid = db.execute(
            "insert into sections(doc,num,title,page,body) values(?,?,?,?,?)",
            (doc, number, heading, page, body),
        ).lastrowid
        records.extend((sid, heading, t) for t in chunks(body))
    vectors = encode([h + " " + t for _, h, t in records])
    for (sid, _, t), v in zip(records, vectors):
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
    offline = _is_offline(config)
    prompt = (
        "Select the most relevant excerpt for the query. Output only the option digit (starting at 1).\n"
        + q
        + "\n"
    )
    prompt += "\n".join(f"{i}. {s}" for i, s in enumerate(options, 1))
    if not offline and config["endpoint"]:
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
                if offline:
                    raise OfflineModeError(
                        "Offline mode is enabled. No local selector is installed at model/qwen.gguf. Review the matches below."
                    )
                from huggingface_hub import hf_hub_download

                model_path.parent.mkdir(parents=True, exist_ok=True)
                cached = hf_hub_download(
                    "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
                    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
                )
                tmp_path = model_path.with_suffix(".gguf.tmp")
                shutil.copy2(cached, tmp_path)
                tmp_path.replace(model_path)

            try:
                from llama_cpp import Llama

                llm = Llama(
                    model_path=str(model_path), n_ctx=2048, n_threads=4, verbose=False
                )
            except Exception as exc:
                if offline:
                    raise OfflineModeError(
                        "Offline mode is enabled. The local selector at model/qwen.gguf could not be loaded. Review the matches below."
                    ) from exc
                raise
        try:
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
        except Exception as exc:
            if offline:
                raise OfflineModeError(
                    "Offline mode is enabled. Local excerpt selection failed. Review the matches below."
                ) from exc
            raise


def answer(db, q, scope=""):
    hits = retrieve(db, q, scope)
    if not hits:
        return dict(hits=hits, quote="", status="No matches found.")
    response = dict(
        hits=hits, quote="", status="No excerpt selected. Review Other matches below."
    )
    best = hits[0]
    source = db.execute(
        "select body from sections where id=?", (best["sid"],)
    ).fetchone()[0]
    options = list(chunks(source, 800))[:3]
    if not options:
        return response
    try:
        n = select(q, [s[:480] for s in options])
    except OfflineModeError as exc:
        response["status"] = str(exc)
        return response
    except Exception:
        response["status"] = "Model unavailable. Review the matches below."
        return response
    if 1 <= n <= len(options):
        response.update(quote=options[n - 1], status="Source extract")
    return response
