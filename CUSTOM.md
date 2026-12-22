# Kleerkast: onze eigen laag op Wardrowbe

Deze repo is het open source project [Wardrowbe](https://github.com/Anyesh/wardrowbe) (de
**kern**) met onze eigen functies ernaast. De kern blijft zo goed als ongewijzigd, zodat updates
van het origineel overgenomen kunnen worden zonder onze functies te breken.

## Hoe het in elkaar zit

| Laag | Waar | Regel |
| --- | --- | --- |
| Kern | alles buiten de mappen hieronder | niet aanpassen, behalve een stekker |
| Stekkers | een paar regels in kernbestanden die `plugs` of `custom` aanroepen | één of twee regels per plek, geen logica |
| Tussenstuk | `backend/app/custom/core.py` | het enige bestand dat kerncode importeert |
| Modules | `backend/app/custom/modules/<functie>/` | één map per functie |
| Schermen | `frontend/components/custom/`, `frontend/lib/custom/`, `frontend/public/custom/` | eigen pagina's in `frontend/app/dashboard/<naam>/` |
| Teksten | `frontend/messages/<taal>/custom.json` | nooit in de tekstbestanden van de kern |
| Tests | `backend/tests/custom/`, `frontend/tests/custom/` | elke functie heeft er |
| Home Assistant | `smart_wardrowbe/`, `repository.yaml` | volledig van ons |

Wat er nu in zit: productfoto's met Gemini, de profielkiezer voor het gezin, Nederlands, het
eigen icoon, en aanmelden op elk adres (thuis en via Tailscale).

Staat een functie uit, dan gedraagt de kern zich exact zoals het origineel. Daarom slagen de
tests van de kern ongewijzigd (één uitzondering: een test die het aantal talen telt).

## Een functie toevoegen

1. Maak `backend/app/custom/modules/<functie>/` met een `MODULE = CustomModule(...)`. Alle
   onderdelen staan beschreven in `backend/app/custom/module.py`: eigen adressen in de API
   (`router`), achtergrondtaken (`worker_functions`, `worker_cron_jobs`, `image_functions`), en
   haken op bestaande taken (`wraps`).
2. Zet de module in de lijst in `backend/app/custom/modules/__init__.py`.
3. Iets nodig uit de kern? Voeg een functie toe aan `core.py` en gebruik die.
4. Eigen gegevens bewaren? Tabellen op `CustomBase` (`backend/app/custom/database.py`), met een
   naam die begint met `custom_`, en een migratie:
   `alembic -c custom_alembic.ini revision -m "..."`. Die geschiedenis staat los van de kern.
5. Een eigen scherm? Maak `frontend/app/dashboard/<naam>/page.tsx` en zet het in `CUSTOM_PAGES`
   in `frontend/lib/custom/navigation.ts`. De tekst komt onder `nav` in elke `custom.json`.
6. Schrijf tests in `tests/custom/`. Die beslissen of een latere update veilig is.

## Een update van het origineel overnemen

```bash
git remote add upstream https://github.com/Anyesh/wardrowbe   # één keer
git fetch upstream
git switch -c update main
git merge upstream/main
```

Botst een kernbestand? Neem de versie van het origineel en zet onze regel terug.
`backend/tests/custom/test_plugs.py` en `frontend/tests/custom/plugs.test.ts` bevatten elke
stekker letterlijk, en falen zolang er een ontbreekt. Alleen als de kern iets hernoemd of
herbouwd heeft, moet `core.py` mee.

Daarna, allemaal verplicht:

```bash
cd backend  && ruff check . && ruff format --check . && pytest      # Postgres en Redis nodig
cd frontend && npm run vocab:gen && npx tsc --noEmit && npm run i18n:check && npx vitest run && npm run build
```

- `i18n:check` toont welke nieuwe teksten nog Nederlands nodig hebben. Tot dan toont de app Engels.
- Nieuwe Python-pakketten? Maak `smart_wardrowbe/constraints.txt` opnieuw met de geteste versies:
  `uv pip compile --python-version 3.11 backend/requirements.txt backend/requirements-extras.txt`.
- Probeer de overstap op een kopie van een bestaande database, niet alleen op een lege.

## Vrijgeven

Home Assistant bouwt de tak `kleerkast-v<versie>`, niet wat er op `main` staat. Zo'n versietak
wijzigt nooit meer; een verbetering krijgt een nieuw nummer. Pas dus als alles slaagt:

1. Zet de nieuwe versie in `smart_wardrowbe/config.yaml` en beschrijf ze in
   `smart_wardrowbe/CHANGELOG.md`.
2. Push eerst de versietak en dan pas `main`, want `main` is wat Home Assistant als nieuwe versie
   ziet: `git push origin main:refs/heads/kleerkast-v0.2.0 && git push origin main`.

Loopt het toch mis, zet dan in Home Assistant de back-up van voor de update terug.
