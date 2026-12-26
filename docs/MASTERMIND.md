# JARVIS Business — MASTERMIND

Aktualizacja: **2026-12-26**. Bieżące ustalenia znajdują się tutaj; zapisy
wcześniejszych wdrożeń i incydentów są [w archiwum](history/MASTERMIND_2026-12-26_before_cleanup.md).
Historyczny limit, zgoda lub udany test nie potwierdza aktualnej gotowości kampanii.

## Cel i granice

Autonomiczny zespół biznesowy odkrywa potrzeby, porównuje okazje, analizuje ekonomikę,
tworzy prywatne produkty, sprawdza jakość i przygotowuje oferty. Dziewięć ról:
Manager, Independent Reviewer, Market Research, Financial Analyst, Product Creator,
Quality, Marketing, Performance i Learning. Właściciel obsługuje system z dashboardu.

Strategia: globalny rynek anglojęzyczny, 100 nisz → 10 analiz → 3 dopracowane produkty.
Priorytet: użytkowe 3D, szablony, automatyzacje, zasoby fotograficzne i inne skalowalne
produkty cyfrowe. Agenci dobierają nisze i platformy według dowodów; brak dowodów
może uzasadniać zakończenie bez produktu. Konfiguracja: `config/business_strategy.json`.
Preferowane są bezpłatne źródła i deterministyczne narzędzia. Popularność nie dowodzi sprzedaży.

## Architektura i decyzje

- Jeden adaptacyjny graf zadań, jedna kolejka PostgreSQL i wspólna pamięć.
  Manager deleguje i nadzoruje; agenci przekazują typowane wyniki i pytania.
- Pierwsze biznesowe oceny Managera i Reviewera mają ten sam zamrożony pakiet
  dowodów, bez wzajemnego podglądu. Konflikty i poprawki są ograniczone.
- Research uzupełnia luki dowodowe; Financial Analyst korzysta z obliczeń
  deterministycznych. Product Engine przyjmuje deklaratywne projekty, a Quality
  niezależnie odczytuje zapisane pliki i ocenia wymagania produktu.
- Learning analizuje również kampanie nieudane i zatrzymane. Wnioski, hipotezy,
  symulacje i rzeczywiste obserwacje pozostają rozdzielone. Ulepszenia wymagają
  pomiarów, niezależnego review, właściwej zgody, wersjonowania i rollbacku.
- Budżet, publikacja i zmiany strategiczne pozostają pod kontrolą właściciela.
  Zaplanowane 500 PLN nie jest zgodą na wydatki. W autonomicznym zakresie dopuszczamy
  jedną naprawczą próbę błędnej odpowiedzi po rozliczeniu kosztu; niepewne koszty
  pozostają zablokowane i nigdy nie wywołują automatycznego ponowienia.
- Zachowujemy fencing prób, idempotencję, atomowe efekty i stałą kolejność blokad.
  Sekrety pozostają w ignorowanym `.env`. Brak dowolnego shella lub kodu modelu.
- Szablony legacy i adapter pilota obsługują zapisane przebiegi i ich zgody.
  Są warstwą zgodności, nie drugim schedulerem nowych kampanii. Ich usunięcie
  wymaga migracji istniejących danych, nie samego usunięcia pliku.

[Architektura](architecture.md) · [Struktura projektu](PROJECT_STRUCTURE.md) ·
[Specyfikacja operacyjna](JARVIS_AGENT_SPEC_v0.1.md).

## Stan DEV i ograniczenia

Dashboard/API: `http://localhost:8100`, n8n: `http://localhost:5688`.
PostgreSQL bez portu hosta, schemat do `0009`. Start bazowy pozostaje Mock/0 USD;
DEV był osobno przygotowany jako LIVE. Sam tryb LIVE nie udziela zgody na zadanie.
Aktywny routing TEST przypina dziewięć ról do Luny bez eskalacji; Balanced v1
zachowano do późniejszego przywrócenia. Cleanup nie zmienia modeli, polityk ani zgód.

Dashboard obsługuje tworzenie, sterowanie, ponawianie nieudanych etapów oraz kosz
kampanii i produktów. Usunięcie jest odwracalne i zachowuje koszty, pliki i historię.
Aktywne zadania lub niepewne rozliczenia blokują usunięcie kampanii. Przywrócenie
niczego nie uruchamia. Termin, budżet, weto i wymagane zgody nadal obowiązują.

Istnieją adaptery Blender/OpenSCAD/CadQuery, HTML, XLSX, PDF/SVG i n8n. Dostępność
jest wykrywana w środowisku wykonania; binding nie jest dowodem poprawnego wykonania.
Wizualne QA przez model pozostaje wyłączone w polityce. Nie wolno zastępować go
kontrolą formatu. Aktywne konta sprzedażowe i automatyczna publikacja nie są gotową
integracją. Wyniki Mock i testy plików nie dowodzą popytu ani rentowności.

Ostatni rozpoznany błąd eksperymentu adaptacyjnego dotyczył odwołań Learninga
spoza właściwego raportu. Schemat wiąże report_id z jego własnymi source_job_ids;
raport bez zadań wymaga pustej listy. Nie obniżono walidacji ani nie ponowiono
płatnej próby w ramach naprawy. [Zapis eksperymentu](ADAPTIVE_EXPERIMENT_001.md)
jest historyczną wyceną, nie aktualną autoryzacją. Bieżący stan i ważność zgód
należy odczytywać z dashboardu.

Pełny rzeczywisty E2E i jakość biznesowego produktu nie są potwierdzone.
Historia ograniczonych odbiorów: [Pilot 001](PILOT_001.md),
[natywna produkcja](NATIVE_PRODUCTION.md), [incydent Reviewera](REVIEWER_INCIDENT.md).

## Cleanup 26.12.2026

Usunięto martwe `stage_handoffs` z nieużywaną mapą zależności, `simple_tools`,
protokół `AIProvider` bez implementujących konsumentów i nieużywane deklaracje UI.
Potwierdzenie: referencje w kodzie/testach/skryptach oraz kontrola TypeScript.
Rzeczywiste handoffy grafu, heartbeat i kontrolowane narzędzia pozostają.

Scalono kontrolę rozliczeń retry/odzyskiwania. Stałe instrukcje hosta przeniesiono
do istniejącego `prompt_bundle`, bez zmiany ich treści i aktywnych wersji.
Storage i worker korzystają bezpośrednio z Product Engine/katalogu adapterów;
stara fasada importów pozostaje dla istniejących klientów i testów.
Nie dodano frameworków, zmian schematu, funkcji biznesowych ani nowej orkiestracji.

Dokumentacja operacyjna oddziela bieżącą architekturę od historycznych stanów.
Nie usunięto zapisów incydentów, istniejących wyników, kont budżetowych ani migracji.
Kontrole: Ruff całego `app/scripts/tests`, TypeScript z wykrywaniem martwych
deklaracji, build oraz lokalne linki dokumentacji przechodzą. Treść trzech
przeniesionych instrukcji porównano znak po znaku z kopią sprzed cleanupu.
Celowana regresja sześciu plików: **92 passed, 4 failed**. Wszystkie cztery
niepowodzenia odtworzono także na kodzie sprzed refaktoryzacji:

- `test_luna_pilot_real_blender_artifact_qa_final_review_offer_without_network`:
  `no_affordable_route` po wcześniejszych poprawnych etapach.
- `test_product_queue_real_child_files_downloads_previews_and_acceptance`:
  kontekst QA przekracza dawną asercję 5000 bajtów.
- `test_business_workflow_passes_recipe_to_creator_and_quality` oraz
  `test_real_mock_workflow_emits_transactional_handoffs_without_anchoring`:
  przebiegi legacy pozostają running w granicach tych testów.

To wcześniejsze problemy do osobnej diagnozy, nie zaliczone testy. Nie zmieniano
oczekiwań, limitów ani walidacji, aby ukryć błędy. Testy używały wyłącznie
izolowanej `jarvis_test`, Mock i atrap transportu; nie wykonano płatnego API
ani nie modyfikowano kampanii DEV. Pełnej regresji nie wykonywano.

Wdrożenie cleanupu na **localhost:8100** zakończone. API i worker healthy;
dashboard i readiness zwracają 200, chroniony endpoint bez tokena 401.
Zachowano 9 agentów, 21 kampanii i 16 produktów; aktywna kolejka jest pusta.
Nie zmieniano runtime modeli, istniejących zgód, limitów ani schematu bazy.

## Priorytety

### Jeden zatwierdzony zakres kampanii — 26.12.2026

Aktualne zatrzymanie `Eksperyment adaptacyjny Luna 001` wynikało z walidacji
`campaign_reflection_evidence_not_in_context` w pierwszym zadaniu Learninga.
Nie zapisujemy surowej odpowiedzi providera, więc nie odtwarzamy jej brakujących
identyfikatorów. Po wcześniejszym związaniu schematu z właściwym raportem nie było
nowej płatnej próby. Niezależnym problemem były nakładające się zgody kampanii,
każdego zadania oraz prywatnej produkcji.

Nowy formularz tworzy istniejący workflow adaptacyjny z `autonomous=true`.
Jedna zgoda `campaign_execution` obejmuje zadania agentów, prywatne artefakty,
QA, ograniczone poprawki i ofertę. Po zatwierdzeniu właściciel uruchamia kampanię;
pośrednie `job_execution`, `workflow_product` i decyzje potwierdzające samo
zatrzymanie nie powstają w tym zakresie. Reviewer zachowuje niezależność i weto.
Brak nowych dowodów lub nierozwiązany konflikt daje jawne zakończenie, bez
wymuszenia produktu i bez pętli kolejnych akceptacji.

Znany błąd kontraktu odpowiedzi może otrzymać najwyżej jedną naprawczą próbę
danego zadania. To nowy Job z odnośnikiem do poprzedniego, informacją o błędzie
i niezmienionym budżetem kampanii. Wszystkie próby zużywają ten sam limit kroków.
Timeout, awaria API, niepewne rozliczenie, brak uprawnień lub wyczerpanie limitów
nie uruchamiają automatycznego retry. QA nadal może zlecać ograniczone poprawki
projektu w istniejącej pętli Creator ↔ Quality.

Snapshot zadania zawiera hash wejścia i pełnej konfiguracji; wykonanie ponownie
sprawdza zgodę kampanii, model, uprawnienia, terminy i atomowy budżet. Nie dodano
silnika ani kolejki. Nie zmieniono routingu Luna. Publikacja, zakupy, reklamy,
aktywacja ulepszeń i zmiany strategiczne pozostają poza tym zakresem.

Dawnych zgód nie rozszerzamy automatycznie. Akcja dashboardu „Przygotuj autonomiczny
przebieg” tworzy nowy wniosek na bazie istniejącego workflow, bez resetu kosztów,
wyników i deadline. Historyczne piloty wymagające szczególnych warunków zachowują
zgodność, a nowe kampanie używają zwykłego workflow. Przygotowanie niczego nie uruchamia.

DEV: API i worker przebudowane i uruchomione na `localhost:8100`, schemat pozostaje
`0009`. Backup przed zmianą zakresu: ignorowane
`artifacts/adaptive-experiment-001/before-autonomy.dump` (indeks archiwum odczytany).
Nowa zgoda kampanii `475e5fea-04c7-4338-b80a-4b20f9ee03a0` oczekuje w Decyzjach;
stara zgoda pozostaje niezmieniona. Limit **0,43 USD / 20 zadań**, już rozliczono
**0,00248730 USD**. Kampania wstrzymana, zero aktywnych zadań i niepewnych rezerwacji.
Termin pozostaje **27.12.2026 01:56 CET**. Uruchomienie: zatwierdzić nowy zakres
w Decyzjach, następnie wybrać Uruchom w Kampaniach. Zwykły start obejmie przygotowaną
naprawę Learninga; nie powtarza poprawnych wyników i nie resetuje starych kosztów.

Kontrole lokalne: `test_workflow_system.py` **20 passed**, w tym pełny graf dziewięciu
ról, niezależne oceny, brak pośrednich zgód, integralność snapshotu, zachowanie starej
zgody, ograniczone odzyskiwanie i blokada niepewnego kosztu. Szerszy celowany zestaw
pięciu plików: **87 passed, 1 failed, 1 deselected**. Jedyny błąd dotyczył dawnego
fixture dashboardu dodającego Job poza grafem (zakaz istniał przed tą zmianą).
Fixture przełączono na normalne `create_internal`/`admit`; osobne ponowienie testu:
**1 passed**. Oczekiwania projekcji i zabezpieczenie admission pozostają niezmienione.
Ruff całego `app/scripts/tests`, TypeScript i build przechodzą. HTTP: dashboard i readiness
200, endpoint agentów bez tokena 401. Nie wykonywano pełnej regresji ani płatnego API.

1. Domknąć kontrolowany przebieg adaptacyjny po akceptacji właściciela. Mierzyć
   wykonanie planu, jakość dowodów, poprawki, koszty i kompletność wyniku.
2. Na podstawie błędów usprawniać zdolności całego zespołu. Nie maskować braków
   danych, niedostępnych narzędzi ani problemów produktu zmianą kryteriów.
3. Walidować technologie i podłączać autoryzowane wyniki sprzedaży. Learning
   porównuje mierzalne rezultaty z wcześniejszymi, z zachowaniem kohort.
4. Dopiero potem stroić osobowości, instrukcje i UX/UI oraz wykonać pełną regresję.

[Roadmapa i kryteria odbioru](roadmap.md).

## JARVIS Core, Business i Personal

**Core**: wspólne rejestry, kontrakty, kolejka, narzędzia, routing, budżety,
akceptacje, audyt i mechanizmy pamięci. **Business**: research, ekonomika,
produkty, oferty i wyniki rynku. To granice odpowiedzialności, nie osobne
wdrożone aplikacje. **Personal** pozostaje przyszłą koncepcją personalizacji
i zarządzania ekosystemem; nie jest implementowany. Wymaga osobnego zakresu
danych, sekretów, uprawnień, budżetów i zgód. Wspólny silnik nie daje wspólnego
dostępu do prywatnych danych.
