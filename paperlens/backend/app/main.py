from . import captions, dialogue, memory, scholarly
from . import comparison, figures, reports
from threading import Lock
from . import analysis
import json
from fastapi.responses import StreamingResponse
from . import llm
import os
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from contextlib import asynccontextmanager
from sqlalchemy import JSON, update as sql_update
from fastapi import Query
from . import indexing
import hashlib
import secrets
import time
from pathlib import Path
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    create_engine,
    delete,
    select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base

root = (
    Path(
        os.getenv("PAPERLENS_STORAGE", Path(__file__).resolve().parents[2] / "storage")
    )
    / "database"
)
root.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{root / 'paperlens.db'}")
Base = declarative_base()
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex())
ttl = 604800


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="user")
    theme = Column(String, default="light")
    draft = Column(String, default="")


class Login(Base):
    __tablename__ = "sessions"
    token_hash = Column(String, primary_key=True)
    user_id = Column(ForeignKey("users.id"), nullable=False)
    expires_at = Column(Integer, nullable=False)


Base.metadata.create_all(engine)


def database():
    with Session(engine) as db:
        yield db


def check_request(request: Request):
    if request.method != "GET" and request.headers.get("x-paperlens") != "1":
        raise HTTPException(403, "Invalid request")


@asynccontextmanager
async def lifespan(application):
    with (ThreadPoolExecutor(max_workers=1) as worker,
          ThreadPoolExecutor(max_workers=1) as warmup):
        application.state.worker = worker
        application.state.warmup = warmup
        application.state.preparing = None
        with Session(engine) as db:
            for paper in db.scalars(select(Paper)):
                job = db.get(Job, paper.id)
                if not job or job.state == "processing":
                    enqueue(db, paper.id)
        yield


app = FastAPI(dependencies=[Depends(check_request)], lifespan=lifespan)


@app.middleware("http")
async def private(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class Profile(BaseModel):
    name: str = Field(max_length=64, pattern=r"\S")
    theme: Literal["light", "dark"]


class Registration(Credentials, Profile):
    theme: Literal["light", "dark"] = "light"


class Draft(BaseModel):
    draft: str = Field(max_length=4000)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current(request: Request, db=Depends(database)):
    entry = db.get(Login, digest(request.cookies.get("pl_session", "")))
    if not entry or entry.expires_at <= time.time():
        raise HTTPException(401, "Please sign in again.")
    user = db.get(User, entry.user_id)
    if not user or db.get(Suspension, user.id):
        raise HTTPException(401, "Please sign in again.")
    return user


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/auth/me")
def me(user=Depends(current)):
    return dict(
        id=user.id,
        role=user.role,
        name=user.name,
        email=user.email,
        theme=user.theme,
        draft=user.draft,
    )


def start(user, db, response):
    token = secrets.token_urlsafe(32)
    db.execute(delete(Login).where(Login.expires_at <= time.time()))
    db.add(
        Login(
            token_hash=digest(token), user_id=user.id, expires_at=int(time.time()) + ttl
        )
    )
    db.commit()
    response.set_cookie(
        "pl_session", token, httponly=True, samesite="strict", max_age=ttl
    )
    return me(user)


@app.post("/api/v1/auth/register", status_code=201)
def register(data: Registration, response: Response, db=Depends(database)):
    user = User(
        name=data.name.strip(),
        email=data.email.lower(),
        theme=data.theme,
        password_hash=hasher.hash(data.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    return start(user, db, response)


@app.post("/api/v1/auth/login")
def login(data: Credentials, response: Response, db=Depends(database)):
    user = db.scalar(select(User).filter_by(email=data.email.lower()))
    try:
        hasher.verify(user.password_hash if user else dummy, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Email or password is incorrect.")
    if not user:
        raise HTTPException(401, "Email or password is incorrect.")
    if db.get(Suspension, user.id):
        raise HTTPException(403, "Account suspended. Contact your administrator.")
    return start(user, db, response)


@app.post("/api/v1/auth/logout")
def logout(request: Request, response: Response, db=Depends(database)):
    db.execute(
        delete(Login).where(
            Login.token_hash == digest(request.cookies.get("pl_session", ""))
        )
    )
    db.commit()
    response.delete_cookie("pl_session")
    return {"ok": True}


@app.patch("/api/v1/users/me")
def update(data: Profile, user=Depends(current), db=Depends(database)):
    user.name, user.theme = data.name.strip(), data.theme
    db.commit()
    return me(user)


@app.patch("/api/v1/users/draft")
def save(data: Draft, user=Depends(current), db=Depends(database)):
    user.draft = data.draft.strip()
    db.commit()
    return me(user)


class Paper(Base):
    __tablename__ = "papers"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"))
    title = Column(String)
    added = Column(Integer)


Paper.__table__.create(engine, checkfirst=True)
files = root.parent / "uploads"
files.mkdir(exist_ok=True)


@app.get("/api/v1/documents")
def papers(user=Depends(current), db=Depends(database)):
    rows = db.scalars(
        select(Paper)
        .filter_by(owner=user.id)
        .where(Paper.id.not_in(select(Archive.key)))
        .order_by(Paper.added.desc())
    )
    return [status(db, p) for p in rows]


@app.post("/api/v1/documents/upload")
async def upload(
    request: Request, title: str, user=Depends(current), db=Depends(database)
):
    body = bytearray()
    async for block in request.stream():
        body.extend(block)
        if len(body) > 25 * 1024**2:
            raise HTTPException(413, "Choose a PDF under 25 MB.")
    if not body.startswith(b"%PDF-") or b"%%EOF" not in body[-4096:]:
        raise HTTPException(400, "This file does not look like a complete PDF.")
    key = secrets.token_hex(16)
    (files / key).write_bytes(body)
    db.add(
        Paper(id=key, owner=user.id, title=title[:255], added=int(time.time() * 1000))
    )
    db.commit()
    enqueue(db, key)
    return papers(user, db)


@app.get("/api/v1/documents/{key}/file")
def pdf(key: str, user=Depends(current), db=Depends(database)):
    from fastapi.responses import FileResponse

    paper = owned(db, key, user)
    return FileResponse(
        files / paper.id,
        media_type="application/pdf",
        headers={"X-Content-Type-Options": "nosniff"},
    )


class Job(Base):
    __tablename__ = "processing_jobs"
    key = Column(ForeignKey("papers.id"), primary_key=True)
    stage = Column(String)
    progress = Column(Integer)
    state = Column(String)
    summary = Column(JSON)


class Extraction(Base):
    __tablename__ = "extractions"
    key = Column(ForeignKey("papers.id"), primary_key=True)
    data = Column(JSON)


Base.metadata.create_all(engine)


@lru_cache(maxsize=1)
def store():
    return indexing.ChromaStore(root.parent / "chroma")


def process(key):
    def report(stage, progress, state="processing", summary=None):
        with Session(engine) as db:
            db.execute(
                sql_update(Job)
                .where(Job.key == key)
                .values(stage=stage, progress=progress, state=state, summary=summary)
            )
            db.commit()

    try:
        import pymupdf

        # The single PDF worker schedules at most one concurrent warm-up.
        if app.state.preparing is None or app.state.preparing.done():
            app.state.preparing = app.state.warmup.submit(llm.prepare_local)
        report("Checking PDF", 2)
        units, data = indexing.extract(files / key, report)
        report("Grouping related passages", 50)
        chunks = indexing.segments(units)
        report("Preparing search", 65)
        store().replace(key, chunks, report)
        data["chunks"] = chunks
        data["sections"] = list(dict.fromkeys(c["section"] for c in chunks))
        with Session(engine) as db:
            db.merge(Extraction(key=key, data=data))
            db.commit()
        report(
            "Ready",
            100,
            "ready",
            dict(
                pages=data["pages"],
                passages=len(chunks),
                warnings=data["warnings"],
                tables=len(data["tables"]),
                ocr=data["ocr"],
            ),
        )
    except Exception as exc:
        logging.exception("Paper processing failed for %s", key)
        message = (
            "Processing failed. Check the local model and available memory, then retry."
        )
        if isinstance(exc, pymupdf.FileDataError):
            message = "Cannot read this PDF. Try exporting a new copy."
        elif isinstance(exc, FileNotFoundError):
            message = "File missing. Upload the PDF again."
        elif isinstance(exc, ValueError) and str(exc).startswith(
            ("Upload", "Choose", "No readable")
        ):
            message = str(exc)
        elif isinstance(exc, OSError):
            message = (
                "Check disk space and the connection for the first model download."
            )
        report(message, 0, "failed")


def enqueue(db, key):
    db.merge(Job(key=key, stage="Queued", progress=0, state="processing"))
    db.commit()
    app.state.worker.submit(process, key)


def owned(db, key, user):
    p = db.get(Paper, key)
    if not p or p.owner != user.id or db.get(Archive, key):
        raise HTTPException(404, "Paper unavailable.")
    return p


def status(db, p):
    entry = db.get(LibraryItem, p.id)
    job = db.get(Job, p.id)
    return dict(
        id=p.id,
        favorite=bool(entry and entry.favorite),
        folder=entry.folder if entry else None,
        page=entry.page if entry else 1,
        opened=entry.opened if entry else 0,
        title=p.title,
        added=p.added,
        stage=job.stage if job else "Queued",
        progress=job.progress if job else 0,
        state=job.state if job else "processing",
        summary=job.summary if job else None,
    )


@app.get("/api/v1/documents/{key}/status")
def progress(key: str, user=Depends(current), db=Depends(database)):
    return status(db, owned(db, key, user))


@app.post("/api/v1/documents/{key}/retry")
def retry(key: str, user=Depends(current), db=Depends(database)):
    paper = owned(db, key, user)
    changed = db.execute(
        sql_update(Job)
        .where(Job.key == key, Job.state == "failed")
        .values(state="processing")
    )
    if not changed.rowcount:
        raise HTTPException(409, "Only failed uploads can be retried.")
    enqueue(db, key)
    return status(db, paper)


def extracted(key: str, user=Depends(current), db=Depends(database)):
    owned(db, key, user)
    if db.get(Job, key).state != "ready":
        raise HTTPException(409, "Paper is not ready.")
    return db.get(Extraction, key).data


@app.get("/api/v1/documents/{key}/sections")
def sections(data=Depends(extracted)):
    return data["sections"]


@app.get("/api/v1/documents/{key}/tables")
def tables(data=Depends(extracted)):
    return data["tables"]


@app.get("/api/v1/documents/{key}/formulas")
def formulas(data=Depends(extracted)):
    return data["formulas"]


@app.get("/api/v1/documents/{key}/passages")
def passages(
    key: str,
    q: str = Query("", max_length=400),
    offset: int = Query(0, ge=0),
    data=Depends(extracted),
):
    chunks = data["chunks"]
    if q.strip():
        return [chunks[i] for i in store().search(key, q.strip(), min(5, len(chunks)))]
    return chunks[offset : offset + 20]


# Phase 3. Store each question and its verified answer together as a single turn.


class Chat(Base):
    __tablename__ = "chats"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"), nullable=False, index=True)
    papers = Column(JSON, nullable=False)
    title = Column(String)
    updated = Column(Integer)


class Turn(Base):
    __tablename__ = "chat_turns"
    id = Column(Integer, primary_key=True)
    chat = Column(ForeignKey("chats.id"), index=True)
    question = Column(String)
    answer = Column(String)
    citations = Column(JSON)


Base.metadata.create_all(engine)


class Selection(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=12)


class ChatSelection(BaseModel):
    document_ids: list[str] = Field(max_length=12)


class Question(BaseModel):
    mode: Literal["auto", "paper", "general"] = "auto"
    question: str = Field(min_length=1, max_length=600, pattern=r"\S")


def conversation(db, user, key):
    chat = db.get(Chat, key)
    if not chat or chat.owner != user.id:
        raise HTTPException(404, "Chat unavailable.")
    for pid in chat.papers:
        owned(db, pid, user)
    return chat


def chat_info(c):
    return dict(id=c.id, title=c.title, document_ids=c.papers)


@app.get("/api/v1/health/models")
def model_info(user=Depends(current)):
    return llm.health()


@app.post("/api/v1/chats")
def new_chat(data: ChatSelection, user=Depends(current), db=Depends(database)):
    ids = list(dict.fromkeys(data.document_ids))
    for key in ids:
        owned(db, key, user)
        if db.get(Job, key).state != "ready":
            raise HTTPException(409, "Wait for the paper to finish processing.")
    chat = Chat(
        id=secrets.token_hex(16),
        owner=user.id,
        papers=ids,
        title="New chat",
        updated=time.time_ns(),
    )
    db.add(chat)
    db.commit()
    return chat_info(chat)


@app.get("/api/v1/chats")
def history(user=Depends(current), db=Depends(database)):
    return [
        chat_info(c)
        for c in db.scalars(
            select(Chat).filter_by(owner=user.id).order_by(Chat.updated.desc())
        )
        if not any(db.get(Archive, k) for k in c.papers)
    ]


@app.get("/api/v1/chats/{key}")
def read_chat(key: str, user=Depends(current), db=Depends(database)):
    c = conversation(db, user, key)
    rows = db.scalars(select(Turn).filter_by(chat=key).order_by(Turn.id))
    return dict(
        **chat_info(c),
        messages=[
            dict(id=t.id, question=t.question, answer=t.answer, citations=t.citations)
            for t in rows
        ],
    )


@app.delete("/api/v1/chats/{key}")
def remove_chat(key: str, user=Depends(current), db=Depends(database)):
    c = conversation(db, user, key)
    db.execute(delete(Turn).where(Turn.chat == key))
    db.delete(c)
    db.commit()
    return {"ok": True}


@app.get("/api/v1/messages/{mid}/citations")
def evidence(mid: int, user=Depends(current), db=Depends(database)):
    row = db.get(Turn, mid)
    if not row:
        raise HTTPException(404, "Message unavailable.")
    conversation(db, user, row.chat)
    return row.citations


@app.post("/api/v1/chats/{key}/messages")
def ask(key: str, data: Question, user=Depends(current), db=Depends(database)):
    c = conversation(db, user, key)
    docs = []
    if not c.papers and data.mode == "paper":
        raise HTTPException(422, "Select a paper or use General mode.")
    for pid in c.papers if data.mode != "general" else []:
        p = owned(db, pid, user)
        docs.append(
            dict(
                id=pid,
                title=p.title,
                data=(info := extracted(pid, user, db)),
                chunks=info["chunks"],
            )
        )
    question = data.question.strip()
    owner = user.id
    recent = db.scalars(
        select(Turn).filter_by(chat=key).order_by(Turn.id.desc()).limit(memory.LIMIT)
    ).all()
    turns = [(t.question, t.answer) for t in reversed(recent)]
    recent = [
        Turn(question=t.question, answer=t.answer, citations=t.citations)
        for t in recent
    ]
    db.rollback()

    def generate():
        source = data.mode
        if source == "auto":
            yield {"stage": "Choosing a source…"}
        source, effective, selected, previous, direct = memory.plan(
            question, docs, recent, data.mode
        )
        yield {
            "stage": "Thinking…" if source in ("general", "conversation")
            else "Reading your papers…",
            "source": source,
        }
        with Session(engine) as local:
            reader = local.get(User, owner)

            def load(d):
                return app.state.worker.submit(
                    dialogue.native, files / d["id"]
                ).result()

            def inspect(d):
                return figure_entries(d["id"], reader, local)

            def image(d, i):
                return image_bytes(d["id"], i, reader, local)

            def lookup(d, kind, n, page):
                if kind == "figure" and "printed_figures" in d["data"]:
                    def render(pn, box, label):
                        return app.state.worker.submit(
                            scholarly.render_known, files / d["id"], n, pn, box, label
                        ).result()
                    return captions.from_index(d["data"]["printed_figures"], n, page, render)
                return app.state.worker.submit(
                    scholarly.locate, files / d["id"], kind, n, page, app.state.worker
                ).result()

            if direct:
                text, citations = direct, previous.get("citations", [])
            elif source == "missing":
                text, citations = (
                    "Select a PDF in a new chat so I can check the source.",
                    [],
                )
            elif source == "general":
                text, citations = yield from llm.general_stream(question, turns)
            else:
                text, citations = yield from dialogue.respond_stream(
                    store(),
                    selected,
                    effective,
                    previous,
                    load,
                    inspect,
                    image,
                    level=preferences(reader, local)["level"],
                    lookup=lookup,
                )
        return text, citations

    def stream():
        try:
            pending = generate()
            prefix = ""
            shown = []
            while True:
                try:
                    event = next(pending)
                except StopIteration as result:
                    text, citations = result.value
                    break
                if "sources" in event:
                    updated = event.pop("sources")
                    if updated[:len(shown)] != shown:
                        raise ValueError("Citation sequence changed")
                    previous_count = len(shown)
                    shown = updated
                    for h in shown[previous_count:]:
                        yield json.dumps({"citation": h}) + "\n"
                prefix += event.get("delta", "")
                yield json.dumps(event) + "\n"
            if not text.startswith(prefix):
                raise ValueError("Stream diverged from answer")
            if citations[:len(shown)] != shown:
                raise ValueError("Citation mismatch")
            for h in citations[len(shown):]:
                yield json.dumps({"citation": h}) + "\n"
            # Send citations first and avoid splitting ordinary words or units.
            import textwrap
            for chunk in textwrap.wrap(
                text[len(prefix):], width=28, expand_tabs=False, replace_whitespace=False,
                drop_whitespace=False, break_on_hyphens=False, break_long_words=False,
            ):
                yield json.dumps({"delta": chunk}) + "\n"
            with Session(engine) as session:
                chat = session.get(Chat, key)
                if not chat or chat.owner != owner:
                    yield json.dumps({"error": "Chat was removed."}) + "\n"
                    return
                turn = Turn(
                    chat=key, question=question, answer=text, citations=citations
                )
                session.add(turn)
                chat.updated = time.time_ns()
                if chat.title == "New chat":
                    chat.title = question[:72]
                session.commit()
                yield json.dumps(dict(done=True, id=turn.id, answer=text)) + "\n"
        except Exception:
            logging.exception("Question processing failed")
            yield (
                json.dumps(
                    {
                        "error": "Unable to verify an answer. Check the model service and try again."
                    }
                )
                + "\n"
            )

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


reading_lock = Lock()


class Reading(Base):
    __tablename__ = "reading_cache"
    key = Column(ForeignKey("papers.id"), primary_key=True)
    signature = Column(String)
    result = Column(JSON)


Base.metadata.create_all(engine)


class SummaryRequest(BaseModel):
    mode: Literal["short", "simple", "detailed", "section_wise"] = "short"


class Explanation(BaseModel):
    kind: Literal["table", "formula", "term"]
    index: int = Field(ge=0)


def reading(key: str, user=Depends(current), db=Depends(database)):
    data = extracted(key, user, db)
    title = owned(db, key, user).title
    signature = hashlib.sha256(
        json.dumps(
            [analysis.VERSION, llm.provider, llm.model, title, data], sort_keys=True
        ).encode()
    ).hexdigest()
    db.rollback()
    with reading_lock, Session(engine) as session:
        saved = session.get(Reading, key)
        if saved and saved.signature == signature:
            return dict(**saved.result, cached=True)
        session.rollback()
        try:
            result = analysis.build(data, key, title)
        except Exception as exc:
            logging.exception("Unable to generate reading")
            if str(exc) == "No readable summary evidence":
                raise HTTPException(
                    422, "No readable sections. Check the PDF text or OCR."
                )
            raise HTTPException(
                503,
                "Could not prepare this paper. Check Ollama and the configured model, then retry.",
            )
        session.merge(Reading(key=key, signature=signature, result=result))
        session.commit()
        return dict(**result, cached=False)


@app.post("/api/v1/documents/{key}/summaries")
def summarize(request: SummaryRequest, result=Depends(reading)):
    return dict(
        mode=request.mode,
        groups=result["summaries"][request.mode],
        cached=result["cached"],
        questions=result["questions"],
    )


@app.get("/api/v1/documents/{key}/summaries")
def summaries(result=Depends(reading)):
    return dict(modes=result["summaries"], cached=result["cached"])


@app.get("/api/v1/documents/{key}/knowledge")
@app.post("/api/v1/documents/{key}/knowledge")
def knowledge(result=Depends(reading)):
    return dict(
        groups=result["knowledge"],
        terms=result["terms"],
        questions=result["questions"],
        cached=result["cached"],
    )


@app.get("/api/v1/documents/{key}/questions")
def suggestions(result=Depends(reading)):
    return result["questions"]


@app.post("/api/v1/documents/{key}/explain")
def explain(
    key: str, request: Explanation, user=Depends(current), db=Depends(database)
):
    data = extracted(key, user, db)
    try:
        if request.kind == "term":
            term = reading(key, user, db)["terms"][request.index]
            return dict(label=term["term"], items=[term])
        return analysis.explain(
            data, key, owned(db, key, user).title, request.kind, request.index
        )
    except IndexError:
        raise HTTPException(404, "This item was not found in the paper.")


# Account and library extensions live in separate tables so existing databases
# can be opened without destructive schema changes.
class Preferences(Base):
    __tablename__ = "preferences"
    owner = Column(ForeignKey("users.id"), primary_key=True)
    values = Column(JSON, nullable=False)


class Folder(Base):
    __tablename__ = "folders"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"), index=True)
    name = Column(String, nullable=False)


class LibraryItem(Base):
    __tablename__ = "library_items"
    key = Column(ForeignKey("papers.id"), primary_key=True)
    folder = Column(ForeignKey("folders.id"), nullable=True)
    favorite = Column(Integer, default=0)
    page = Column(Integer, default=1)
    opened = Column(Integer, default=0)


class Annotation(Base):
    __tablename__ = "annotations"
    id = Column(String, primary_key=True)
    paper = Column(ForeignKey("papers.id"), index=True)
    page = Column(Integer)
    text = Column(String)
    quote = Column(String)
    rects = Column(JSON)
    created = Column(Integer)


Base.metadata.create_all(engine)


class Choices(BaseModel):
    academic_role: Literal["Student", "Researcher", "Faculty", "Other"] = "Student"
    interests: str = Field(default="", max_length=300)
    level: Literal["Beginner", "Intermediate", "Expert"] = "Intermediate"
    accent: Literal["Terracotta", "Forest", "Indigo", "Plum"] = "Terracotta"
    size: Literal["Small", "Standard", "Large"] = "Standard"
    summary: Literal["short", "simple", "detailed", "section_wise"] = "short"
    onboarded: bool = False


class Personal(Choices, Profile):
    pass


@app.get("/api/v1/users/preferences")
def preferences(user=Depends(current), db=Depends(database)):
    prefs = db.get(Preferences, user.id)
    return dict(
        name=user.name,
        theme=user.theme,
        **(prefs.values if prefs else Choices().model_dump()),
    )


@app.patch("/api/v1/users/preferences")
@app.post("/api/v1/users/onboarding")
def customize(data: Personal, user=Depends(current), db=Depends(database)):
    user.name, user.theme = data.name.strip(), data.theme
    db.merge(
        Preferences(owner=user.id, values=data.model_dump(exclude={"name", "theme"}))
    )
    db.commit()
    return preferences(user, db)


class FolderName(BaseModel):
    name: str = Field(pattern=r"\S", max_length=80)


def my_folder(db, user, fid):
    f = db.get(Folder, fid)
    if not f or f.owner != user.id:
        raise HTTPException(404, "Folder unavailable.")
    return f


@app.get("/api/v1/folders")
def folders(user=Depends(current), db=Depends(database)):
    return [
        dict(id=f.id, name=f.name)
        for f in db.scalars(
            select(Folder).filter_by(owner=user.id).order_by(Folder.name)
        )
    ]


@app.post("/api/v1/folders")
@app.patch("/api/v1/folders/{fid}")
def set_folder(
    data: FolderName, fid: str = None, user=Depends(current), db=Depends(database)
):
    f = (
        my_folder(db, user, fid)
        if fid
        else Folder(owner=user.id, id=secrets.token_hex(16))
    )
    name = data.name.strip()
    if any(
        x["name"].casefold() == name.casefold() and x["id"] != f.id
        for x in folders(user, db)
    ):
        raise HTTPException(409, "Choose another folder name.")
    f.name = name
    db.add(f)
    db.commit()
    return dict(id=f.id, name=f.name)


@app.delete("/api/v1/folders/{fid}")
def drop_folder(fid: str, user=Depends(current), db=Depends(database)):
    f = my_folder(db, user, fid)
    db.execute(
        sql_update(LibraryItem).where(LibraryItem.folder == fid).values(folder=None)
    )
    db.delete(f)
    db.commit()
    return {"ok": True}


class Organization(BaseModel):
    favorite: bool | None = None
    folder: str | None = None
    page: int | None = Field(default=None, ge=1)


def valid_page(db, key, page):
    job = db.get(Job, key)
    if not job or not job.summary or page > job.summary["pages"]:
        raise HTTPException(422, "Choose an available page.")


@app.patch("/api/v1/documents/{key}")
def organize(key: str, data: Organization, user=Depends(current), db=Depends(database)):
    p = owned(db, key, user)
    entry = db.get(LibraryItem, key) or LibraryItem(key=key)
    if "folder" in data.model_fields_set:
        entry.folder = my_folder(db, user, data.folder).id if data.folder else None
    if data.favorite is not None:
        entry.favorite = int(data.favorite)
    if data.page is not None:
        valid_page(db, key, data.page)
        entry.page = data.page
        entry.opened = int(time.time() * 1000)
    db.add(entry)
    db.commit()
    return status(db, p)


class NoteText(BaseModel):
    text: str = Field(max_length=5000, default="")


class Mark(NoteText):
    page: int = Field(ge=1)
    quote: str = Field(default="", max_length=8000)
    rects: list[tuple[float, float, float, float]] = Field(
        default_factory=list, max_length=500
    )


def note_data(n):
    return dict(id=n.id, page=n.page, text=n.text, quote=n.quote, rects=n.rects)


@app.get("/api/v1/documents/{key}/annotations")
def notes(key: str, user=Depends(current), db=Depends(database)):
    owned(db, key, user)
    return [
        note_data(n)
        for n in db.scalars(
            select(Annotation).filter_by(paper=key).order_by(Annotation.created.desc())
        )
    ]


@app.post("/api/v1/documents/{key}/annotations")
def add_note(key: str, data: Mark, user=Depends(current), db=Depends(database)):
    owned(db, key, user)
    valid_page(db, key, data.page)
    if not data.text.strip() and not data.rects:
        raise HTTPException(422, "Write a note or select text.")
    if any(not (0 <= x < r <= 1 and 0 <= y < b <= 1) for x, y, r, b in data.rects):
        raise HTTPException(422, "Select text within this page.")
    n = Annotation(
        id=secrets.token_hex(16), paper=key, created=time.time_ns(), **data.model_dump()
    )
    db.add(n)
    db.commit()
    return note_data(n)


def my_note(db, user, aid):
    n = db.get(Annotation, aid)
    if not n:
        raise HTTPException(404, "Note unavailable.")
    owned(db, n.paper, user)
    return n


@app.patch("/api/v1/annotations/{aid}")
def edit_note(aid: str, data: NoteText, user=Depends(current), db=Depends(database)):
    n = my_note(db, user, aid)
    if not data.text.strip() and not n.rects:
        raise HTTPException(422, "Write a note.")
    n.text = data.text
    db.commit()
    return note_data(n)


@app.delete("/api/v1/annotations/{aid}")
def delete_note(aid: str, user=Depends(current), db=Depends(database)):
    db.delete(my_note(db, user, aid))
    db.commit()
    return {"ok": True}


def locate_pdf(path, page, quote, ocr):
    import pymupdf
    import re
    import unicodedata

    def clean(t):
        return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", t).casefold())

    with pymupdf.open(path) as doc:
        pg = doc[page - 1]

        def normalized(box):
            rect = (pymupdf.Rect(box) * pg.rotation_matrix) & pg.rect
            return [
                rect.x0 / pg.rect.width,
                rect.y0 / pg.rect.height,
                rect.x1 / pg.rect.width,
                rect.y1 / pg.rect.height,
            ]

        blocks = pg.get_text(
            "dict",
            flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES,
            sort=True,
        )["blocks"]
        rows = [
            (span["bbox"], span["text"])
            for block in blocks
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
        target = clean(quote)
        if not target:
            return []
        rects = pg.search_for(quote.strip("➢• "))
        if rects and target in clean(" ".join(pg.get_textbox(r) for r in rects)):
            return [normalized(r) for r in rects]
        for seq in [rows, ocr]:
            text = "".join(clean(t) for _, t in seq)
            start = text.find(target)
            if start < 0:
                continue
            pos = 0
            result = []
            for box, t in seq:
                length = len(clean(t))
                if length and pos < start + len(target) and pos + length > start:
                    result.append(normalized(box))
                pos += length
            return result
    return []


class Location(BaseModel):
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=1800)


@app.post("/api/v1/documents/{key}/locate")
def locate(key: str, location: Location, data=Depends(extracted)):
    page, quote = location.page, location.quote
    if page > data["pages"]:
        raise HTTPException(404, "Page unavailable.")
    fallback = [
        (box, c["text"])
        for c in data["chunks"]
        if c["page"] == page and quote.strip("➢• ") in c["text"]
        for box in c["boxes"]
    ]
    return app.state.worker.submit(
        locate_pdf, files / key, page, quote, fallback
    ).result()


class Comparison(Base):
    __tablename__ = "comparisons"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"), index=True)
    result = Column(JSON, nullable=False)
    created = Column(Integer)


class FigureSet(Base):
    __tablename__ = "figure_sets"
    key = Column(ForeignKey("papers.id"), primary_key=True)
    entries = Column(JSON, nullable=False)


class Export(Base):
    __tablename__ = "exports"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"), index=True)
    request = Column(JSON, nullable=False)


Base.metadata.create_all(engine)
figure_lock = Lock()


@app.post("/api/v1/comparisons")
def compare(data: Selection, user=Depends(current), db=Depends(database)):
    keys = list(dict.fromkeys(data.document_ids))
    if not 2 <= len(keys) <= 6:
        raise HTTPException(422, "Select two to six different papers.")
    docs = [dict(id=k, title=owned(db, k, user).title) for k in keys]
    owner = user.id
    for doc in docs:
        doc["reading"] = reading(doc["id"], user, db)
    result = comparison.compare(docs)
    row = Comparison(
        id=secrets.token_hex(16),
        owner=owner,
        result=result,
        created=int(time.time() * 1000),
    )
    db.add(row)
    db.commit()
    return dict(id=row.id, **result)


@app.get("/api/v1/comparisons")
def previous(user=Depends(current), db=Depends(database)):
    return [
        dict(id=x.id, papers=x.result["papers"], created=x.created)
        for x in db.scalars(
            select(Comparison)
            .filter_by(owner=user.id)
            .order_by(Comparison.created.desc())
        )
        if not any(db.get(Archive, p["id"]) for p in x.result["papers"])
    ]


@app.get("/api/v1/comparisons/{key}")
def compared(key: str, user=Depends(current), db=Depends(database)):
    row = db.get(Comparison, key)
    if not row or row.owner != user.id:
        raise HTTPException(404, "Comparison unavailable.")
    for p in row.result["papers"]:
        owned(db, p["id"], user)
    return dict(id=row.id, **row.result)


def figure_entries(key, user, db):
    owned(db, key, user)
    with figure_lock:
        saved = db.get(FigureSet, key)
        if saved:
            return saved.entries
        data = extracted(key, user, db)
        scans = data.get("scans", {})
        visual = {int(n) for n, info in scans.items() if info.get("visual")}
        if visual and len(visual) == data["pages"] and all(i.get("box") for i in scans.values()):
            # Avoid waiting behind another upload when every figure is already located.
            items = [dict(index=n-1, page=n, box=scans[str(n)]["box"],
                          caption="", heading="", raster=True) for n in sorted(visual)]
        else:
            items = app.state.worker.submit(
                figures.inspect, files / key, {t["page"] for t in data["tables"]}, visual
            ).result()
        db.add(FigureSet(key=key, entries=items))
        db.commit()
        return items


@app.get("/api/v1/documents/{key}/figures")
def list_figures(key: str, user=Depends(current), db=Depends(database)):
    return dict(vision=bool(figures.model()), items=figure_entries(key, user, db))


def image_bytes(key, index, user, db):
    items = figure_entries(key, user, db)
    if not 0 <= index < len(items):
        raise HTTPException(404, "Figure unavailable.")
    return app.state.worker.submit(figures.render, files / key, items[index]).result()


@app.get("/api/v1/documents/{key}/figures/{index}")
def figure_file(key: str, index: int, user=Depends(current), db=Depends(database)):
    return Response(image_bytes(key, index, user, db), media_type="image/png")


@app.post("/api/v1/documents/{key}/figures/{index}/describe")
def describe_figure(key: str, index: int, user=Depends(current), db=Depends(database)):
    owned(db, key, user)
    if not figures.model():
        raise HTTPException(
            409, "Vision descriptions are unavailable. No vision model is configured."
        )
    image = image_bytes(key, index, user, db)
    try:
        text = figures.describe(image)
        if not text:
            raise ValueError()
        return dict(description=text, model=figures.model())
    except Exception:
        raise HTTPException(
            503,
            "Vision unavailable. Check that the configured Ollama model supports images and is installed.",
        )


class ExportRequest(SummaryRequest):
    kind: Literal["summary", "knowledge", "chat", "comparison"]
    key: str = Field(min_length=1, max_length=80)
    format: Literal["pdf", "md"]


def make_report(req, user, db):
    if req.kind == "comparison":
        result = compared(req.key, user, db)
        titles = [p["title"] for p in result["papers"]]
        report = reports.Report("Paper comparison", " · ".join(titles))
        report.rows = result["rows"]
        report.titles = titles
        if result["links"]:
            report.group("Related passages")
            for pair in result["links"]:
                for h in pair["sources"]:
                    report.line(h["quote"], [h], h["paper"] + " · " + pair["label"])
        if result["contrasts"]:
            report.group("Differences in coverage")
            for c in result["contrasts"]:
                report.line(comparison.contrast_text(result, c), c["sources"])
        for row in result["rows"]:
            report.group(row["label"])
            for title, items in zip(titles, row["cells"]):
                report.items(items, title)
    elif req.kind == "chat":
        chat = read_chat(req.key, user, db)
        titles = [owned(db, k, user).title for k in chat["document_ids"]]
        report = reports.Report("Paper chat", " · ".join(titles))
        if not chat["messages"]:
            raise HTTPException(409, "Ask a question first.")
        for m in chat["messages"]:
            report.group(m["question"])
            report.line(m["answer"], m["citations"])
    else:
        title = owned(db, req.key, user).title
        data = reading(req.key, user, db)
        if req.kind == "summary":
            label = {
                "short": "Short summary",
                "detailed": "Detailed summary",
                "simple": "Simple summary",
                "section_wise": "Section summaries",
            }[req.mode]
            groups = data["summaries"][req.mode]
        else:
            label = "Key knowledge"
            groups = data["knowledge"] + [dict(label="Key terms", items=data["terms"])]
        report = reports.Report(label, title)
        for g in groups:
            report.group(g["label"])
            report.items(g["items"])
    return report


@app.post("/api/v1/exports")
def register_export(data: ExportRequest, user=Depends(current), db=Depends(database)):
    make_report(data, user, db)
    row = Export(id=secrets.token_hex(16), owner=user.id, request=data.model_dump())
    db.add(row)
    db.commit()
    return {"id": row.id}


@app.get("/api/v1/exports/{key}")
def download_export(key: str, user=Depends(current), db=Depends(database)):
    row = db.get(Export, key)
    if not row or row.owner != user.id:
        raise HTTPException(404, "Export unavailable.")
    req = ExportRequest(**row.request)
    report = make_report(req, user, db)
    is_pdf = req.format == "pdf"
    filename = (
        "PaperLens-"
        + req.kind
        + ("-" + req.mode if req.kind == "summary" else "")
        + "."
        + req.format
    )
    return Response(
        report.pdf() if is_pdf else report.markdown(),
        media_type="application/pdf" if is_pdf else "text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# Administrative records are additive so existing installations retain their data.
class Suspension(Base):
    __tablename__ = "suspensions"
    uid = Column(ForeignKey("users.id"), primary_key=True)


class Archive(Base):
    __tablename__ = "archives"
    key = Column(ForeignKey("papers.id"), primary_key=True)


class Audit(Base):
    __tablename__ = "admin_events"
    id = Column(Integer, primary_key=True)
    actor = Column(String)
    action = Column(String)
    target = Column(String)
    created = Column(Integer)


Base.metadata.create_all(engine)


def administrator(user=Depends(current)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user


def record(db, actor, action, target):
    db.add(
        Audit(
            actor=actor.email,
            action=action,
            target=target,
            created=int(time.time() * 1000),
        )
    )
    db.commit()
    return {"ok": True}


@app.get("/api/v1/admin")
def overview(actor=Depends(administrator), db=Depends(database)):
    from sqlalchemy import func

    people = {
        u.id: dict(
            id=u.id,
            name=u.name,
            email=u.email,
            role=u.role,
            suspended=bool(db.get(Suspension, u.id)),
            papers=0,
        )
        for u in db.scalars(select(User).order_by(User.id.desc()))
    }
    docs = []
    for p in db.scalars(select(Paper).order_by(Paper.added.desc())):
        j = db.get(Job, p.id)
        info = j.summary or {} if j else {}
        people[p.owner]["papers"] += 1
        docs.append(
            dict(
                id=p.id,
                title=p.title,
                added=p.added,
                owner=people[p.owner]["email"],
                archived=bool(db.get(Archive, p.id)),
                state=j.state if j else "processing",
                stage=j.stage if j else "Queued",
                pages=info.get("pages", 0),
                bytes=(files / p.id).stat().st_size if (files / p.id).exists() else 0,
            )
        )

    def count(model):
        return db.scalar(select(func.count()).select_from(model))

    events = [
        dict(actor=e.actor, action=e.action, target=e.target, created=e.created)
        for e in db.scalars(select(Audit).order_by(Audit.id.desc()).limit(100))
    ]
    return dict(
        users=list(people.values()),
        documents=docs,
        events=events,
        metrics={
            "Questions": count(Turn),
            "Analyzed papers": count(Reading),
            "Comparisons": count(Comparison),
            "Export requests": count(Export),
            "Notes and highlights": count(Annotation),
        },
    )


class AccountAction(BaseModel):
    action: Literal["promote", "demote", "suspend", "restore", "revoke", "delete"]


def authorized_write(db, actor):
    # Serialize permission changes and recheck authority after taking the write lock.
    db.execute(sql_update(User).where(User.id == actor.id).values(role=User.role))
    db.refresh(actor)
    if db.get(Suspension, actor.id) or actor.role != "admin":
        raise HTTPException(403, "Administrator access required.")


@app.patch("/api/v1/admin/users/{uid}")
def manage_user(
    uid: int, data: AccountAction, actor=Depends(administrator), db=Depends(database)
):
    authorized_write(db, actor)
    if uid == actor.id:
        raise HTTPException(409, "You cannot change your own access.")
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User unavailable.")
    blocked = db.get(Suspension, uid)
    action = data.action
    target = u.email
    if action == "delete":
        if not blocked or db.scalar(select(Paper.id).where(Paper.owner == uid)):
            raise HTTPException(
                409, "Suspend the account and remove its documents first."
            )
        db.delete(blocked)
        for model in [Preferences, Folder, Comparison, Export]:
            db.execute(delete(model).where(model.owner == uid))
        db.delete(u)
    elif action == "restore" and blocked:
        db.delete(blocked)
    elif action == "suspend" and not blocked:
        db.add(Suspension(uid=uid))
    elif action == "promote" and not blocked and u.role == "user":
        u.role = "admin"
    elif action == "demote" and not blocked and u.role == "admin":
        u.role = "user"
    elif action != "revoke":
        raise HTTPException(409, "Account changed. Refresh and try again.")
    db.execute(delete(Login).where(Login.user_id == uid))
    return record(db, actor, action + " account", target)


class DocumentAction(BaseModel):
    action: Literal["archive", "restore", "retry", "delete"]


@app.patch("/api/v1/admin/documents/{key}")
def manage_document(
    key: str, data: DocumentAction, actor=Depends(administrator), db=Depends(database)
):
    authorized_write(db, actor)
    p = db.get(Paper, key)
    if not p:
        raise HTTPException(404, "Paper unavailable.")
    old = db.get(Archive, key)
    job = db.get(Job, key)
    action = data.action
    title = p.title + " · " + db.get(User, p.owner).email
    if action == "archive" and not old:
        db.add(Archive(key=key))
    elif action == "restore" and old:
        db.delete(old)
    elif action == "retry" and not old and job and job.state == "failed":
        job.state = "processing"
        job.stage = "Queued"
        job.progress = 0
    elif action == "delete" and old and job and job.state != "processing":
        related = {key}
        for chat in db.scalars(select(Chat).filter_by(owner=p.owner)):
            if key in chat.papers:
                related.add(chat.id)
                db.execute(delete(Turn).where(Turn.chat == chat.id))
                db.delete(chat)
        for comp in db.scalars(select(Comparison).filter_by(owner=p.owner)):
            if any(x["id"] == key for x in comp.result["papers"]):
                related.add(comp.id)
                db.delete(comp)
        for item in db.scalars(select(Export).filter_by(owner=p.owner)):
            if item.request["key"] in related:
                db.delete(item)
        for model in [Archive, LibraryItem, FigureSet, Reading, Extraction, Job]:
            db.execute(delete(model).where(model.key == key))
        db.execute(delete(Annotation).where(Annotation.paper == key))
        db.delete(p)
        store().collection.delete(where={"paper": key})
        (files / key).unlink(missing_ok=True)
    else:
        raise HTTPException(
            409, "Document changed or still processing. Refresh and try again."
        )
    result = record(db, actor, action + " document", title)
    if action == "retry":
        app.state.worker.submit(process, key)
    return result
