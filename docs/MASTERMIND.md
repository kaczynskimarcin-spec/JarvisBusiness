# JARVIS Business — MASTERMIND

Aktualizacja: **2026-12-25**. Ten dokument oddziela wizję, stan DEV, zmiany kodu
oraz wykonane sprawdzenia. [Historia wdrożeń](history/MASTERMIND_2026-12-24.md)
zachowuje poprzednie ustalenia i dowody; nie opisuje automatycznie obecnego kodu.
Specyfikacja operacyjna: [JARVIS_AGENT_SPEC_v0.1.md](JARVIS_AGENT_SPEC_v0.1.md).

## Natywna produkcja 3D — naprawa i wdrożenie DEV

2026-12-25 naprawiono start Blendera: bufor PulseAudio 64 MiB naruszał limit pliku
8 MB jeszcze przed wykonaniem receptury. Procesy produkcyjne otrzymują `-noaudio`,
bez podnoszenia limitów. Osobna warstwa obrazu instaluje systemowy NumPy dla Pythona
Blendera; zależność uwzględniono też w konfiguracji CI. Obie ścieżki produkcji,
receptura i deklaratywne CSG, eksportują STL, GLB, kompresowany BLEND i render PNG.
GLB ma kontrolowaną konwersję jednostek, walidację samowystarczalności, geometrii
i wymagań produktu oraz obsługę zapisu/typów artefaktów. Adapter Blender ma wersję 2.

Osiem celowanych przypadków sprawdziło rzeczywiste narzędzia Blender/OpenSCAD/CadQuery,
worker → zapisane artefakty → Quality, odrzucenie uszkodzenia, dobór GLB, zasoby
zewnętrzne, timeout, izolację sekretów i niezmieniony limit plików. Cztery przypadki
przeszły w pierwszym przebiegu, pozostałe cztery po poprawieniu danych testowych
i jednoznacznego testu zapisu ponad limit. Ruff zaliczony. Testy DB tylko jarvis_test.

Wdrożono API i worker w DEV/8100; bez nowego DDL, rewizja 0007. Tryb MOCK,
budżet 0 i wyłączone płatne wywołania pozostają bez zmian. W odbiorze natywnych narzędzi
frontend miał identyczną sumę kontrolną jak wcześniej; zmiany Command OS wdrożono
później osobnym poleceniem, opisanym niżej. Backup DEV i obraz rollbacku są lokalnie w
`.tools/deployments/native-production/`. Bez pełnej regresji, publikacji i API modeli.
To odbiór technicznej produkcji, nie jakości estetycznej, fizycznego wydruku ani popytu.
[Dowody, ograniczenia i pliki odbioru](NATIVE_PRODUCTION.md).

## Frontend Command OS — wdrożony w DEV/8100

2026-12-25 przebudowano zalogowany interfejs według dostarczonego wzorca HTML:
pięć kategorii, mapa dziewięciu agentów, kompaktowe statystyki,
boczna kolumna decyzji/aktywności i osobna konfiguracja. Zachowano istniejące API,
formularze, uprawnienia, sterowanie, rozróżnienie Mock/real oraz ekran logowania.
Animacje nadal wynikają wyłącznie z nowych zdarzeń przekazań, bez odtwarzania historii
po zmianie procesu. Po osobnym poleceniu właściciela wykonano build TypeScript/Vite
i odtworzono kontenery API oraz workera. DEV działa na http://localhost:8100,
bez zmiany PostgreSQL/n8n i schematu 0007. Zachowano MOCK, budżet API 0 i wyłączone
płatne wywołania. Pierwsze wdrożenie nie obejmowało odbioru przeglądarkowego. [Zakres i kontrakty danych](COMMAND_OS_UI.md).

Przygotowano prywatny podgląd techniczny **Technical preview - Blender tray (Mock)**
w portfolio Produkty przez istniejący endpoint i kolejkę. STL/GLB/BLEND/PNG są
rzeczywistymi plikami, oceny modelu są Mock. Lokalne pliki są w
`artifacts/dev-preview/`; bez publikacji, zmiany budżetów i wznowienia Pilota 001.

## Dopracowanie UX/UI — odbiór przeglądarkowy

2026-12-25 poprawiono rozmieszczenie dziewięciu agentów, routing połączeń według
wymiarów kart, zawijanie nazw, wyrównanie ikon/przycisków, focus, miniatury produktów,
odstępy i widoki mobilne. Uproszczono komunikaty oraz ukryto techniczny identyfikator
kampanii w szczegółach. Długie tabele przewijają się z zachowaniem nagłówków.

Celowany odbiór w Chromium obejmował nawigację, szczegóły agentów, portfolio,
konfigurację i responsywność 320–1920 px. Bez kolizji kart/połączeń, ucinania nazw
oraz błędów JavaScript w sprawdzonych przebiegach. Zweryfikowano focus klawiatury,
Escape i powrót focusu. Wszystkie żądania modyfikujące dane były blokowane przez
skrypty odbioru; nie uruchamiano kampanii ani operacji właściciela. Build i wdrożenie
API/workera na localhost:8100; bez zmian backendu, DDL, danych biznesowych i logowania.
MOCK, budżet 0, płatne API wyłączone. Bez pełnej regresji. Szczegóły i granice odbioru:
[Command OS UI](COMMAND_OS_UI.md#dopracowanie-uxui--2026-12-25).

## Routing v1 — wdrożenie DEV i gotowość kampanii API

2026-12-25 właściciel zatwierdził dobór modeli z raportu jako bazę v1. Sol obsługuje
rutynowe planowanie, analizy, projektowanie i Learning; Astra krytyczne decyzje Managera
i niezależny review; Luna ekstrakcję/marketing/KPI; Terra kontrolę jakości. Faza i trudność
dobierają preferencję, a host zachowuje wszystkie bramki providerów, narzędzi i budżetu.
Szczegóły: [Routing v1](ROUTING_V1.md).

Dodano odczytowy raport modeli z kanonicznych Run/Job/CostEntry i ocen ewaluacji,
bez duplikowania pamięci: koszty, tokeny, średni czas/p95, skuteczność techniczna,
osobne hostowe QA oraz jakość z checks i niezależnym finalnym review. Mock, niepewne
koszty i brakujące pomiary pozostają jawne. Raport trafia do Learning, które proponuje
wersjonowane preferencje profili i wagi przez istniejące pilotaże, review, zgody i rollback.
2026-12-25 wykonano backup DEV, build i wdrożenie API/workera na 8100. Migracja
pozostaje na 0007; brak nowego DDL. Wszystkie dziewięć aktywnych promptów jest zgodnych
z pakietami repozytorium po synchronizacji przez wersje, akceptacje i aktywację owner API.
Usunięto blokery pojemności instrukcji i tokenów oraz zawyżone rezerwowanie całego
kontekstu trasy. Limity per rola są konfigurowalne, a job może je wyłącznie zawęzić.
MOCK, wyłączone trasy OpenAI i zerowe budżety pozostają aktywnym stanem DEV.

Bezpłatne metadane potwierdziły dostęp konta do Luna, Sol, Terra i Astra. Nie wykonano
generacji ani płatnego API. Przygotowano nową, oddzielną kampanię research-only:
5 hipotez → do 1 pogłębionej analizy → 0 produktów, maksymalnie sześć wywołań.
Górna wycena 8,92 PLN z buforami mieści się w proponowanych 10 PLN. Plan przypina
źródła, routing, katalog i polityki; niezależne pierwsze oceny pozostają zachowane.
Nie wznowiono Pilota 001 ani odrzuconej produkcji. Uruchomienie wymaga osobnej zgody.

Wykonano sześć testów celowanych na jarvis_test, Ruff i kontrolę usług/metod odczytu.
Siedem lokalnych generatorów przeszło kontrole plików; Blender zgłasza błąd sandboxa
i pozostaje ograniczeniem produkcyjnym. Obecny pilot nie wymaga produkcji. Źródła
są skąpe: z 47 obserwacji tylko 9 przeszło filtr tytułów, dla jednej z pięciu hipotez;
nie potwierdzono popytu ani sprzedaży. Brak danych może zakończyć kampanię wcześniej.
Bez pełnej regresji, zmian UX/UI i publikacji. [Raport gotowości](API_PILOT_READINESS.md).

Kolejność dalszych działań: zgoda właściciela na dokładny, aktualny plan do 10 PLN →
jednorazowy pilot i uzgodnienie usage/kosztów → ocena niezależnych rekomendacji →
uzupełnienie dowodów popytu i usunięcie ograniczeń produkcji → osobne zgody na produkt
i dalsze wydatki. Pomiar modeli zbiera dane bez automatycznej zmiany routingu.

## Wizja i zasady

Dziewięć ról współpracuje nad odkrywaniem potrzeb, ekonomiką, produkcją, QA, marketingiem
oraz uczeniem na rzeczywistych wynikach. Strategia: globalny rynek anglojęzyczny,
użytkowe modele 3D, szablony, automatyzacje, zasoby fotograficzne i inne produkty cyfrowe;
lejek **100 nisz → 10 analiz → 3 dopracowane produkty**. Liczników nie uzupełniamy fikcją.

Rozwijamy istniejące FastAPI, PostgreSQL, Alembic, kolejkę i kontrolowane adaptery.
Nie dodajemy frameworka agentowego ani drugiej pamięci. Właściciel zatwierdza wydatki,
publikację i zmiany strategiczne. Plan 500 PLN nie jest zgodą na wydatki; eksperyment
API do 10 PLN nadal wymaga osobnej zgody. Mock jest domyślny.

## Stan DEV — Pilot 001, 2026-12-24

Wdrożono zaległy kod P0/P1, dynamiczną produkcję, research i pętlę Learning do DEV
na porcie **8100**. API i worker działają w **MOCK**, z budżetem API 0 i wyłączonymi
płatnymi wywołaniami. Alembic `upgrade head` zakończył się na **0007**; nowe zmiany
wykorzystują istniejące JSONB i nie wymagają dodatkowej migracji.

Przed wdrożeniem zatrzymano API/worker i wykonano dump DEV. Kopię odtworzono na
osobnej bazie `jarvis_restore_pilot001` serwisu `test-db`: 168 zadań, 30 tabel,
rewizja 0007, zgodne z DEV sprzed Pilota. Kopia i identyfikator obrazu rollbacku
pozostają lokalnie w ignorowanym `.tools/deployments/pilot-001/`.
SHA256 kopii: `5220b0654c062f52c6242966daddbc86db6603ff5b0edc425f41640ed4ce50a4`.

Pilot **704ccd4a-b466-4b0a-a3c5-5a5779772238** ma zawężony zakres **5 → 1 → 1**,
40 zadań maksymalnie, Mock i zerowy koszt API. Rzeczywiste bezpłatne odczyty dostarczyły
pięć hipotez, ale żadna nie spełniła komercyjnych kryteriów kwalifikacji. Wybrany temat
jest wyłącznie badaniem wykonalności technicznej, nie zatwierdzoną okazją rynkową.
Szczegóły, ograniczenia i końcowy wynik: [Pilot 001](PILOT_001.md).

Właściciel odrzucił kolejną bramkę tworzenia prywatnego produktu i polecił zakończyć
na analizie. Portfel i workflow są **stopped**: 11 zakończonych zadań czterech ról,
zgodne zamrożone wejścia pierwszej pary ocen, 11 znanych zerowych wpisów kosztowych.
Manager i Reviewer wskazali `research_more`, finanse `insufficient_data`.
Nie wykonano produktu, QA, oferty ani zadania Learning. Brak danych sprzedażowych.

Usunięto bloker `no_affordable_route`: Mock mierzy własny rzeczywisty JSON wejścia,
bez doliczania instrukcji i narzutu protokołu, których nie używa. Limit wejścia pozostaje;
rozliczanie rzeczywistych providerów nie zostało poluzowane. Właściciel osobno zatwierdził
wznowienie tego samego workflow po naprawie. Kolejne bramki zachowują własne zgody.

To ograniczony odbiór operacyjny, nie pełna walidacja P0/P1. Nie uruchomiono pełnej
regresji, płatnego API ani publikacji. Poniższe opisy „niewdrożone” i „nie wykonano”
dokumentują stan wcześniejszych iteracji kodu; aktualny status jest w tej sekcji i raporcie Pilota.

## Poprzedni punkt odniesienia DEV

- Ostatni potwierdzony commit wdrożeniowy: **6750d09**, port **8100**, schemat **0007**.
- Commerce Engine, Market Research Engine, Product Engine, adaptacyjny graf i Learning
  są wdrożone z ograniczoną kontrolą uruchomienia. Nie oznacza to odbioru pełnego cyklu.
- Według raportu tego wdrożenia: API/worker/PostgreSQL/n8n healthy, provider Mock,
  APPROVAL_REQUIRED, płatne wywołania wyłączone. W tej iteracji nie sprawdzano usług.
- Wykonany wówczas backup/restore na test-db i kontrola migracji zachowały 2766 rekordów
  w 27 istniejących tabelach. Lokalizacja kopii, SHA256 i obraz rollbacku są w historii.
- Konta Etsy/Gumroad/Payhip i zdalne transporty sprzedaży pozostają niepodłączone.
  Harmonogramy nie zostały automatycznie aktywowane. Brak dowodu realnej kampanii/sprzedaży.

## Ustalenia audytu

**P0:** finalizacja mogła pozostawić częściowe efekty po błędzie domenowym;
wyjątek kontrolera mógł blokować claim/recovery; portfel narzucał Mock w handoffach;
brakowało wspólnego limitu dla powiązanych analiz, produkcji, Commerce i ewaluacji.

**P1:** receptury produkcji i techniczne QA mają wąski zakres; research opiera się na
próbkach dyskusji i importach, bez reprezentatywnego pokrycia rynku; analiza Commerce
uruchamia Learning bez zależnego review. Raporty sprzedaży nie są automatycznie
przypisane do eksperymentów baseline/candidate. Routing korzysta z priors, a budżety
workflow są dzielone równo między maksymalną liczbę kroków. Ollama nie ma pełnej ścieżki
w kontraktach i workerze. Dashboard nadal korzysta ze starszych widoków kampanii.

Zachowujemy fencing, idempotencję, niezależne pierwsze oceny, weto Reviewera, ograniczone
poprawki i delegowanie, osobny token właściciela, wersjonowanie oraz rollback.
Katalog narzędzi nie udziela uprawnień, a pamięć i źródła nie są instrukcjami systemowymi.

## Poprawki P0 w kodzie — niewdrożone i niezweryfikowane wykonaniem

### Atomowość i izolacja awarii

- `queue.finish_job`: rozliczenie kosztu pozostaje w transakcji zewnętrznej.
  Efekty `persist_result` i ich flush są w savepoincie. Błąd domenowy lub nieoczekiwany
  wycofuje efekty, usuwa wynik próby i kończy zadanie bez retry; koszt/niepewna rezerwacja
  i audyt pozostają. Receipt sukcesu powstaje dopiero po poprawnym zapisie efektów.
- `controller_runtime` daje wspólną granicę błędów, także importów, dla akceptacji,
  workflow, Commerce, ewaluacji i recovery. Nie dodaje kolejnego grafu ani dispatchera AI.
- Każdy rekord ma savepoint; wadliwe workflow/Commerce/ewaluacje otrzymują stan błędu,
  a odzyskiwanie wadliwej próby zachowuje niepewne środki. Wygaśnięcie zgody pozostaje
  skuteczne także przy błędzie jej powiązanego kontrolera. Logi nie zawierają payloadów.
- Awaria bazy uniemożliwiająca commit nadal wymaga istniejącej dzierżawy i recovery.
  Nie deklarujemy izolacji dowolnego zawieszenia procesu ani exactly-once usług zewnętrznych.

### Jeden zakres kampanii

- Kanonicznym korzeniem jest istniejący `ResearchPortfolio`. `campaign_policy` obsługuje
  politykę, admission, zgodę i odczyt stanu, bez nowej tabeli lub równoległej pamięci.
- `PortfolioCreate.execution` przypina jeden provider (`mock` albo `openai`), maksymalny
  koszt kampanii, limit pojedynczego zadania, łączną liczbę zadań oraz kursy dla ręcznych
  wydatków. Deadline pochodzi z portfela. Polityka nie ma endpointu samodzielnej zmiany.
- Domyślnie Mock/0 USD. Realny wariant potrzebuje dodatnich limitów i osobnej zgody
  `campaign_execution`; powstaje ona przez owner-only
  `POST /v1/research/portfolios/{id}/activation` i istniejące zatwierdzanie akceptacji.
  Sam wniosek lub konfiguracja nie aktywują budżetu. Odrzucenie zatrzymuje kampanię.
- Zgoda kampanii nie zastępuje indywidualnych zgód zadań OpenAI, LIVE, flagi płatnych
  wywołań, zweryfikowanych cen/FX, limitu pilotażu, polityk agentów ani zgód publikacji.
- Analizy i prototypy dziedziczą provider i limity zamiast narzuconego Mock. Pierwsze
  oceny Managera/Reviewera nadal mają identyczny zamrożony pakiet i osobne zadania.
- Commerce i analizy wyników dziedziczą korzeń z artefaktu/workflow. Ewaluacje dziedziczą
  go z zadania Learning. Kontrola wejść artifact_id/parent_artifact_id zapobiega
  odłączeniu powiązanej pracy od budżetu lub mieszaniu kampanii.
- Admission blokuje korzeń i liczy także zadania nieudane oraz czekające na zgodę;
  idempotentne ponowne zgłoszenie nie zużywa kolejnego kroku. Claim i dispatch ponownie
  sprawdzają przypięty zakres. Czas zadania jest ograniczony deadline kampanii.
- Pauza blokuje nowe admission i claim; rozpoczęte wykonanie może się zakończyć.
  Stop anuluje oczekujące i sygnalizuje zatrzymanie wykonywanych z zachowaniem rozliczeń.
- Harmonogramy pozostają Mock. Realny portfel tworzy właściciel jawnie; zgoda harmonogramu
  nie tworzy automatycznie kolejnych budżetów OpenAI. Stare portfele mają domyślny zakres
  Mock/0. Historyczne snapshoty i samodzielne zadania zachowują poprzednie zabezpieczenia.

### Wspólny budżet

- Istniejący `BudgetAccount` dostaje klucz `campaign:{portfolio_id}`. Claim/settle API
  blokują go w tej samej sortowanej kolejności co system, agent i job. Nie powstaje drugi
  manager kosztów. Systemowy budżet API nadal ma własny limit.
- Zgoda ręcznego wydatku Commerce rezerwuje limit w koncie kampanii. Wymaga zadeklarowanego
  przez właściciela konserwatywnego kursu danej waluty do USD, przypiętego do zgody kampanii
  i ważnego najwyżej do jej deadline. To oświadczenie właściciela, nie pobrany kurs rynkowy.
- Faktyczny koszt raportowany przez właściciela rozlicza tę samą rezerwację raz. Przekroczenie
  jest zapisane i blokuje konto; raport nie udziela zgody na przekroczenie. Kwoty nie są
  ponownie doliczane do budżetu na podstawie zbiorczych raportów sprzedaży.
- Po wygaśnięciu upoważnienia nie uwalniamy niepewnego wydatku automatycznie.
  Owner-only `POST /v1/commerce/publications/{id}/reconcile` pozwala rozliczyć
  `not_executed` (koszt zero) lub `failed_action` z faktycznym kosztem i uzasadnieniem.
  Nie tworzy to potwierdzenia publikacji ani aktywnego konektora.
- Samodzielne, historyczne oferty bez kampanii nie otrzymują wstecz fikcyjnych rezerwacji.
  Pełny nowy cykl musi zachować powiązanie z portfelem; nie należy przenosić pracy do
  samodzielnych zadań w celu obchodzenia jego limitu.

Schemat pozostaje **0007**: użyto istniejących JSONB, Approval, BudgetAccount i rezerwacji.
Nie wykonywano migracji, wdrożenia, testów, buildów, lintów ani płatnego API tej iteracji.
Kod P0 wymaga odrębnej walidacji przed wykorzystaniem go do wydatków.

## Dynamiczny Product Engine — kod przed walidacją i wdrożeniem

Zamiast rozszerzać katalog gotowych produktów dodano deklaratywny język projektu.
Stara receptura pozostaje zgodna, ale nie jest jedyną ścieżką. `design_brief` określa
niezmienny cel, odbiorcę, ograniczenia i kryteria odbioru; `requirements` określa
wymagane rezultaty. Creator proponuje `design`, a host wybiera dostępne adaptery.
Model nie może zmienić briefu/testów w poprawce ani dostarczyć kodu do wykonania.

- **3D:** kompozycja box/cylinder/sphere, union/difference/intersection, pozycje i rotacje.
  Host kompiluje dane do OpenSCAD lub interpretuje je w zaufanym CadQuery/Blender.
  Limity: 32 węzły, głębokość 10, rozwinięta praca CSG do 128, ograniczenia geometrii,
  plików, timeoutów i kampanii. To nie jest dowolny Python, import CAD ani organiczny sculpt.
- **Arkusze:** dowolne kontrolowane kolumny tekstowe/liczbowe oraz zależności arytmetyczne
  add/subtract/multiply/divide. Formuły generuje host, bez makr i linków. QA sprawdza
  formuły oraz opcjonalne przypadki liczbowe z niezmiennego briefu niezależną arytmetyką
  Decimal. Bez przypadków zakres to struktura formuł, nie potwierdzenie obliczeń.
  Nie uruchomiono silnika Excel/LibreOffice i nie deklarujemy jego zastąpienia.
- **Grafika/dokumenty/n8n:** kompozycje prostych figur SVG/PNG, swobodna bezpieczna treść
  PDF/HTML i graf kilku nieaktywnych literalnych rekordów n8n. N8n nie otrzymuje
  poświadczeń, wyrażeń, konektorów ani deklaracji dowolnej automatyzacji biznesowej.
- **Pętla:** projekt → faktyczne wykonanie → zapis wersji → niezależne techniczne/obrazowe
  QA → poprawka. Wykorzystuje istniejące TeamTask, kolejkę, gate właściciela i Creator ↔
  Quality. Błąd wykonania projektu może utworzyć osobne zadanie naprawcze tylko przy
  znanym koszcie, w limicie rewizji briefu/workflow i zwykłych kroków/czasu/budżetu.
  Nie ponawiamy niepewnych wywołań ani nie oznaczamy nieudanego zadania jako sukcesu.
- **Walidacja:** rzeczywiste pliki sprawdzane są według wymagań konkretnego produktu,
  a nie zawsze objętości tacki czy arkusza Expenses. Obejmuje granice wymiarów i objętości,
  manifold/winding, bezpieczne formuły, treść, manifest projektu i nieaktywny graf workflow.
- **Obrazy:** host bierze do 2 PNG z zapisanych plików, sprawdza SHA256, normalizuje do
  JPEG do 512 px i wiąże z zadaniem/zgodą. Rzeczywiste rendery Blender odróżnia od
  projekcji STL i kolumn arkusza. Brak rendererów PDF/HTML nie jest udawany; wymagane
  niepokryte cele wizualne blokują płatne admission. `visual_targets` pozwala właścicielowi
  jawnie określić zakres, np. STL bez oceny wizualnej towarzyszącego PDF.
- **Multimodalne QA:** osobne `visual_checks` muszą pokrywać kryteria i odwoływać się do
  rzeczywistych plików. Mock/niezałączony obraz nie daje pozytywnego potwierdzenia.
  Wymagana ocena wizualna blokuje akceptację, gdy jej nie wykonano albo nie przeszła.
- **Koszty i routing:** `vision_policy.json` domyślnie wyłączony, bez przypisanych modeli.
  Właściciel musi dostarczyć aktualny modelowy limit tokenów obrazu, detail i daty
  ważności. Wejście obrazowe mieści się w rezerwowanym limicie wejścia trasy, a rzeczywiste
  usage rozlicza dotychczasowy Budget Manager. Obowiązują wszystkie zgody P0 i LIVE.
  Schemat wyjściowy jest przypięty hashem; zmiana kontraktu wymaga nowego płatnego zadania
  i zgody. Duże schematy mogą wymagać jawnej konfiguracji trasy do 65536 tokenów wejścia
  i odpowiedniej rezerwacji — nie zwiększono automatycznie limitów istniejących tras.

Adapter deklaruje własny compiler, wymagane pliki i komponent projektu. Rozszerzenie
wymaga przeglądu kodu hosta, kontraktów i walidacji; nie jest importem narzędzia z URL.
Wersje projektu i pliki pozostają w Artifact/ArtifactFile, a Learning zachowuje istniejące
odnośniki do wyników produkcji, kosztów i błędów. Kandydaci promptów Creator/Quality v5
nie zostali aktywowani. Brak zmian UX/UI, frameworków, zależności lub DDL.

Nie wykonano testów, buildów, produkcji plików, wdrożenia ani płatnego API tej iteracji.
Dostępność programów nadal oznacza wykryte zależności, nie potwierdzone wykonanie.
Specyfikacja i przykład: [dynamiczne produkty](DYNAMIC_PRODUCTS.md).
Źródło formatu obrazów i zasad ich tokenizacji: [OpenAI Docs](https://developers.openai.com/api/docs/guides/images-vision).

## P1 Market Research — implementacja przed walidacją i wdrożeniem

Rozszerzono istniejące adaptery i SourceObservation, bez drugiej pamięci i zmian DDL.
HN obejmuje treść postów/komentarzy, Stack Exchange treść pytań z atrybucją/licencją,
a GitHub publiczne issues i repozytoria jako alternatywy. Nowe adaptery nie były
uruchamiane: dostępność w katalogu oznacza implementację, nie potwierdzone połączenie.
GitHub ma wspólny odstęp 65 s, cache i trwały backoff, z respektowaniem Retry-After
oraz X-RateLimit-Reset. Nie wykorzystujemy tokena GitHub ani prywatnych repozytoriów.

- Zapytania weryfikujące pozostają powiązane z pierwotną hipotezą; filtr słów kotwiczących
  odrzuca oczywiście nietrafne wyniki. Weryfikacja obejmuje potrzeby, skargi, alternatywy
  i wzmianki cenowe. To jawny triage leksykalny, nie semantyczny dowód dopasowania produktu.
- Deduplikacja obejmuje URL, wskazany URL pierwotny i identyczny tekst. Do pogłębionej
  analizy wymagane są aktualne potrzeby z co najmniej dwóch rodzin źródeł i dwóch
  przypisanych autorów. To korelacja źródeł, bez deklaracji statystycznej niezależności.
- TTL pobrania nie odmładza publikacji. Potrzeby mają horyzont 180 dni, ceny 30 dni;
  nieznana data publicznej wypowiedzi nie kwalifikuje jej jako aktualnego dowodu.
  Import właściciela pozostaje odrębnie oznaczonym oświadczeniem.
- Trend porównuje liczby pasujących dyskusji HN w sąsiadujących, pełnych okresach 28 dni.
  Brak porównywalności lub sprzeczne pomiary daje unknown. Jest to uwaga użytkowników,
  nie popyt zakupowy, wielkość rynku ani przychód. Liczniki popularności nie dowodzą sprzedaży.
- Ceny w tekście są niezweryfikowanymi wzmiankami; znak dolara nie ustala waluty.
  Ceny ofertowe konkurencji z importów są oddzielone od transakcji. Nie podłączono
  katalogów marketplace ani nie zadeklarowano dostępu do danych sprzedaży konkurencji.
- Ekonomika współdzieli EconomicsInput i calculate_finance: cena, prowizja, opłata stała,
  koszt jednostkowy, marketing, zwroty, podatek, nakład stały, czas i stawka pracy.
  Każde podane pole wymaga opisu pochodzenia (assumption albo owner_observed), okresu
  ważności i referencji dla obserwacji. Brak wartości nie oznacza zera. PLN/USD/EUR/GBP
  liczone są osobno, bez wymyślonego FX. Scenariusz stresowy: cena -20%, zwroty +5 pp,
  wybrane koszty i czas +20%; wynik jest scenariuszem, nie rzeczywistym zyskiem.
- Właściciel może uzupełnić ekonomikę przez PUT /v1/research/portfolios/{id}/economics/{candidate_id}.
  Zmiana po zakończonej analizie archiwizuje jej referencję i wymaga nowej niezależnej
  pary ocen; aktywnej analizy i uruchomionego produktu nie przepisujemy. Ponowna analiza
  nadal zużywa wspólny limit kampanii, kroków, kosztów i czasu; historia ograniczona do 50.
- Ranking uwzględnia rzeczywisty katalog Product Engine i wykryte zależności; brak
  możliwości obniża priorytet i blokuje produkt. Wykrycie programu nie dowodzi udanego
  eksportu. Fotografia pozostaje niedostępna; n8n ma wyłącznie ograniczony, nieaktywny graf.
- Produkt wymaga aktualnych wieloźródłowych potrzeb, sygnału zapłaty lub dodatniej
  przypisanej obserwacji sprzedaży, rozpoznanych alternatyw, niesprzecznych sygnałów,
  kompletnej dodatniej ekonomiki bazowej/stresowej, dostępnej technologii oraz zgodnych
  niezależnych ocen. Przy handoffie sprawdzamy kategorię i plan adapterów bez wykonania.
  Zero wybranych produktów jest prawidłowym wynikiem lejka 100 → 10 → 3.
- Learning otrzymuje referencje do kwalifikacji i blokad jako hipotezy we wspólnej pamięci;
  brak rekomendacji nie staje się fikcyjnym doświadczeniem sprzedażowym.

Nie wykonano testów, buildów, audytów, zbierania danych, wdrożenia ani płatnego API.
Pozostają: osobno zlecona walidacja, autoryzowane dane ofertowe/transakcyjne, weryfikacja
konkretnego projektu i reprezentatywność rynku. Szczegóły: [Market Research](MARKET_RESEARCH_ENGINE.md).

## Domknięcie Commerce → Performance → Learning → Reviewer — kod przed odbiorem

Wyniki Commerce mają zależny przebieg: Performance kończy analizę przed Learning,
a osobny Independent Reviewer ocenia wnioski i propozycje Learning. Stan trzech zadań
jest w istniejącej SharedExperience, z idempotencją, terminem, limitem i izolacją błędów.
Nie uruchomiono tej ścieżki ani płatnego API. Pierwsze niezależne oceny Managera
i Reviewera w kampanii oraz w Commerce pozostają niezależne.

Raporty sprzedaży otrzymują trace oferty, artefaktu/wersji, QA, workflow, kampanii,
jobów decyzyjnych, promptów, modeli, routingu i narzędzi. Nowe workflow przypinają hash
strategii. Stare bez wersji nie otrzymują wstecz wymyślonej identyfikacji. Znane koszty
USD, niepewne wpisy i brak pomiaru są oddzielone od deklarowanych kosztów i sprzedaży
w natywnej walucie. Nie deklarujemy przyczynowości ani pełnego zysku przy brakach kosztów.

BusinessOutcome może wskazać commerce_source_id. Zgodność okresu, produktu, platformy,
waluty, metryk i joba w trace jest sprawdzana; przypisanie baseline/candidate trafia
do tej samej SourceObservation, bez drugiego zapisu sprzedaży. Dla ewaluacji zmian
konfiguracji ta ścieżka jest wymagana. Brak przypisania, porównywalnych views, waluty
lub odpowiedniej próby blokuje kryterium biznesowe.

Instrukcje zachowują PromptVersion/LearningProposal. Zmiany routingu/narzędzi/process
mają wersjonowany plan i hash w SharedExperience, bazę porównania, mierniki i referencje.
Pierwsze review ocenia propozycję; osobna zgoda właściciela pozwala na ograniczony pilot
z zamrożonymi checks i parą baseline/candidate. Normalne kolejka, zgody zadań, uprawnienia,
provider i budżety nadal obowiązują. Potem host mierzy jakość, koszt, czas oraz dostępne
wyniki narzędzi/biznesu. Zmiany workflow wymagają odrębnych zakończonych workflow;
ich koszt/czas obejmuje cały proces. Mock nie potwierdza rzeczywistej poprawy.

Przed aktywacją promptu i konfiguracji dochodzi **finalne review zmierzonych dowodów**,
związane hashem z konkretną ewaluacją. Uwzględniono dla niego budżet; realne zadanie
Reviewera również wymaga własnej zgody wykonania. Historyczne ewaluacje bez tego zakresu
nie odblokowują nowej aktywacji. Zablokowany review nie jest automatycznie ponawiany.
Aktywacja i rollback konfiguracji mają własne zgody, kontrolę aktualnego baseline,
transakcyjną zmianę pod blokadą i previous_id. Wycofana wersja blokuje nowe efekty
finalizacji z zachowaniem rozliczenia kosztu P0 i oznacza powiązane wnioski jako wycofane.

Wykonywalne zmiany są wąskie: trzy wagi routingu (bez zmiany modeli/providerów/cen),
wybór już dozwolonych narzędzi i ograniczenie pętli nowych workflow. Nie podnoszą limitów
ani uprawnień. Nowa strategia, konektor, dowolna reorganizacja procesu lub format
pozostają rekomendacją wymagającą implementacji hosta, review i zgody właściciela.
Nie wykonujemy tekstowych ustawień jako kodu. Nie dodano tabel, frameworków ani UI.

Dokumentacja i endpointy: [pętla Learning](LEARNING_LOOP.md). Nie wykonano testów,
buildów, migracji, wdrożenia, aktywacji ani płatnych wywołań tej iteracji.

## Aktualny plan naprawczy

1. **Odbiór P0:** po osobnym zleceniu sprawdzić rollback częściowych efektów z zachowaniem
   kosztów, błędny rekord i import kontrolera, równoległy claim/settle, admission/idempotencję,
   niepewne koszty, pauzę/stop/deadline, odrzucenie zgody, provider mismatch, ręczne
   rezerwacje/rozliczenie/overspend i brak wpływu nowej polityki na niezależność Reviewera.
2. **Wdrożenie P0:** wykonane z backupem, restore na oddzielnej bazie, migracją do head
   i kontrolą uruchomienia. Pilot 001 nie zastępuje odłożonej walidacji odporności P0.
3. **P1 — pierwszy produkt:** osobno zweryfikować nowe adaptery, aktualność, deduplikację,
   wieloźródłowe bramki, scenariusze finansowe, ponowne niezależne oceny oraz odmowę wyboru
   przy niedostatecznych dowodach. Następnie wybrać wąski wykonalny problem, uzupełnić źródła i ekonomikę,
   zweryfikować nowy język projektu, eksporty native, zgodność starszych artefaktów,
   nienaruszalność briefu, przypadki liczbowe, pętle napraw i multimodalne QA (w tym
   brak quote/renderera i fałszywe referencje plików). Osobno odebrać nową zależną pętlę
   Commerce → Performance → Learning → niezależny Reviewer, kanoniczne przypisania
   eksperymentów, pilotaże konfiguracji, końcowe review dowodów, konkurencyjne aktywacje,
   wygasanie zgód oraz rollback promptów/routingu/narzędzi/workflow.
4. **Próba rzeczywista:** przygotować kampanię z proponowanym limitem do 10 PLN,
   uzyskać osobną zgodę. Pierwszy produkt może publikować ręcznie właściciel;
   pełna automatyzacja platform nie jest warunkiem pierwszego eksperymentu.
5. **Rozwój:** lepsze pokrycie rynku, kalibracja routingu, elastyczniejszy podział budżetu,
   kolejne receptury i autoryzowane konektory z outbox/fencing/reconciliation.
   Na końcu osobowości, strojenie instrukcji, UX/UI i uzgodniona pełna regresja.

Dokumenty: [architektura](architecture.md), [struktura](PROJECT_STRUCTURE.md),
[roadmapa](roadmap.md), [research](MARKET_RESEARCH_ENGINE.md),
[produkty](PRODUCT_STUDIO.md), [Commerce](COMMERCE_ENGINE.md).

## Docelowe granice JARVIS Core, Business i Personal

**JARVIS Core** to wspólny fundament: rejestry agentów, kompetencji i narzędzi,
wersjonowane kontrakty i instrukcje, kolejka z fencing/idempotencją, routing providerów,
budżety, akceptacje, audyt oraz mechanizmy przechowywania i wersjonowania pamięci.
Core nie zawiera strategii sprzedaży ani decyzji o platformach.

**JARVIS Business** korzysta z Core i posiada dziewięć ról biznesowych, strategię,
Research, Product Engine, Commerce, Performance oraz domenowe doświadczenia Learning.
Kampania zachowuje jeden wspólny limit i jawny trace decyzji, produktów oraz wyników.

**JARVIS Personal** pozostaje wyłącznie przyszłą koncepcją. Wymaga osobnego zakresu
funkcji: przyszła personalizacja oraz zarządzanie całym ekosystemem JARVIS należą
do JARVIS Personal. To kierunek rozwoju, bez implementacji w obecnym etapie.
Personal wymaga osobnego zakresu
danych, sekretów, uprawnień, narzędzi, budżetów i akceptacji. Współdzielenie mechanizmu
pamięci nie oznacza wspólnego dostępu do danych. Transfer Business ↔ Personal wymaga
wyraźnej polityki i zgody; nie dopuszczamy automatycznego mieszania kontekstów.

Najpierw stabilizujemy obecny modularny monolit i kontrakty. Ewentualne wydzielanie Core
ma być stopniowe, bez przepisywania działającej infrastruktury. W tej iteracji nie dodano
Personal, usług, frameworków ani nowych granic wdrożeniowych.

## Jednorazowy Pilot API E2E 001 — przygotowany, bez uruchomienia

2026-12-25 przygotowano profil 5 hipotez → 1 analiza → do 1 produktu → QA →
końcowy Independent Reviewer → prywatna oferta. Zachowano Financial Analyst,
niezależne pierwsze oceny Managera/Reviewera i osobną zgodę na produkcję.
Maksymalnie 9 wywołań, bez retry/poprawek/delegacji i publikacji. Proponowany limit
20 PLN; górna wycena z buforami 15.16 PLN. To odrębny zakres od research-only 10 PLN.

Panel Kampanie pokazuje plan, modele, tokeny, wycenę, źródła i blokady. Przygotowanie
używa istniejących Workflow/WorkflowStage, ResearchPortfolio, Approval i wspólnego
budżetu. Nie zmienia domyślnej adaptacyjnej orkiestracji. Start wymaga osobnej zgody
budżetowej i późniejszej kontrolowanej aktywacji runtime. MOCK/0/paid=false pozostają.
Przed planem zebrano 28 rzeczywistych obserwacji w pięciu bezpłatnych zapytaniach
Stack Exchange; niepowiązane wyniki HN odfiltrowano. Obserwacje nie potwierdzają sprzedaży.

Sześć testów celowanych jarvis_test i Ruff zaliczone; build i odczyt panelu w Chromium
zaliczone. Bez płatnego wykonania, nowego produktu, nowej migracji i pełnej regresji.
[Plan, koszt i bramki uruchomienia](API_E2E_PILOT.md).

### Odczyt gotowości — 2026-12-25, 13:52 Europe/Warsaw

Odczyt istniejącego API, bez uruchamiania zadań: workflow
`5e20bb1a-9688-4a72-b613-aae777cf4ea4` ma status `stopped`, bez zapisanych etapów.
`can_start=false`. Zgoda `a500ced4-7a73-4293-aada-0378e66d5e2a` ma status
`approved` (decyzja właściciela z dashboardu 11:03:37), ważna do 2026-12-25
17:03:21 Europe/Warsaw. Zgoda dotyczy zamrożonego planu; nie odblokowuje
zatrzymanego workflow ani płatnego środowiska.

Zakres pozostaje 5 hipotez → 1 analiza z finansami i niezależnymi pierwszymi
ocenami → maksymalnie 1 produkt → QA → końcowy Reviewer → prywatna oferta.
14 obserwacji, do 9 wywołań, bez retry/poprawek i publikacji; produkcja wymaga
oddzielnej akceptacji. Limit właściciela 20 PLN, runtime 3.50138523 USD;
zamrożona górna wycena 15.1550533376 PLN z buforami, nie nowa wycena rynkowa.

API zgłasza blokady: nieautoryzowane limity agentów i wspólnego budżetu,
nieaktywne trasy modeli, brak klucza w runtime, wyłączony płatny runtime,
brak autoryzacji budżetu runtime, brak konfiguracji FX i workera LIVE.
Blender nie jest zgłaszany jako bloker; ten odczyt nie zastępuje testu produkcji
ani potwierdzenia dostępu konta OpenAI do modeli.

Dashboard: Kampanie → Pilot API E2E 001 → Zakres, modele i gotowość.
Przycisk „Uruchom kampanię” pojawia się wyłącznie w sesji właściciela przy
`can_start=true`. Obecnego zatrzymanego szkicu nie można wznowić zwykłym
sterowaniem. Po wygaśnięciu/zmianie planu dostępne „Odśwież plan · nowa zgoda”
zastępuje nieuruchomiony szkic i wymaga ponownej akceptacji; samo odświeżenie
nie aktywuje wydatków. Przed startem potrzebna jest osobno autoryzowana
konfiguracja runtime i ponowna kontrola gotowości. W tej iteracji nie zmieniono
konfiguracji, zgód ani stanu kampanii i nie wykonano płatnych wywołań.

### Gotowość nowego planu — 2026-12-25, po konfiguracji LIVE

Nowszy stan zastępuje powyższy odczyt: na polecenie właściciela aktywowano tylko
trasy OpenAI wymagane przez dziewięć kroków pilota, limity pojedynczych zadań
według wyceny oraz wspólny limit systemu i uczestniczących agentów 3.50138523 USD.
Nie zmieniono uprawnień, narzędzi ani instrukcji. Bezpłatny GET /v1/models
potwierdził poprawność lokalnego klucza i dostęp do czterech przypiętych modeli;
nie dowodzi to jeszcze poprawności płatnego wywołania ani dostępnego salda konta.
Oficjalny cennik OpenAI zweryfikowano ponownie. Najnowsza tabela NBP
249/A/NBP/2026 z 23 grudnia nadal podaje 4.1542 PLN/USD. Runtime FX ważny do
2026-12-26 00:00 UTC; ważność samego planu jest krótsza.

DEV API i worker działają w LIVE przez jawny override
`compose.dashboard-live.yaml`; podstawowy compose pozostaje domyślnie MOCK.
Klucz i parametry lokalne pozostają w ignorowanym `.env`. Obie usługi healthy.
Worker ma dostęp do sieci zewnętrznej. Przed aktywacją odczyt nie wykazał
oczekujących zadań ani aktywnych workflow. Nie uruchomiono kampanii.

Nowy workflow: `2444fc04-10e0-421f-9beb-32ffcc67c248`, status `paused`.
Nowa zgoda: `5d196ca2-618d-42d9-98c0-51c075dfcd2a`, status `pending`.
Hash: `d28313ded9aa4dbabb6e928ab425e7438302f09716c01d361dd9ed1ad71e4c6a`.
Plan ważny do 2026-12-25 19:58:39 Europe/Warsaw, 14 obserwacji, ten sam zakres
i limit 20 PLN (cap 3.50138523 USD; górna wycena 15.1550533376 PLN).
Odczyt gotowości zwraca wyłącznie `owner_budget_approval_required`;
`can_start=false`, 0 etapów i 0 tokenów OpenAI. Stara zgoda nie została
przeniesiona na nowy plan. Zatrzymany szkic zachowano w historii.

Uruchomienie przez właściciela: Decyzje → zatwierdzenie nowej kampanii i limitu
20 PLN → Kampanie → Pilot API E2E 001 → „Uruchom kampanię”. Panel odświeża
gotowość co pięć sekund; przycisk pojawi się po zgodzie, o ile pozostałe warunki
nadal są spełnione. Osobna zgoda produkcyjna nadal obowiązuje. Bez publikacji.
Sama konfiguracja LIVE nie stanowi zgody na wydatki; w tej iteracji nie
zatwierdzono nowego planu ani nie wykonano płatnego żądania.

Ponowne wdrożenie tej konfiguracji:
`docker compose -f compose.yaml -f compose.dashboard-live.yaml up -d --no-deps --wait api worker`.
Powrót do domyślnego MOCK: zwykłe `docker compose up -d --no-deps --wait api worker`
przy lokalnych JARVIS_MODE=MOCK, JARVIS_API_BUDGET=0 i JARVIS_PAID_CALLS_ENABLED=false.
Nie zmieniano schematu ani nie wykonywano pełnej regresji.

Końcowy odczyt podczas kontroli dashboardu: nowa zgoda ma już status `approved`
(nie była zatwierdzana przez skrypt tej iteracji), workflow nadal `paused`.
API zwraca `blockers=[]`, `can_start=true`; Chromium potwierdził widoczny panel
kampanii i przycisk uruchomienia. Skrypt przeglądarkowy blokował wszystkie metody
poza GET. Startu nie wykonano. Powyższy stan `pending` dokumentuje moment
przygotowania, a nie końcowy status. Kontrola kolejki/wywołania po starcie nie
wchodziła w zakres tej iteracji.
