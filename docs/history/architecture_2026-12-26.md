> Archiwum sprzed cleanupu 26.12.2026. Stany, limity i zgody opisują
> historyczne kontrole. Aktualny stan: [MASTERMIND](../MASTERMIND.md).

# Architektura JARVIS Business

Frontend Command OS (wdrożony DEV/8100, 2026-12-25): istniejące `main.tsx` i `CommandCenter.tsx`
otrzymały układ według wzorca HTML, z izolowanymi stylami `command-os.css`.
Bez zmian architektury backendu i logowania. Rejestry i operacje pozostają przy
istniejącym kliencie `/v1/*`; mapa i aktywność korzystają z odczytu command-center.
[Nawigacja, dane i status odbioru](../COMMAND_OS_UI.md). Wykonano build TypeScript/Vite
i uruchomiono zmienione kontenery API/workera; bez pełnej regresji i testów przeglądarkowych.

Routing v1 (wdrożony w DEV/8100, 2026-12-25): `routing_baseline.py` interpretuje
zatwierdzone preferencje ról/faz, `model_router.py` egzekwuje istniejące bramki,
a `model_measurements.py` odczytuje kanoniczne koszty, czasy, wyniki i niezależnie
przejrzane oceny. Metryki zasilają istniejący Learning bez nowej tabeli/kolejki.
Optymalizacja profili używa wersji, pilotaży i rollbacku `learning_changes.py`.
[Kontrakt i ograniczenia](../ROUTING_V1.md). Instrukcje dziewięciu ról zsynchronizowano
przez istniejące API wersjonowania, zgód i aktywacji. Konfigurowalne pojemności
wejścia/wyjścia i konserwatywna rezerwacja rzeczywistego wejścia zachowują bramki budżetu.
Jednorazowy runner kampanii przypina źródła, katalog, routing i polityki; wykorzystuje
istniejący ResearchPortfolio jako wspólny limit, kolejkę, fencing i audyt. Sześć zadań
research-only ma po jednej próbie; po zakończeniu lub błędzie portfel jest zamykany,
a tymczasowe polityki przywracane bez zwalniania niepewnego kosztu. Domyślne usługi
pozostają MOCK/0. [Gotowość kampanii](../API_PILOT_READINESS.md).

## Aktualizacja operacyjna — Pilot 001

2026-12-24 wdrożono zaległy kod P0/P1 w DEV/8100 i wykonano backup/restore na osobnej
bazie test-db oraz `upgrade head` do 0007. Ograniczony Pilot Mock zakończono na analizie
decyzją właściciela; produkcja nie została zatwierdzona. Nie jest to pełny odbiór
architektury. [Raport](../PILOT_001.md), [aktualny stan](../MASTERMIND.md).
Poniższe opisy stanu „przed wdrożeniem” zachowują kontekst wcześniejszych iteracji.

Docelowy podział jest logiczny: **Core** udostępnia wykonanie, rejestry, kontrakty,
budżety, akceptacje, audyt i mechanizm pamięci; **Business** posiada strategię,
dziewięć ról i silniki domenowe. **Personal** to wyłącznie przyszły konsument Core,
z oddzielnymi danymi, sekretami i politykami. Nie zaimplementowano Personal ani
automatycznej wymiany kontekstów. Szczegóły granic i kolejności w MASTERMIND.

## Poprawki P0 w kodzie — przed walidacją i wdrożeniem

Stan DEV poniższych silników opisuje wdrożenie `6750d09`/`0007`. Nowe poprawki P0 nie
zostały uruchomione. Aktualny plan i archiwum dowodów: [MASTERMIND](../MASTERMIND.md).

`campaign_policy.py` przypina do istniejącego ResearchPortfolio jeden provider,
deadline, limit wszystkich zadań i koszty. Nie dodaje kontrolera grafu: workflow nadal
wykonuje istniejące `collaboration.py`, a Commerce ograniczony adapter czterech zadań.
Wspólne admission w `enqueue_agent` wiąże snapshot z kampanią i odrzuca zmianę providera,
przekroczenie limitu albo wejście łączące różne kampanie. Kolejne etapy zachowują
idempotencję, niezależne pierwsze oceny i zgodę właściciela.

Nowe handoffy researchu wybierają provider z polityki portfela; domyślnie Mock/0.
OpenAI wymaga osobnego `campaign_execution` oraz dotychczasowych zgód job_execution,
LIVE, flagi płatnych wywołań i kontroli cen/FX. Harmonogramy nie tworzą realnych kampanii.
Samodzielne zadania i historyczne snapshoty zachowują istniejące zabezpieczenia.

`BudgetAccount(campaign:{id})` jest dodatkowym kontem istniejącego Budget Managera.
Sortowana kolejność blokad obejmuje agent, campaign, job i system. Rezerwacja próby
oraz rozliczenie uwzględniają wszystkie te konta; niepewny koszt pozostaje zatrzymany.
Ręczne wydatki powiązanego Commerce rezerwują konto kampanii po zgodzie właściciela.
Kurs waluty to jawny konserwatywny parametr tej zgody, nie aktywna integracja FX.
Brak potwierdzenia wykonania nie zwalnia rezerwacji; właściciel raportuje koszt lub
rozlicza niewykonaną/nieudaną akcję. Nie ma automatycznego transportu publikacji.

Finalizacja oddziela savepoint efektów od rozliczenia kosztów. Błąd efektu wycofuje
cały lokalny zapis biznesowy, zachowując koszt i audyt. `controller_runtime.py` izoluje
wyjątki i importy kontrolerów; savepointy pojedynczych rekordów ograniczają wadliwe
workflow, oferty, ewaluacje, akceptacje i próby. Awaria samej bazy nadal podlega recovery.
Nie dodano DDL, frameworków ani zależności; schemat pozostaje `0007`.

## Dynamiczne projektowanie — kod przed walidacją i wdrożeniem

`product_design.py` określa niezmienny brief i typowany projekt kompozycyjny.
`ProductSpec` zachowuje legacy oraz nową ścieżkę declarative-product-v1. Creator proponuje
implementację; host normalizuje ją względem niezmiennego briefu i requirements.
`ProductionAdapter.design_builder/design_outputs/design_component` wiążą kompilator,
rzeczywiste pliki i wymagany komponent bez importowania kodu wskazanego przez model.
`dynamic_products.py` i `native_design.py` wykonują bounded CSG, arkusze i grafikę;
`design_validation.py` sprawdza zapisane pliki według wymagań konkretnego produktu.

Pętla wykorzystuje istniejące TeamTask/Creator ↔ Quality, wersje i kolejkę. Znany-kosztowo
błąd wykonania projektu może utworzyć ograniczoną naprawę; failed pozostaje w historii,
a zależność terminalna jest dozwolona tylko przez marker hosta dla tej konkretnej naprawy.
Nie zmieniono limitów kampanii, gate właściciela, weta ani niezależnych pierwszych ocen.

`visual_quality.py` ładuje własne pliki, sprawdza hashe i przypina obrazy do snapshotu.
Router wymaga możliwości vision, aktualnego modelowego quote i miejsca w rezerwowanym
limicie wejścia. `vision_policy.json` domyślnie wyłączony; bez quote nie ma płatnego
admission. Worker przekazuje rzeczywiste obrazy do Responses; host odróżnia wykonanie
multimodalne od Mock i sprawdza referencje oraz komplet kryteriów. Brak podglądu/rendererów
nie udaje pozytywnego wyniku. Schemat wyjściowy jest przypięty hashem do nowych zadań.

Nie uruchomiono tej ścieżki, testów ani buildów. [Kontrakt i granice](../DYNAMIC_PRODUCTS.md).

## Commerce Engine — DEV, podstawowa kontrola uruchomienia

`commerce_adapters.py` definiuje rozszerzalny kontrakt i rzeczywiste lokalne buildery
Etsy/Gumroad/Payhip. Rejestr hosta nie ładuje modułów, URL ani poleceń wskazanych przez model.
`commerce_platforms.json` opisuje oficjalne źródła, ograniczenia i referencje kosztowe;
nie aktywuje kont. Wszystkie transporty publikacji i automatycznego odczytu sprzedaży
pozostają niezaimplementowane, co API zgłasza jawnie.

`commerce_pricing.py` wykorzystuje istniejący calculate_finance do warunkowych propozycji
cen. Opłaty i koszty pochodzą z jawnych, ważnych profili właściciela w jednej walucie;
brak FX i domyślnego zerowania niewiadomych. `commerce_engine.py` wybiera platformę,
wersjonuje ofertę, wiąże intenty z istniejącym Approval Engine i eksportuje faktyczne ZIP.
Paczki odwołują się do istniejących Artifact/ArtifactFile i sprawdzają integralność plików.

Migracja `0007` dodaje CommerceOffer i CommercePublication. Snapshoty ofert są niezmienne,
z odrębnymi wersjami per produkt/platforma i idempotencją. Intenty ręcznych publikacji,
aktualizacji i wycofań mają zgodę właściciela, limit wydatku i termin; nie stanowią
transportu zewnętrznego, rezerwacji budżetu API ani potwierdzenia marketplace.
Potwierdzenia właściciela są oznaczone owner_reported. Mock nie dopuszcza publikacji.

`commerce_coordination.py` używa istniejącego enqueue/routingu/kolejki: Financial Analyst
i Marketing, potem niezależne pierwsze oceny Managera i Reviewera na identycznych danych.
Worker przesuwa rozpoczęty proces, ograniczony do 4 zadań i 24 h; brak pętli poprawek.
Dotychczasowe uprawnienia, fencing prób, zgody płatnych zadań i Budget Manager są zachowane.

`commerce_results.py` zapisuje raporty raz w SourceObservation, bez drugiego magazynu
sprzedaży lub doświadczeń. Blokada platformy/konta/produktu oraz okresy chronią przed
ponownym naliczeniem. Performance wykorzystuje istniejące obliczenia, Learning otrzymuje
commerce w kanonicznej analizie zespołu i odnośniki SharedExperience. Waluty, symulacje,
deklaracje właściciela i dowód przyczynowości pozostają rozdzielone.

`commerce_api.py` dziedziczy autoryzację /v1 i wymaga tokena właściciela dla zmian stanu.
Brak zmian UX/UI, frameworków i zależności. Wdrożono DEV/8100 na `0007` po backupie,
odtworzeniu i kontroli migracji na izolowanej kopii oraz porównaniu danych DEV.
Build, Ruff i odczytowa kontrola uruchomienia przeszły; bez pełnej regresji,
zadań agentów i płatnego API. Transporty nadal niepodłączone. Protokół i źródła:
[Commerce Engine](../COMMERCE_ENGINE.md), dowody wdrożenia: [MASTERMIND](../MASTERMIND.md).

## Market Research Engine — DEV, walidacja funkcjonalna odłożona

Nowa warstwa `research_engine.py` prowadzi trwały, ograniczony portfel hipotez 100 → 10 → 3.
`research_sources.py` rozszerza istniejący PublicResearch o jawny rejestr adapterów,
cache PostgreSQL, deduplikację i wspólne limity/backoff. `market_intelligence.py` wykonuje
deterministyczny triage potrzeb, deklaracji zapłaty, ofert konkurentów i porównywalnych
trendów; `research_contracts.py` definiuje wejścia, a `research_api.py` autoryzowane operacje.
Konfiguracja źródeł i wersjonowany ranking są w `config/research_engine.json`.

Migracja `0006` dodaje ResearchPortfolio i ResearchSourceState; SourceObservation nadal
jest kanonicznym magazynem dowodów, a SharedExperience wspólną pamięcią doświadczeń.
Portfolio przechowuje odnośniki i stan kontrolera, nie kopie dokumentów ani wyników agentów.
Krok blokuje portfel, następnie wspólną kolekcję, provider i query; tworzenie workflow
ma stałe klucze idempotencji. Jeden krok ma do 3 odczytów, kampania do 120 przetworzonych
zapytań, deadline i cel do 100 hipotez. Ograniczenia źródeł nie są obchodzone.

Do 10 kwalifikowanych hipotez trafia do istniejących workflow badawczych. Kompaktowy,
hostowy `market_intelligence` i odnośniki dowodów docierają do Financial Analyst,
Managera, Reviewera i Product Creatora. Pierwsze oceny nadal otrzymują identyczny,
zamrożony pakiet. Po obu pozytywnych ocenach właściciel może osobno zlecić do 3 prototypów
z ProductSpec; istniejące bramki produkcji i Quality pozostają w mocy. Nowe handoffy są
wyłącznie Mock/0 USD. Liczniki zaakceptowanych prototypów Mock są oddzielone od produktów
poza Mock; nie ma automatycznej publikacji ani deklarowania sprzedaży na podstawie ruchu.

Schedule obsługuje dodatkowy typ `market_research`; dotychczasowe szablony są zachowane.
Bootstrap dodaje nieaktywne harmonogramy, a n8n przygotowane starty i ograniczoną
kontynuację. Backend wymaga zatwierdzonego zakresu i ważnego TTL, niezależnie od n8n.
Learning korzysta z istniejącej pamięci i obserwacji biznesowych, z hipotezami wyraźnie
oddzielonymi od potwierdzonych faktów.

Wdrożono 2026-12-24 na DEV/8100 po backupie i odtworzeniu kopii w test-db.
Migracja 0006 przeszła kontrolę upgrade/downgrade/reupgrade na kopii i zachowania danych
w DEV; nowe tabele są zgodne z ORM. Build, scoped Ruff, zdrowie usług i odczytowe HTTP/auth
przeszły podstawową kontrolę. Nie uruchomiono kampanii, źródeł ani płatnego API.
Pełna walidacja funkcjonalna i regresja pozostają odłożone.
Pełny protokół, API, ograniczenia i następne kroki: [Market Research Engine](../MARKET_RESEARCH_ENGINE.md).

## Modularny Product Engine — DEV, kontrola ograniczona

Rozszerzenie wykorzystuje istniejące narzędzie `product.build`, kompetencje, kolejkę,
worker, Artifact/ArtifactFile i pamięć PostgreSQL. Bez nowych zależności i migracji.
Wdrożenie z 2026-12-24 objęło Ruff, build runtime, podstawową kontrolę HTTP oraz
4 zadania Mock: dwie wersje małego STL OpenSCAD i ponowną walidację Quality.
Nie wykonano pełnej regresji ani prób pozostałych adapterów; szczegóły w MASTERMIND.

Przepływ: typowany ProductSpec → dostępność/polityka → przypięty plan → istniejący worker
→ zarejestrowane adaptery → raport plików → fenced finalize → nowa wersja artefaktu
→ niezależne ponowne odczytanie przez Quality → indywidualna akceptacja właściciela.

`product_adapters.py` definiuje kontrakt adaptera: ID, wersję, dostarczane formaty,
oczekiwane pliki, zależności i zaufany builder. Rejestr jest jawny i rozszerzany w kodzie
hosta; model nie podaje modułu, komendy, URL ani pliku wykonywalnego do załadowania.
Dodanie adaptera wymaga implementacji, kontraktu ProductSpec, obsługi walidacji jego
formatów oraz dopuszczenia w katalogu `product.build`. Sama deklaracja w JSON nie
uruchamia technologii. `product_recipes.py` zachowuje dotychczasowe generatory dokumentów.

`product_engine.py` wybiera zestaw adapterów na podstawie wymagań, preferencji, limitu
liczby adapterów i priorytetów `capabilities.json.production`. Blender dostarcza STL,
edytowalny plik i render; CadQuery STL/STEP; OpenSCAD STL/źródło; pozostałe adaptery
arkusz, PDF, SVG, HTML i nieaktywny n8n. Potrzeba STEP lub renderu zmienia kandydatów.
Brak pełnego pokrycia kończy planowanie błędem. Wykrywanie pakietu/executable jest
informacją o zależnościach, nie dowodem poprawnego wykonania ani pełnej gotowości QA.

Istniejące `formats` pozostaje trybem jawnym. Nowy tryb:

```json
{"selection":"auto","requirements":{"category":"utility_3d","deliverables":["stl","step"],"editable":true,"max_adapters":2}}
```

Host usuwa przekazany przez klienta plan i sam tworzy `production_plan` oraz opcje dla
Creatora. Snapshot utrwala wybrany zestaw, zależności i hash silnika, receptur i polityki.
Do kontekstu modelu trafia skrót planu; pełna wersja pozostaje w snapshotach. Opcjonalne
opcje i pamięć można ograniczyć również w samodzielnym zadaniu Creatora. Router i SDK
korzystają z tego samego strict schema bez prezentacyjnych tytułów i wartości domyślnych;
nazwy pól oraz ograniczenia kontraktu pozostają. Pozwala to zachować istniejące limity.
Zmiana planu, kodu lub zależności blokuje wykonanie zamiast zastępować narzędzie już po
zgodzie. Jeżeli dopiero wynik modelu proponuje specyfikację, kontrolowany plan powstaje
w workerze i nadal jest walidowany przed generowaniem oraz zapisem. Nie ma ponawiania
płatnego wywołania w celu naprawienia błędu narzędzia.

`product_sandbox.py` uruchamia wyłącznie zaufane polecenia adapterów bez shella,
w osobnym katalogu i bez dziedziczenia kluczy API lub danych bazy. Native tool ma timeout
70 s i ograniczenia POSIX CPU/rozmiaru pliku. Całość pozostaje w grupie procesów i terminie
zadania istniejącego workera. Maksymalny plik ma 8 MB, paczka 16 MB; odrzucane są symlinki,
wyjścia spoza katalogu i nieoczekiwane nazwy. Nie jest to osobna maszyna wirtualna ani
sandbox obcego kodu: bezpieczeństwo opiera się również na kontrolowanych recepturach,
uprawnieniach i izolacji obecnego kontenera. Narzędzia nie publikują i nie kupują.

`product_factory.py` jest fasadą dotychczasowych wywołań. `product_storage.py` centralizuje
zapis paczki, hashów, raportu produkcji i linii wersji w istniejącym finalize. Manifest
zawiera `lineage.product_id`, numer i rodzica; ArtifactFile nadal jest źródłem bajtów.
Blokada advisory linii produktu serializuje rewizje, a zapis po nieaktualnym rodzicu jest
odrzucany. Unikalny job i fencing pozostają granicą idempotencji. Nowa wersja ma nowe ID,
pliki i akceptację. Brak manifestu wersji w starszych danych oznacza wirtualną wersję 1.

`GET /v1/products/tools` pokazuje stan zależności i adapterów, `POST /v1/products/build`
przyjmuje specyfikację i opcjonalnego rodzica, `GET /v1/products/{id}/versions` zwraca
do 100 ostatnich wersji. Brak specyfikacji przy nowym produkcie oznacza automatyczny
wybór użytkowego 3D; przy rewizji dziedziczona jest specyfikacja rodzica. Pozostałe
endpointy, prywatne pliki, akceptacje i frontend pozostają zgodne z dotychczasowym API.

Quality nie ufa raportowi buildera: ponownie czyta pliki, sprawdza komplet wyjść adapterów,
formaty, przechowywane hashe i raport produkcji. Nie wykonuje źródeł z artefaktu.
Kontrole geometryczne nadal dotyczą kontrolowanej tacki; PDF/SVG/arkusz/n8n korzystają
z istniejących walidatorów. Akceptacja nie oznacza publikacji ani potwierdzenia wartości
biznesowej. Aktualny n8n to manual trigger + literal Set, nie ogólny wykonawca workflow.

Istniejąca pamięć otrzymuje indeksy produktów i wersji. `learning_analysis.production`
oblicza agregaty z Artifact/Job i ograniczoną próbkę czasów/adapterów z raportów produkcji.
Kontrole buildera, późniejsze Quality i wyniki sprzedaży są różnymi obserwacjami.
Mock pozostaje oddzielną kohortą. Nie powstaje dodatkowy magazyn plików lub pamięci.

## Fundament inteligencji i autonomii — DEV, kontrola ograniczona

Rozszerzenie z 2026-12-22 zachowuje FastAPI, PostgreSQL, Alembic, istniejącą kolejkę,
worker i providery. Nie wymaga nowej migracji, frameworka ani zmian dashboardu.
Wdrożono je w DEV 2026-12-24 z podstawową kontrolą uruchomienia, bez pełnej regresji.
Nie potwierdza to pełnego cyklu autonomicznego. Aktualny stan DEV jest opisany
w [MASTERMIND](../MASTERMIND.md), a kolejność rozwoju w [roadmapie](../roadmap.md).

```mermaid
flowchart LR
    Goal[Cel i limity właściciela] --> DAG[Istniejący graf zadań i komunikacja]
    Catalog[Katalog kompetencji i narzędzi] --> DAG
    DAG --> Gate[Uprawnienia i walidacja hosta]
    Gate --> Router[Trudność, kompetencje, jakość, koszt]
    Router --> Queue[Snapshot, akceptacja, rezerwacja, kolejka]
    Queue --> Worker[Ograniczony worker i istniejące adaptery]
    Worker --> Memory[(PostgreSQL: wyniki i doświadczenia)]
    Memory --> DAG
    Memory --> Learning[Learning: mierzalne propozycje]
    Learning --> Review[Niezależny Reviewer i właściciel]
    Review --> Versions[Wersje, kontrolowane wdrożenie i rollback]
```

### Routing

`model_routes` pozostaje jedynym rejestrem aktywnych tras, modeli i cen. Nowy
`config/routing_policy.json` opisuje wagi jakości, niezawodności i kosztu, kompetencje
profili modeli, maksymalną trudność oraz minimalną trudność dla ról decyzyjnych.
Nazwy modeli i ich możliwości nadal pochodzą z `config/models.json`. Nie zmieniono
cenników ani nie weryfikowano dostępności API w tej iteracji.

Router filtruje trasy po providerze wskazanym w zadaniu, wymaganiach modelu i kompetencji,
trudności, rozmiarze kontekstu, aktualności ceny i twardym limicie kosztu. Może wybrać
trasę obsługującą wyższą trudność. Profil modelu również musi dopuszczać trudność zadania.
Wynik rankingu łączy jakość, niezawodność i udział konserwatywnej rezerwacji w limicie.
Remisy rozstrzyga dopasowanie roli, koszt, priorytet i ID trasy.

Jakość pochodzi z istniejących, niezależnie ocenionych i zakończonych rzeczywistych
ewaluacji z deterministycznymi kryteriami właściciela; jest ograniczona do tej samej
wersji promptu, modelu, providera i wystarczającej trudności zadania. To wynik konkretnych
przypadków, nie uniwersalny benchmark. Przy braku takich pomiarów stosowana jest jawnie
oznaczona **ocena konfiguracyjna**, a nie rzekomy pomiar jakości. Mock nie dostarcza
dowodów jakości modeli rzeczywistych. Niezawodność używa ograniczonej historii odrębnych
zadań tego promptu i trudności; ponowienia nie zwiększają liczby próbek. Odmowy, niepełne
odpowiedzi i błędy struktury są odróżniane od anulowania i blokad administracyjnych.

Nowe wymagania zadania: `required_competencies`, `required_model_capabilities`,
`minimum_quality`. Snapshot trasy zawiera uzasadnienie, źródło oceny, liczby próbek,
efektywną trudność, wersję i hash polityki. Pomiary wpływają na kolejne przyjęcia zadań;
nie zmieniają już zatwierdzonego wywołania. Zmiana katalogu lub polityki blokuje nowe
wykonanie nieaktualnego snapshotu. Stare snapshoty zachowują dotychczasową ścieżkę.

Bootstrap przygotowuje dodatkowe trasy z profili jako **wyłączone** kandydatury, zachowując
istniejące rekordy. Inicjalizacja DEV z 2026-12-24 dodała 19 wyłączonych tras.
Właściciel musi osobno sprawdzić
modele/ceny i włączyć wybrane trasy przez istniejące API. Router nie zmienia providera,
uprawnień, budżetu ani nie ponawia niepewnego płatnego wywołania.

### Kompetencje, narzędzia i adaptacja

`config/capabilities.json` definiuje kompetencje ról, rodzaje zadań oraz katalog narzędzi:
domenę, role, fazę wykonania i rodzaj efektu. `app/capabilities.py` przecina katalog
z rzeczywistymi uprawnieniami agenta i zarejestrowanymi adapterami hosta.
Autoryzowany `GET /v1/capabilities` pokazuje katalog, politykę oraz możliwości agentów.
Planowanie otrzymuje kompaktowy wykaz kompetencji i narzędzi możliwych do wyboru.
Deklaracja katalogowa sama nie instaluje programu ani nie nadaje uprawnień.

Typowane zadanie może wskazać `required_competencies`, `tool_choices` i dla tworzenia
produktu `generation: ProductSpec`. Host sprawdza kompetencje wykonawcy, narzędzia,
uprawnienia i zależności przed dodaniem zadania. Receptura określona przez właściciela
ma pierwszeństwo. Podstawowe obliczenia i kontrole wynikające z roli pozostają obowiązkowe;
wybór narzędzi nie pozwala ominąć Quality ani walidacji finansowej. Komunikacja dopuszcza
wyłącznie odczyt pamięci. Pierwsze oceny nadal otrzymują identyczny zamrożony pakiet.
`tool_choices: null` zachowuje dotychczasowe domyślne narzędzia; jawna lista wybiera
opcjonalne narzędzia. Pominięcie `memory.read` wyłącza pobranie dodatkowych historii
i analiz pamięci w tym zadaniu. Nie usuwa dowodów dostarczonych przez zależności.

Nie powstaje drugi interpreter ani osobna pętla narzędziowa. Istniejący graf realizuje
planowanie → zadanie → wynik → dalszy plan lub pytanie, z ograniczeniami kroków, głębokości,
czasu, kosztu i rund. Wybory są wykonywane w dotychczasowych fazach: przygotowanie danych,
kontrolowany generator plików lub walidacja przy finalize. Snapshot zapisuje wybrane
narzędzia i hash rejestru. Dostępność bibliotek i programów produktowych nadal sprawdzają
istniejące mechanizmy runtime; katalog nie deklaruje ich jako wykrytych.

Research korzysta z istniejących źródeł i kolektorów. `research.sources` jest dostępne
w zadaniach; `research.search` pozostaje oddzielnym pobieraniem przez istniejący endpoint,
bez samoczynnego uruchamiania sieci przez propozycję agenta. Obrazy wymagają odrębnej
wyceny i zgody. `sales.observe` i `sales.publish` są jawnymi planami integracji;
nie można ich wybrać do wykonania. Nowy adapter wymaga kontrolowanej implementacji hosta,
powiązania z fazą wykonania, kontraktu wejścia/wyniku, polityki i budżetu. Zewnętrzny zapis
wymaga również zgody, outboxa/idempotencji i uzgodnienia niepewnego wyniku.

### Learning i kontrola zmian

Wniosek w istniejącej pamięci może zawierać `change: ImprovementPlan`: zakres instrukcji,
strategii, procesu, routingu lub narzędzi; cel, wersję bazową, dozwolone ustawienia,
metryki, minimalną próbę, plan porównania, ograniczenia kosztu/czasu i plan rollbacku.
Nieznany pomiar bazowy pozostaje `null`. Host dostarcza wersje bazowe, weryfikuje ich
powiązanie z propozycją i sprawdza źródłowe zadania. Nie przyjmuje zmian uprawnień,
budżetów ani limitów bezpieczeństwa jako ustawień eksperymentu.

Pełna propozycja pozostaje w wyniku zadania Learning. `shared_experiences` przechowuje
indeks i stan istniejącego niezależnego review oraz decyzji właściciela. Wycofanie
rekomendacji usuwa ją z aktywnego kontekstu. Instrukcje zachowują istniejące porównania
baseline/candidate, wersjonowanie, akceptację i rollback. Pozostałe propozycje nie są
wykonywalnymi patchami: wymagają osobnego zatwierdzonego wdrożenia i porównania danej
technologii lub konfiguracji. Porównanie promptów nie nadaje im stanu `confirmed`.
Wersjonowane pliki polityk można wycofać wraz z kodem; ta iteracja nie wykonuje takich
wdrożeń. Symulacje, hipotezy i potwierdzone doświadczenia pozostają rozdzielone.

## Architektura etapu 1 — zapis historyczny

Opis historycznej infrastruktury. Aktualne rozszerzenie korzysta z tej samej kolejki
i PostgreSQL: [adaptacyjna współpraca](../agent-collaboration.md) oraz
[struktura projektu](../PROJECT_STRUCTURE.md). Schemat współpracy wymaga migracji `0005`.

```mermaid
flowchart LR
    Owner[Właściciel / lokalny klient] -->|Bearer token, 8100| API[FastAPI]
    API -->|enqueue + audyt w transakcji| DB[(PostgreSQL: jarvis)]
    Worker[Worker: niezależny proces] -->|SKIP LOCKED + dzierżawa| DB
    Worker --> Child[Ograniczony czasowo proces MockProvider]
    Worker -->|fenced finalize: wynik + receipt + koszt + audyt| DB
    Owner -->|5688| N8N[n8n: harmonogram nieaktywny]
    N8N --> NDB[(PostgreSQL: n8n, oddzielna rola)]
    N8N -.->|przyszły health schedule| API
```

Jeden PostgreSQL obsługuje dwie bazy i dwie role bez superusera (`jarvis`, `n8n`).
Rola bootstrap `postgres` służy wyłącznie inicjalizacji/administracji. Publiczny dostęp
do obu baz jest odebrany. Baza nie ma mapowania portu hosta. Sieć `private` jest internal:
worker i PostgreSQL nie mają trasy do internetu. API i n8n są dodatkowo w sieci `local`,
ponieważ publikacja portów na hoście wymaga sieci z mostem. Ich porty są związane tylko
z loopback. Blokada płatnych wywołań wynika z walidacji MOCK, braku providera sieciowego,
SDK i kluczy API; samo API i n8n mogą mieć ruch wychodzący.

## Kolejka

1. API waliduje wyłącznie kontrakt `mock.echo`, zapisuje job oraz audit w jednej transakcji.
2. Unikalny klucz idempotencji serializuje równoczesne żądania. Skrót kanonicznego body
   wykrywa konflikt ponownego użycia klucza. Jest to mechanizm funkcjonalny deduplikacji.
3. Worker zajmuje dostępny job poprzez `SELECT … FOR UPDATE SKIP LOCKED`, ustawia
   dzierżawę i tworzy `run` atomowo. Nie utrzymuje transakcji podczas wykonania providera.
4. Osobny proces wykonawczy ma twardy deadline. Timeout obejmuje rozruch i jest egzekwowany
   terminate/kill. Rodzic odświeża heartbeat także podczas oczekiwania na wynik.
5. Finalize blokuje job i porównuje `active_run_id`, status i dzierżawę. Stara próba
   po timeout/utracie dzierżawy nie zapisze wyniku ani efektu.
6. Sukces zapisuje jeden `effect_receipt` na job, wynik, run, audyt i koszt w jednej
   transakcji. Awaria commita wycofuje cały zapis; ponowny finalize nie powiela efektu.
7. Porażka planuje retry z backoff 1, 2, 4… maks. 30 sekund, do `max_attempts`.
   Reaper odzyskuje wygasłe dzierżawy (również z `SKIP LOCKED`), oznacza run błędem
   `lease_expired` i planuje następną próbę. Ostatnia nieudana próba kończy job jako failed.

Statusy: `queued → running → succeeded` lub `running → retrying → running`; po
wyczerpaniu prób `failed`. Dzierżawa = timeout + 10 sekund marginesu (konfigurowalny).
Nie jest odnawiana bez końca. Po SIGTERM worker kończy aktualną, ograniczoną czasowo
pracę; Compose daje 315 sekund. Po SIGKILL odzyskanie następuje po wygaśnięciu dzierżawy.

Gwarancja: at-least-once computation z jednym zatwierdzonym **lokalnym efektem** na job.
Przy zwykłej konkurencji tylko jeden worker zajmuje job. Nie deklarujemy exactly-once
dla przyszłych zewnętrznych usług: potrzebują własnego klucza idempotencji oraz outboxa
lub uzgadniania stanu. Mock nie ma skutków zewnętrznych; samo obliczenie może się powtórzyć.

## Pamięć i audyt

Minimalne tabele: `jobs`, `runs`, `effect_receipts`, `cost_entries`, `audit_events`.
Run rejestruje provider, model, `instruction_version=infra-v1`, próby i czasy. Koszt MOCK
jest dokładnie 0 PLN (również ograniczenie CHECK w bazie). Zużycie tokenów przy sukcesie
wynosi 0; nieudane próby mają pusty obiekt usage. Brak baz dla niezaimplementowanych agentów.
Audyt jest trwałą historią aplikacyjną; administrator bazy może go zmienić — nie jest WORM.

`Settings` dopuszcza wyłącznie MOCK / mock / mock-v1 i budżet 0. `AIProvider` to kontrakt
rozszerzeń; nie ma SDK ani implementacji sieciowej. Routing realnych modeli, rezerwacje
budżetowe i akceptacje pojawią się w etapie 2, przed jakimkolwiek płatnym wywołaniem.

## Gotowość i izolacja

Liveness nie wymaga bazy. Readiness sprawdza połączenie, wersję migracji i tabelę jobs.
Health workera sprawdza heartbeat (30 s) oraz bazę. Docker restart policy odtwarza
zakończony proces, ale sam status unhealthy nie restartuje kontenera — wymaga reakcji
operatora. Worker po błędzie DB próbuje ponownie, bez uznawania zadania za zakończone.

Testy używają osobnej sieci i bazy `jarvis_test` z tmpfs, bez portów hosta.
GitHub Actions uruchamia rzeczywisty PostgreSQL. DEV app pracuje jako UID 10001,
z read-only filesystem, tmpfs, bez capabilities i bez Docker socket. n8n nie dostaje
sekretu API JARVIS; przykładowy harmonogram sprawdza tylko publiczny endpoint readiness.

## Market Research P1 — kod przed walidacją i wdrożeniem

PublicResearch -> zarejestrowane adaptery -> istniejące SourceObservation/ResearchSourceState
-> market_intelligence -> research_viability -> istniejący workflow/Financial Analyst
-> niezależne pierwsze oceny Managera i Reviewera -> owner gate -> Product Engine.
Zapytania weryfikujące niosą candidate_id, nie tworzą wyłącznie nowych nazw nisz.
Współdzielony finance_contracts.EconomicsInput i calculate_finance obsługują datowane,
udokumentowane założenia w PLN/USD/EUR/GBP bez automatycznego FX. Brak danych nie jest
zerem kosztu. Wynik stresowy to scenariusz, nie wynik finansowy. Zmiana założeń po
analizie wymaga nowej niezależnej oceny; dotychczasowe referencje pozostają w historii.

Ranking łączy aktualne wieloźródłowe potrzeby z katalogiem produkcyjnym i jego polityką.
Brak adaptera/dependencji blokuje produkt, a wykrycie zależności nie dowodzi wykonania.
Wymagane są dowody zapłaty, rozpoznanie alternatyw, niesprzeczne sygnały, ekonomika,
niezależne oceny i zgody. Zero kwalifikowanych produktów jest poprawną decyzją.
Learning otrzymuje referencje kwalifikacji jako hipotezy w istniejącej pamięci.
Nie zmieniono DDL, harmonogramów, UI ani aktywacji providerów. Nie wykonano testów,
buildów, pobierania danych badawczych ani płatnego API. Szczegóły: [Research P1](../RESEARCH_EVIDENCE.md).

## Zależna pętla Commerce i wersjonowane ulepszenia — kod przed odbiorem

Commerce results -> Performance job -> Learning job -> Independent Reviewer job.
commerce_feedback używa istniejącej SharedExperience i kolejki. Raporty SourceObservation
wiążą ofertę, wersję produktu, QA, workflow, kampanię, decyzje, prompty, modele, narzędzia
i wersje konfiguracji. BusinessOutcome.commerce_source_id przypina eksperyment do
kanonicznego raportu, bez powielania sprzedaży; nie dowodzi przyczynowości.

PromptVersion/LearningProposal pozostają rejestrem instrukcji. learning_changes zapisuje
wersje w SharedExperience: wagi routingu, wybór już dozwolonych narzędzi i ograniczenia
nowych workflow. Owner zatwierdza ograniczony pilot z zamrożonymi checks. Host porównuje
prawdziwe joby/workflow przez istniejące check_result, Run/CostEntry i business_comparison.
learning_review wiąże finalne review z hashem pomiarów. Aktywacja i rollback mają osobne
zgody i kontrolę baseline; rollback blokuje efekty z wycofanej wersji z zachowaniem kosztu.
Nie zmieniono DDL, UI, uprawnień, modeli/providerów/cen ani limitów budżetu. Strategia
lub nowe konektory pozostają rekomendacją wymagającą implementacji hosta. Bez testów,
buildów, wdrożenia i płatnego API. [Kontrakty i ograniczenia](../LEARNING_LOOP.md).
