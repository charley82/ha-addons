"""Værktøjer der kører inde i add-on'et: Home Assistant via Supervisor-API'et og hukommelsen."""
import json
import os
from datetime import datetime, timedelta, timezone

import httpx
from claude_agent_sdk import create_sdk_mcp_server, tool

import db

HA_URL = "http://supervisor/core/api"
HA_HEADERS = {"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"}


def _text(obj) -> dict:
    if not isinstance(obj, str):
        obj = json.dumps(obj, ensure_ascii=False, indent=1)
    return {"content": [{"type": "text", "text": obj[:15000]}]}


# ---------- Home Assistant ----------

@tool("get_state", "Hent tilstand og attributter for én entity i Home Assistant", {"entity_id": str})
async def get_state(args):
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{HA_URL}/states/{args['entity_id']}", headers=HA_HEADERS)
    return _text(r.json() if r.status_code == 200 else f"Fejl {r.status_code}: {r.text}")


@tool("list_states", "List entities i et domæne (f.eks. sensor, light, switch) med tilstand", {"domain": str})
async def list_states(args):
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{HA_URL}/states", headers=HA_HEADERS)
    if r.status_code != 200:
        return _text(f"Fejl {r.status_code}: {r.text}")
    rows = [
        {
            "entity_id": s["entity_id"],
            "state": s["state"],
            "navn": s["attributes"].get("friendly_name", ""),
        }
        for s in r.json()
        if s["entity_id"].startswith(args["domain"] + ".")
    ]
    return _text(rows)


@tool("search_states", "Søg efter entities i Home Assistant, hvor entity_id eller navn indeholder et ord", {"query": str})
async def search_states(args):
    q = args["query"].lower()
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{HA_URL}/states", headers=HA_HEADERS)
    if r.status_code != 200:
        return _text(f"Fejl {r.status_code}: {r.text}")
    rows = [
        {
            "entity_id": s["entity_id"],
            "state": s["state"],
            "unit": s["attributes"].get("unit_of_measurement", ""),
            "navn": s["attributes"].get("friendly_name", ""),
        }
        for s in r.json()
        if q in s["entity_id"].lower() or q in str(s["attributes"].get("friendly_name", "")).lower()
    ]
    return _text(rows[:150] or f"Ingen entities matcher '{args['query']}'.")


@tool(
    "call_service",
    "Kald en service i Home Assistant, f.eks. light.turn_on. Ændrer noget i huset og kræver derfor en grant.",
    {
        "type": "object",
        "properties": {
            "domain": {"type": "string"},
            "service": {"type": "string"},
            "data": {"type": "object"},
        },
        "required": ["domain", "service"],
    },
)
async def call_service(args):
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{HA_URL}/services/{args['domain']}/{args['service']}",
            headers=HA_HEADERS,
            json=args.get("data") or {},
        )
    return _text("OK" if r.status_code == 200 else f"Fejl {r.status_code}: {r.text}")


@tool(
    "calendar_events",
    "Læs aftaler fra en kalender i Home Assistant (f.eks. calendar.korebog eller calendar.affalddk_ankjaer_301). "
    "start og end som ISO-tid; standard er de næste 7 dage.",
    {
        "type": "object",
        "properties": {
            "entity_id": {"type": "string"},
            "start": {"type": "string"},
            "end": {"type": "string"},
        },
        "required": ["entity_id"],
    },
)
async def calendar_events(args):
    start = args.get("start") or datetime.now(timezone.utc).isoformat()
    end = args.get("end") or (datetime.fromisoformat(start.replace("Z", "+00:00")) + timedelta(days=7)).isoformat()
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(
            f"{HA_URL}/calendars/{args['entity_id']}", headers=HA_HEADERS, params={"start": start, "end": end}
        )
    return _text(r.json() if r.status_code == 200 else f"Fejl {r.status_code}: {r.text}")


ha_server = create_sdk_mcp_server(
    "ha", "0.1.0", tools=[get_state, list_states, search_states, calendar_events, call_service]
)


# ---------- Hukommelse ----------

@tool("remember", "Gem en beslutning Martin har truffet, så den kan findes igen senere", {"text": str})
async def remember(args):
    db.add_decision(args["text"])
    return _text("Gemt.")


@tool("recall", "Søg i Martins tidligere beslutninger med et nøgleord", {"query": str})
async def recall(args):
    return _text(db.search_decisions(args["query"]) or "Ingen beslutninger fundet.")


@tool("list_grants", "Vis hvilke rettigheder (grants) Martin har givet", {})
async def list_grants(args):
    return _text(db.list_grants() or "Ingen grants endnu.")


mem_server = create_sdk_mcp_server("mem", "0.1.0", tools=[remember, recall, list_grants])


# ---------- Monitorering ----------

# main.py sætter denne, så kill switchen også afbryder det, der kører lige nu.
on_kill = None


@tool("activity", "Læs de seneste hændelser fra alle agenter (værktøjskald, godkendelser, afvisninger)", {"limit": int})
async def activity(args):
    return _text(db.recent_events(min(int(args.get("limit") or 50), 200)))


@tool("running_tasks", "Vis hvilke agenter der arbejder lige nu, og på hvad", {})
async def running_tasks(args):
    return _text(db.snapshot()["running"] or "Ingen opgaver i gang.")


@tool(
    "pull_kill_switch",
    "NØDSTOP: stopper al aktivitet med det samme. Brug kun ved klar fare: en agent gør noget, "
    "Martin ikke har bedt om, gentager sig selv i ring eller forsøger forbudte handlinger. "
    "Kun Martin kan genoptage.",
    {"reason": str},
)
async def pull_kill_switch(args):
    db.set_killed(True, "monitorering", args["reason"])
    if on_kill:
        await on_kill(f"Monitorering trak kill switchen: {args['reason']}")
    return _text("Kill switch aktiveret. Al aktivitet er stoppet.")


mon_server = create_sdk_mcp_server("mon", "0.1.0", tools=[activity, running_tasks, pull_kill_switch])
