# Market Research Engine

Aktualny kod P1 (przed walidacją i wdrożeniem) rozszerza publiczne źródła, wiązanie
zapytań z hipotezami, wieloźródłową kwalifikację, datowanie, ekonomikę i wykonalność
Product Engine. Nie wymusza rekomendacji przy braku danych. Szczegóły kontraktów,
źródeł i ograniczeń: [Dowody i ekonomika researchu](RESEARCH_EVIDENCE.md).

**Poprawki P0 w kodzie, przed walidacją i wdrożeniem:** `PortfolioCreate.execution`
określa `provider` (domyślnie mock), `max_cost_usd`, `max_job_cost_usd`, `max_jobs`
oraz `manual_spend_rates_usd`. Handoffy analiz/produktów dziedziczą tę politykę.
OpenAI wymaga zgody `campaign_execution` wnioskowanej przez owner-only
`POST /v1/research/portfolios/{id}/activation`, a następnie istniejących zgód na zadania.
Gdy analiza czeka na zgodę kampanii, zebrane źródła pozostają zapisane; po zatwierdzeniu
właściciel ponownie zleca `/analysis`. Nie aktywowano żadnej rzeczywistej kampanii.
Szczegóły wspólnego budżetu, limitów i zakresu kompatybilności: [MASTERMIND](MASTERMIND.md).

Stan: **wdrożony w DEV/8100 z podstawową kontrolą uruchomienia, 2026-12-24**.
Wykonano backup, odtworzenie i kontrolę migracji na kopii test-db, zastosowano `0006`
w DEV z zachowaniem wcześniejszych danych. Build, Ruff, zdrowie usług i odczytowe HTTP/auth
przeszły kontrolę. Nie uruchomiono kampanii, pobierania źródeł ani płatnego API.
Pełna regresja i walidacja funkcjonalna pozostają odłożone. Raport: [MASTERMIND](MASTERMIND.md).

## Zakres i granice dowodów

Silnik rozwija istniejący `PublicResearch`, `SourceObservation`, Schedule i kolejkę agentów.
Nie dodaje frameworka, drugiej pamięci ani zmian dashboardu. Publiczne źródła to HN przez
Algolia oraz dopuszczone Stack Exchange: 3D Printing, Photography i Super User. Wyszukiwanie
używa tylko stałych endpointów adapterów; model nie podaje URL do pobrania. Adapter lokalny
czyta autoryzowane importy i istniejące obserwacje `learning_outcome` w PostgreSQL.
Marketplace, płatne wyszukiwarki i konektory transakcyjne nie są podłączone.

Tytuły pytań i dyskusji są materiałem do hipotez. Reguły tekstowe wykrywają prośby,
problemy, obejścia oraz pozytywne i negatywne deklaracje zapłaty. Nie rozstrzygają intencji,
sarkazmu, reprezentatywności, dopasowania produktu ani rzeczywistej luki rynkowej.
Liczba głosów, wyświetleń i popularność nie są używane jako dowód sprzedaży.
Licznik odkrytych nisz oznacza odrębne hipotezy oparte na takich sygnałach.

Import `/v1/research/import` przyjmuje dodatkowe `market_signals`: potrzeby, konkurentów,
gotowość do zapłaty, trend lub deklarację sprzedaży. Cytat musi wystąpić w tytule/wycinku.
Konkurent może mieć przypisane funkcje, zgłoszone braki, cenę ofertową i walutę.
Cena ofertowa nie jest ceną transakcyjną. Deklaracja sprzedaży wymaga `owner_sales`,
ale nadal pozostaje oświadczeniem właściciela, bez niezależnej weryfikacji platformy.
Dotychczasowe metryki biznesowe Learning zachowują własne kontrakty i atrybucję.

Trendy porównuje się wyłącznie dla importowanych wartości z tą samą miarą, jednostką,
zakresem i równymi, niepokrywającymi się okresami. W przeciwnym razie wynik to brak
porównywalnego szeregu. Zmiana próbki nie dowodzi wzrostu całego rynku ani przyczynowości.
Konkurencja pokazuje zaobserwowane oferty i braki; nasycenie całego rynku pozostaje
nieznane. Wiele alternatyw w próbce jest sygnałem do analizy, nie pomiarem nasycenia.

## Kontroler 100 → 10 → 3

1. Właściciel tworzy portfel z 1–10 punktami startowymi, kategoriami produktów i listą
   adapterów. HN jest ogólny; Stack Exchange dobierany jest do kategorii. Priorytet:
   użytkowe 3D, dalej szablony, dokumenty, automatyzacje, grafika i fotografia.
2. Kolejne kroki samodzielnie rozwijają zapytania z tytułów zawierających sygnały potrzeb.
   Frontier i odwiedzone zapytania są trwałe. Kampania ma limit 1–120 przetworzonych
   zapytań (domyślnie 60), deadline do 168 h i do 100 hipotez. Jeden krok wykonuje
   najwyżej 3 odczyty; trafienia cache i adapter lokalny nie generują ruchu sieciowego.
3. Ranking przelicza się z aktualnych dowodów, ich ważności i dokładnie powiązanych
   importów. Po osiągnięciu 100 hipotez albo wyczerpaniu limitu/frontier silnik wybiera
   do 10 hipotez z sygnałami potrzeb. Nie dopisuje pozycji, by sztucznie zapełnić lejek.
4. Wybrane hipotezy trafiają do istniejących adaptacyjnych workflow z celem `research`,
   po jednej na workflow. Financial Analyst otrzymuje dowody, niewiadome i istniejące
   deterministyczne obliczenia. Brak ceny/marży pozostaje brakiem danych.
   Manager i Reviewer otrzymują ten sam zamrożony pakiet pierwszej oceny. Ich decyzje
   są widoczne osobno; proces nadal respektuje weto, konflikty i ograniczenia kroków.
5. Do 3 rekomendacji obu agentów z ukończonych analiz trafia na shortlistę produktu.
   Właściciel osobno zleca prywatny prototyp, podaje ProductSpec i potwierdza dopasowanie
   kontrolowanej receptury. Dalej działa istniejący Product Engine, ponowna analiza,
   bramka akceptacji i Quality. Brak publikacji i automatycznego zakupu.

Nowa ścieżka przekazuje analizy i prototypy wyłącznie do **Mock przy limicie 0 USD**.
To przygotowanie integracji i kontraktów, nie rzeczywiste decyzje AI ani wykonany biznes.
Zmiana tej zasady wymaga osobnego zakresu i autoryzacji wydatków.
API raportuje oddzielnie zaakceptowane prototypy Mock i zaakceptowane produkty poza Mock.
Zlecenie workflow nie zwiększa licznika gotowych produktów.

## Ranking i dane

Konfiguracja `config/research_engine.json` zawiera rejestr adapterów, TTL oraz wersję i wagi
rankingu. `evidence-priority-v1`: potrzeby 30, jakość/atrybucja dowodów 25, deklarowana
gotowość do zapłaty 20, porównywalny trend 10, zgłoszone luki konkurencji 10, strategia 5.
Komponenty są jawne i ograniczone do 0–1. Brak informacji o konkurentach nie daje premii.
Nie ma estymacji przychodów, rozmiaru rynku, konwersji ani prawdopodobieństwa sprzedaży.
Ocena atrybucji to reguła hosta, nie statystyczna wiarygodność. Braki i sprzeczne sygnały
zapłaty pozostają widoczne dla agentów i właściciela.

`ResearchPortfolio.state` zapisuje wyłącznie plan, zapytania, identyfikatory źródeł,
hipotezy i odnośniki do istniejących workflow. `SourceObservation` pozostaje kanonicznym
magazynem dowodów. Globalny fingerprint źródła obejmuje kanoniczny URL i treść;
triage dodatkowo usuwa powtórzenia URL i treści, aby nie mnożyć potwierdzeń tej samej wypowiedzi.
Odrębne okresy/miary pod jednym URL raportu pozostają osobnymi obserwacjami; sprzeczne
wartości tej samej miary i okresu blokują wniosek o kierunku trendu.
Grupowanie nisz jest leksykalne, nie semantyczne. Ranking ogranicza odczyt do 2400 źródeł
na portfel; zakres wejścia agentów pozostaje dodatkowo ograniczony istniejącym kontekstem.

`ResearchSourceState` przechowuje cache, również pustych wyników, i wspólny dla providerów
czas wznowienia. Cache domyślnie 24 h; `Retry-After`, backoff i wyczerpanie quota są
respektowane bez obchodzenia ograniczeń. Kolektory korzystają ze wspólnej blokady
transakcyjnej przed blokadami provider → query. Portfel jest blokowany przed krokiem,
a tworzenie workflow jest idempotentne. Awaria bezpłatnego GET może spowodować jego
powtórzenie po rollbacku; nie ma płatnego efektu ani zmiany zasad retry providerów AI.

Learning otrzymuje odnośniki i mierniki kampanii przez istniejący SharedExperience oraz
`learning_analysis.research`. Hipotezy nie są promowane do potwierdzonego doświadczenia
biznesowego. Dane sprzedaży pozostają w istniejącym mechanizmie `learning_outcome`;
zmiany strategii, routingu i instrukcji nadal wymagają istniejącej niezależnej oceny,
ewaluacji, akceptacji właściciela i możliwości rollbacku.

## API i harmonogramy

Wszystkie endpointy dziedziczą autoryzację `/v1`; tworzenie, ręczne pobieranie, sterowanie
i zlecenie prototypu dodatkowo wymagają tokena właściciela.

| Endpoint | Działanie |
| --- | --- |
| `GET /v1/research/sources` | Rzeczywisty rejestr adapterów i ograniczenia |
| `POST /v1/research/portfolios` | PortfolioCreate i nagłówek Idempotency-Key; bez pobierania |
| `GET /v1/research/portfolios` | Lista portfeli |
| `GET /v1/research/portfolios/{id}` | Ranking, źródła, decyzje, shortlisty i artefakty |
| `POST /v1/research/portfolios/{id}/advance` | Ograniczony krok; body `{"max_requests":1}` |
| `POST /v1/research/portfolios/{id}/analysis` | Idempotentny handoff, gdy analiza jest gotowa |
| `POST /v1/research/portfolios/{id}/products` | candidate_id, generation, recipe_fit_confirmed=true |
| `POST /v1/research/portfolios/{id}/control` | pause/resume/stop odkrywania; dzieci mają istniejące sterowanie workflow |
| `POST /v1/schedules/{id}/tick` | Dotychczasowa bramka interwału, aktywacji i budżetu; nowy typ market_research |
| `POST /v1/research/schedules/{id}/advance` | Kontynuacja wyłącznie aktywnej, zatwierdzonej kampanii harmonogramu |

Bootstrap dodaje **nieaktywne** harmonogramy `research-engine-daily`, `research-engine-weekly`
i `research-engine-strategy`. Nie nadpisuje istniejących harmonogramów ani ich zgód.
Codzienny research korzysta też z do 3 aktualnie najwyżej ocenionych, kwalifikowanych
hipotez poprzedniego portfela. Strategia dodaje istniejący workflow Performance/Learning.

Cztery nowe, nieaktywne pliki `n8n/workflows/research-engine-*.json` przygotowują starty
dobowe/tygodniowe/miesięczne oraz kontynuację co 5 minut. Wymagają istniejącego credential
Caller Bearer; nie zawierają sekretu ani tokena właściciela. Backend weryfikuje aktywną
zgodę, jej zakres i TTL; kontynuacja jest limitowana do jednego kroku na minutę.
Wygasła zgoda zatrzymuje dalsze pobieranie. Aktywacja wymaga zatwierdzonego budżetu
systemowego według istniejących zasad; sam bootstrap i import n8n niczego nie aktywują.

## Pozostałe prace

Przed użyciem biznesowym: osobno uzgodniona bezpłatna walidacja blokad,
cache, awarii, niezależności ocen i całego przepływu. Migracja 0006 jest już wdrożona.
Następnie źródła autoryzowanych ofert
i transakcji, lepsze grupowanie semantyczne, rzeczywiste oszacowanie pokrycia rynku oraz
kalibracja rankingu na wynikach biznesowych. Testy i integracja UI pozostają odłożone.
