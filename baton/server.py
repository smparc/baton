"""The web app: a thin layer over Session. One process, in-memory, local use only."""

from __future__ import annotations

from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .core import load_cases, load_protocol
from .llm import LLMError, make_llm
from .session import Session

WEB = Path(__file__).resolve().parent.parent / "web"
PROTOCOL = load_protocol()
CASES = load_cases()

app = FastAPI(title="Baton")
llm = make_llm()
sessions: dict[str, Session] = {}
lock = Lock()           # one step at a time, so role windows never see half an update


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=600)


class Confirm(BaseModel):
    fact_id: str
    role: str


def session(case_id: str) -> Session:
    if case_id not in CASES:
        raise HTTPException(404, "No such case.")
    if case_id not in sessions:
        sessions[case_id] = Session(CASES[case_id], llm, PROTOCOL)
    return sessions[case_id]


def run(case_id: str, action) -> dict:
    with lock:
        s = session(case_id)
        try:
            action(s)
        except LLMError as e:
            raise HTTPException(502, str(e)) from e
        return s.snapshot()


@app.get("/api/cases")
def list_cases():
    return [{"id": c["id"], "short": c["short"], "title": c["title"]} for c in CASES.values()]


@app.get("/api/cases/{case_id}")
def read(case_id: str):
    return run(case_id, lambda s: None)


@app.post("/api/cases/{case_id}/reset")
def reset(case_id: str):
    with lock:
        sessions.pop(case_id, None)
    return read(case_id)


@app.post("/api/cases/{case_id}/ems")
def next_call_turn(case_id: str):
    return run(case_id, lambda s: s.step_ems())


@app.post("/api/cases/{case_id}/witness/start")
def start_witness(case_id: str):
    return run(case_id, lambda s: s.start_witness())


@app.post("/api/cases/{case_id}/witness/reply")
def reply(case_id: str, body: Reply):
    return run(case_id, lambda s: s.witness_reply(body.text))


@app.post("/api/cases/{case_id}/confirm")
def confirm(case_id: str, body: Confirm):
    return run(case_id, lambda s: s.confirm(body.fact_id, body.role))


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
