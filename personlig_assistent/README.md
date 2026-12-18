# Personlig assistent – Home Assistant add-on (v0.1)

Martins personlige assistent. Du skriver til den på Telegram. Den uddelegerer opgaver til 12 roller, beder om lov på Telegram før den handler, og viser i HA's sidebjælke, hvem der arbejder på hvad.

## Det skal du bruge

- **Anthropic API-nøgle** fra console.anthropic.com. Det er forbrugsbetaling og ikke det samme som dit Claude-abonnement.
- **En Telegram-bot.** Skriv til @BotFather, vælg `/newbot`, og gem det token, du får.
- **Dit Telegram chat-id.** Skriv til @userinfobot, så svarer den med dit id.

## Installation (lokalt add-on)

1. Kopiér mappen `personlig_assistent` til `/addons/` på HA-maskinen, f.eks. med Samba- eller SSH-add-on'et.
2. Gå til **Indstillinger → Add-ons → Add-on-butik**, vælg **⋮ → Søg efter opdateringer**, og find **Personlig assistent** under "Lokale add-ons".
3. Installér add-on'et. Bygningen tager et par minutter første gang.
4. Udfyld `anthropic_api_key`, `telegram_token` og `telegram_chat_id` under **Konfiguration**.
5. Start add-on'et. Slå **Vis i sidebjælke** til.
6. Skriv "hej" til din bot på Telegram.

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
