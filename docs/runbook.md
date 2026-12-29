# Runbook DEV

Płatna kampania wymaga osobnej zgody właściciela w panelu. Domyślny stos działa bez kosztów.

## Sekrety i dostęp

`.env` zawiera losowe hasła PostgreSQL i token lokalnego API.
Generatory zachowują istniejące, niepuste sekrety i uzupełniają brakujące. Zabezpiecz dostęp kontem Windows i BitLockerem;
DEV używa pliku, nie zewnętrznego vaulta. `.env` i kopie baz nigdy nie trafiają do Git.
Nie używaj `docker compose config` bez `--quiet` w raportach - wypisuje podstawione sekrety.
Kontenery z lokalnym dostępem do Docker Engine mogą odczytać zmienne środowiskowe.

API działa tylko na tym komputerze (loopback). Dostęp z telefonu wymaga osobnego wdrożenia z TLS/VPN.

## Diagnoza

- `docker compose ps` - oczekiwane API, worker, postgres healthy; migrate exited 0.
- `docker compose logs --tail 100 api worker` - logi strukturalne zawierają typ zdarzenia
  i identyfikator zadania, bez payloadu i treści wyjątku. Access log API jest wyłączony.
- `/health/ready` 503 - sprawdź stan postgres i wynik migracji.
- `docker compose run --rm migrate` - ponowienie migracji po usunięciu przyczyny błędu.
- `docker compose exec -T api alembic check` - wykrycie rozbieżności modeli i migracji.
- Worker unhealthy - sprawdź bazę i heartbeat, potem `docker compose restart worker`.
  Sam unhealthy nie powoduje restartu przez Docker. Nie resetuj jobów ręcznie:
  reaper odzyskuje wygasłe dzierżawy. Do 1800 s timeout + 10 s grace + polling/backoff.

Przy braku narzędzi w terminalu otwórz nowy terminal po uruchomieniu Docker Desktop.
`start.cmd` nie instaluje systemowych pakietów ani nie zmienia polityki PowerShell.

## Testy

`python scripts/full_test.py` sprawdza ostatni commit: styl kodu, wszystkie testy w sześciu
równoległych częściach i panel w przeglądarce. Test, który nie przeszedł, powtarza raz osobno.
Wynik zapisuje w `TEST_REPORT.md`. Nie rusza systemu DEV i nie startuje w trakcie kampanii
ani przy niezapisanych zmianach. Dopisany fragment nazwy uruchamia tylko pasujące testy.

`scripts/test.ps1` buduje obraz testowy i uruchamia testy na izolowanej bazie `jarvis_test`.
Panel: `npm ci --ignore-scripts`, `npm run build`, `npm run test:e2e` w `frontend/`, na osobnym
stosie testowym z `JARVIS_E2E_TOKEN`. `python scripts/backup_restore.py` sprawdza kopię
i odtwarzanie na sztucznych danych.

## Kopia zapasowa

Wersja PostgreSQL jest przypięta; nie podnoś major version poprzez samą zmianę tagu.
Przed aktualizacją wykonaj dump i sprawdź odtwarzanie. Przykład bez przekierowania
binarnego przez stary PowerShell:

```powershell
New-Item -ItemType Directory -Force artifacts | Out-Null
docker compose stop worker api
docker compose exec -T postgres pg_dump -U postgres -d jarvis -Fc -f /tmp/jarvis.dump
docker compose cp postgres:/tmp/jarvis.dump artifacts/jarvis.dump
docker compose start api worker
```

Osobno zachowaj zaszyfrowaną kopię `.env`.
Kopia ma zawierać wersję commita, PostgreSQL i lockfile. Nie wysyłaj backupów do repo.
Zatrzymanie workera jest łagodne i może potrwać do jego timeoutu.

## Odtwarzanie

Najpierw odtwórz na osobnym, izolowanym projekcie testowym i sprawdź wynik. Dla tej samej
wersji infrastruktury: uruchom świeżą bazę z tymi samymi rolami, zatrzymaj API/worker,
skopiuj dump przez `docker compose cp`, a potem `pg_restore -U postgres -d jarvis
--clean --if-exists /tmp/jarvis.dump`. Restore nadpisuje dane docelowe:
sprawdź nazwę projektu i bazę przed wykonaniem. Odtwórz `.env`, wykonaj
migracje do wymaganej wersji, uruchom usługi i zweryfikuj readiness oraz próbne zadanie.

## Aktualizacja zależności

Zmień świadomie `requirements/*.in`, zweryfikuj metadane PyPI i obrazy, użyj
`pip-tools==7.7.0`: `python -m piptools compile --strip-extras --generate-hashes
--output-file requirements.txt requirements.in` w folderze `requirements/`, analogicznie dev. Nie edytuj hashy ręcznie.
Uruchom testy na rzeczywistym PostgreSQL. Zapisz logiczny commit i push
dopiero po potwierdzeniu prywatności repo.

## Odświeżenie cen modeli

1. Porównaj `config/models.json` z [cennikiem OpenAI](https://developers.openai.com/api/docs/pricing)
   (Standard, krótki kontekst). OpenAI nie podaje daty ważności: `price_valid_until`
   to nasz termin ponownej kontroli, zwykle dwa tygodnie. Po nim płatne zadania są blokowane.
2. Wdróż nową wersję, potem uruchom `.\.venv\Scripts\python.exe -m scripts.refresh_prices`.
   Skrypt aktualizuje ceny istniejących tras przez API właściciela i nie włącza żadnej z nich.

## Nowa wersja instrukcji agentów

Po wdrożeniu zmian w `prompts/` lub `app/prompt_bundle.py`: `python -m scripts.sync_agent_prompts
--activate --activation-reason "..."`. Skrypt używa tokena właściciela z `.env`.
