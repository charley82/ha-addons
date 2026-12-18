"""Dashboard, der vises i Home Assistants sidebjælke via Ingress."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

import db
from roles import role_list

api = FastAPI()
api.state.on_kill = None  # sættes af main.py
INDEX = Path(__file__).parent / "static" / "index.html"


@api.get("/", response_class=HTMLResponse)
def index():
    return INDEX.read_text(encoding="utf-8")


@api.get("/api/state")
def state():
    snap = db.snapshot()
    snap["roles"] = role_list()
    return snap


# Dashboardet nås kun via HA Ingress, så kun brugere logget ind i HA kan trykke på knapperne.
@api.post("/api/kill")
async def kill():
    db.set_killed(True, "Martin", "Dashboard-knap")
    if api.state.on_kill:
        await api.state.on_kill("Stoppet af dig fra dashboardet.")
    return {"killed": True}


@api.post("/api/resume")
def resume():
    db.set_killed(False, "Martin", "Dashboard-knap")
    return {"killed": False}
