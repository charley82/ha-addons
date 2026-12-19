# Personlig assistent – Home Assistant add-on (v0.4)

Martins personlige assistent. Du skriver til den på Telegram. Den uddelegerer opgaver til 13 roller, inkl. Monitorering, beder om lov på Telegram før den handler, og viser i HA's sidebjælke, hvem der arbejder på hvad.

## Det skal du bruge

- **Anthropic API-nøgle** fra console.anthropic.com. Det er forbrugsbetaling og ikke det samme som dit Claude-abonnement.
- **En Telegram-bot.** Skriv til @BotFather, vælg `/newbot`, og gem det token, du får.
- **Dit Telegram chat-id.** Skriv til @userinfobot, så svarer den med dit id.

## Installation

1. Tilføj repoet `https://github.com/charley82/ha-addons` under Indstillinger → Apps → ⋮ → Repositories.
2. Installér **Personlig assistent**.
3. Udfyld `anthropic_api_key`, `telegram_token` og `telegram_chat_id` under **Konfiguration**, og start add-on'et.
4. Skriv "hej" til din bot på Telegram.

## Tal med assistenten via Claude

`POST /api/chat` med `{"message": "..."}` (via HA Ingress, kræver HA-login) sender en opgave til assistenten og returnerer svaret. Claude bruger det gennem connectoren "Home Assistant Martin", så Martin kan tale med Claude, og Claude taler med assistenten. Alt spejles til Telegram. Godkendelser går kun til Martin på Telegram.

## Kill switch

`/stop` på Telegram, den røde knap på dashboardet eller rollen Monitorering ved fare stopper al aktivitet. Kun du kan genoptage med `/fortsaet` eller knappen. `/status` viser, hvem der arbejder.

## Sådan virker adgangen

| Niveau | Eksempler | Regel |
|---|---|---|
| Læse | HA-tilstande, filer, web | Frit |
| Kladder | Hukommelse, forslag | Frit |
| Udføre | `call_service` i HA | Spørger på Telegram: Ja én gang / Ja altid / Nej |
| Forbudt | Penge, handel, adgangskoder | Altid afvist |

"Ja altid" gemmes som en grant i `/data/assistent.db`. Databasen kommer med i HA-backuppen til Synology.

## Status

Koblet på: Home Assistant (læse og styre), hukommelse, web-research og Telegram.
Mangler: Gmail og Kalender, GitHub, Saxo og Nordnet, Tomino. Rollerne findes allerede og siger selv til, når de mangler adgang.
