# Idéer & backlog — MX Fantasy

Öppna grejer och beslut som väntar. **Klart tas bort** — historik i git och `docs/REFACTOR.md`.

## Var idéerna bor

| Fil | Vad |
|-----|-----|
| **`IDEAS.md`** (den här) | MX Fantasy **i det här repot** — uppdelat per serie/område nedan. |
| **`IDEAS-KANALHUGGET.md`** | **Kanalhugget** — **fiske**-content (kanal, abborre, kust). **Inte MX Fantasy.** Ligger här tillfälligt; inget deploy på mx-fantasy.se. |

Säg *”lägg till i idélistan: …”* + vilken sektion (t.ex. MXSM, plattform), eller *”uppdatera idélistan”*. Filen **behöver inte pushas** om du bara antecknar lokalt.

**Sanity prod (säsong):** AMA 2026 arkiverat · tippa/highscore pekar på **2027** · SX öppnar ~100 dagar före Anaheim 1 · bekräfta **2027-priser** + **national numbers** på prod om siffror ska synas överallt.

---

## Plattform & gemensamt

| Idé | Kommentar |
|-----|-----------|
| **PWA-banner bara på mobil** | Inte beslutat — desktop ser “Installera” i Chrome. |
| **Light mode** | Uppskjutet — mörk UI by design. |
| **Refactor** | Nästa skiva → `docs/REFACTOR.md`. Ny feature: `services/` + blueprint, inte mer monolit. |
| **Sticky race-strip mobil** | Valfritt. |
| **`www` / Search Console** | Backup-verifiering. |
| **Tidrapport serverlagring** | Idag localStorage-utkast. |

---

## AMA · Supercross · Motocross · säsongsteam

| Läge / idé | Kommentar |
|------------|-----------|
| **2027-kalender** | Seedas vid boot (`ensure_ama_2027_calendar`). |
| **Picks-lock** | SX **100 dagar** före series start (`picks_lock.py`). |
| **Säsongsteam promo** | På (`SEASON_TEAM_PROMO_LIVE`). |
| **Säsongsteam Combined** | **Av** — flip `SEASON_TEAM_COMBINED_LIVE` när total highscore = tippa + lag. |
| **SMX overlay nästa säsong** | `official_smx_2026.py` — mindre manuell lista om SX+MX-import räcker. |

---

## SMX

| Idé | Kommentar |
|-----|-----------|
| **Spelarpoäng 1×/2×/3×** | **Beslut 2026:** 1× hela säsongen i tippa. Inför 2027: produktbeslut innan kod. Tävlings-multiplikator i kalender kvar som idag. |

*Playoffs 2026 (referens): Columbus · Carson · Ridgedale — trackmaps/posters på plats.*

---

## WSX

| Idé | Kommentar |
|-----|-----------|
| **Trackmaps** | Dedikerade WSX-filer saknas ofta; story-hype finns. AMA/SMX/MXGP 2027-kartor under `static/trackmaps/`. |

---

## MXGP

**Läge:** Scaffold + admin-test · `MXGP_PUBLIC_PLAY=False`.

| Kvar innan publik |
|-------------------|
| `MXGP_PUBLIC_PLAY` |
| Kalender final (FIM 2027) |
| Trackmaps TBA-banor |
| Resultatimport / entry per GP |
| Copy, manual, reminders |
| Soft launch (tippa → resultat → LB + mina poäng) |

---

## MXON

**Läge:** Egen tippa-schema (nation/klass) · ingår i SEO `/tippa-mxon` · AMA-arkiv rör inte MXON-poäng.

| Idé | Kommentar |
|-----|-----------|
| *(inga öppna i filen just nu)* | Lägg race-specifika önskemål här vid behov. |

---

## MXSM

**Läge:** Tippa, Orbits, HS, LB, mina poäng, admin-test i kod · prod = UC 2027 + seriekort · **publik tippa av** · boot kör hela scaffold (deploy-gate saknas).

| Kvar innan publik |
|-------------------|
| **Deploy-gate** — kör inte full 2026-sandbox / admin-test-race på Render; bara UC 2027 (+ ev. 2027 roster) |
| `MXSM_PUBLIC_PLAY=True` |
| Soft launch-check |
| Roster-brands (CSV/DB-luckor) |
| Copy / manual / SEO (ev. `/tippa-mxsm`) |
| Hero-foto (ersätt flagga) |
| **Senare:** mini-säsongsteam, derby, underdog-chip, hemmabaneboost, klubbligor |

**V1:** Topp 6 MX1 + MX2 (+ HS), U17 via `tippa_classes`. Heats påverkar inte tipppoäng.

---

## Paris SX

**Läge:** `PARIS_PUBLIC_PLAY=True` · helg med `phase` (lör/sön) · idempotent seed `paris_fantasy.py`.

| Idé | Kommentar |
|-----|-----------|
| *(inga öppna i filen just nu)* | Startlista/tider/remount — underhåll inför event via seed + ev. prod-sync (se series playbook). |

---

## Motoaction (jobbverktyg i samma repo)

| Idé | Kommentar |
|-----|-----------|
| **Kundmail MIVV** | Ev. utan sympathy-rad i MIVV-avslut — verifiera copy. |

Kundmail i övrigt: mallar i `static/kundmail.js` — *stryk artikel och skicka övriga* (slut/inkommer) nov 2026.

---

## Admin & produkt (MX Fantasy)

**Beslut okt 2026:** Nuvarande admin-översikt räcker till första AMA 2027-raceveckorna.

| # | Idé | Prioritet | Kommentar |
|---|-----|-----------|-----------|
| A1 | Racevecka / drift | Hög (säsong) | Checklista nästa event från DB + samma logik som Picks. |
| A2 | Aktiva serier nu | Medel | Live-serie, nästa datum, anomalier. |
| A3 | Picks-trend | Medel | Sparkline 24–48 h (`created_at` på picks). |
| A4 | Ligor (djupare) | Låg | Ensamma ligor, största, nya/vecka. |
| A5 | Datakvalitet | Låg / försäsong | Bild, trackmap, `start_time`. |
| A6 | Besök Fas 2 | Uppskjuten | Path, referrer, session. |
| A7 | Wizard avhopp | Låg | Steg-events race_picks. |
| A8 | Extern analytics | Valbar | Plausible/Umami. |
| A9 | Live raceday | Nice | UV/timme eller KPI-refresh. |

**När:** A1–A3 när första riktiga 2027-raceveckan känns.

---

*Senast strukturerad om: nov 2026 (per-projekt; Kanalhugget = fiske, egen fil).*