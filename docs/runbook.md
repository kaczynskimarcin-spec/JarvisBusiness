# Runbook DEV

Aktualny silnik i zasady kosztów opisuje [etap 2](stage2-engine.md),
a status integracji — [integracje](integrations.md). Płatna kampania wymaga osobnej
zgody właściciela w dashboardzie. Domyślny stos nadal MOCK, budżet zero.

## Sekrety i dostęp

`.env` zawiera losowe hasła PostgreSQL, klucz szyfrowania n8n i token lokalnego API.
Generatory zachowują istniejące, niepuste sekrety i uzupełniają brakujące. Zabezpiecz dostęp kontem Windows i BitLockerem;
DEV używa pliku, nie zewnętrznego vaulta. `.env` i kopie baz nigdy nie trafiają do Git.
Nie używaj `docker compose config` bez `--quiet` w raportach — wypisuje podstawione sekrety.
Kontenery z lokalnym dostępem do Docker Engine mogą odczytać zmienne środowiskowe.

API i n8n wiążą porty tylko do loopback. `N8N_SECURE_COOKIE=false` jest ustawieniem
lokalnego HTTP. Dostęp z telefonu wymaga osobnego, późniejszego wdrożenia z TLS/VPN.
Brak realnych kluczy API oraz internal network jest celowy. Harmonogramy nie są aktywowane.

## Diagnoza

- `docker compose ps` — oczekiwane API, worker, postgres i n8n healthy; migrate exited 0.
- `docker compose logs --tail 100 api worker` — logi strukturalne zawierają typ zdarzenia
  i identyfikator zadania, bez payloadu i treści wyjątku. Access log API jest wyłączony.
- `/health/ready` 503 — sprawdź stan postgres i wynik migracji.
- `docker compose run --rm migrate` — ponowienie migracji po usunięciu przyczyny błędu.
- `docker compose exec -T api alembic check` — wykrycie rozbieżności modeli i migracji.
- Worker unhealthy — sprawdź bazę i heartbeat, potem `docker compose restart worker`.
  Sam unhealthy nie powoduje restartu przez Docker. Nie resetuj jobów ręcznie:
  reaper odzyskuje wygasłe dzierżawy. Do 300 s timeout + 10 s grace + polling/backoff.
- n8n — `/healthz` dowodzi działania procesu, `/healthz/readiness` również gotowości DB.

Przy braku narzędzi w terminalu otwórz nowy terminal po uruchomieniu Docker Desktop.
`start.cmd` nie instaluje systemowych pakietów ani nie zmienia polityki PowerShell.

## Harmonogramy

Aktualny instalator wszystkich czterech nieaktywnych workflow i credential caller:
`python scripts/sync_n8n.py`. Trzy nowe harmonogramy wymagają zatwierdzonego budżetu
i decyzji API oraz osobnej aktywacji w n8n. Token owner nie trafia do n8n.

Repo zawiera `n8n/workflows/mock-health-schedule.json` z `active=false`. Import:

```powershell
docker compose exec -T n8n n8n import:workflow --input=/workflows/mock-health-schedule.json
```

Import jest idempotentny względem stałego ID. Harmonogram odpytuje wyłącznie
`http://api:8100/health/ready`; nie ma credentials ani płatnych node'ów. Pozostaw go
nieaktywnym do decyzji właściciela. Wykonanie `smoke.py` importuje go automatycznie.
JavaScript/Python Code nodes wymagają osobnego task runnera, którego nie wdrażamy
na tym etapie. Schedule i HTTP Request nie wymagają Code node ani AI Assistant.

## Kopia zapasowa

Wersja PostgreSQL jest przypięta; nie podnoś major version poprzez samą zmianę tagu.
Przed aktualizacją wykonaj dump i sprawdź odtwarzanie. Przykład bez przekierowania
binarnego przez stary PowerShell:

```powershell
New-Item -ItemType Directory -Force artifacts | Out-Null
docker compose stop worker api n8n
docker compose exec -T postgres pg_dump -U postgres -d jarvis -Fc -f /tmp/jarvis.dump
docker compose exec -T postgres pg_dump -U postgres -d n8n -Fc -f /tmp/n8n.dump
docker compose cp postgres:/tmp/jarvis.dump artifacts/jarvis.dump
docker compose cp postgres:/tmp/n8n.dump artifacts/n8n.dump
docker compose start api worker n8n
```

Osobno zachowaj zaszyfrowaną kopię `.env` (zwłaszcza `N8N_ENCRYPTION_KEY`) i wolumenu
`n8n_data` przy zatrzymanym n8n. Dump bazy nie zastępuje plików binary data w wolumenie.
Kopia ma zawierać wersję commita, PostgreSQL/n8n i lockfile. Nie wysyłaj backupów do repo.
Zatrzymanie workera jest łagodne i może potrwać do jego timeoutu.

## Odtwarzanie

Najpierw odtwórz na osobnym, izolowanym projekcie testowym i sprawdź wynik. Dla tej samej
wersji infrastruktury: uruchom świeżą bazę z tymi samymi rolami, zatrzymaj API/worker/n8n,
skopiuj dump przez `docker compose cp`, a potem `pg_restore -U postgres -d jarvis
--clean --if-exists /tmp/jarvis.dump` i analogicznie dla n8n. Restore nadpisuje dane docelowe:
sprawdź nazwę projektu i bazę przed wykonaniem. Odtwórz `.env` i n8n_data, wykonaj
migracje do wymaganej wersji, uruchom usługi i zweryfikuj readiness oraz próbne zadanie.
Procedura restore jest instrukcją; osobny restore drill nie stanowi testu odtworzenia
kontenerów wykonywanego przez smoke.py. Wynik ewentualnego drill zapisuj w raporcie.

## Aktualizacja zależności

Zmień świadomie `requirements*.in`, zweryfikuj metadane PyPI i obrazy, użyj
`pip-tools==7.7.0`: `python -m piptools compile --strip-extras --generate-hashes
--output-file requirements.txt requirements.in`, analogicznie dev. Nie edytuj hashy ręcznie.
Uruchom testy na rzeczywistym PostgreSQL i pełny smoke. Zapisz logiczny commit i push
dopiero po potwierdzeniu prywatności repo.

## Odświeżenie cen modeli

1. Porównaj `config/models.json` z [cennikiem OpenAI](https://developers.openai.com/api/docs/pricing)
   (Standard, krótki kontekst). OpenAI nie podaje daty ważności: `price_valid_until`
   to nasz termin ponownej kontroli, zwykle dwa tygodnie. Po nim płatne zadania są blokowane.
2. Wdróż nową wersję, potem uruchom `.\.venv\Scripts\python.exe -m scripts.refresh_prices`.
   Skrypt aktualizuje ceny istniejących tras przez API właściciela i nie włącza żadnej z nich.
