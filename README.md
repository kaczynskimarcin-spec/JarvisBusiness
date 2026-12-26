# JARVIS Business

Lokalny system agentów z trwałą kolejką, kontrolą kosztów, zatwierdzaniem decyzji
i responsywnym dashboardem React/TypeScript. Domyślnie działa bezpłatnie w **MOCK**.
Nie publikuje produktów, nie kupuje usług i nie wykonuje płatnego API bez odrębnej zgody.

## Uruchomienie

Wymagany Docker Desktop z kontenerami Linux i Compose v2 lub nowszym:

```powershell
.\start.cmd
```

- Dashboard: http://localhost:8100/
- Swagger: http://localhost:8100/docs
- Readiness: http://localhost:8100/health/ready
- n8n: http://localhost:5688/
- PostgreSQL: wyłącznie wewnątrz Docker, bez portu hosta.

Skrypt tworzy brakujące losowe sekrety w ignorowanym `.env`, zachowuje istniejące,
wykonuje migrację i idempotentną instalację zespołu. Backend i frontend korzystają
z jednego originu. ResolveAI pozostaje osobnym projektem, siecią i wolumenami.

Dashboard wymaga `JARVIS_API_TOKEN`. Do zatwierdzania decyzji i zmian konfiguracji
potrzebny jest dodatkowo `JARVIS_OWNER_TOKEN`. Oba są w lokalnym `.env`; nie kopiuj
ich do repo ani czatu. Dashboard przechowuje tokeny wyłącznie w pamięci karty.
Token właściciela nie jest przekazywany do workera ani n8n. Konto właściciela samego
n8n tworzy się w jego standardowym interfejsie pierwszego uruchomienia.

## Co działa

Zaakceptowana strategia: **100 nisz → 10 analiz → 3 dopracowane produkty**, przede
wszystkim użytkowe 3D, szablony, automatyzacje i zasoby fotograficzne na globalny rynek
anglojęzyczny. Dobór nisz/platform należy do agentów i opiera się na danych. Publikację,
budżet i strategiczne zmiany zatwierdza właściciel. Profil znajduje się w
[`config/business_strategy.json`](config/business_strategy.json); [opis strategii i wdrożenia](docs/team-workflow.md).
Lejek i adaptery produkcyjne korzystają ze wspólnej kolejki i limitów kampanii.
Dostępność narzędzi jest sprawdzana w środowisku wykonania.

- Dziewięć ról z osobnymi kontraktami, instrukcjami i trwałą pamięcią: Manager,
  Independent Reviewer, Market Research, Financial Analyst, Product Creator,
  Quality, Marketing, Performance i Learning.
- Adaptacyjny graf zadań: Manager planuje i deleguje, agenci uzupełniają dowody,
  oceniają okazje niezależnie oraz tworzą i poprawiają produkt w zatwierdzonym zakresie.
- Rejestry agentów, modeli i niezmiennych instrukcji; aktywacja i rollback przez decyzje.
- Atomowe rezerwacje USD dla systemu/agenta/zadania, rozliczenie rzeczywistych tokenów
  według przypiętego cennika i zatrzymanie niepewnego kosztu po awarii.
- Rzeczywisty bezpłatny search HN/Algolia, cache i deduplikacja oraz import danych
  właściciela. Dyskusje są oznaczone jako dyskusje, nie sprzedaż. Ranking pozostaje
  nieokreślony, gdy brak porównywalnych dowodów popytu.
- Deterministyczna ekonomika i KPI; brakujące koszty pozostają nieznane.
- Product Engine: deklaratywne projekty, Blender/OpenSCAD/CadQuery, HTML, XLSX,
  PDF/SVG i n8n; wersje, manifest, pliki do pobrania i niezależne QA.
- Dashboard: sterowanie kampaniami, jawne retry, kosz i przywracanie produktów/kampanii.
- Learning tworzy kandydatów i minimum 20 par porównawczych. Ewaluacja mock nie może
  stanowić dowodu poprawy ani dopuścić aktywacji.
- Oficjalny SDK OpenAI ze structured outputs, odmowami, błędami i tokenami; bez retry SDK.
  Adapter obrazów i opcjonalny adapter Ollama są przygotowane, lecz nieaktywne.

MOCK testuje przepływ oprogramowania. Nie stanowi rzeczywistej oceny rynku, wizualnego
QA ani eksperymentu sprzedażowego. Poprawny plik nie dowodzi przydatności produktu,
ergonomii ani popytu. Wymagane kryteria bez dostępnej metody weryfikacji pozostają jawne.

## Pierwszy eksperyment

Widok **Centrum operacyjne** zawiera interaktywną mapę agentów, dziennik zdarzeń,
panel szczegółów, porównanie ocen i sterowanie procesami. Animacje wynikają z audytu
backendu. [Obsługa centrum zarządzania](docs/command-center.md) opisuje telemetrię,
uprawnienia oraz rozdzielenie wyników Mock i rzeczywistej kampanii.

Kampanię tworzysz i obsługujesz w dashboardzie. API udostępnia akcje właściwe dla
jej stanu: start, wstrzymanie, zatrzymanie i przygotowanie retry. Publikacja i koszty
wymagają odpowiednich zgód. Wygasła zgoda lub historyczna wycena nie uruchamia nowego
przebiegu. Ukończone wyniki i rozliczenia pozostają po zatrzymaniu i usunięciu do kosza.

[MASTERMIND](docs/MASTERMIND.md) opisuje aktualny stan, ograniczenia i następne kroki.
Pełny rzeczywisty E2E oraz jakość biznesowego produktu nie są jeszcze potwierdzone.

W dashboardzie otwórz **Przepływy pracy**, podaj temat i kilka nisz. Domyślnie użyte
zostaną zapisane źródła i mock. Źródła publiczne można zebrać wcześniej w widoku
**Research i źródła** jako właściciel. Założenia finansowe są opcjonalne: ich brak
zwraca `insufficient_data`, a nie ukryte zera.

Manager i Reviewer otrzymują identyczny pakiet danych i oddzielne instrukcje. Pierwsza
ocena Reviewera nie zawiera rekomendacji Managera. Po zatwierdzeniu prototypu powstaje
plik i raport QA; ZIP pobiera się z widoku eksperymentu. Marketing tworzy wyłącznie
szkic. Własne wyniki i feedback można dołączyć do parametrów; import wymaga właściciela.

## Testy

```powershell
.\start.cmd -Test
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/team_smoke.py
.\.venv\Scripts\python.exe scripts/smoke.py
.\.venv\Scripts\python.exe scripts/backup_restore.py
```

`team_smoke.py` wykonuje rzeczywisty przepływ API/worker z **symulowanym AI**, akceptuje
wyłącznie testowy prototyp offline, sprawdza niezależność wejść i rzeczywisty ZIP.
`smoke.py` sprawdza zgodność etapu 1, dwa workery, retry, timeout, SIGKILL i trwałość
po odtworzeniu kontenerów. Powoduje krótką przerwę dostępności JARVIS.

Testy integracyjne używają wyłącznie `jarvis_test`, resetują jego schemat, nigdy bazę DEV.
Backup drill tworzy dwie losowo nazwane bazy na serwisie `test-db`, wykonuje rzeczywisty
`pg_dump`/`pg_restore`, porównuje zawartość wszystkich tabel i usuwa tylko bazy tego drill.
Raporty lokalne znajdują się w ignorowanym `artifacts/`.

Frontend: `npm ci --ignore-scripts`, `npm run build`, `npm run test:e2e` w `frontend/`.
Playwright wymaga lokalnego `JARVIS_E2E_TOKEN` przekazanego przez środowisko procesu.
GitHub Actions sprawdza Python, PostgreSQL, TypeScript, przeglądarki desktop/mobile,
budowę kontenera i odtwarzanie bazy. Sekrety CI są wyłącznie syntetycznymi tokenami testowymi.

## n8n i kontrola kosztów

```powershell
.\.venv\Scripts\python.exe scripts/sync_n8n.py
```

Skrypt instaluje credential **caller**, importuje cztery workflow i pozostawia je nieaktywne.
Codzienny research przyrostowy, cotygodniowy szeroki research i miesięczna analiza strategii
mają osobne szablony. Budżet i ważna decyzja są sprawdzane również po stronie API;
samo włączenie node'a n8n nie nadaje uprawnień. Zmiana cron wymaga aktualizacji szablonu
n8n i metadanych. DEV nie publikuje automatycznie konfiguracji n8n z dashboardu.

Plan pilotażu **500 PLN** nie jest zgodą na wydatki. W domyślnej instalacji budżet
API wynosi zero, a worker MOCK nie wykonuje płatnych zadań. Stan tras DEV może być
inny po jawnej konfiguracji właściciela. Niepewnego kosztu
nie zerujemy i nie ponawiamy automatycznie zapytania. Operator może uzgodnić go z dowodem
rozliczenia przez chroniony endpoint.

Przygotowanie testu realnego API do **10 PLN**:

```powershell
.\.venv\Scripts\python.exe scripts/live_test.py
```

Polecenie tylko zapisuje plan; nie wywołuje API. Uruchomienie wymaga odrębnej jednorazowej
zgody, lokalnego klucza OpenAI, świeżego kursu/cennika i izolowanego profilu LIVE.
Szczegóły historycznej procedury w [planie testu](docs/live-test-plan.md).
Runtime LIVE wymaga aktualnej konfiguracji, ważnego zakresu i odpowiednich zgód;
samo uruchomienie kontenera nie autoryzuje wywołania.

## Struktura i dokumentacja

Rozszerzenie współpracy agentów i migracja `0005` są wdrożone w DEV po kopii bazy
i ograniczonych sprawdzeniach; pełna regresja jest odroczona. Nowe kampanie używają
`adaptive`, wcześniejsze zachowują `legacy`. [Protokół](docs/agent-collaboration.md)
opisuje ograniczenia.

`app/` — API, registry, router, budżety, approval, role, workflow, providerzy i narzędzia.

`config/`, `prompts/` — konfigurowalne modele, ceny, role i indywidualne instrukcje.

`frontend/` — React/TypeScript i Playwright.

`migrations/`, `tests/`, `scripts/`, `n8n/`, `.github/workflows/` — migracje, weryfikacja i obsługa.

- [Silnik i bezpieczeństwo](docs/stage2-engine.md)
- [MASTERMIND: wizja, decyzje, stan i roadmapa](docs/MASTERMIND.md)
- [Struktura projektu](docs/PROJECT_STRUCTURE.md)
- [Adaptacyjne zadania i komunikacja](docs/agent-collaboration.md)
- [Zespół i kontrakty współpracy](docs/team-workflow.md)
- [Status integracji](docs/integrations.md)
- [Gotowość pierwszego rzeczywistego cyklu](docs/first-real-cycle.md)
- [Centrum zarządzania agentami](docs/command-center.md)
- [Pracownia produktów: Blender, CAD, Excel, PDF/SVG i n8n](docs/PRODUCT_STUDIO.md)
- [Raport odbioru pracowni produktów](docs/acceptance-product-studio.md)
- [Raport odbioru](docs/acceptance-stage2-and-team.md)
- [Specyfikacja źródłowa](docs/JARVIS_AGENT_SPEC_v0.1.md)
- [Runbook i backup](docs/runbook.md)

`docker compose stop` zatrzymuje usługi; `docker compose up -d --wait` je wznawia.
`down` zachowuje nazwane wolumeny. `down -v` usuwa dane i nie jest używane w skryptach.
To DEV na laptopie. Wdrożenie na PC, TLS/VPN, produkcyjny vault i dystrybucja produktów
pozostają osobnym zakresem. Poprzedni README zachowano jako historyczny snapshot w docs/.
