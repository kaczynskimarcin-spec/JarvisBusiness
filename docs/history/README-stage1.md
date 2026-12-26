> Archiwum sprzed cleanupu 26.12.2026. Stany, limity i zgody opisują
> historyczne kontrole. Aktualny stan: [MASTERMIND](../MASTERMIND.md).

# JARVIS Business

Archiwalny opis etapu 1. Aktualny stan opisuje [README](../../README.md)
i [raport etapu 2 oraz zespołu](../acceptance-stage2-and-team.md).

Fundament DEV dla przyszłego systemu agentów. Etap 1 obsługuje wyłącznie `mock.echo`:
nie wymaga klucza OpenAI, nie wykonuje płatnych zapytań i nie publikuje produktów.

## Uruchomienie na Windows

Wymagany uruchomiony Docker Desktop z kontenerami Linux i Docker Compose v2 lub nowszym.
Python na hoście jest potrzebny tylko do pracy nad kodem oraz dodatkowego testu akceptacyjnego.

```powershell
git clone https://github.com/kaczynskimarcin-spec/JarvisBusiness.git
cd JarvisBusiness
.\start.cmd
```

Skrypt tworzy losowe sekrety w ignorowanym `.env`, sprawdza Docker i porty, buduje obraz,
czeka na PostgreSQL, wykonuje migracje i uruchamia API, worker i n8n. Kolejne uruchomienia
zachowują sekrety. `start.cmd` stosuje politykę PowerShell wyłącznie do procesu skryptu;
nie zmienia ustawień systemowych. Dla Linux/macOS: `python scripts/init_env.py`, następnie
`docker compose up -d --build --wait --wait-timeout 240`.

| Usługa | Adres / dostęp |
|---|---|
| FastAPI / Swagger | http://localhost:8100/docs |
| Liveness | http://localhost:8100/health/live |
| Readiness bazy i migracji | http://localhost:8100/health/ready |
| n8n | http://localhost:5688 |
| PostgreSQL | wyłącznie sieć Docker, `postgres:5432` |

n8n przy pierwszym wejściu pokazuje standardowe tworzenie lokalnego konta właściciela.
Hasło do tego konta wybiera właściciel w UI; nie jest to hasło PostgreSQL. Rejestracja
usługi cloud ani klucz API nie są potrzebne. Skrypty nie tworzą konta z narzuconym hasłem.

## Pierwsze zadanie

```powershell
$tokenLine = Get-Content .env | Where-Object { $_ -like 'JARVIS_API_TOKEN=*' }
$token = $tokenLine.Split('=', 2)[1]
$headers = @{ Authorization = "Bearer $token"; 'Idempotency-Key' = [guid]::NewGuid().ToString() }
$body = @{ payload = @{ text = 'Hello JARVIS' } } | ConvertTo-Json
$job = Invoke-RestMethod http://localhost:8100/v1/jobs -Method Post -Headers $headers -ContentType 'application/json' -Body $body
Invoke-RestMethod "http://localhost:8100/v1/jobs/$($job.id)" -Headers $headers
```

Po krótkiej chwili status zmieni się na `succeeded`, a `result.text` zawiera tekst wejściowy.
Historia jest dostępna pod `/v1/jobs/{id}/runs`, audyt pod `/audit`, koszty pod `/costs`.
Każdy z tych endpointów wymaga Bearer tokena. Ten sam `Idempotency-Key` i body zwracają
to samo zadanie (HTTP 200); inny body z tym samym kluczem zwraca HTTP 409.

Wyłącznie do testów awarii: `payload.delay_ms`, `payload.fail_until_attempt`,
`timeout_seconds` (0.2–300), `max_attempts` (1–10). Timeout obejmuje start procesu.

## Testy

```powershell
.\start.cmd -Test
```

Lub osobno:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1
```

Testy uruchamiają izolowany PostgreSQL `jarvis_test` w osobnej sieci i pamięci tmpfs.
Sprawdzają migrację w górę/w dół, zgodność modeli, API, konkurencję, retry, fencing,
rollback i idempotencję. Nie czyszczą bazy DEV. Żądanie testów na bazie o innej nazwie
kończy się błędem. Bez bazy testy integracyjne są jawnie pomijane.

Praca nad kodem na hoście:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff check app tests migrations scripts
.\.venv\Scripts\python.exe -m pytest -q -m 'not integration'
.\.venv\Scripts\python.exe scripts/smoke.py
```

`smoke.py` wykonuje rzeczywisty test stosu DEV: tworzy wyłącznie zadania mock, skaluje
worker do dwóch kontenerów, zabija worker, importuje nieaktywny workflow, zatrzymuje
i odtwarza kontenery **bez usuwania wolumenów**. Zapisuje `artifacts/smoke.json`.
Uruchamiaj go, gdy nie potrzebujesz nieprzerwanej dostępności lokalnego JARVIS.

## Obsługa

```powershell
docker compose ps
docker compose logs --tail 100 api worker
docker compose stop
docker compose up -d --wait
docker compose exec -T api alembic current
docker compose exec -T api alembic check
```

`docker compose down` zachowuje dane w nazwanych wolumenach. `down -v` usuwa je —
nie jest używane w skryptach. Kopie zapasowe i odtwarzanie opisano w [runbooku](../runbook.md).
Nie zmieniaj haseł w `.env` po inicjalizacji bazy bez odpowiadającego `ALTER ROLE`.

## Struktura

```text
app/                  konfiguracja, API, kolejka, worker, provider mock i modele
migrations/           wersjonowany schemat Alembic
docker/postgres/      inicjalizacja oddzielnych ról i baz JARVIS/n8n
n8n/workflows/        wyłączony przykładowy harmonogram health check
scripts/              start, testy, generowanie sekretów, test całego stosu
tests/                testy jednostkowe, API, transakcji i PostgreSQL
docs/                 specyfikacja, architektura, decyzje, runbook, raport
.github/workflows/    CI z rzeczywistym PostgreSQL
compose.yaml          izolowany projekt jarvisbusiness
requirements*.txt     dokładne zależności wraz z hashami
```

Projekt jest przeznaczony do lokalnego DEV. Dashboard, realni providerzy, budżety płatnych
wywołań, agentowe reguły akceptacji i wdrożenie na PC należą do kolejnych etapów.
Szczegóły: [architektura](../architecture.md), [decyzje](../decisions.md),
[dalszy rozwój](../roadmap.md), [specyfikacja](../JARVIS_AGENT_SPEC_v0.1.md).
