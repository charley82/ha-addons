"""Personlig assistent: Telegram som brugerflade, Claude Agent SDK som hjerne,
gatekeeper med grants og et dashboard via HA Ingress."""
import asyncio
import json
import os
import uuid

import uvicorn
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    ResultMessage,
    TextBlock,
)
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import db
import google_api
import tools
from roles import PA_PROMPT, build_agents
from google_api import google_server
from tools import ha_server, mem_server, mon_server
from web import api

OPTS = json.load(open("/data/options.json"))
os.environ["ANTHROPIC_API_KEY"] = OPTS["anthropic_api_key"]
CHAT_ID = int(OPTS["telegram_chat_id"])
google_api.configure(OPTS.get("google_client_id", ""), OPTS.get("google_client_secret", ""))

# ---------- Gatekeeper ----------

# Læse og kladder: frit.
FREE = {
    "Read", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite", "ToolSearch",
    "mcp__ha__get_state", "mcp__ha__list_states", "mcp__ha__search_states", "mcp__ha__calendar_events",
    # Google: læse mail og kalender og lave mailkladder. Der findes intet værktøj til at sende eller slette.
    "mcp__google__gmail_search", "mcp__google__gmail_read", "mcp__google__gmail_create_draft",
    "mcp__google__calendar_list_calendars", "mcp__google__calendar_list_events",
    "mcp__mem__recall", "mcp__mem__remember", "mcp__mem__list_grants",
    # Monitorering: at læse loggen og at trække nødstoppet må aldrig vente på godkendelse.
    "mcp__mon__activity", "mcp__mon__running_tasks", "mcp__mon__pull_kill_switch",
}
# Forbudt: aldrig, uanset grants.
FORBIDDEN_WORDS = ("trade", "order", "transfer", "payment", "password", "handel", "betal")
SUBAGENT_TOOLS = ("Task", "Agent")
# HA-domæner, hvor "Ja altid" ikke tilbydes: de spørger hver gang.
SENSITIVE_DOMAINS = {"lock", "alarm_control_panel", "cover", "homeassistant", "hassio", "script", "automation"}


def scope_of(tool: str, tool_input: dict) -> str:
    """Hvad en grant gælder for. For HA-services er det domænet, f.eks. 'light'."""
    if tool == "mcp__ha__call_service":
        return str(tool_input.get("domain", "?"))
    if tool == "mcp__google__calendar_create_event":
        return "google_kalender"
    return "*"

telegram_app: Application | None = None
pending: dict[str, asyncio.Future] = {}


def _decision(kind: str, reason: str = "") -> dict:
    out = {"hookEventName": "PreToolUse", "permissionDecision": kind}
    if reason:
        out["permissionDecisionReason"] = reason
    return {"hookSpecificOutput": out}


async def ask_martin(agent: str, tool: str, tool_input: dict, scope: str) -> str:
    """Sender en godkendelse til Telegram og venter op til 10 min. på svar."""
    key = uuid.uuid4().hex[:10]
    fut = asyncio.get_running_loop().create_future()
    pending[key] = fut
    scope_txt = f" ({scope})" if scope != "*" else ""
    text = (
        f"🔐 *{agent}* vil bruge `{tool}`{scope_txt}\n"
        f"```\n{json.dumps(tool_input, ensure_ascii=False, indent=1)[:800]}\n```"
    )
    row = [InlineKeyboardButton("Ja én gang", callback_data=f"{key}|once")]
    if scope not in SENSITIVE_DOMAINS:
        row.append(InlineKeyboardButton(f"Ja altid{scope_txt}", callback_data=f"{key}|always"))
    row.append(InlineKeyboardButton("Nej", callback_data=f"{key}|no"))
    buttons = InlineKeyboardMarkup([row])
    await telegram_app.bot.send_message(CHAT_ID, text, reply_markup=buttons, parse_mode="Markdown")
    try:
        return await asyncio.wait_for(fut, timeout=600)
    except asyncio.TimeoutError:
        return "no"
    finally:
        pending.pop(key, None)


async def kill_all(reason: str):
    """Kill switch: afbryd det der kører, afvis ventende godkendelser og giv Martin besked."""
    for fut in list(pending.values()):
        if not fut.done():
            fut.set_result("no")
    try:
        if client:
            await client.interrupt()
    except Exception as e:  # noqa: BLE001 – stoppet skal altid gennemføres
        db.log_event("system", "fejl", f"interrupt fejlede: {e}")
    if telegram_app:
        await telegram_app.bot.send_message(
            CHAT_ID, f"🛑 KILL SWITCH: al aktivitet er stoppet.\n{reason}\n\nSkriv /fortsaet for at genoptage."
        )


async def pre_tool(input_data, tool_use_id, context):
    tool = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {}) or {}
    agent = input_data.get("agent_type") or "assistent"

    # Kill switch slår alt andet: intet værktøj kører, mens den er aktiv.
    if db.is_killed():
        db.log_event(agent, "blokeret", f"{tool} (kill switch aktiv)")
        return _decision("deny", "Kill switch er aktiv. Stop arbejdet og vent på Martin.")

    if tool in SUBAGENT_TOOLS:
        sub = tool_input.get("subagent_type", "?")
        db.task_start(tool_use_id, sub, tool_input.get("description", ""))
        db.log_event(sub, "start", tool_input.get("description", ""))
        return _decision("allow")

    if any(w in tool.lower() for w in FORBIDDEN_WORDS):
        db.log_event(agent, "afvist", f"{tool} (forbudt)")
        return _decision("deny", "Forbudt handling: penge, handel og adgangskoder er aldrig tilladt.")

    scope = scope_of(tool, tool_input)
    if tool in FREE or (scope not in SENSITIVE_DOMAINS and db.has_grant(tool, scope)):
        db.log_event(agent, "værktøj", tool if scope == "*" else f"{tool} ({scope})")
        return _decision("allow")

    answer = await ask_martin(agent, tool, tool_input, scope)
    if answer == "always" and scope not in SENSITIVE_DOMAINS:
        db.add_grant(agent, tool, scope, "udfør", "Givet via Telegram")
    if answer in ("once", "always"):
        db.log_event(agent, "godkendt", f"{tool} ({answer})")
        return _decision("allow")
    db.log_event(agent, "afvist", tool)
    return _decision("deny", "Martin afviste handlingen eller svarede ikke.")


async def post_tool(input_data, tool_use_id, context):
    if input_data.get("tool_name") in SUBAGENT_TOOLS:
        db.task_end(tool_use_id)
        db.log_event(input_data.get("tool_input", {}).get("subagent_type", "?"), "færdig", "")
    return {}


# ---------- Telegram ----------

client: ClaudeSDKClient | None = None
lock = asyncio.Lock()


async def tg_send(text: str):
    """Send tekst til Martin på Telegram, delt i stykker under Telegrams grænse."""
    if not telegram_app or not text.strip():
        return
    for i in range(0, len(text), 4000):
        await telegram_app.bot.send_message(CHAT_ID, text[i:i + 4000])


async def _typing_loop():
    """Viser "skriver…" i Telegram, indtil opgaven stopper (Telegram fjerner den efter ~5 sek.)."""
    try:
        while True:
            await telegram_app.bot.send_chat_action(CHAT_ID, "typing")
            await asyncio.sleep(4)
    except asyncio.CancelledError:
        pass
    except Exception:  # noqa: BLE001 – en manglende "skriver…" må aldrig stoppe en opgave
        pass


async def run_query(text: str, source: str) -> str:
    """Kører én opgave hos assistenten.

    Hovedagentens tekst sendes til Telegram, i samme øjeblik den er skrevet (ikke først når
    hele opgaven, inkl. Monitorerings efterkontrol, er færdig). Subagenternes interne tekst
    sendes ikke. Returnerer hele svaret, så /api/chat kan give det videre til Claude.
    """
    if db.is_killed():
        return "🛑 Kill switch er aktiv. Skriv /fortsaet for at genoptage."
    async with lock:
        db.log_event("Martin", "besked" if source == "telegram" else f"besked via {source}", text)
        if source != "telegram":
            await tg_send(f"🗣 Via {source}: {text}")
        typing = asyncio.create_task(_typing_loop())
        parts: list[str] = []
        try:
            await client.query(text)
            async for msg in client.receive_response():
                if isinstance(msg, AssistantMessage) and msg.parent_tool_use_id is None:
                    chunk = "\n\n".join(b.text for b in msg.content if isinstance(b, TextBlock)).strip()
                    if chunk:
                        parts.append(chunk)
                        await tg_send(chunk)
                elif isinstance(msg, ResultMessage):
                    if not parts and msg.result:
                        parts.append(msg.result)
                        await tg_send(msg.result)
                    if msg.is_error:
                        db.log_event("system", "fejl", f"{msg.subtype}: {msg.errors}")
                    break
        except Exception as e:  # noqa: BLE001 – Martin skal altid have besked om fejl
            db.log_event("system", "fejl", repr(e))
            parts.append(f"⚠️ Fejl: {e}")
            await tg_send(f"⚠️ Fejl: {e}")
        finally:
            typing.cancel()
    return "\n\n".join(parts).strip() or "(intet svar)"


async def on_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != CHAT_ID or not update.message or not update.message.text:
        return
    if db.is_killed():
        await update.message.reply_text("🛑 Kill switch er aktiv. Skriv /fortsaet for at genoptage.")
        return
    await run_query(update.message.text, "telegram")


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    key, answer = q.data.split("|", 1)
    fut = pending.get(key)
    if fut and not fut.done():
        fut.set_result(answer)
    label = {"once": "✅ Godkendt én gang", "always": "✅ Godkendt altid (for dette område)", "no": "❌ Afvist"}[answer]
    await q.edit_message_text(f"{q.message.text}\n\n{label}")


async def cmd_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != CHAT_ID:
        return
    db.set_killed(True, "Martin", "Telegram /stop")
    await kill_all("Stoppet af dig via /stop.")


async def cmd_resume(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != CHAT_ID:
        return
    db.set_killed(False, "Martin", "Telegram /fortsaet")
    await update.message.reply_text("▶️ Genoptaget. Assistenten tager imod opgaver igen.")


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != CHAT_ID:
        return
    snap = db.snapshot()
    lines = ["🛑 Kill switch AKTIV" if snap["killed"] else "✅ Kører normalt"]
    lines += [f"• {t['agent']}: {t['description']}" for t in snap["running"]] or ["Ingen opgaver i gang."]
    await update.message.reply_text("\n".join(lines))


# ---------- Start ----------

async def main():
    global client, telegram_app
    db.init()
    os.makedirs("/data/work", exist_ok=True)

    options = ClaudeAgentOptions(
        system_prompt=PA_PROMPT,
        model=OPTS.get("model") or None,
        agents=build_agents(),
        mcp_servers={"ha": ha_server, "mem": mem_server, "mon": mon_server, "google": google_server},
        hooks={
            "PreToolUse": [HookMatcher(matcher=None, hooks=[pre_tool])],
            "PostToolUse": [HookMatcher(matcher=None, hooks=[post_tool])],
        },
        cwd="/data/work",
    )

    async with ClaudeSDKClient(options=options) as c:
        client = c
        # concurrent_updates: godkendelsesknapper skal kunne behandles, mens en besked stadig er i gang.
        telegram_app = (
            Application.builder().token(OPTS["telegram_token"]).concurrent_updates(True).build()
        )
        tools.on_kill = kill_all
        api.state.on_kill = kill_all
        api.state.chat = run_query
        telegram_app.add_handler(CommandHandler("stop", cmd_stop))
        telegram_app.add_handler(CommandHandler("fortsaet", cmd_resume))
        telegram_app.add_handler(CommandHandler("status", cmd_status))
        telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
        telegram_app.add_handler(CallbackQueryHandler(on_button))
        await telegram_app.initialize()
        await telegram_app.start()
        await telegram_app.updater.start_polling()
        db.log_event("system", "start", "Assistenten er startet")

        server = uvicorn.Server(uvicorn.Config(api, host="0.0.0.0", port=8099, log_level="warning"))
        await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
