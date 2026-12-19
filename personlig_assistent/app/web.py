"""Dashboard, der vises i Home Assistants sidebjælke via Ingress."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

import db
import google_api
from roles import role_list

api = FastAPI()
api.state.on_kill = None  # sættes af main.py
api.state.chat = None  # sættes af main.py
INDEX = Path(__file__).parent / "static" / "index.html"


@api.get("/", response_class=HTMLResponse)
def index():
    return INDEX.read_text(encoding="utf-8")


@api.get("/api/state")
def state():
    snap = db.snapshot()
    snap["roles"] = role_list()
    snap["google"] = google_api.status()
    return snap


# Dashboardet nås kun via HA Ingress, så kun brugere logget ind i HA kan trykke på knapperne.
@api.post("/api/kill")
async def kill():
    db.set_killed(True, "Martin", "Dashboard-knap")
    if api.state.on_kill:
        await api.state.on_kill("Stoppet af dig fra dashboardet.")
    return {"killed": True}


class ChatIn(BaseModel):
    message: str
    source: str = "Claude"


@api.post("/api/chat")
async def chat(body: ChatIn):
    """Lader Claude (via Martins HA-connector) tale med assistenten. Svaret spejles til Telegram.

    Godkendelser af handlinger går stadig kun til Martin på Telegram.
    """
    if not api.state.chat:
        return {"reply": "Assistenten er ikke klar endnu."}
    reply = await api.state.chat(body.message, body.source[:40] or "Claude")
    return {"reply": reply}


@api.post("/api/resume")
def resume():
    db.set_killed(False, "Martin", "Dashboard-knap")
    return {"killed": False}


# ---------- Google-forbindelse (kun via Ingress, dvs. kræver HA-login) ----------

@api.get("/api/google/auth_url")
def google_auth_url():
    try:
        return {"url": google_api.auth_url()}
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


class GoogleCode(BaseModel):
    url: str


@api.post("/api/google/connect")
async def google_connect(body: GoogleCode):
    try:
        return await google_api.finish_auth(body.url)
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@api.post("/api/google/disconnect")
async def google_disconnect():
    await google_api.disconnect()
    return google_api.status()
