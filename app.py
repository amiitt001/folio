import json
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from db import connect, setup
from engine import answer
from export import to_markdown


@asynccontextmanager
async def lifespan(app):
    setup()
    yield


app = FastAPI(lifespan=lifespan)
views = Jinja2Templates(directory="views")


def redirect(url="/"):
    return RedirectResponse(url, status_code=303)


@app.get("/")
def desk(
    request: Request,
    m: int = 1,
    view: str = "research",
    s: int = 0,
    doc: str = "",
    q: str = "",
):
    with connect() as db:
        matters = db.execute("select * from matters order by id desc").fetchall()
        matter = db.execute("select * from matters where id=?", (m,)).fetchone()
        if not matter:
            raise HTTPException(404)
        docs = db.execute("select * from docs").fetchall()
        section = db.execute(
            "select * from sections join docs using(doc) where id=?", (s,)
        ).fetchone()
        if section:
            doc = section["doc"]
        library = db.execute(
            'select id,num,title,doc from sections where (?="" or doc=?) and body like ? order by id',
            (doc, doc, "%" + q + "%"),
        ).fetchall()
        notes = [
            (r, json.loads(r["result"]))
            for r in db.execute(
                "select * from notes where matter=? order by id desc", (m,)
            )
        ]
        sids = {h["sid"] for _, a in notes for h in a["hits"]}
        sources = {
            r["id"]: r
            for r in db.execute(
                "select id,page,name,url from sections join docs using(doc) where id in (%s)"
                % ",".join("?" * len(sids)),
                tuple(sids),
            )
        }
        exports = {
            n["id"]: to_markdown(n["q"], a, n["created"], sources) for n, a in notes
        }
        return views.TemplateResponse(
            request,
            "desk.html",
            dict(
                view=view,
                m=m,
                matter=matter,
                matters=matters,
                docs=docs,
                doc=doc,
                section=section,
                library=library,
                notes=notes,
                exports=exports,
                q=q,
            ),
        )


@app.get("/health")
def health():
    try:
        with closing(connect()) as db:
            count = db.execute("select count(*) from sections").fetchone()[0]
    except sqlite3.Error:
        return JSONResponse({"status": "error", "provisions": 0}, status_code=503)
    return {"status": "ok", "provisions": count}


@app.get("/source/{doc}")
def source(doc: str):
    with connect() as db:
        item = db.execute("select path from docs where doc=?", (doc,)).fetchone()
        if not item:
            raise HTTPException(404)
        path = Path(item[0])
        return FileResponse(path)


@app.post("/matter")
def matter(name: str = Form(min_length=1, max_length=90)):
    name = name.strip()
    if not name:
        return redirect()
    with connect() as db:
        db.execute("insert or ignore into matters(name) values(?)", (name,))
        mid = db.execute("select id from matters where name=?", (name,)).fetchone()[0]
    return redirect(f"/?m={mid}")


@app.post("/ask")
def ask(
    m: int = Form(), q: str = Form(min_length=3, max_length=400), scope: str = Form("")
):
    with connect() as db:
        if not db.execute("select 1 from matters where id=?", (m,)).fetchone():
            raise HTTPException(404)
        start = time.monotonic()
        result = answer(db, q, scope)
        db.execute(
            "insert into notes(matter,q,result,ms) values(?,?,?,?)",
            (m, q, json.dumps(result), round((time.monotonic() - start) * 1000)),
        )
    return redirect(f"/?m={m}")
