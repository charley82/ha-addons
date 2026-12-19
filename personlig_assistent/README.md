# Personlig assistent – Home Assistant add-on (v0.5)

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

## Gmail og Google Kalender

Assistenten logger ind på din Google-konto med sin egen lille Google-app. Det sætter du op én gang:

1. Gå til [console.cloud.google.com](https://console.cloud.google.com), og opret et nyt projekt, f.eks. "MartinPA".
2. **APIs & Services → Library**: slå **Gmail API** og **Google Calendar API** til.
3. **Google Auth Platform → Branding** (OAuth consent screen): vælg *External*, giv appen et navn og din mail.
4. **Audience**: tryk **Publish app** (In production). Ellers udløber adgangen efter 7 dage. Appen skal ikke verificeres, når kun du bruger den; du ser bare en advarsel "Google hasn't verified this app" ved login, som du klikker forbi (Avanceret → Fortsæt).
5. **Clients → Create client**: type **Desktop app**. Kopiér *Client ID* og *Client secret*.
6. I HA: add-on'et → **Konfiguration** → udfyld `google_client_id` og `google_client_secret`, gem og genstart.
7. Åbn **Assistent** i sidebjælken → **Forbind Google**. Log ind og giv adgang. Til sidst viser browseren en fejlside på `localhost`; kopiér hele adressen fra adresselinjen ind i feltet på dashboardet, og tryk **Gem adgang**.

Adgangen gemmes i `/data/assistent.db` og kan fjernes igen med **Afbryd Google** på dashboardet.

| Værktøj | Regel |
|---|---|
| Søge og læse mail, læse kalendere (Google og HA) | Frit |
| Lave mailkladder | Frit, sendes aldrig |
| Oprette kalenderaftaler (uden deltagere) | Spørger på Telegram (område `google_kalender`) |
| Sende eller slette mail | Findes ikke |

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

Koblet på: Home Assistant (læse og styre, inkl. HA-kalendere), Gmail og Google Kalender, hukommelse, web-research og Telegram.
Mangler: GitHub, Saxo og Nordnet, Tomino. Rollerne findes allerede og siger selv til, når de mangler adgang.
