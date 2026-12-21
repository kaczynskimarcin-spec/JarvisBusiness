# Centrum zarządzania agentami

Dashboard pod <http://127.0.0.1:8100> ma ciemny interfejs React/TypeScript, interaktywną
mapę dziewięciu ról i szczegóły otwierane kliknięciem lub klawiaturą. Na telefonie
mapa ma układ dwóch kolumn. SVG i CSS nie wymagają dodatkowych bibliotek ani usług.
Pozostałe widoki konfiguracji, researchu, instrukcji i budżetów zachowano.

## Dane i animacje

`GET /v1/command-center` jest chronioną projekcją stanu PostgreSQL. Aktualizacja odbywa
się co 2 sekundy, bez nakładających się żądań. Węzły pokazują faktyczny stan kolejki,
model aktualnego wykonania lub model wybrany dla trybu systemu. Planowany model OpenAI
jest osobną informacją w szczegółach agenta, nie dowodem jego uruchomienia.

Przy tworzeniu etapu workflow silnik zapisuje w tej samej transakcji
`workflow.stage_queued` i `agent.handoff`. Przekazanie zawiera ID procesu, źródłowego
i docelowego zadania, role oraz typ zależności. Wynik może być przekazany tylko po
powodzeniu poprzednika. Zależność marketing → performance jest **sterowaniem**:
wyniki sprzedaży pochodzą z danych właściciela, a nie z wygenerowanego marketingu.
Nie ma przekazania Manager → Reviewer przy pierwszych ocenach.

Runner rzeczywistej kampanii zapisuje takie same zdarzenia na podstawie jawnych
zależności: batch screeningu → pogłębiona analiza → finanse → dwie niezależne oceny.
Sam porządek wykonania nie jest traktowany jako dowód przekazania wyniku.

Przerywane linie przedstawiają architekturę współpracy. Ruch na połączeniu trwa
5 sekund i wymaga nowego zapisu `agent.handoff`. Nie stosujemy losowych animacji,
odtwarzania historii przy otwarciu widoku ani odtwarzania zaległości po utracie
łączności. Na awarię połączenia panel reaguje oznaczeniem danych jako nieaktualnych
i zatrzymaniem animacji. Uwzględnia `prefers-reduced-motion`.

Dziennik otrzymuje ostatnie 120 zapisów, prezentuje do 40 po wybraniu filtra,
z deduplikacją ID zdarzeń. Wstrzymanie **dziennika** zatrzymuje wyłącznie jego podgląd.
Pełniejszy zapis audytowy pozostaje w backendzie; nowe zdarzenia nie są rekonstruowane
dla historycznych workflow wykonanych przed wdrożeniem telemetrii.

## Szczegóły, decyzje i sterowanie

`GET /v1/command-center/agents/{id}` udostępnia aktywne i archiwalne instrukcje,
uprawnienia, narzędzia, ostatnie 30 zadań i 30 wykonań. Drawer pokazuje bieżące zadanie,
wybór do 20 aktywnych zadań (również gdy agent wykonuje inne zadanie),
wyniki, tokeny i koszt. Zużycie Mock jest oznaczone jako symulowane i oddzielone od
OpenAI. Historia i wyniki nie są przykładowymi danymi frontendowymi.

Porównanie Managera i Reviewera dotyczy procesu wybranego w selektorze. Pokazuje
pochodzenie wyniku i sprawdza identyczność wejść pierwszych ocen. Dla ograniczonej
rzeczywistej kampanii researchowej nadal dostępne jest oddzielne porównanie w widoku
**Research i źródła**.

Nowy przycisk **Uruchom proces Mock** jawnie tworzy bezpłatny workflow: `provider=mock`,
`max_cost_usd=0`, źródła z cache. Nie używa klucza OpenAI, płatnych narzędzi ani publikacji.
Pełny test zespołu obejmuje 11 etapów i bramkę właściciela przed prototypem offline.

Sterowanie i decyzje korzystają z istniejących endpointów i wymagają tokena właściciela.
Przyciski są blokowane dla niedozwolonego stanu, lecz ostateczna kontrola uprawnień jest
w backendzie. Wstrzymanie workflow blokuje następne etapy; rozpoczęte ograniczone
wywołanie może się zakończyć. Wstrzymanie pojedynczego zadania jest dostępne przed
wykonaniem. Zatrzymanie korzysta z istniejącego mechanizmu anulowania i fencing.
Panel nie aktywuje samodzielnie modeli, instrukcji, harmonogramów ani budżetów.

## Statystyki i kampania 100 → 10 → 3

Liczniki wykonanych zadań są agregowane w bazie, niezależnie od limitu listy historii.
Średni czas pochodzi z faktycznych dat rozpoczęcia i zakończenia. Koszty i rezerwacje
pochodzą z ledgeru, brak danych jest jawny. Wyniki Mock nie są sprzedażą ani walidacją popytu.

Plan zawiera 100 hipotez. Pokrycie źródłami oznacza liczbę hipotez z publicznymi
obserwacjami po konserwatywnym filtrze tytułu/kontekstu; nie jest liczbą przebadanych
nisz. Postęp 100 → 10 → 3 zlicza osobno zakończone zadania rzeczywistej kampanii
i jej produkty z QA. Mock nie zwiększa tych liczników. Obecna kampania ma zakres
`research_only`, więc nie tworzy trzech produktów i nie wykazuje fikcyjnej sprzedaży.

## Infrastruktura i wdrożenie

Addytywna migracja `0003` dodaje tylko `worker_heartbeats`; nie zmienia danych biznesowych.
Worker publikuje stan co 5 sekund i przy zmianie zadania. Brak heartbeat przez ponad
30 sekund albo zapis `stopped` oznacza brak aktywnego workera. Bez żadnego pomiaru stan
jest nieustalony. Awaria procesu jest wykrywana przez wygaśnięcie pomiaru.

Stan API i bazy pochodzi z odpowiedzi backendu. n8n jest jawnie oznaczone jako
**bez telemetrii** — aplikacja nie ma dostępu do Docker socket i nie zgaduje jego zdrowia.
Dotychczasowy healthcheck Compose dla n8n pozostaje aktywny. Nie dodano dostępu
administracyjnego do Dockera, zmian sieci, portów ani wolumenów produkcyjnych.

Zastosuj migrację i odtwórz kontenery API/workera z nowego obrazu. `check_ready` wymaga
`0003`. Backup/restore testujemy wyłącznie na osobnych bazach `test-db`, zgodnie
z lokalnymi zasadami projektu; kopii DEV nie wykonano. Powrót do poprzedniego kodu
wymaga również kontrolowanego downgrade do `0002`; usuwa on wyłącznie telemetrię workera.

## Walidacja

Backend: testy autoryzacji, braku fikcyjnych danych i wycieku ustawień, wygasania
heartbeatów, trwałych i idempotentnych przekazań, niezależności ocen oraz kontroli procesu.
Regresja jest wykonywana na izolowanym PostgreSQL `jarvis_test`.

Playwright sprawdza desktop i telefon: dziewięć węzłów, wszystkie zakładki szczegółów,
wersje instrukcji, menu, filtry i pauzę dziennika, tworzenie procesu, rzeczywiste zdarzenia
backendu z Mock Provider, zatwierdzanie/odrzucanie, kontrolę zadań i procesów, wyniki,
awarię połączenia i powrót bez animowania historii. Testy wykonują wyłącznie Mock.
Środowisko testowe ma pusty klucz OpenAI, budżet zero i `paid_calls_enabled=false`.
Tokeny testowe są syntetyczne. Testowe workflow nie trafiają do bazy DEV.

Wynik lokalnej walidacji: **102 testy backendu i 10 testów przeglądarkowych zaliczone**.
Budowa TypeScript/Vite i Ruff poprawne. Rzeczywisty drill `pg_dump`/`pg_restore` na dwóch
losowo nazwanych bazach testowych potwierdził zgodność liczników i hashy wszystkich
tabel, w tym nowej telemetrii. Koszt OpenAI podczas testów: **0 USD**.
Zrzuty widoków desktop/mobile: `artifacts/command-*.png`; raporty i trace pozostają
lokalne, poza repozytorium. CI wykonuje tę samą regresję z syntetycznymi tokenami.
