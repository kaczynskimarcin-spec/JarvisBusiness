# Archiwum MASTERMIND do wdrożenia Commerce Engine

Ten dokument jest zapisem historycznym. Aktualny stan i plan: [MASTERMIND](../MASTERMIND.md).
Historyczne deklaracje o migracjach i kontrolach dotyczą wyłącznie opisanych wdrożeń.

# JARVIS Business — MASTERMIND

Żywy zapis wizji, decyzji i kierunku projektu. Aktualizacja: **2026-12-24**.
Specyfikacja operacyjna: [JARVIS_AGENT_SPEC_v0.1.md](../JARVIS_AGENT_SPEC_v0.1.md).

## Commerce Engine — DEV, podstawowa kontrola uruchomienia

Aktualizacja 2026-12-24: dodano modularne przygotowanie sprzedaży oparte na istniejącym
Product Engine, kolejce, rejestrze agentów, budżetach, akceptacjach i pamięci PostgreSQL.
Silnik dobiera platformę, proponuje cenę i przygotowuje rzeczywistą paczkę oferty,
marketingu, licencji i istniejących plików produktu. Oferty są niezmiennie wersjonowane.

Decyzje i granice:

- Etsy, Gumroad i Payhip mają konkretne adaptery **lokalnych szkiców**, nie aktywne
  integracje kont. Profile zawierają źródła oficjalnych zasad, opłat i dostępności API,
  datę sprawdzenia oraz wygaśnięcie. Payhip nie jest traktowany jako API publikacji.
  Brak transportów, OAuth i autoryzacji jest jawny w katalogu i API.
- Wybór platformy uwzględnia kategorię, koszt wejścia, kompletność ekonomiki i ograniczenia
  plików. Nie deklaruje zasięgu ani sprzedaży z samej popularności. Cena jest propozycją
  z deterministycznych obliczeń; nieznane prowizje i koszty nie stają się zerami.
  Potrzebny jest aktualny profil opłat właściciela, obejmujący kraj, kanał i procesor.
- Financial Analyst i Marketing pracują przez istniejącą kolejkę. Następnie Manager
  i Independent Reviewer otrzymują identyczny pakiet do niezależnej pierwszej oceny.
  Kontroler ma maksymalnie 4 zadania, 24 h i brak automatycznych ponowień.
  Mock pozostaje domyślny; OpenAI podlega istniejącym zgodom i rezerwacjom kosztu.
- Publikacja, aktualizacja i wycofanie mają trwałe intenty i zgodę właściciela związaną
  z wersją oferty, kontem, akcją, walutą, limitem ręcznego wydatku i terminem.
  Obsługiwany jest ręczny proces właściciela oraz jego potwierdzenie, nie zdalny dispatch.
  Stan owner_reported nie jest potwierdzeniem API. System nie płaci, nie kupuje reklam
  i nie przedstawia tej zgody jako rezerwacji budżetu; automatyczny transport będzie
  wymagał istniejącego Budget Managera, FX, outboxa i uzgodnienia niepewnych efektów.
- Rzeczywiste raporty właściciela trafiają raz do SourceObservation jako commerce_outcome.
  Deduplikacja i blokada zakresu odrzucają powtórne naliczenie i nakładające się okresy;
  waluty nie są mieszane, a nieznane widoki nie tworzą konwersji.
  Performance i Learning otrzymują metryki oraz odnośniki. Dane pozostają deklaracją
  właściciela, nie niezależnym dowodem platformy lub przyczynowej poprawy strategii.
- Nie zmieniono zasad aktywacji Learning: niezależny Reviewer, mierzalne ewaluacje,
  zgody właściciela na zmiany strategiczne, wersje i rollback nadal obowiązują.

**Wdrożenie 2026-12-24, identyfikator `20261224-164904`:** DEV na
`http://localhost:8100`, migracja `0007`, obraz
`sha256:42bd430cb2571d9d9cbcb585154329f5d25d811c0152dc18799227caef7118b1`. API, worker,
PostgreSQL i n8n mają status healthy. Zachowano `APPROVAL_REQUIRED`, Mock oraz
`paid_calls_enabled=false`. Wdrożenie obejmuje Commerce Engine i wcześniejsze poprawki
narzędzia zgodności n8n oraz organizacji CI. UX/UI bez zmian.

- Po zatrzymaniu zapisów API/workera wykonano pełny `pg_dump -Fc` bazy DEV.
  Ignorowana kopia: `.tools/deployments/commerce-engine-20261224-164904/jarvis-dev-before-commerce-20261224-164904.dump`.
  SHA256: `c3f3b8be5f148174a257e3ba82a4dce6e48706fcd943863cb6cbb90cf47a98e5`.
- Backup odtworzono wyłącznie w `jarvis_restore_drill_2d61ed89` na `test-db`.
  Porównano kopię z DEV, sprawdzono upgrade 0006 → 0007, zgodność nowych tabel z ORM,
  downgrade wyłącznie kopii do 0006 oraz ponowny i powtórny upgrade. Zachowano wszystkie
  **2766 rekordów w 27 istniejących tabelach**. Po migracji DEV odrębnie porównano
  fingerprinty istniejących danych: bez zmian. Nie wykonywano restore/downgrade DEV.
- Build runtime i Ruff zmienionych plików przeszły. Odczytowa kontrola potwierdziła
  liveness/readiness, HTML dashboardu, ochronę caller/owner, katalog 3 platform Commerce,
  pustą listę ofert, 5 adapterów researchu, 9 agentów i 3 nieaktywne harmonogramy.
  API i worker korzystają z tego samego obrazu, bez wykrytych błędów uruchomienia.
- Nowe tabele Commerce są puste. Nie uruchomiono kampanii, zadań agentów, źródeł,
  publikacji ani płatnego API. Koszt API tej operacji: 0. Nie wykonano pełnej regresji
  ani procesu sprzedażowego; kontrola uruchomienia nie stanowi odbioru funkcjonalnego.
- Poprzedni obraz: `jarvisbusiness-app:before-commerce-20261224-164904`.
  Backup i szczegółowe raporty pozostają lokalnie w powyższym ignorowanym katalogu.
  Odtworzoną bazę kontrolną usunięto po weryfikacji; backup zachowano.
  Commit wdrożeniowy pomija pełne CI (`[skip ci]`) zgodnie z ograniczeniem regresji.

Następnie: uzgodniona walidacja funkcjonalna, rzeczywiste autoryzacje platform,
udokumentowany zakres operacji, rezerwacje kosztu i bezpieczne konektory. Dopiero potem
kontrolowany eksperyment sprzedażowy właściciela. Osobowości, strojenie instrukcji,
UX/UI i pełna regresja pozostają na końcu. Szczegóły: [Commerce Engine](../COMMERCE_ENGINE.md).

## Market Research Engine — DEV, podstawowa kontrola uruchomienia

Aktualizacja 2026-12-24: dodano ograniczony kontroler odkrywania nisz, rozwijanie zapytań
z rzeczywistych sygnałów potrzeb, rejestr bezpłatnych źródeł i dynamiczny ranking hipotez.
Wykorzystuje istniejące PublicResearch, SourceObservation, Schedule, kolejkę, Product Engine
i wspólną pamięć. Dedykowane tabele ResearchPortfolio i ResearchSourceState dodaje
migracja `0006`; nie są drugą pamięcią doświadczeń ani magazynem kopii dowodów.

Decyzje architektoniczne:

- HN/Algolia i wybrane Stack Exchange dostarczają dyskusji, nie danych sprzedaży.
  Dane ofert, luk konkurencji i porównywalnych trendów pochodzą z autoryzowanych importów.
  Sygnały zapłaty, ceny ofertowe, popularność i potwierdzona sprzedaż pozostają rozdzielone.
  Bez pokrycia rynku nasycenie jest nieznane. Grupowanie i triage są leksykalne, nie pełną
  analizą semantyczną; agent weryfikuje przydatność odkrytych hipotez.
- Lejek 100 → 10 → 3 ma trwały frontier, deadline i limit odczytów. Nie uzupełnia braków
  wymyślonymi niszami. Ranking jest jawnym priorytetem badawczym, nie prognozą przychodu.
  Do 10 analiz korzysta z istniejących adaptacyjnych workflow, Financial Analyst oraz
  niezależnego, zamrożonego pakietu pierwszych ocen Managera i Reviewera.
- Nowe handoffy analiz i prototypów używają wyłącznie Mock i limitu 0 USD. Właściciel
  osobno zleca maksymalnie 3 prywatne prototypy i potwierdza dopasowanie receptury.
  Product Engine, Quality i istniejące akceptacje nadal obowiązują. Mock nie potwierdza
  gotowości biznesowej; publikacja i wydatki pozostają nieautoryzowane.
- PostgreSQL przechowuje cache, także pustych wyszukiwań, i wspólny backoff providerów.
  Deduplikacja URL/treści nie pozwala liczyć tej samej wypowiedzi jako wielu potwierdzeń.
  Harmonogramy dzienne, tygodniowe i strategiczne oraz kontynuacja n8n są przygotowane
  jako nieaktywne. Kontynuacja wymaga ważnej zgody dotyczącej danego harmonogramu.
- Learning otrzymuje odnośniki do kanonicznych źródeł, kampanii i wyników produkcji.
  Hipotezy nie są promowane do potwierdzonego doświadczenia. Niezależny review, mierzalna
  ewaluacja, zgoda właściciela na zmiany strategiczne i rollback pozostają obowiązujące.

**Wdrożenie 2026-12-24, identyfikator `20261224-141451`:** DEV na
`http://localhost:8100`, migracja `0006`, obraz
`sha256:8a518da2c0b168d328ccfbeec4befc08aaf58463489c959005a726fe391bad45`.
API, worker, PostgreSQL i n8n mają status healthy. Zachowano tryb przygotowania
`APPROVAL_REQUIRED`, domyślnego providera Mock i `paid_calls_enabled=false`.

- Przed zmianą zatrzymano API/worker i wykonano pełny `pg_dump -Fc` bazy `jarvis`.
  Lokalna, ignorowana przez Git kopia:
  `.tools/deployments/research-engine-20261224-141451/jarvis-dev-before-research-20261224-141451.dump`.
  SHA256: `aa99191d38f458a2603da4a27386bb09bbe94679bcc68455ecb3fc80ec863320`.
- Kopię odtworzono wyłącznie w `jarvis_restore_drill_8e19ce3f` na `test-db` i porównano
  z zatrzymanym DEV. Upgrade 0006, downgrade kopii do 0005, ponowny i powtórny upgrade,
  zgodność nowych tabel z ORM i rejestracja endpointów przeszły kontrolę. Zachowano
  wszystkie 2762 rekordy w 25 wcześniejszych tabelach. Po migracji DEV odrębnie porównano
  fingerprinty tych tabel: bez zmian. Nie wykonywano restore ani downgrade na DEV.
- Build runtime i Ruff zmienionych plików przeszły. Kontrola odczytowa potwierdziła
  liveness/readiness, HTML dashboardu, ochronę tokenem caller i owner, 5 adapterów,
  odczyt portfeli, 9 agentów i 3 nowe nieaktywne harmonogramy.
- Nie uruchomiono kampanii, zadań agentów ani pobierania źródeł. Nowe tabele są puste;
  rzeczywisty koszt API 0. Nie wykonano pełnej regresji ani zmian UX/UI.
  Katalog n8n jest zamontowany; nowe szablony pozostają nieaktywne i nie są importowane
  ani aktywowane automatycznie w edytorze n8n.
- Poprzedni obraz zachowano jako `jarvisbusiness-app:before-research-20261224-141451`.
  Szczegółowe raporty ograniczonej kontroli są lokalnie w powyższym katalogu wdrożenia;
  backupy, raporty i sekrety nie należą do commita.

To podstawowa kontrola wdrożenia, nie odbiór funkcjonalny całego silnika.
Następnie: uzgodniona bezpłatna walidacja cache, blokad, awarii,
harmonogramów i handoffów; później autoryzowane konektory ofert/transakcji, kalibracja
rankingu na rzeczywistych wynikach i rozwój pokrycia rynku. Osobowości, strojenie promptów,
UX/UI i pełna regresja pozostają na końcu. Szczegóły: [Market Research Engine](../MARKET_RESEARCH_ENGINE.md).

## Wizja

Prywatny zespół dziewięciu agentów prowadzi biznesowe eksperymenty: odkrywa potrzeby,
weryfikuje ekonomikę, tworzy oryginalne produkty, sprawdza jakość i przygotowuje marketing.
Uczy się na rzeczywistych wynikach, zachowując możliwość odtworzenia każdej decyzji.
Właściciel kontroluje wydatki, publikację i strategiczne zmiany zachowania systemu.

Strategia [global-digital-products-v1](../../config/business_strategy.json): rynek globalny,
domyślnie anglojęzyczny; priorytet użytkowych modeli 3D, szablonów, automatyzacji,
zasobów fotograficznych i innych skalowalnych produktów cyfrowych. Lejek **100 nisz →
10 pogłębionych analiz → 3 dopracowane produkty** jest celem kampanii portfelowej.
Nisze i platformy wybiera się na podstawie danych. Liczników nie uzupełniamy symulacją.

## Przyjęte decyzje

- Rozwijamy obecną infrastrukturę FastAPI, PostgreSQL, Alembic, kolejki i workerów.
  Bez nowego frameworka agentowego i bez przebudowy UX/UI w tym etapie.
- Priorytet realizacji: fundamenty inteligencji → autonomia → technologie → funkcjonalności
  biznesowe. Osobowości agentów, optymalizacja instrukcji, UX/UI i pełna regresja są
  etapem końcowym. Odłożenie regresji nie upoważnia do płatnych eksperymentów bez walidacji.
- Nowe kampanie używają `adaptive`: typowanych zadań i zależności zamiast obowiązkowej
  sekwencji ról. Starsze kampanie i jawne `legacy` zachowują poprzedni kontroler.
- Manager planuje, deleguje i nadzoruje. Kompetencje ról ograniczają rodzaje pracy,
  ale nie tworzą obowiązkowej hierarchii komunikacji. Każdy agent może zgłaszać zadania
  oraz pytania do innych; host waliduje propozycje przed wykonaniem.
- Pierwsze oceny Managera i Reviewera mają identyczne zamrożone wejście i nie korzystają
  z wzajemnych decyzji ani pamięci. Pierwsze wiadomości czekają na oba wyniki.
- Reviewer ma niezależne weto, może zlecać reanalizy i rekomendować bezpośrednio
  właścicielowi. Najwyżej 3 rundy konfliktu; limity mogą zatrzymać dialog wcześniej.
  Manager nie może sam unieważnić weta.
- Creator ↔ Quality: domyślnie 2, maksymalnie 3 poprawki. Nowe pliki i oceny zachowują
  historię. Marketing produktu wymaga jego kontroli jakości. Receptury są kontrolowane;
  agent nie otrzymuje dowolnego shella ani wykonywania kodu.
- Każde pytanie wymagające odpowiedzi, reanaliza, poprawka i nadzór zużywa zwykłe kroki,
  czas i budżet. Nie zwiększamy limitów, aby zmieścić plan. Opcjonalna historia może
  zostać ograniczona do rozmiaru istniejącej trasy; pominięcia są zapisane w snapshotach.
  Dowody, jawne blokery oraz kryteria akceptacji nie są w ten sposób usuwane.
- Pamięć i wiadomości są danymi, nie źródłem uprawnień. Learning tworzy kandydatów
  instrukcji; niezależny review, ewaluacja i zgoda właściciela poprzedzają aktywację.
- Plan pilotażu **500 PLN** nie upoważnia do wydatków. Próba realnego API do **10 PLN**
  wymaga osobnej jednorazowej zgody. W bieżącym wdrożeniu płatne wywołania są wyłączone.

## Architektura

`collaboration_contracts.py` definiuje zadania i wiadomości. `collaboration.py` zarządza
grafem, niezależnymi ocenami, konfliktem i poprawkami, wykorzystując istniejący
`execution.py → queue.py → worker.py → agent_results.py`. Modele wybiera obecny router.
Snapshot obejmuje prompt, model oraz wersję i hash polityki koordynacji.

PostgreSQL przechowuje Job/Run, rezerwacje i rozliczenia, akceptacje, artefakty oraz
pamięć agentów. Migracja **0005** dodaje `team_tasks`, `task_dependencies`,
`agent_messages`, `task_conflicts` i `shared_experiences`. Nowe doświadczenia zawierają
decyzje, konflikty, wyniki, wnioski, awarie i pomiary wykonania z pochodzeniem.
Learning otrzymuje ograniczony kontekst z wyszukiwaniem PostgreSQL full-text.
Historia Mock jest oznaczona i pomijana przez wykonania rzeczywiste.

Zachowane granice: atomowe blokady budżetu, fencing próby, idempotencja efektów,
brak automatycznego ponowienia niepewnego płatnego wywołania, token właściciela dla
decyzji i konfiguracji. Akceptacja konfliktu nie aktywuje budżetu ani publikacji.
API obsługuje podgląd grafu, komunikację, konflikty, rekomendacje i wspólne doświadczenia.

Dokumenty szczegółowe: [struktura projektu](../PROJECT_STRUCTURE.md),
[protokół współpracy](../agent-collaboration.md), [silnik](../stage2-engine.md),
[narzędzia produktów](../PRODUCT_STUDIO.md), [runbook](../runbook.md).

## Aktualny stan i weryfikacja

**2026-12-24: Product Engine wdrożono w DEV na porcie 8100.** API i worker korzystają
z obrazu `sha256:773f2219e5176a8abf4b6cfe684dd667ac80e46b1ccaa544564ebf939a1b3c5e`.
Usługi są healthy; PostgreSQL i n8n nie były wymieniane. Alembic `upgrade head` pozostawił
schemat na `0005` — nowe DDL nie było wymagane. Zachowano aktywne prompty, włączone
trasy i istniejące limity budżetu; cztery konta zadań kontrolnych mają limit zero.

Przeszły Ruff zmienionych plików, build runtime i inicjalizacja routingu dziewięciu ról
Mock. Podstawowa kontrola HTTP objęła port 8100, readiness/liveness, OpenAPI, katalog
adapterów, raporty Learning obu kohort i odmowę dostępu bez tokena. Dashboard zachował
asset `/assets/index-CFiT3pMo.js`. Worker nie otrzymuje tokena właściciela; API i worker
mają wyłączone płatne wywołania, budżet API zero i brak wstrzykniętego klucza OpenAI.

Ograniczony smoke DEV wykonał **4 zadania Mock**: utworzenie wersji 1 i 2 małej tacki
STL przez automatycznie wybrany OpenSCAD oraz oddzielne kontrole Quality każdej wersji.
Obie kontrole plików przeszły; sprawdzono łańcuch wersji, hash pobranego STL i odnośnik
produkcji w Learning. Dwa artefakty pozostają w DEV jako prywatne prototypy Mock, bez
akceptacji i publikacji. Jest to rzeczywiste generowanie plików z symulowanymi decyzjami
AI, nie eksperyment biznesowy. Zależności ośmiu adapterów wykryto; wykonanie pozostałych
adapterów nie zostało sprawdzone w tej iteracji. Pełnej regresji, współbieżności rewizji,
prób odporności i rollbacku nie uruchomiono. Koszt płatnego API: **0 PLN**.

Kontrola ujawniła i usunęła dwie blokady: rozmiar schematu/kontekstu po rozbudowie
kontraktów oraz grupowanie wyrażenia JSONB w raporcie PostgreSQL. Router i SDK używają
wspólnego zwięzłego strict schema, zachowującego pola i ograniczenia. Pełny plan produkcji
pozostaje w snapshotach; do modelu trafia skrót, a opcjonalny kontekst Creatora można
ograniczyć. Nie podniesiono limitów tokenów, czasu ani kosztów.

Lokalna kopia sprzed wdrożenia:
`.tools/deployments/product-engine-20261224-122212/product-20261224-122212.dump`.
SHA-256: `830ff955edd18f870567f75096260e9089736f93b60869d2368f56b45c8f1ac0`.
Indeks archiwum odczytano; odtwarzania nie wykonywano. Metadane, log buildu i raport
smoke: `.tools/product-deployment.json` oraz katalog tego wdrożenia; pozostają poza Git.
Obrazy rollbacku: `jarvisbusiness-app:before-product-api-20261224-122212` i
`jarvisbusiness-app:before-product-worker-20261224-122212`. Ewentualny rollback wymaga
uwzględnienia nowych snapshotów i wersji artefaktów; nie wykonywano go. Commit używa
`[skip ci]`, aby nie uruchamiać pełnej regresji. Sekrety i niezwiązane zmiany wykluczono.

**Historia wdrożenia fundamentów `8e6854d` (2026-12-24):** API i worker używały
obrazu `sha256:61f1525ec2b997b3e09cf0b206b39f6723b5ea60b57fc51992c12cf07a603a3d`.
API, worker, PostgreSQL i n8n są healthy; PostgreSQL i n8n nie były wymieniane.
Ruff 13 zmienionych plików Pythona przeszedł, obraz runtime zbudowano. Wykonano
standardową inicjalizację `app.bootstrap` z Alembic: baza była i pozostaje na `0005`,
bez nowego DDL. Dodano 19 **wyłączonych** kandydatur tras. Porównanie stanu przed i po
potwierdziło zachowanie aktywnych promptów, włączonych tras oraz limitów budżetu.

Podstawowa kontrola objęła readiness na opublikowanym porcie 8100, liveness, OpenAPI,
dashboard i niezmieniony asset `/assets/index-CFiT3pMo.js`, nowy katalog kompetencji,
dziewięć ról, odczyt Learning dla obu kohort i odmowy dostępu bez wymaganych tokenów.
Inicjalizacja kontraktów i wybór tras Mock przeszły dla wszystkich dziewięciu ról
na minimalnym wejściu, bez kolejkowania i wykonywania zadań. Nie jest to weryfikacja
pełnego cyklu agentów, planowania, zmian narzędzi ani jakości wyników biznesowych.
API i worker mają budżet API zero i wyłączone płatne wywołania; klucz OpenAI nie jest
do nich przekazywany. Worker nie otrzymuje tokena właściciela. Nie aktywowano instrukcji,
kampanii ani harmonogramów. Pełnej regresji i testu rollbacku nie uruchomiono.

Kopia DEV przed inicjalizacją: ignorowany katalog
`.tools/deployments/autonomy-20261224-113921/autonomy-20261224-113921.dump`.
SHA-256: `54b69cebc6e0c5c21356f5e887e978ff447b98b3f4352a325d45794b4a0f33cd`.
Odczytano indeks archiwum `pg_restore --list`; nie wykonywano odtwarzania.
Metadane i wynik kontroli: `.tools/autonomy-deployment.json` oraz katalog tego wdrożenia.
Poprzednie obrazy zachowano jako `jarvisbusiness-app:before-autonomy-api-20261224-113921`
i `jarvisbusiness-app:before-autonomy-worker-20261224-113921`. Przed ich użyciem należy
uwzględnić ewentualne zadania utworzone już po wdrożeniu. Kopii, metadanych i sekretów
nie umieszczamy w Git. Commit używa `[skip ci]`, aby nie uruchamiać pełnej regresji.

**Historia wdrożenia Learning `f4dffe8` (2026-12-22):** API i worker
korzystały z obrazu `sha256:ced978e82818a5f397f3227502be4f69e268fa4f6b407f1b9ba4d5c5221f8f05`.
Przeszły Ruff zmienionych plików i ograniczone kontrole uruchomienia opisane poniżej.
Schemat pozostaje na `0005`; nowe migracje nie były wymagane. Pełnej regresji nie wykonano.
Poniższy zapis migracji i smoke dotyczy wcześniejszego wdrożenia `582e196`.

**Historia wdrożenia `582e196`: migracja 0005, API i worker, port 8100.**
API, worker, PostgreSQL i n8n były healthy. Oba procesy aplikacji używały obrazu
`sha256:c066fa9741b6dd7fa3c784638079426c49db1d8153f7d688b916f66ed2c6da8b`.
PostgreSQL i n8n nie były odtwarzane ani wymieniane. Nie uruchomiono kampanii w DEV.
Kopia DEV z wersji `0004`: ignorowany katalog
`.tools/backups/20261222184037/jarvis-dev-0004.dump`.
SHA-256: `4428c36966fa6816259827d404b93914dab38d0b12616a58b92e44ad1e7186f2`.
Kopii i lokalnych metadanych wdrożenia nie umieszczamy w Git.

Odtworzenie na oddzielnej bazie `test-db` zachowało dane DEV; porównano fingerprint
20 dotychczasowych tabel, łącznie 2681 rekordów. Sprawdzono upgrade `0004 → 0005`,
zgodność nowych tabel z ORM, downgrade wyłącznie izolowanej kopii, ponowny i idempotentny
upgrade oraz niezmienność wszystkich dotychczasowych rekordów.
Powtarzalna procedura: `scripts/verify_team_migration.py`; odmawia pracy poza oddzielną
bazą odtworzeniową na `test-db`. Nigdy nie wykonuje downgrade DEV.

Smoke Mock ujawnił przekroczenie limitu wejścia po dołączeniu historii. Poprawka
ogranicza opcjonalny kontekst i usuwa powtórzone fragmenty narracji; nie zwiększa limitu
routingu. Ponowiony smoke na izolowanej kopii przeszedł **11 zadań Mock**, identyczne
rzeczywiste wejścia pierwszych ocen, **3 rundy konfliktu** i eskalację do właściciela.
Koszt API: **0 zł**. Ruff przeszedł dla wdrażanych plików Python.

Po wdrożeniu sprawdzono readiness/liveness, stronę i zasób JS, odczyt dziewięciu agentów,
nowe trasy zadań/wiadomości/konfliktów/pamięci/rekomendacji oraz odmowę dostępu bez
tokena API i właściciela. Frontend nadal serwuje `index-CFiT3pMo.js`; brak zmian UX/UI.
API i worker mają `APPROVAL_REQUIRED`, budżet API 0 i wyłączone płatne wywołania;
nie wstrzyknięto klucza OpenAI. Worker nie otrzymuje tokena właściciela.

Pełna regresja jest odroczona na polecenie właściciela. Commit używa `[skip ci]`, aby
push nie uruchomił automatycznie pełnego zestawu. Niezwiązane lokalne zmiany CI/n8n
pozostawiono poza commitem. Wyniki nie stanowią akceptacji produkcyjnej ani biznesowej.

Rollback: lokalne metadane `.tools/team-deployment.json` wskazują kopię i zachowane
obrazy `before-team-api-20261222184037` oraz `before-team-worker-20261222184037`.
Schemat 0005 jest addytywny. Ewentualny rollback kodu wymaga uwzględnienia migracji
i nowych zadań; odtwarzanie kopii oznacza utratę późniejszych zapisów i wymaga osobnej
decyzji. Downgrade został wykonany wyłącznie na izolowanej kopii, nigdy na DEV.

## Rozszerzenie Learning — wdrożone w DEV, walidacja ograniczona

Wykorzystujemy dotychczasowe `shared_experiences`, Job/Run/CostEntry, SourceObservation,
LearningProposal, PromptVersion i Approval. **Bez nowych tabel, migracji ani frameworka.**
Raporty są obliczane z danych kanonicznych, nie zapisywane jako druga baza doświadczeń.
Pełny wniosek pozostaje w wyniku zadania Learning; wspólna pamięć zawiera indeks,
krótki tekst do wyszukiwania, odnośniki oraz audytowany stan review i akceptacji.

### Analiza całego zespołu i wykorzystanie wniosków

- Raport obejmuje role, powodzenia/awarie, znane koszty, nieustalone lub brakujące wpisy
  kosztu, średni czas, kontrolę plików, konflikty i rodzaje zapisów pamięci w oknie 1–90 dni.
  Agregaty dotyczą całej kohorty; przykłady zadań są ograniczoną, niereprezentatywną próbką.
- Powtarzalność błędu wymaga tego samego kodu w co najmniej dwóch różnych zadaniach;
  ponowienia jednego zadania nie udają wielu niezależnych problemów. Raport pokazuje
  liczbę dotkniętych agentów. Nie wykonuje semantycznego grupowania dowolnych tekstów błędów.
- Learning otrzymuje hostowy `learning_analysis`, identyfikator zaakceptowanej strategii,
  pomiary i źródłowe zadania. Dawne, powielone historie zastępuje analiza kanoniczna.
  Może zapisać do czterech wniosków: teza, rekomendacja, źródłowe zadania, zakres
  process/strategy i opcjonalne powiązanie z kandydatem instrukcji. Źródła muszą być
  obecne w rzeczywiście przekazanym pakiecie hosta.
- Następne zadania adaptacyjne odczytują zaakceptowane rekomendacje z istniejącej
  wspólnej pamięci. Akceptowane wnioski mają priorytet wśród dopasowanych wyników.
  Pierwsze oceny Managera/Reviewera nadal nie otrzymują historii. Limity kontekstu
  pozostają bez zmian; opcjonalne fragmenty i próbki mogą zostać ograniczone z zapisem
  `omitted_context`. Brak dostępnej trasy zatrzymuje wykonanie zamiast zwiększać limit.

### Symulacja, hipoteza i potwierdzenie

`record_state` rozdziela simulation/hypothesis/confirmed. Brak klasyfikacji starego
wpisu oznacza hipotezę. Mock jest osobną kohortą i nie potwierdza realnych ulepszeń.
Wynik modelu nie może sam nadać wnioskowi statusu confirmed.

Udokumentowany wniosek rozpoczyna jako hipoteza. Niezależny Reviewer może go odrzucić.
Osobna decyzja `learning_lesson` właściciela dopuszcza rekomendację do kontekstu,
ale sama nie potwierdza jej prawdziwości. Potwierdzenie wymaga powiązanego, zaliczonego
porównania non-Mock oraz review i zgody właściciela. Zakres potwierdzenia jest jawny:
jakość/koszt/czas, a dla wniosków strategicznych również zaobserwowana metryka biznesowa.
Potwierdzony test pliku pozostaje faktem technicznym, nie dowodem popytu czy sprzedaży.
Treść rekomendacji nadal jest niezaufanym kontekstem, nie nowym uprawnieniem.

Właściciel może wycofać wniosek. Historia i wyniki nie są usuwane; wycofana rekomendacja
przestaje zasilać kolejne zadania. Ponowne dopuszczenie wymaga nowej wersji. Zmiana review
unieważnia wcześniejsze dopuszczenie, jeśli nie dotyczy tej samej zatwierdzonej oceny.

### Automatyczna ewaluacja

Dotychczasowe porównanie baseline/candidate zachowuje 20–30 przypadków, identyczne
wejścia i jedną próbę na zadanie. Właściciel może przekazać `case_checks`: dla każdego
przypadku 1–12 kontroli pól wyniku (`equals`, `contains`, `gte`, `lte`, `nonempty`).
Nie ma wykonywalnych wyrażeń ani oceniania własnej pracy przez LLM. Po zakończeniu
zadań istniejący worker automatycznie zapisuje wynik kontroli schematu, odwołań do
źródeł wejścia oraz kryteriów właściciela. Ręczna ocena nie nadpisuje tych kryteriów.
Bez `case_checks` pozostaje zgodna ścieżka ręcznych ocen właściciela.

Wynik uwzględnia minimalny przyrost jakości, próg każdego przypadku, brak krytycznej
regresji, relacje kosztu/czasu, całkowity budżet ewaluacji i opcjonalny próg biznesowy.
Nowa ewaluacja z dodatnim limitem przypadku wymaga także jawnego `max_total_cost_usd`.
Koszt jest porównywany na Decimal z istniejącym rozliczeniem; nieustalony koszt blokuje
zaliczenie. Deadline wykonania jest zapisany w snapshotach i sprawdzany przed dispatch.
Oddzielne okno obserwacji biznesowych wynosi domyślnie 30 dni. Sam scorer nie uruchamia
modeli, testów produktów, płatnego API ani dodatkowych zadań. Uruchomienie benchmarku
nadal wymaga właściciela, a płatne zadania — dotychczasowych odrębnych zgód i budżetów.

Wyniki biznesowe importuje wyłącznie właściciel do istniejącego rejestru źródeł.
Wymagane są realne zadanie i wersja instrukcji, wariant, eksperyment, produkt, platforma,
okres, waluta, metryki oraz pochodzenie. Import jest idempotentny i nie nadpisuje
obserwacji. Status `owner_attested` oznacza deklarację właściciela, nie niezależne
potwierdzenie przez konektor platformy. Nie sumujemy nakładających się okresów ani walut.
Porównanie wymaga zgodnych produktu/platformy/okresu/waluty oraz minimalnej liczby sprzedaży.
Metryki: konwersja albo wynik netto na sprzedaż; dla drugiej wymagany jest kod waluty.
Brak danych oznacza oczekiwanie lub niezaliczenie, nigdy zmyślone zero ani dowód wpływu
przyczynowego. Zakończony benchmark i jego obserwacje są zamrożone; nowa próba wymaga
nowej wersji propozycji.

Reviewer nadal ocenia propozycje niezależnie. Aktywacja kandydata wymaga pomiarów,
review i osobnej zgody właściciela; oceniony baseline musi nadal być aktywny.
Zgoda zapamiętuje poprzedni prompt. Rollback tworzy kolejną decyzję właściciela,
sprawdza aktywną wersję i wyłącza powiązane rekomendacje. Nie zmienia uprawnień,
budżetu ani konfiguracji strategii. Akceptacja rekomendacji strategicznej również
nie zapisuje automatycznie zmian w `config/business_strategy.json`.

### Trasy backendu

Wszystkie trasy mają istniejącą autoryzację API i prefiks `/v1`; zapisy wymagają tokena właściciela.

| Trasa | Zakres |
|---|---|
| GET /learning/analysis?simulation=false&days=30 | Analiza zespołu i strategii |
| GET /learning/lessons?simulation=false | Wnioski i stan potwierdzenia |
| GET /shared-experiences?state=confirmed | Filtr istniejącej pamięci |
| POST /learning/{proposal_id}/evaluate | Istniejące uruchomienie z rozszerzonymi kryteriami |
| POST /learning/{proposal_id}/outcomes | Udokumentowana obserwacja biznesowa |
| POST /learning/lessons/{id}/activation | Wniosek o decyzję właściciela |
| POST /learning/lessons/{id}/withdraw | Wycofanie rekomendacji |
| POST /learning/{proposal_id}/rollback | Wniosek o powrót do poprzedniego promptu |

**Wdrożenie 2026-12-22:** Ruff zmienionych plików przeszedł, obraz runtime zbudowano,
API i worker wymieniono bez odtwarzania PostgreSQL i n8n. Wszystkie usługi są healthy.
Kontrole HTTP potwierdziły readiness/liveness, dashboard i jego istniejący asset,
dziewięć ról, odczyt raportów i wniosków Learning dla danych rzeczywistych i symulacji,
filtry stanów wspólnej pamięci oraz rekomendacje właściciela. Potwierdzono odmowę
dostępu bez tokena API i wymaganie tokena właściciela, również dla aktywacji wniosku.
Kontrole nie tworzyły kampanii ani nie aktywowały instrukcji. Płatne wywołania są
wyłączone, budżet API wynosi zero, klucz OpenAI nie jest przekazywany do API ani workera.
UX/UI pozostaje bez zmian; dashboard używa `/assets/index-CFiT3pMo.js`.

Nie wykonano pełnej regresji, uruchomień biznesowych ani testów automatycznej ewaluacji,
współbieżności, zgodności legacy, rozmiaru kontekstu, porównywalności obserwacji,
zatwierdzania zmian i rollbacku. Te kontrole pozostają do uzgodnionego etapu walidacji.
Commit wdrożenia oznaczono `[skip ci]`, aby nie uruchamiać pełnej regresji w GitHub Actions.
Lokalne metadane: `.tools/learning-deployment.json`; poprzednie obrazy zachowano jako
`jarvisbusiness-app:before-learning-api-20261222192252` oraz
`jarvisbusiness-app:before-learning-worker-20261222192252`. Nie wykonywano rollbacku.

## Fundament inteligencji i autonomii — DEV, kontrola ograniczona

- `config/capabilities.json` i `app/capabilities.py`: wspólny, rozszerzalny katalog
  kompetencji, rodzajów pracy i narzędzi, z domeną, fazą wykonania oraz stanem integracji.
  Uprawnienia z bazy i kontrolowany adapter hosta są konieczne do użycia narzędzia.
  `GET /v1/capabilities` udostępnia autoryzowany podgląd; nie zmieniono UX/UI.
- `config/routing_policy.json` rozszerza istniejący Model Router o trudność, kompetencje,
  wymagania modelu, jakość i niezawodność względem kosztu. Aktywne trasy i ceny nadal
  przechowuje PostgreSQL. Profile jakości są założeniami konfiguracyjnymi, chyba że
  istnieją odpowiednie zakończone, niezależnie ocenione ewaluacje z pomiarami. Historia
  Mock pozostaje osobna. Snapshot zapisuje podstawę decyzji, próby i hash polityki;
  zmiana polityki blokuje wykonanie nieaktualnych nowych snapshotów. Nie zmieniono
  cenników ani nie potwierdzano dostępności modeli. Bootstrap przygotowuje alternatywne
  trasy jako wyłączone kandydatury; inicjalizacja z 2026-12-24 zarejestrowała 19 takich tras.
- Typowane zadania zawierają wymagane kompetencje, wybór narzędzi i opcjonalną kontrolowaną
  recepturę `ProductSpec`. Agent może rozbić cel na kroki i dostosować dalsze zadania do
  wyników przez istniejący graf i komunikację. Host zachowuje uprawnienia, obowiązkowe
  kontrole roli, ograniczenia delegowania i rund; receptura właściciela ma pierwszeństwo.
  Nie powstał drugi silnik wykonywania kodu. Dostępność programów sprawdza istniejący runtime.
- `ImprovementPlan` w istniejącym wniosku Learning obejmuje instrukcje, strategię, proces,
  routing i użycie narzędzi: wersję bazową, proponowane ustawienia, mierniki i próbę,
  plan porównania, limity kosztu/czasu i rollback. Host dostarcza wersje bazowe i weryfikuje
  źródła. Pełny plan jest w kanonicznym wyniku zadania; wspólna pamięć indeksuje go bez
  duplikowania treści. Zachowano niezależny review, zgodę właściciela i wycofanie wniosku.
  Istniejący executor porównań i rollback promptów obsługuje instrukcje. Pozostałe plany
  są rekomendacjami do osobnego zatwierdzonego wdrożenia i porównania; nie modyfikują
  automatycznie konfiguracji i nie uzyskują potwierdzenia na podstawie testu promptu.
- Research, produkty i QA korzystają z obecnych kolektorów oraz adapterów. Samoczynne
  wyszukiwanie sieciowe w kroku agenta wymaga dalszego adaptera; obecny research.search
  pozostaje oddzielnym pobieraniem. Sprzedaż ma jawny kontrakt kierunku integracji,
  nie działający konektor. Obrazy i publikacja pozostają za odrębnymi bramkami zgody.

Szczegóły przepływu i granic: [architektura](../architecture.md). Schemat pozostaje na
`0005`, tryb domyślny Mock, koszt API tej iteracji 0 PLN. Zakres kontroli wdrożenia opisano
powyżej; szersza walidacja funkcjonalna, pełna regresja i odbiór pozostają do uzgodnienia.

## Modularny Product Engine — DEV, kontrola ograniczona

- Dotychczasowy generator rozdzielono na rejestr adapterów, kontrolowane receptury,
  planowanie i sandbox wykonania. `product_factory.py` pozostaje zgodną fasadą.
  Adaptery obejmują Blender, OpenSCAD, CadQuery, openpyxl, PDF, SVG, HTML i n8n.
  Korzystają z istniejących zależności; nie dodano frameworka ani pakietów.
- `ProductSpec.selection=auto` z typowanymi wymaganiami wybiera najmniejszy dostępny
  zestaw adapterów pokrywający formaty, edytowalność i render. Uwzględnia preferencje
  oraz priorytety `capabilities.json.production`. Tryb jawnych formatów nadal działa.
  Brak wymaganej technologii kończy plan błędem; HTML nie udaje produktu 3D.
  Wykrywanie zależności nie wykonuje programów i jest oznaczone jako nieweryfikujące
  wykonania. Wersja adaptera jest oddzielona od wykrytej lub nieznanej wersji narzędzia.
- Katalog, dostępne adaptery i przypięty plan trafiają do kontekstu Creator Agenta.
  Snapshot obejmuje plan, zależności i hash kodu/receptur/polityki. Host sprawdza je
  przed wykonaniem; worker ponownie kontroluje dostępność. Nie zmieniono providerów,
  budżetów ani zgód. Wybór technologii nie pozwala uruchomić dowolnego kodu.
- Native tools otrzymują wyłącznie polecenia zapisane w adapterach, osobny katalog,
  oczyszczone środowisko bez sekretów, timeout i ograniczenia plików. POSIX ogranicza
  również CPU i rozmiar zapisu. Zachowano twardy deadline i sprzątanie grupy procesów
  istniejącego workera. To kontrolowane receptury w obecnym kontenerze, nie izolator
  pozwalający bezpiecznie uruchamiać obcy kod. Nie wykonuje się pobranych źródeł.
- Artefakty i pliki nadal zapisuje istniejący fenced finalize w PostgreSQL. Manifest
  zawiera linię produktu, numer wersji, rodzica, plan i raport produkcji z hashami plików,
  wersjami adapterów i czasami. Nowa wersja jest niezmienna; nie nadpisuje poprzednich
  plików i nie dziedziczy akceptacji. Blokada transakcyjna linii produktu odrzuca zapis
  na nieaktualnym rodzicu. Stare artefakty są prezentowane jako wersja 1 bez przepisywania.
- API budowy obsługuje wymagania automatyczne i `parent_artifact_id`; brak generacji
  w nowej budowie domyślnie żąda użytkowego 3D, a w rewizji przejmuje specyfikację rodzica.
  Creator ↔ Quality automatycznie wiąże poprawkę z poprzednim artefaktem. Dodano
  `GET /v1/products/{artifact_id}/versions`, bez zmian dashboardu.
- Quality ponownie waliduje zapisane bajty, komplet plików określony przez adaptery,
  hashe i raport produkcji. Zgoda właściciela nadal dotyczy konkretnej wersji prywatnego
  prototypu. Walidacja plików nie potwierdza wyglądu, ergonomii, dopasowania fizycznego
  ani popytu. n8n pozostaje nieaktywnym workflow manualnym bez zewnętrznych wywołań.
- Wspólna pamięć przechowuje odnośniki do produktu, wersji i kanonicznego wyniku.
  Learning otrzymuje agregaty formatów, wyników kontroli budowy, błędów oraz ograniczoną
  próbkę wersji z adapterami i czasami. Nie powstaje druga baza produktów ani doświadczeń.
  Dane Mock i rzeczywiste są rozdzielone; wyniki produkcji nie są wynikami sprzedaży.

Schemat pozostaje na `0005`; wersjonowanie wykorzystuje istniejące manifesty i blokady,
bez nowej migracji. Próba uruchomienia zapisała wersje i wyniki Mock w istniejących tabelach.
Receptury wciąż obejmują ograniczony
model tacki, arkusz wydatków, dokumenty/schemat SVG oraz prosty workflow n8n — silnik
nie deklaruje dowolnego modelowania CAD, fotografii ani podłączonych generatorów AI.
Zakres wykonanej podstawowej kontroli opisano powyżej. Szersze kontrole kompatybilności,
wyboru adapterów, ograniczeń zasobów i równoległych rewizji pozostają do uzgodnienia.

## Ograniczenia

Adaptacyjny kontroler umożliwia planowanie; fixture Mock pozostaje deterministycznym
scenariuszem technicznym. Nie dowodzi samodzielnego prowadzenia biznesu. Dotychczasowe
raporty odbioru dotyczą wcześniejszych wersji. Nie potwierdzają nowej koordynacji.
Ograniczone testy migracji i smoke nie zastępują regresji ani prób odporności.

Cel 100 → 10 → 3 nie jest jeszcze pełnym kontrolerem portfela. Jeden brief obejmuje
maksymalnie 10 nisz; kampanie nadal mają ograniczony zakres kroków. Wspólna pamięć
nie zamienia ocen agentów w zweryfikowane dane sprzedażowe. Dostępność narzędzi
zależy od istniejących integracji, autoryzacji źródeł i bezpiecznych receptur.
Nowe instrukcje w `prompts/` są kandydatami; wdrożenie kodu nie aktywuje ich automatycznie
w istniejącej bazie. Realne eksperymenty i aktywacja instrukcji wymagają osobnego etapu.

## Roadmapa

1. **Fundamenty:** kompetencje, pomiary, wyjaśnialny routing, bezpieczne kontrakty adapterów.
2. **Autonomia:** lepsze planowanie i adaptacja do wyników, wybór narzędzi, mierzalne kryteria
   oraz kontrolowane eksperymenty Learning z odwracalnym wdrożeniem.
3. **Technologie:** autoryzowany research, rozwój generatorów produktów i QA, konektory
   rzeczywistych wyników sprzedaży, uzgadnianie skutków zewnętrznych i idempotencja.
   Product Engine jest wdrożony z ograniczoną kontrolą; dalsza walidacja, a następnie
   kolejne kontrolowane receptury użytkowych 3D, szablonów, dokumentów i automatyzacji.
4. **Funkcjonalności biznesowe:** portfel 100 → 10 → 3, kontrolowany eksperyment po walidacji
   i zgodzie na wydatki, uczenie na realnych obserwacjach. Publikacja wymaga osobnej zgody.
5. **Na końcu:** osobowości agentów, optymalizacja instrukcji, UX/UI i pełna regresja.

Szczegółowe priorytety i warunki uruchomienia: [roadmapa](../roadmap.md).

Aktualizując dokument, oddzielaj wdrożone zachowanie, faktycznie wykonane sprawdzenia
i zamierzenia. Nie zapisuj sekretów, surowych danych klientów ani treści autoryzacji.
