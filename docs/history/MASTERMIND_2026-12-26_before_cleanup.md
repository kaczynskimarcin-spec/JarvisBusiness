> Archiwum sprzed cleanupu 26.12.2026. Stany, limity i zgody opisują
> historyczne kontrole. Aktualny stan: [MASTERMIND](../MASTERMIND.md).

﻿# JARVIS Business — MASTERMIND

Aktualizacja: **2026-12-26**. Ten dokument oddziela wizję, stan DEV, zmiany kodu
oraz wykonane sprawdzenia. [Historia wdrożeń](../history/MASTERMIND_2026-12-24.md)
zachowuje poprzednie ustalenia i dowody; nie opisuje automatycznie obecnego kodu.
Specyfikacja operacyjna: [JARVIS_AGENT_SPEC_v0.1.md](../JARVIS_AGENT_SPEC_v0.1.md).

## Bieżący punkt odniesienia — samodzielna obsługa kampanii i produktów

2026-12-26: dashboard otrzymał operacje **Usuń** i **Przywróć** oraz osobny
kosz produktów i kampanii. Usuwanie jest odwracalne: ukrywa wpis z głównych
list, zachowując pliki, QA, relacje, pamięć i rozliczenia. Wymaga sesji
właściciela. Kampanię trzeba wcześniej zakończyć/zatrzymać; aktywne zadania
i niepewne rezerwacje blokują usunięcie. Produkt używany w aktywnej kampanii
lub zadaniu wymaga najpierw zatrzymania pracy. Przywracanie nie uruchamia agentów.
Wykorzystano istniejące JSONB i Audit Log, bez nowej migracji lub modułu.

Ręczne zatrzymanie kampanii zapisuje punkt odzyskiwania. Jeżeli nie ma
niezakończonych rozliczeń, dashboard pozwala przygotować wznowienie zachowujące
wyniki. Etapy anulowane przez zatrzymanie można jawnie ponowić w ramach limitów;
wstrzymany workflow może przygotować więcej niż jeden przerwany etap, bez
ich wykonywania w tle. Nowe próby API nadal wymagają istniejących zgód.
Wygasły budżet, niepewny koszt i weto biznesowe nie są omijane.

Po starcie eksperymentu adaptacyjnego przez właściciela Learning zakończył się
błędem `campaign_reflection_evidence_not_in_context`. Schemat odpowiedzi teraz
wiąże każdy report_id z dozwolonymi source_job_ids dokładnie tego raportu;
raport bez wykonanych zadań wymaga pustej listy. Instrukcja wyjaśnia tę regułę.
Nie obniżono walidacji i nie ponowiono płatnego zadania. To poprawka kontraktu,
nie potwierdzenie jakości następnej odpowiedzi ani pełnego rzeczywistego E2E.

Wdrożono na localhost:8100. Build React/TypeScript zakończył się poprawnie,
API i worker są healthy. Odczyty list produktów/kampanii i ich koszy działają;
bieżąca kampania udostępnia usunięcie oraz ponowienie nieudanego etapu.
Bezpłatne dopasowanie wejścia Learning z nowym schematem: 64 815 tokenów,
oba raporty zachowane. Testów regresyjnych i mutacyjnych CRUD nie uruchamiano;
nie usuwano żadnego istniejącego produktu ani kampanii w ramach wdrożenia.

## Przygotowanie eksperymentu adaptacyjnego Luna — zapis wcześniejszego stanu

2026-12-26: przygotowano **Eksperyment adaptacyjny Luna 001** na istniejącym
workflow adaptacyjnym, bez specjalnej ścieżki pilota i bez narzuconej niszy
lub produktu. [Zakres, wycena, identyfikatory i uruchomienie](../ADAPTIVE_EXPERIMENT_001.md).
Learning analizuje dwa wybrane poprzednie raporty przed niezależnym review
i planowaniem Managera. Pochodzenie testowe raportów pozostaje jawne;
nie jest potwierdzeniem popytu ani sprzedaży. Dodano obsługę otwartego celu
oraz zgodność kontekstu Learning z wejściem Managera, bez nowego frameworka.

Limit kampanii: **0,43 USD**, proponowany pułap **2 PLN**, wyłącznie Luna,
bez eskalacji; do 20 zadań, 5 hipotez, 1 pogłębionej analizy, 1 produktu
i 2 rund poprawek. Dowody i zgody mogą uzasadniać zakończenie bez produktu.
Zatwierdzony zakres jest powiązany odciskiem planu; wykonanie sprawdza model
i limity wejścia/wyjścia. Niezależność ocen, osobne zgody na zadania i produkcję,
wersjonowanie, limity kampanii oraz zakaz publikacji pozostają bez zmian.

Właściciel zatwierdził budżet z dashboardu w trakcie przygotowania; próba startu
trafiła na poprzedni runtime Mock (`paid_execution_disabled`), przed utworzeniem
zadania. Po przygotowaniu DEV LIVE na 8100 i korekcie odzyskiwania od tego
błędu kampania jest **paused**, bez blokad, z przyciskiem **Uruchom kampanię**.
Nie uruchamiamy jej w ramach przygotowania. Stare queued zadanie bez prób
zatrzymano; historyczny wydatek 0,12606893 USD zachowano. Koszt i rezerwacje
nowej kampanii wynoszą zero. Nie wykonano płatnych wywołań.

Weryfikacja: 7 celowanych testów Mock/PostgreSQL zaliczonych, Ruff, lokalne
dopasowanie tras i kontekstu dziewięciu ról, health API/workera i odczyt akcji
dashboardu. Pełnej regresji nie wykonywano. Metadane API potwierdziły dostęp
do Luny; wycena opiera się na oficjalnych cenach i kursie NBP 4,1542 z 23.12.
Zgoda/kurs wygasają 27.12 o 01:56 czasu polskiego. Wizualne QA przez model
pozostaje nieaktywne i nie może być pozorowane jako dostępna zdolność.

Następny krok: decyzja właściciela o starcie z dashboardu; po wykonaniu ocena
przepływu informacji, dowodów, kosztów i jakości artefaktów. Nie zwiększamy
automatycznie budżetu ani nie wymuszamy produkcji, gdy badania jej nie uzasadnią.

## Learning po każdym zakończeniu kampanii

2026-12-26: istniejący moduł `learning_analysis` automatycznie zapisuje w tej
samej pamięci SharedExperience raport zakończenia każdego workflow o stanie
`completed`, `failed` lub `stopped`. Obejmuje również badania zakończone przed
uruchomieniem agentów: brak dowodów, zatrzymanie, błąd lub wygaśnięcie portfolio.
Osobny krok istniejącego kontrolera izoluje awarie raportowania od wykonywania
kampanii. Raportowanie jest deterministyczne, bezpłatne i nie uruchamia modelu.
Worker uzupełnia także wcześniejsze zakończone przebiegi, po 10 na krok.

Raport wiąże stan końcowy, błędy kontrolera i zadań, decyzje Managera/Reviewera,
QA, koszty według walut oraz niezakończone możliwości z konkretnymi zadaniami.
Kody błędów są obserwacjami, nie udowodnionymi przyczynami. Sygnały dotyczące
nieskutecznej strategii i niewykorzystanego etapu pozostają hipotezami do oceny;
odrzucenie słabej okazji nie jest automatycznie porażką biznesową. Brak danych
sprzedażowych lub rozliczenia nie staje się zerem ani oceną rentowności.
Raport wcześniejszej kampanii o podobnym przeznaczeniu jest punktem odniesienia
obserwacyjnego, nie dowodem porównywalności lub przyczynowej poprawy.

Raport ma stabilny odcisk stanu. Powtórne tyknięcie workera nie duplikuje go,
a wznowienie lub dokończenie zachowanego zadania tworzy nową wersję z historią.
W kolejnym autoryzowanym zadaniu Learning otrzymuje maksymalnie trzy oczekujące
raporty i musi zwrócić odpowiadające im `campaign_reviews`: analizę przyczyn,
nieskutecznych strategii, okazji, rekomendacji i niepewności. Rezerwacja raportów
używa blokad PostgreSQL i należy do konkretnego zadania. Nieudana analiza
pozostawia raport do ponownego rozpatrzenia przy kolejnym autoryzowanym zadaniu;
nie ponawiamy płatnego wywołania. Raport oczekujący na model lub review jest
oznaczony jako oczekujący — nie przedstawiamy go jako gotowego wniosku agenta.

Refleksja wymaga istniejącej niezależnej oceny Reviewera. Dopiero dotychczasowe
ewaluacje baseline–candidate, wymagane zgody właściciela i potwierdzenie zakresu
mogą uczynić lekcję zweryfikowaną. Nie podnosimy poziomu potwierdzenia tylko
dlatego, że przebieg lub review zakończyły się sukcesem. Learning widzi historię
ewaluacji instrukcji i zmian procesów/routingu/narzędzi: wersję bazową, pomiary,
kryteria, regresje, akceptacje i rollback. Zachowane są istniejące mechanizmy
wersjonowania, porównania identycznych wejść oraz niezależnej oceny końcowej.

`Lesson.target_agents` kieruje wniosek do właściwych agentów. Zwykłe zadania
otrzymują tylko potwierdzone lekcje z wymaganym review i zgodą; wycofane,
cofnięte oraz niepotwierdzone lekcje nie trafiają jako zalecenia do wykonania.
Learning nadal może analizować hipotezy. Potwierdzone lekcje pozostają w kontekście
także podczas ograniczania opcjonalnej historii. Pierwsze oceny Managera
i Reviewera pozostają niezależne i zachowują wspólny, zamrożony pakiet dowodów.

Nie dodano modułów, tabel, modeli AI, frameworków ani automatycznych wywołań
płatnych. DEV pozostaje w Mock na porcie 8100. Analiza modelowa kampanii LIVE
wymaga istniejącej autoryzacji i budżetu; sam raport hosta nie jest taką zgodą.

Weryfikacja: zaliczono 14 celowanych przypadków obejmujących idempotencję,
sukces/błąd/zatrzymanie kampanii, izolację awarii raportu, oba werdykty review,
blokady PostgreSQL, odzyskanie nieudanej rezerwacji analizy, filtrowanie lekcji,
historię pomiarów, istniejącą ewaluację 20 przypadków i przebieg dziewięciu ról
w Mock. Ruff zaliczony; pełnej regresji nie wykonywano. Po wdrożeniu API i worker
Healthy, dashboard i readiness HTTP 200. Potwierdzono raporty **20/20** terminalnych
workflow oraz **4/4** zakończonych portfolio researchu. **24** raporty pozostają
`pending_authorized_learning`; nie uruchomiono ich analizy modelowej ani nie
oznaczono ich jako niezależnie ocenionych lekcji. API i worker: Mock, budżet API 0,
płatne wywołania wyłączone. Brak zmian schematu i wymaganych migracji.

## Poprzedni punkt odniesienia — autonomia projektowania i ocena produktu

2026-12-26: istniejący Product Engine i adaptacyjna pętla Creator ↔ Quality
otrzymują porównanie koncepcji, wybór technologii oraz zapis eksperymentów
w wersjach Artifact. `ProductDesign.concepts` przechowuje 2–3 alternatywy,
kompromisy i falsyfikowalny test; `selected_concept` wskazuje realizowaną
koncepcję. Puste pole pozostaje zgodnością starszych projektów. Alternatywy
niezbudowane są oznaczane jako hipotezy. Wybrana technologia musi być naprawdę
dostępna i dozwolona. Wykonanie realizuje nadal katalog adapterów i sandbox,
bez modelowego kodu Python, powłoki ani nieautoryzowanych operacji sieciowych.

Usunięto ograniczenie geometrii do pudełek, kul i walców: kontrolowany CSG
obsługuje także `cone` — ścięty stożek o zadanych dolnej i górnej średnicy
oraz wysokości, w Blenderze, OpenSCAD i CadQuery. Limity DAG, rozmiarów,
czasu, pamięci i liczby plików pozostają. To rozszerzenie języka danych,
a nie dostęp do dowolnego skryptu CAD.

Creator podczas poprawki otrzymuje niezależny odczyt zapisanych plików,
pomiary i poprzedni projekt. `revision_notes` dokumentuje wadę, zmianę i
oczekiwany efekt. Host zapisuje w istniejącym manifeście `experiment`:
wybraną koncepcję, niezbudowane alternatywy, rodzica wersji, rzeczywiste
niezaliczone testy oraz usunięte i nowe niepowodzenia testów technicznych.
Nie utożsamiamy poprawy testów plików z potwierdzeniem użyteczności lub sprzedaży.
Kolejne próby korzystają z tych samych limitów kampanii i zgód. Nie uruchamiamy
dodatkowych eksperymentów równolegle poza zatwierdzonym zakresem.

Quality ocenia zamrożone `DesignBrief.criteria`: przeznaczenie, funkcjonalność,
użyteczność i estetykę, metodą przeglądu projektu, pliku, pomiaru, obrazu lub
testu fizycznego. Bez listy obowiązują przegląd celu i funkcjonalności oraz
informacyjne oceny użyteczności i estetyki. `requirement_reviews` wskazuje
konkretne odwołania do dowodów hosta, wyjaśnienie i proponowaną poprawkę.
Poprawne pliki nie zastępują tej oceny. Przegląd projektu jest wnioskowaniem
agenta; pomiary i rendery nie dowodzą dopasowania fizycznego ani popytu.
Wymagana estetyka uruchamia istniejącą ścieżkę wizualną bez zmiany modelu;
brak dostępnej zdolności lub dowodów blokuje zaliczenie. Mock nie potwierdza
wizji. Nie ma podłączonego fizycznego stanowiska testowego.

Brak dowodu dla obowiązkowego kryterium prowadzi do `product_evidence_required`,
zamiast bezcelowego przebudowywania produktu. Kolejna wadliwa wersja bez zmiany
implementacji prowadzi do `product_revision_no_progress`. Rzeczywiste wady
pozostają w ograniczonej pętli poprawek i niezależnej ponownej kontroli.
Wspólna pamięć Learning otrzymuje wyniki wymagań i wskazania nieweryfikowalnych
cech przy dotychczasowych odnośnikach do kanonicznego zadania i artefaktu.
Nie dodano drugiej bazy pamięci, modułu ani automatycznej publikacji.

Plan: najpierw sprawdzić kontrolowane warianty na rzeczywistych plikach,
następnie — po zgodzie na koszt — ocenić trafność wyborów Creator i QA
z rzeczywistymi modelami. Dopiero pomiary porównawczych prób i feedback klientów
mogą potwierdzić wzrost jakości lub skuteczności biznesowej. Routing TEST/Luna,
niezależność Reviewera i akceptacje właściciela pozostają bez zmian.

Weryfikacja lokalna: **20 testów zaliczonych**, w trzech celowanych zestawach:
14 produkcja/QA/kontrakty i przebieg dziewięciu ról, 4 warunki zatrzymania
poprawek i przypadek graniczny CAD, 2 zgodność archiwalnych plików i wykrywanie
ich modyfikacji. Wykonano rzeczywiste eksporty CAD oraz lokalne pliki SVG/PNG
i wersjonowanie w izolowanym PostgreSQL `jarvis_test`. Oceny modeli były Mock
lub odpowiedzią testową SDK; nie są dowodem autonomii modelu LIVE. Ruff zaliczony,
pełnej regresji nie wykonywano. Zgodność starszych `design.json` sprawdzamy
semantycznie, a historyczne źródła generatora przez oryginalny raport hosta
i integralność zachowanej recepty, receiptu oraz plików. Nie wykonujemy
archiwalnego kodu; nowa produkcja wymaga aktualnego zaufanego interpretera.
DEV pozostaje na 8100 z API i workerem w Mock oraz wyłączonymi płatnymi wywołaniami.
Zmiany nie wymagają migracji danych.

## Poprzedni punkt odniesienia — research sterowany lukami dowodowymi

2026-12-26: Research Engine przyjmuje cel `objective` bez obowiązkowych nisz
`seeds`. Kategorie i źródła pozostają granicą właściciela, a nie listą gotowych
produktów. Wstępny temat z dyskusji może być wyłącznie `unqualified_observation`;
nie jest potwierdzoną potrzebą. Osobno liczymy eksplorację, pogłębione analizy
i produkty kwalifikowane. Lejek 100 → 10 → 3 wyznacza maksima, nie obowiązek
wypełnienia listy produktami bez dowodów.

Manager, Market Research i Independent Reviewer mogą zwracać typowany
`collaboration.research_plan`: continue/pivot/stop, uzasadnienie, ugruntowane
hipotezy, segmenty klientów, alternatywy, warunki obalenia oraz pytania z luką,
zapytaniem, adapterem i kryterium odbioru. Pytanie eksploracyjne nie musi jeszcze
mieć hipotezy; gotowa hipoteza wymaga istniejących źródeł z wejścia agenta.
Można przeformułować istniejącego kandydata z zachowaniem historii wypowiedzi.
Nie akceptujemy dowolnych adresów ani rozszerzenia uprawnień do źródeł.

Plan wykonuje istniejący ResearchPortfolio i kontroler adaptacyjny: maksymalnie
jedna ograniczona kolekcja na krok, wyłącznie autoryzowane adaptery publiczne
lub importy właściciela, deduplikacja, cache i cooldown. Zachowane są pierwotne
limity zapytań, kroków, kosztu i czasu. Równoległe plany współdzielą kolejkę
portfela i budżet. Zależne analizy czekają na zebranie danych; nowe dowody mogą
odblokować oczekiwanie wywołane brakiem danych, ale nie ręczną pauzę właściciela.
Obie pierwsze oceny pozostają zamrożone i niezależne — plany po tych ocenach
są przetwarzane dopiero po zakończeniu obu wyników.

Zamiast ślepego rozszerzania każdego tytułu przez wszystkie adaptery, kontroler
wybiera kolejną lukę i preferuje inne rodziny źródeł oraz adaptery o mniejszej
liczbie pustych odpowiedzi. Wynik pobrania wpływa na dalsze pytania. Nieudana
integracja ani brak wyników nie stanowią dowodu braku popytu. Dodatkowe hipotezy
od agentów są propozycjami, nie faktami. Pamięć zespołu przechowuje odwołania do
planów i kanonicznych źródeł, bez drugiego magazynu obserwacji.

Mierniki `research_quality` w rankingu/API obejmują aktualne źródła, rodziny
źródeł i autorów potrzeb, obserwowane alternatywy, alternatywy z ceną i walutą,
dodatnie/ujemne deklaracje gotowości do zapłaty, porównywalny trend, opis hipotezy
klienta, udokumentowaną ekonomikę i próbę poszukiwania kontrdowodów. Lista luk
oraz coverage_fraction mierzą pokrycie badania, nigdy prawdopodobieństwo sprzedaży.
Publiczne deklaracje, ceny ofertowe i same próby wyszukiwania nie są transakcjami.

Financial Analyst, Manager i Reviewer otrzymują luki i porównanie możliwości.
Niepełne dane dopuszczają eksplorację, lecz nie kwalifikują produktu. Brakujące
ceny/koszty pozostają nieznane, bez domyślnych zer i kursów. Z przygotowania
oferty pilota usunięto sztywne 9 USD: potrzebne są aktualne źródła cenowe w jednej
jawnej walucie; ich brak zatrzymuje ofertę. Pozostałe historyczne nisze w pliku
benchmarku pilota nie są domyślną strategią Research Engine. Dawne zgody i wyniki
nie są przepisywane; zmiana definicji nie odnawia akceptacji starego planu.

Wdrożenie pozostaje na localhost:8100, schema 0009, API/worker MOCK, budżet runtime
0 i wyłączone płatne wywołania; modele i trasy nie są zmieniane. Nie dodano
frameworka, migracji ani zmian UX/UI. Weryfikacja obejmuje izolowane lokalne
scenariusze i transport SDK zastąpiony atrapą. Nie uruchomiono rzeczywistej
kampanii badawczej ani płatnego API. Dostępność adaptera oznacza implementację
i konfigurację, nie potwierdzenie bieżącej łączności z każdym serwisem.

Odbiór wdrożenia: **8 lokalnych scenariuszy zaliczonych**, Ruff poprawny;
dashboard i /health/ready HTTP 200, API i worker Healthy. Odczyt istniejącego
portfela potwierdził ranking z evidence-coverage-v1 i pricing_research. Schemat
pozostaje 0009, uruchomionych kampanii jest 0, stare zadanie OpenAI ma attempts=0.
Nie wykonano pełnej regresji ani płatnego wywołania. Obecna implementacja i testy
nie dowodzą jeszcze skuteczności odkrywania rentownych nisz przez realne modele.

Następne priorytety: ocena jakości wyszukanych hipotez na niezależnym zbiorze,
QA zależne od zastosowania produktu, mierzalna pętla Learning i autoryzowany
eksperyment rynkowy. Rozbudowa źródeł sprzedażowych wymaga legalnego dostępu;
nie zastępujemy go nieautoryzowanym scrapingiem ani fikcyjnymi wynikami.

## Bieżący punkt odniesienia — P0 autonomii i orkiestracji

Ta sekcja podsumowuje wdrożenie P0. Poniższe wpisy opisują historię kolejnych
iteracji, a ich oznaczenia MOCK/LIVE i numery migracji nie zastępują tego stanu.
DEV: localhost:8100, wspólne API i worker, schemat 0009; P0 nie wprowadza DDL,
nowych modułów, modeli, providerów ani zwiększeń budżetu. Routing TEST pozostaje
bez zmian. Wdrożenie i lokalna weryfikacja nie stanowią zgody na płatne zadania.

Wdrożenie P0 wymusza **MOCK, provider mock, runtime budget 0 i paid calls false**
w API i workerze, bez edycji .env ani tras TEST. Automatyczna kontrola odrzuciła
restart z compose.dashboard-live.yaml, ponieważ aktywowałby płatne wykonania
przy zachowanym starym zadaniu OpenAI w kolejce. Zadanie należy do nieudanej
kampanii i nie zostało ponowione; ewentualne przyszłe przełączenie LIVE pozostaje
osobnym działaniem wymagającym zgody właściciela.

Ustalenia audytu: zakończony pilot Luna dowodzi integracji produkcji i prywatnej
oferty, nie autonomicznego sukcesu biznesowego. Najnowszy graf Mock zużył sześć
zadań uzgadniania mimo zgodnych ocen research_more. Brak publikacji, danych
sprzedażowych i udokumentowanych aktywowanych ulepszeń w DEV; te zdolności nie są
potwierdzone biznesowo. Nie należy traktować liczby źródeł jako dowodu popytu.

Zmiany P0:

- Nowe kampanie używają workflow adaptacyjnego; legacy w żądaniu jest aliasem
  kompatybilności. Historyczne rozpoczęte grafy zachowują wyniki i etapy, a ich
  szablony są tłumaczone na istniejące TeamTask/TaskDependency. Nie przepisujemy
  historycznych Job/Run ani naliczeń. Odczyt historii nie uruchamia konwersji.
- Jedyną ścieżką kolejkowania workflow jest collaboration.admit → enqueue_agent.
  Pilot pozostaje zatwierdzonym ograniczeniem zakresu, dostarczającym konteksty
  etapów i wycenę; jego polityka nie kolejkuje już zadań. Dynamiczne delegowanie
  w zwykłym grafie korzysta z istniejących kontraktów i kompetencji. Zatwierdzony
  pilot nie może sam dopisywać niewycenionych wywołań modelu.
- Zgodne reject kończy kampanię. Zgodne research_more zatrzymuje ją na braku
  danych, zamiast wymuszać proceed. Kolejna ocena wymaga zmiany fingerprintu
  źródeł, deterministycznych obliczeń, pomiarów lub artefaktów; sama parafraza,
  nowy czas pobrania albo powielenie analizy nie wystarcza. Pierwsze oceny nadal
  otrzymują wspólny zamrożony kontekst bez wzajemnego podglądu. Limit trzech rund
  i weto Reviewera pozostają w mocy.
- Wspólne retry/continue/actions obsługują błędy techniczne Mock i OpenAI.
  Ponowienie ma nowy Job i zgodę job_execution dla OpenAI, zachowuje koszty oraz
  ukończone etapy i wymaga osobnego wznowienia. Nie wolno podmienić wyniku, z
  którego skorzystały już wykonane zależne zadania. Niepewne rezerwacje/koszty,
  odrzucone decyzje, deadline i wykorzystane limity pozostają blokadami.
  Stare specjalne endpointy wznowień są zgodnością historyczną, nie podstawową
  ścieżką odzyskiwania nowych kampanii. Wygaśnięcie planu nie odnawia zgody.
- Dopasowanie kontekstu jest wspólne dla ról: usuwa wyłącznie powielone narracje
  i opcjonalną historię, zapisując pominięcia. Nie obcina wymaganych źródeł,
  decyzji ani kontroli produktu. Brak dopasowania nadal blokuje wykonanie.
  Router zapisuje bezpieczne kategorie odrzuceń: wejście, koszt, profil,
  kompetencje, jakość, ważność ceny i wycena obrazów; dashboard pokazuje przyczynę.

Warunki odbioru P0: brak rund bez zmiany dowodów; zero ponownej produkcji przy
ponawianiu dalszego etapu; brak automatycznego płatnego ponowienia; zachowane
fencing/idempotencja, niezależność Reviewera i zgody właściciela. Lokalna
weryfikacja korzysta wyłącznie z jarvis_test, Mock oraz zastąpionego transportu
SDK. Pełna regresja i rzeczywista kampania wymagają odrębnego etapu.

Weryfikacja P0: **8 zaliczonych scenariuszy** w izolowanej jarvis_test — zgodne
research_more/reject, nowe dowody jako warunek kolejnej oceny, diagnostyka
routingu, pełny graf dziewięciu ról przy domyślnych limitach Mock z dalszą pętlą
Commerce/Performance/Learning/Reviewer, pilot z prawdziwymi plikami Blendera i
zastąpionym transportem SDK, zachowanie znanego kosztu i nowa zgoda przy retry,
blokada niepewnego kosztu oraz brak claim starego płatnego zadania kampanii
terminalnej. Ruff i build dashboardu zakończone poprawnie. Nie wykonano pełnej
regresji, publikacji ani płatnego wywołania. Obraz bezpośrednio poprzedzający
wdrożenie nie był już dostępny do ponownego otagowania; istniejący obraz rollbacku
jarvisbusiness-app:before-campaign-lifecycle-20261225 pozostał zachowany.

Po wdrożeniu API i worker mają stan Healthy; dashboard i /health/ready zwracają
HTTP 200. Odczyt /workflows/{id}/actions dla ostatniej zatrzymanej kampanii
zwraca prepare_controller oraz zachowaną historię 15 prób. Nie wznowiono jej.
Schemat nadal 0009. Stare zadanie OpenAI pozostaje queued z attempts=0;
liczba uruchomionych kampanii wynosi 0. Potwierdzono ustawienia workera:
MOCK, provider mock, paid_calls_enabled=false, api_budget=0.

Plan po P0: P1 — research sterowany lukami dowodowymi, wymagania i użytkowe QA,
mierzalna pętla Learning z niezależnym porównaniem; P2 — autoryzowany eksperyment
rynkowy i wyniki sprzedaży. Personalizacja i zarządzanie ekosystemem należą do
przyszłego JARVIS Personal. Nie poszerzamy zakresu tej implementacji o Personal.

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
[Dowody, ograniczenia i pliki odbioru](../NATIVE_PRODUCTION.md).

## Frontend Command OS — wdrożony w DEV/8100

2026-12-25 przebudowano zalogowany interfejs według dostarczonego wzorca HTML:
pięć kategorii, mapa dziewięciu agentów, kompaktowe statystyki,
boczna kolumna decyzji/aktywności i osobna konfiguracja. Zachowano istniejące API,
formularze, uprawnienia, sterowanie, rozróżnienie Mock/real oraz ekran logowania.
Animacje nadal wynikają wyłącznie z nowych zdarzeń przekazań, bez odtwarzania historii
po zmianie procesu. Po osobnym poleceniu właściciela wykonano build TypeScript/Vite
i odtworzono kontenery API oraz workera. DEV działa na http://localhost:8100,
bez zmiany PostgreSQL/n8n i schematu 0007. Zachowano MOCK, budżet API 0 i wyłączone
płatne wywołania. Pierwsze wdrożenie nie obejmowało odbioru przeglądarkowego. [Zakres i kontrakty danych](../COMMAND_OS_UI.md).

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
[Command OS UI](../COMMAND_OS_UI.md#dopracowanie-uxui--2026-12-25).

## Routing v1 — wdrożenie DEV i gotowość kampanii API

2026-12-25 właściciel zatwierdził dobór modeli z raportu jako bazę v1. Sol obsługuje
rutynowe planowanie, analizy, projektowanie i Learning; Astra krytyczne decyzje Managera
i niezależny review; Luna ekstrakcję/marketing/KPI; Terra kontrolę jakości. Faza i trudność
dobierają preferencję, a host zachowuje wszystkie bramki providerów, narzędzi i budżetu.
Szczegóły: [Routing v1](../ROUTING_V1.md).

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
Bez pełnej regresji, zmian UX/UI i publikacji. [Raport gotowości](../API_PILOT_READINESS.md).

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
Szczegóły, ograniczenia i końcowy wynik: [Pilot 001](../PILOT_001.md).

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
Specyfikacja i przykład: [dynamiczne produkty](../DYNAMIC_PRODUCTS.md).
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
konkretnego projektu i reprezentatywność rynku. Szczegóły: [Market Research](../MARKET_RESEARCH_ENGINE.md).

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

Dokumentacja i endpointy: [pętla Learning](../LEARNING_LOOP.md). Nie wykonano testów,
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

Dokumenty: [architektura](../architecture.md), [struktura](../PROJECT_STRUCTURE.md),
[roadmapa](../roadmap.md), [research](../MARKET_RESEARCH_ENGINE.md),
[produkty](../PRODUCT_STUDIO.md), [Commerce](../COMMERCE_ENGINE.md).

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
[Plan, koszt i bramki uruchomienia](../API_E2E_PILOT.md).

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

### Incydent Reviewera LIVE — 2026-12-25

Późniejszy przebieg kampanii zakończył się `stage_failed`: Independent Reviewer
zwrócił odpowiedź odrzuconą lokalnie jako `invalid_structured_output`.
Zachowano screening, research i finanse; Manager ma 0 prób i pozostaje queued
w zakończonym workflow. Reviewer kosztował 0.076898 USD, łączny spent systemu
0.11336193 USD, held=0. Bez ponowienia i bez zmian historycznych wyników.
Naprawiono utratę diagnostyki walidacji, nie osłabiając kontraktów ani autoryzacji.
Nie da się potwierdzić konkretnego naruszonego pola historycznej odpowiedzi:
nie została zapisana, a bezpłatny odczyt response_id zwraca 404.
[Ustalenia, koszty, poprawka i ograniczenia diagnozy](../REVIEWER_INCIDENT.md).

### Tymczasowy routing TEST — 2026-12-25

Na polecenie właściciela aktywny profil to `test` w `config/routing_policy.json`.
Wszystkie dziewięć ról ma osobną aktywną trasę `<agent>.test.openai.3` wskazującą
wyłącznie `gpt-6-luna`. Pozostałe trasy OpenAI wyłączono, bez usuwania ich modeli,
stawek i limitów. Mock pozostaje bezpłatnym providerem do symulacji.
Nie wdrażano przerwanego pomysłu Economy ani wyboru profili w dashboardzie.

TEST jawnie dopuszcza Luna do zadań wszystkich ról na potrzeby sprawdzenia
integracji; nie jest potwierdzeniem jakości biznesowej ani zastępstwem testów
kompetencji. Priory jakości TEST wynosi 0.50. Role, narzędzia, uprawnienia,
schematy odpowiedzi, niezależność Reviewera, limity, rezerwacje i zgody pozostają.
Learning, fazy krytyczne i mechanizm fallback nie mogą wybrać droższego modelu.
Dodatkowa kontrola dispatch odrzuca w TEST każdy płatny snapshot spoza Luna,
także historyczny. Bootstrap rejestruje trasy TEST jako wyłączone; ich aktywacja
w DEV została wykonana jawnie przez istniejące API właściciela.

Routing v1 zachowano w niezmienionym `baseline` jako profil `balanced`.
Powrót: ustawić `active_profile=balanced`, wyłączyć trasy `.test.openai.3`,
przywrócić poprzednie flagi tras przez owner API i ponownie wdrożyć API/worker.
Lokalna kopia stanu sprzed przełączenia: `.tools/test-routing/before.json`
(ignorowana, zawiera trasy/polityki/limity, bez kluczy). Przywrócenie nie oznacza
ponownego wykorzystania starych zgód: nowy plan wymaga aktualnych cen i akceptacji.

Definicja przyszłego pilota E2E korzysta w TEST wyłącznie z Luna. Przy tych samych
limitach tokenów i dziewięciu wywołaniach wycena wynosi 0.071680 USD, czyli
0.409437952 PLN z istniejącymi buforami. To nowa wycena, nie modyfikacja
historycznego planu ani jego limitu 20 PLN. Nie przygotowano ani nie uruchomiono
nowej kampanii i nie ponowiono poprzedniej. Zmiana polityki unieważnia zgodność
starego przypiętego planu; nie przenosi jego zgody na TEST.

DEV na 8100: API i worker healthy. Odczyt potwierdził 9 ról/9 aktywnych tras,
jeden model Luna oraz niezmienione próby starej kampanii (Manager 0, Reviewer 1).
Spent systemu nadal 0.11336193 USD, held=0. Bez płatnych wywołań.
Build i Ruff zaliczone. Dodano przypadki regresji TEST i dostosowano jawne
sprawdzenia baseline v1; testów w tej iteracji nie uruchamiano.

### Jednorazowa kampania integracyjna TEST Luna E2E 001

Przygotowano osobny workflow `d5c16f1f-0028-439e-9b6b-d4a251ef53ba`, paused,
z akceptacją `64f1052c-e9ca-4f25-9955-1c0cfb5144de`, pending. Stara kampania
i jej wyniki pozostają zachowane. Klucz idempotencji `private-integration-test-001`
zapobiega ponownemu przygotowaniu tej samej jednorazowej kampanii.

Zakres: 5 hipotez z 14 aktualnych zapisanych obserwacji → 1 analiza → finanse
z jawnymi niewiadomymi → niezależne pierwsze oceny Managera i Reviewera → osobna
zgoda produkcyjna → maksymalnie 1 rzeczywisty artefakt Blender (STL/GLB/PNG)
→ techniczne QA → końcowy Reviewer → prywatny szkic oferty. Wyłącznie Luna,
do 9 wywołań, bez retry, rewizji, delegowania i eskalacji. Brak publikacji.

To test współpracy i przesyłania wyników, nie walidacja rentowności. Pierwsze
decyzje dotyczą bezpieczeństwa i technicznej wykonalności prototypu. W TEST
brak ceny/popytu nie jest finansową bramką stopu; pozostaje niewiadomą w raporcie.
Negatywne decyzje, blokery bezpieczeństwa, QA i veto nadal zatrzymują wykonanie.
Nie gwarantujemy dojścia do produktu mimo negatywnego review.

Host przypina `integration_test` w planie i snapshotach, wynikach i manifestach.
Wyniki, artefakty, wspólne doświadczenia oraz oferta trafiają do istniejącej
kategorii danych testowych (`simulation`), z osobnym oznaczeniem integration_test:
API i pliki będą rzeczywiste, wynik biznesowy nie jest potwierdzony.
Koszt i usage nadal są rzeczywistymi kosztami OpenAI. Dane tych zadań wykluczono
z agregacji doświadczeń biznesowych Learning. Publikacja testowej oferty jest
blokowana istniejącą kontrolą kategorii danych. Bez nowego magazynu pamięci.

Wycena: 0.071680 USD; 0.409437952 PLN z buforami FX 10% i rozliczenia 25%,
kurs 4.1542 PLN/USD. Proponowany limit **1 PLN**, cap 0.17506926 USD.
Wycena ważna do **2026-12-25 23:04:47 Europe/Warsaw**. Zmiana planu/cen/polityki
wymaga nowej zgody. Nie aktywowano zgody ani nie uruchomiono kampanii.
Odczyt gotowości: jedynie owner_budget_approval_required. API i worker healthy.
Build i Ruff zakończone poprawnie; bez płatnych wywołań i pełnej regresji.

Dashboard: Decyzje → akceptacja nowego planu do 1 PLN → Kampanie →
TEST Luna E2E 001 → Uruchom kampanię. Produkcja zatrzyma się na osobnej zgodzie.

### Diagnoza błędu TEST Luna E2E 001 i dashboardu — 2026-12-25

Kampania `d5c16f1f-0028-439e-9b6b-d4a251ef53ba` zakończyła się błędem
`stage_failed`. Jedynym wykonanym etapem był `research_extract`, zadanie
`fb66e17d-6c3d-482d-b3e7-701c2896d4c3`, jedna próba, wyłącznie `gpt-6-luna`.
Provider zwrócił `completed`, poprawny kontrakt odpowiedzi, 5969 input / 1304
output tokenów przy limicie wyjścia 2048. Błąd powstał dopiero przy zapisie efektów:
`unverifiable_evidence_reference` oznacza niepoprawny UUID źródła lub nieistniejące
źródło wskazane w odpowiedzi. Wszystkie 14 źródeł przekazanych w wejściu istnieje
w bazie. To nie problem routingu na droższy model ani zależności: kolejne etapy
zostały prawidłowo zablokowane po błędzie pierwszego etapu. Dokładnego błędnego
ID nie można odzyskać: odrzucony wynik został wycofany, store=false; nie zgadujemy go.

Koszt zadania wynosi 0.00139805 USD, znany i rozliczony; walidacja hosta nie
unieważnia rachunku API. Nie ponawiano wywołań i nie zmieniano zapisanych wyników,
statusu kampanii, jej zgód ani liczby prób.

Poprawka wiąże pola `evidence_ids` (także w zagnieżdżonych findings) ze skończonym
enum identyfikatorów źródeł konkretnego wejścia. Pamięć historyczna nie rozszerza
tej listy. Bez źródeł dozwolona jest tylko pusta lista. Schemat z enum jest
uwzględniany przy estymacji wejścia i wysyłany w Structured Outputs; host nadal
sprawdza obecność w bazie i w wejściu, bez automatycznego podmieniania referencji.
Zapisujemy bezpieczne liczniki błędnych UUID, braków w bazie i odwołań spoza
wejścia w istniejącym Run.usage/audycie; bez treści modelu i identyfikatorów źródeł.
Wszystkie etapy integracyjne otrzymują jawny cel testowy w briefie.

Nazwy Astra/Sol/Terra na mapie pochodziły z błędu projekcji: wybierano pierwszą
trasę według złożoności, również gdy była wyłączona. Projekcja wybiera teraz
wyłącznie trasy aktywne, z ważnymi cenami i zgodne z blokadą TEST. Nie zmieniano
historycznych nazw faktycznie użytych modeli. Status i licznik bieżącej pracy
pomijają zadania z terminalnych workflow; historyczne błędy są w latest_job
i historii, nie utrzymują agenta wiecznie w stanie błędu. Nie zmieniamy rekordów
zadań tylko po to, aby naprawić prezentację.

Celowane regresje: enum źródeł w żądaniu SDK, brak cytowań z pamięci, walidacja
UUID/braków/wyjścia spoza wejścia, poprawne referencje, zachowanie kosztu i
idempotencji, brak efektów po rollbacku, brak zależnych zadań po awarii researchu,
Luna na mapie i prawidłowe statusy. PostgreSQL wyłącznie jarvis_test, MockTransport,
bez kluczy i dostępu do płatnego API. 38 pozostałych przypadków przeszło w pierwszej
grupie; 14 przypadków źródeł/telemetrii przeszło po aktualizacji fixture legacy
i jego limitu wejścia do 64 KiB. Bez pełnej regresji i bez ponownego testu LIVE.

Po wdrożeniu na 8100 API i worker healthy. Odczyt potwierdził dla wszystkich
9 agentów model i planned_model `gpt-6-luna`, status idle, active_job_count=0.
TEST nadal failed, jedna próba; spent systemu 0.11475998 USD i held=0 — bez zmiany
wskutek diagnozy, testów i wdrożenia. Sprawdzenie przeglądarkowe jest odczytowe,
z zablokowanymi mutacjami. Nie przygotowywano nowej zgody ani ponowienia.

### TEST Luna E2E 001 — przygotowany przebieg 2

Na kolejne polecenie właściciela przygotowano nowy przebieg zamiast wznowienia:
poprzedni workflow jest terminalny, a jedyny etap research_extract wykorzystał
jedyną dozwoloną próbę. Brak udanych etapów do skopiowania. Nie odblokowano
starej kampanii ani jej zadań; zachowano źródła, koszty, statusy i historię.

Nowy workflow `a53879e4-8d23-45c4-b940-9031de3cd918` ma status paused,
klucz `private-integration-test-001-run-002`, 14 zachowanych aktualnych źródeł,
ten sam zakres i wyłącznie Luna. Akceptacja
`a3da2497-cb52-441f-97af-cd70fe721365` jest pending, nie przejęto starej zgody.
Limit **1 PLN obejmuje obie próby**: poprzedni koszt 0.00139805 USD odjęto
od nowego cap runtime, który wynosi **0.17367121 USD**. Nowy przebieg wyceniono
na 0.409437952 PLN; łączna wycena z poprzednią próbą i buforami to
0.41742364855125 PLN. Nieznane koszty poprzednika blokują nowe przygotowanie
do czasu uzgodnienia, zamiast zwalniać niepewny budżet.

Plan ważny do **2026-12-26 00:18:31 Europe/Warsaw** (2026-12-25 23:18:31 UTC).
Nowe etapy: 0. Spent systemu nadal 0.11475998 USD. Jedyny bloker:
owner_budget_approval_required. API i worker healthy; build i Ruff poprawne.
Nie uruchamiano zadań płatnych ani testów w tej iteracji.

Dashboard: Decyzje → zatwierdzenie nowej kampanii do 1 PLN → Kampanie →
TEST Luna E2E 001 - przebieg 2 → Uruchom kampanię. Zakres nadal obejmuje
research, finanse, niezależne decyzje, maksymalnie jeden rzeczywisty artefakt,
QA, końcowego Reviewera i prywatną ofertę. Osobna zgoda produkcyjna, walidacja,
brak eskalacji, brak retry i zakaz publikacji pozostają. Wyniki są testowe.

### 2026-12-25 — przegląd ścieżki wykonania po zatrzymaniu przebiegu 2

Aktualny stan zastępuje powyższy opis przygotowania: workflow
`a53879e4-8d23-45c4-b940-9031de3cd918` wykonał research_extract, research,
finance, manager i reviewer, po jednej próbie. Każde wywołanie użyło
`gpt-6-luna`. Następnie kontroler zakończył workflow błędem `invalid_role_input`
jeszcze przed utworzeniem zadania Product Creatora. Dokładna przyczyna:
przekazywane `financial_analysis` nie należało do CreatorInput (`extra_forbidden`).
To błąd kontraktu hosta, nie odpowiedzi API ani wyczerpania tokenów Reviewera.
Koszt pięciu udanych wywołań: **0.00432901 USD**. Odczyt przed wdrożeniem:
spent systemu **0.11908899 USD**, held **0**, brak zadania produkcyjnego.
Nie ponawiano wywołań, nie wznawiano workflow i nie zmieniano istniejących zgód.

Przejrzano wspólne wejścia/wyjścia, instrukcje, przekazywanie kontekstu,
zależności, rozliczenie i odzyskiwanie wszystkich dziewięciu ról:

| Rola | Aktywna instrukcja | Trasa TEST | Limit wyjścia trasy |
| --- | --- | --- | ---: |
| Manager | v4, zgodna z pakietem | gpt-6-luna | 8192 |
| Independent Reviewer | v4, zgodna z pakietem | gpt-6-luna | 8192 |
| Market Research | v4, zgodna z pakietem | gpt-6-luna | 4096 |
| Financial Analyst | v4, zgodna z pakietem | gpt-6-luna | 4096 |
| Product Creator | v5, zgodna z pakietem | gpt-6-luna | 8192 |
| Quality | v5, zgodna z pakietem | gpt-6-luna | 4096 |
| Marketing | v4, zgodna z pakietem | gpt-6-luna | 4096 |
| Performance | v4, zgodna z pakietem | gpt-6-luna | 4096 |
| Learning | v4, zgodna z pakietem | gpt-6-luna | 16384 |

Wszystkie trasy mają limit wejścia 65536; rzeczywisty limit zadania dodatkowo
ogranicza przypięty plan, limit agenta i rezerwacja budżetu. W zakończonych
etapach limity wyjścia wynosiły odpowiednio 2048/4096/4096/6144/6144.
Nie podnoszono limitów, nie aktywowano nowych instrukcji ani tras eskalacji.

Naprawy systemowe:

- Dopasowano jawne kontrakty Creator, Quality, końcowego Reviewera i Marketing
  do istniejących danych orkiestratora; nieznane pola nadal są zabronione.
  Creator otrzymuje także obie zakończone decyzje, bez naruszania niezależności
  pierwszych ocen Managera i Reviewera.
- Kolejne etapy otrzymują ograniczony dossier QA zamiast powielonego pełnego
  raportu. Przed przejściem bramki host ponownie sprawdza aktualne pliki;
  kompletny raport pozostaje w PostgreSQL. Veto i zgoda produkcyjna pozostają.
- Lokalny przebieg wykrył kolejny bloker produkcyjny: `positive_volume`
  dynamicznego STL zawierał numpy.bool_, przez co zapis JSON raportu do
  PostgreSQL kończył się TypeError. Walidator zwraca teraz zwykły bool, także
  dla geometrii odczytanej z GLB. Nie zmieniono kryteriów jakości.
- Audyt walidacji wejścia zapisuje rolę, typ błędu i bezpieczną lokalizację
  pola; nie zapisuje treści. Nieoczekiwany rollback efektów zapisuje klasę
  wyjątku, bez komunikatu, odpowiedzi modelu i sekretów.
- Wnioski oraz kandydaci ulepszeń Learning z integracyjnego TEST pozostają
  symulacją i nie kwalifikują się do aktywacji jako rzeczywiste doświadczenia.
  Produkcja TEST nie trafia do rzeczywistych statystyk produktów i awarii.

Regresje lokalne obejmują kontrakty SDK wszystkich dziewięciu ról,
pełny pilot z syntetycznymi odpowiedziami przez oficjalny adapter SDK,
rzeczywisty Blender → STL/GLB/PNG → zapis → QA → końcowy Reviewer → prywatna
oferta, a także istniejący przebieg wszystkich dziewięciu ról w Mock.
Sprawdzane są niezależność ocen, zależności po awarii, izolacja kontrolerów,
idempotencja efektów i naliczeń, fencing, timeouty, niepewne koszty, równoległe
rezerwacje, uprawnienia, wersjonowanie/rollback instrukcji i blokada eskalacji.
Wyłącznie izolowany PostgreSQL jarvis_test i lokalne odpowiedzi; test nie
dowodzi jakości ani poprawności przyszłych rzeczywistych odpowiedzi Luny.
Brak zmian UX/UI, płatnych wywołań i publikacji.

Dodatkowa regresja Learning ujawniła niezgodność istniejącego kodu ze schematem:
persist_change zapisuje `kind=improvement`, którego CHECK z rewizji 0005 nie
dopuszczał. Migracja **0008** rozszerza ten CHECK o istniejący rodzaj rekordu,
bez nowych tabel ani usuwania danych. Model ORM i kontrola gotowości wymagają
0008. Downgrade jest blokowany, jeśli istnieją takie rekordy — nie usuwa ich
automatycznie. Przed migracją DEV wymagana jest lokalna kopia pg_dump.
Starsze fixture harmonogramów jawnie wybierają legacy, którego liczbę etapów
sprawdzają; aktualny domyślny adaptive nadal może zatrzymać się na bramce zgody.
Test aktywacji instrukcji uwzględnia wcześniejszą, niezależną bramkę review po
ewaluacji. Nie osłabiono żadnej z tych bramek.

Weryfikacja końcowa: **90 regresji passed**, następnie **1 dodatkowy test passed**
dla starego zadania OpenAI przypisanego do terminalnego workflow. Ruff przeszedł.
Fixture PostgreSQL wykonał upgrade do 0008, sprawdzenie zgodności Alembic oraz
downgrade/re-upgrade pustej bazy testowej. Pełnej regresji projektu nie wykonywano.

Backup DEV: `artifacts/backups/jarvis-dev-pre-0008-20261225.dump`, poza Git.
pg_restore --list poprawnie odczytał 192 pozycje archiwum; nie odtwarzano DEV.
SHA256: `44456e067f076128eb441ac70bd67be7d4bc963373efef34c3e7aa4236f4cc6d`.
Migracja DEV osiągnęła 0008, API i worker przebudowano/uruchomiono na 8100.
Health API, workera, PostgreSQL i n8n: healthy; readiness HTTP 200.

Automatyczna kontrola początkowo zablokowała restart LIVE z powodu starego
queued zadania OpenAI. Przed ponowieniem wykazano odczytowo zero claimable jobs
i zero running workflows; test potwierdził filtr Workflow.status=running w claim.
Restart zaakceptowano po tej weryfikacji, bez kasowania i odblokowywania zadań.

Odczyt po wdrożeniu: dziewięciu agentów idle, active_job_count=0, każdy pokazuje
Lunę. Rzeczywisty następny kontekst Creator z pięciu zachowanych wyników przechodzi
nowy kontrakt i zawiera obie decyzje; sprawdzono wyłącznie callbackiem bez enqueue
i bez zatwierdzania transakcji. Pierwsze wejścia Managera i Reviewera są równe.
Workflow nadal failed/invalid_role_input jako historyczny stan incydentu,
pięć etapów i po jednej próbie bez zmian; koszt kampanii nadal 0.00432901 USD,
spent systemu 0.11908899 USD, held=0. Nie przygotowano automatycznego wznowienia.

### 2026-12-25 — przygotowana kontynuacja TEST Luna od produkcji

Na kolejne polecenie właściciela przygotowano wznowienie **tego samego workflow**
`a53879e4-8d23-45c4-b940-9031de3cd918`, bez nowego przebiegu i kopiowania wyników.
Aktualny status: **paused**. Pięć udanych etapów, ich identyfikatory, wyniki,
snapshoty, próby i rozliczenia pozostały niezmienione; porównano odpowiedzi API
przed i po przygotowaniu. Pierwotny czas startu i błąd incydentu zachowano w
historii/metadanych, bez resetowania limitów i zgody produkcyjnej.

Nowa decyzja `30f17972-11a3-47f5-9fd6-ddd325b8934e` ma status **pending**.
Wykorzystano istniejący rodzaj campaign_execution i mechanizm decyzji właściciela;
nie przyznano nowego budżetu. Zgoda wiąże checkpoint pięciu wyników, przypięty
plan, rozliczenia i istniejącą zgodę produkcyjną. Zmienione dane, niepewne koszty,
rezerwacje held, veto lub wygaśnięcie bramek blokują kontynuację. Przygotowanie
jest idempotentne i nie tworzy zadań. Akceptacja nadal pozostawia workflow paused;
dopiero oddzielny start właściciela może ustawić running. Ogólne sterowanie
workflow nie omija tej bramki.

Pozostały zakres: **product → quality → product_review → marketing**, najwyżej
cztery wywołania, wyłącznie TEST/gpt-6-luna, maksymalnie jeden produkt, bez
ponowień, poprawek, eskalacji i publikacji. Dotychczasowy koszt tego workflow:
**0.00432901 USD**, limit kampanii **0.17367121 USD**, pozostało **0.16934220 USD**.
Łączny limit **1 PLN**, obejmujący także wcześniejszy nieudany przebieg, pozostaje
bez zmian. Górna wycena pozostałych czterech wywołań: **0.039936 USD**, czyli
**0.2281154304 PLN** z dotychczasowymi buforami i kursem. Nie odnawiano kursu,
wyceny ani terminu: zgoda ważna do **2026-12-26 00:18:31 Europe/Warsaw**.

Dashboard na 8100: **Decyzje → Wznowienie TEST Luna od produkcji → zatwierdzenie**,
następnie **Kampanie → Wznów od produkcji**. Widok pokazuje cztery pozostałe etapy,
wycenę i zachowany budżet. Nie zatwierdzano decyzji i nie wywoływano startu.
Odczyt po przygotowaniu: can_start=false, owner_budget_approval_required;
spent systemu nadal **0.11908899 USD**.

Wykonano wyłącznie celowane lokalne regresje przygotowania/wznowienia i planu:
**11 passed** na jarvis_test, bez sieci modelu. Ruff i build React/TypeScript
przeszły. API oraz worker healthy po wdrożeniu. Schemat nadal 0008, bez migracji.

### 2026-12-25 — Product Creator: kontrakt projektu i oczekujące ponowienie

Po starcie z dashboardu produkcja zatrzymała się na `product_design_scope_changed`.
Nieudane zadanie `02435c34-f397-4357-bff8-603a5fa6e9ad` pozostaje failed, jedna
próba, z zachowanym rozliczeniem. Walidator prawidłowo odmówił realizacji
zmienionego zakresu; odrzuconej odpowiedzi nie zachowano, więc nie przypisujemy
modelowi konkretnej zmiany pola. Instrukcja v5 wymagała niezmienności wymagań,
lecz dotychczasowy schemat kazał modelowi zwracać całą specyfikację ProductSpec.

Naprawa: dla dynamicznego produktu kontrakt odpowiedzi modelu dopuszcza teraz
wyłącznie `generation: {design: ...}`. Requirements, design_brief, testy akceptacji
i pozostałe parametry dołącza host z zatwierdzonego wejścia. Dodatkowe pola
w generation są odrzucane, a resolve_design nadal egzekwuje niezmienność zakresu.
Nie nadpisujemy sprzecznych pól zwróconych przez model. Oficjalny adapter SDK
i opcjonalny Ollama stosują ten sam binding; legacy oraz Mock zachowują swój
kanoniczny wynik. Admission, estymacja i kontrola dispatch używają tego samego
kontekstowego schematu. Zasada `Product response binding v1` jest częścią
hashowanych instrukcji wykonania; aktywnej wersji promptu v5 nie podmieniono.

Przygotowano dokładnie jedno dodatkowe zadanie produkcyjne, bez resetu starej
próby, usuwania kosztów czy powtarzania pięciu udanych etapów. Nowy klucz
idempotencji zawiera ID nowej zgody. Po zgodzie i ręcznym starcie kontroler
przepina etap product na nowy job; stary job i jego Run/CostEntry pozostają.
Nieudane ponowienie nie prowadzi do kolejnych automatycznych prób.
Techniczny limit całej kampanii wynosi 10 zadań zamiast 9: pięć ukończonych,
nieudana produkcja, jedno jawnie zatwierdzane ponowienie i trzy dalsze etapy.
Ta zmiana jest częścią nowej zgody; stare zgody nie autoryzują nowego scope.
Kontrola kampanii wybiera zgodę pasującą do wszystkich bieżących pól scope,
zamiast przypadkowej wcześniejszej zgody. Limit pieniężny nie wzrósł.

Workflow `a53879e4-8d23-45c4-b940-9031de3cd918` jest **paused**.
Nowa akceptacja **cbc352b2-bde9-42d0-a372-8fa465fb0a9f** jest **pending**;
can_start=false, jedyny bloker owner_budget_approval_required.
Hash checkpointu obejmuje też bieżący schemat odpowiedzi, binding i silnik
produkcyjny, aby zmiana poprawki po przygotowaniu wymagała nowej weryfikacji.
Dotychczasowe zgody i metadane pierwszego wznowienia zachowano w historii.

Koszt tego workflow z nieudaną produkcją: **0.00584744 USD**; pozostały cap
**0.16782377 USD**, nadal w łącznym limicie 1 PLN obejmującym wcześniejszy test.
Jedno ponowienie produkcji: do **0.012288 USD / 0.0701893632 PLN z buforami**.
Pozostały cykl produkt → QA → końcowy Reviewer → oferta: do **0.2281154304 PLN**.
Deadline i kurs pozostały przypięte: do 2026-12-26 00:18:31 Europe/Warsaw.
Nie zatwierdzano nowej decyzji ani nie uruchamiano płatnego ponowienia.

Lokalnie: **50 passed** w grupie kontraktów/SDK/pilota/produkcji, następnie
**7 passed** po ostatecznym przypięciu bindingu do checkpointu. Użyto jarvis_test
i syntetycznych odpowiedzi, bez płatnej sieci. Test wykonał również pełny cykl
po nieudanej produkcji, zachowując starą próbę, koszty, pięć wyników oraz
tworząc rzeczywiste pliki Blendera. Ruff i build React/TypeScript poprawne.
DEV API i worker healthy, bez migracji (0008). Porównanie przed/po przygotowaniu
potwierdziło identyczne rekordy etapów i spent systemu **0.12060742 USD**, held=0.

### 2026-12-25 — systemowa weryfikacja workflow i pamięci wyników

Ujednolicono bramkę jakości w orkiestracji adaptacyjnej, starszym workflow,
pilocie i akceptacji produktu. Przejście wymaga verdict=pass, potwierdzonych
file_checks oraz braku błędów major/critical. Wynik modelu nie zastępuje walidacji
zapisanych artefaktów; negatywnego werdyktu nie podnosimy automatycznie do pass.

Usunięto bloker Commerce → Performance → Learning: istniejący zapis
commerce_feedback nie był dopuszczony przez CHECK wspólnej pamięci PostgreSQL.
Migracja 0009 rozszerza ten sam rejestr, bez drugiej pamięci i bez usuwania danych.
Nieznany rodzaj doświadczenia jest odrzucany przed SQL, bez zatruwania transakcji.
Downgrade odmawia zawężenia CHECK, jeżeli istnieją wpisy commerce_feedback.

Dodano lokalny scenariusz wszystkich dziewięciu ról w adaptacyjnym grafie zadań,
rzeczywistym artefaktem HTML, QA, niezależnymi pierwszymi ocenami, prywatną ofertą
i niezależnym review wniosków Learning. Osobno sprawdzono sprzężenie zwrotne
Performance/Learning/Reviewer z jawnie syntetycznym wynikiem sprzedaży wyłącznie
w jarvis_test. Brak dowodów nadal blokuje ofertę biznesową. To weryfikacja
techniczna Mock, nie wykonana kampania LIVE ani potwierdzenie popytu lub sprzedaży.
Starsze fixture testów zsynchronizowano z istniejącym routingiem TEST i odrębnym
trybem legacy; nie obniżono wymagań walidacji, zgód ani ograniczeń produkcyjnych.

Backup DEV przed migracją: artifacts/backups/jarvis-dev-pre-0009-20261225.dump,
192 pozycje w pg_restore --list, SHA256:
D42D19BDFCAEC5EA25659E478E1EEF4F73DB12B988453A2AE168AE58F73AEEF8.
Archiwum lokalne, ignorowane przez Git; nie wykonywano restore do DEV.
Przed zatrzymaniem workera: 0 zadań możliwych do pobrania, 0 running workflows.
Routing TEST/Luna i oczekująca zgoda ponowienia produkcji pozostają zachowane.
Właściciel osobno zatwierdza płatne wznowienie; ta weryfikacja go nie uruchamia.

Weryfikacja: celowana grupa 14/14; pełny zestaw 188 przypadków zakończył się
187 passed i jednym błędem starszej próbki bez file_checks. Po uzupełnieniu
tej próbki celowane ponowienie: 1 passed. Nie deklarujemy pojedynczego pełnego
przebiegu 188/188. Ruff: All checks passed. Testy korzystały wyłącznie z jarvis_test,
Mock/syntetycznych odpowiedzi i lokalnych narzędzi; nie wywoływano płatnego API.

Wdrożenie na localhost:8100 zakończone: nowy obraz API/workera, schema=0009,
obie usługi healthy, /health/ready HTTP 200. Poprzedni obraz zachowano jako
jarvisbusiness-app:before-system-workflow-fix-20261225. Wszystkie dziewięć
agentów pokazuje gpt-6-luna i idle. Workflow nadal paused, zgoda
cbc352b2-bde9-42d0-a372-8fa465fb0a9f pending, jedyny bloker
owner_budget_approval_required. Zachowano sześć zadań po jednej próbie:
pięć sukcesów i poprzednią nieudaną produkcję. Koszt workflow 0.00584744 USD,
spent systemu 0.12060742 USD, held=0; bez przyrostu po wdrożeniu.

### 2026-12-25 — zatrzymanie 7/9: dossier QA i kontrolowane ponowienie oceny

Po ręcznym starcie przez właściciela Product Creator wykonał rzeczywisty produkt,
a zadanie Quality zakończyło się technicznie succeeded z negatywnym werdyktem.
Kontroler prawidłowo zatrzymał workflow jako stopped/pilot_quality_failed. Nie był
to błąd transportu API ani limitu tokenów: odpowiedź completed, 5634 tokeny wejścia,
403 wyjścia, limit wyjścia 4096, model gpt-6-luna. QA kosztowało 0.00090568 USD.
Weryfikacja bajtów STL, GLB, źródeł i renderu przechodziła, ale dossier modelu
zawierało tylko agregaty i listy nieudanych kontroli, bez pomiarów i pełnych nazw
zaliczonych testów. Wynik zgłaszał brak dowodów geometrii oraz wymiarów.

Dossier zawiera teraz per-file checks, hashe, rozmiary i ograniczony zestaw
rzeczywistych pomiarów (m.in. dimensions_mm, volume_mm3, triangles). Nie przekazuje
modelowi kodu do wykonania ani pełnych binarnych plików. Hashowane instrukcje
wykonania Quality evidence contract v1 określają pochodzenie raportu, pierwszeństwo
zamrożonych design_brief.checks przed domyślnymi wymiarami starszych receptur oraz
rozróżnienie defektu od niewykonanego badania fizycznego/wizualnego. Nie wymusza to
werdyktu pass i nie usuwa ograniczeń ani obowiązkowych testów. Istniejącego wyniku
QA nie zmieniono; ponowna ocena pozostaje niezależna.

Rozszerzono istniejące resume-prepare o jedno ponowienie QA po negatywnym wyniku,
z zachowaniem produktu, sześciu poprawnych etapów, poprzedniego QA, starej nieudanej
produkcji i wszystkich kosztów. Nowy checkpoint wiąże artefakt z ponownie odczytanym
raportem i polityką QA. Wymaga pełnego rozliczenia, pozostałego budżetu, ważnego
planu i zgody produkcyjnej. Nowa zgoda obejmuje QA → Independent Reviewer → oferta;
techniczny limit zadań uwzględnia dokładnie jedno dodatkowe QA, bez podnoszenia
limitu pieniężnego, automatycznych ponowień, eskalacji modelu ani publikacji.
Po nowym negatywnym QA lub wecie Reviewera workflow ponownie się zatrzymuje.
Akceptacja i osobny ręczny start w dashboardzie pozostają wymagane.

Stan przed przygotowaniem: 8 zadań po jednej próbie (7 succeeded, 1 failed),
spent workflow 0.00802330 USD, remaining 0.16564791 USD, held=0;
spent systemu 0.12278328 USD. Routing TEST pozostaje wyłącznie Luna.

Weryfikacja lokalna: 29 passed (resume, pilot, kontrakty Product Creator i całej
ścieżki wykonawczej), Ruff poprawny, build React/TypeScript poprawny. Dwa nowe
scenariusze potwierdzają wznowienie QA zarówno z wcześniejszą nieudaną produkcją,
jak i bez niej: brak drugiego produktu, stary negatywny raport zachowany, kolejne
zadania wyłącznie quality/product_review/marketing, stare koszty bez zmian.
Fixture izolowanej jarvis_test czyści teraz także research_portfolios, aby limity
poprzedniej próbki nie przenosiły się na kolejną. Nie dotyczy to DEV.

Backup: artifacts/backups/jarvis-dev-pre-qa-resume-20261225.dump (192 pozycje),
SHA256 21B43BEBB89FFC4674A774DB857A9240265555CE0DCB3E678E96FF9834401569.
Wdrożono nowe API i worker na localhost:8100, oba healthy, readiness HTTP 200.
Schemat pozostaje 0009, bez nowej migracji; poprzedni obraz zachowano pod tagiem
jarvisbusiness-app:before-qa-resume-fix-20261225. Przed restartem kolejka miała
0 claimable i 0 running workflows.

Przygotowano nową zgodę dad0b3ab-c17c-460d-9ae3-98677deff51d (pending).
Workflow a53879e4-8d23-45c4-b940-9031de3cd918 jest paused; can_start=false,
jedyny bloker owner_budget_approval_required. Górna wycena trzech pozostałych
wywołań: 0.027648 USD / 0.1579260672 PLN z przypiętymi buforami i kursem.
Pozostały cap: 0.16564791 USD. Nie odnowiono terminu: 2026-12-26 00:18:31
Europe/Warsaw. Po tym terminie potrzebna jest ponowna weryfikacja planu i zgód.
Limit zadań 11 (9 etapów, poprzednie ponowienie produkcji, jedno ponowienie QA)
jest częścią nowej zgody; pieniężny limit 1 PLN pozostał bez zmian.

Dashboard: Decyzje → Wznowienie TEST Luna od QA → zatwierdzenie, następnie
Kampanie → Wznów od QA. Etykiety wznowienia pokazują rzeczywisty etap i sześć
zachowanych wyników. Nie zatwierdzano zgody i nie uruchamiano kampanii.
Końcowy odczyt potwierdził identyczne etapy i wyniki, osiem zadań po jednej próbie,
wyłącznie gpt-6-luna, spent systemu 0.12278328 USD oraz held=0.

### 2026-12-25 — ostatni etap: wejście marketingu i kontynuacja bez produkcji

Kampania osiągnęła osiem zakończonych etapów: nowe QA i końcowy Independent
Reviewer zakończyły się pozytywnie. Błąd no_affordable_route powstał przed
utworzeniem zadania marketingu, nie podczas płatnego wywołania. Konserwatywna
wielkość koperty wynosiła 40138 bajtów przy zatwierdzonym limicie 32768.
Wejście powielało pełny wynik Creator oraz raport QA, który był już przekazany
w artifact_qa. Marketing otrzymuje teraz dossier zapisanych plików zamiast pełnej
kopii produkcyjnej, bez zbędnego AST geometrii i wymiarów starszej receptury.
Zachowuje wymagania produktu, pomiary, werdykt QA, zastrzeżenia, ograniczenia,
końcową ocenę Reviewera i źródła. Nie obcinamy dowodów ani nie zwiększamy limitów.

Kontrola admission na rzeczywistym kontekście: 31710 bajtów <= 32768, Luna,
max_cost_usd=0.006144. Wykonano ją lokalnie w transakcji wycofanej w całości,
bez dispatch, wywołania providera ani zapisanego nowego zadania. Zweryfikowano
także przygotowanie i walidację checkpointu w wycofywanej transakcji. Build
TypeScript/React i Ruff poprawne; nie uruchamiano zestawu testów regresyjnych.

Rozszerzono istniejący mechanizm resume o ostatni, dotąd nieuruchomiony etap.
Kontynuacja wymaga ośmiu poprawnych wyników, pozytywnego aktualnego QA i końcowej
oceny Reviewera, kompletnych znanych kosztów i ważnych zgód. Nie podnosi limitu
zadań ani budżetu; zachowuje także historyczną nieudaną produkcję i stare QA.
Checkpoint wiąże artefakt, raport, wyniki i poprawiony kod przekazywania danych.
Nowa akceptacja i osobny ręczny start pozostają wymagane. Nie omija weta Reviewera.

DEV na localhost:8100: API i worker healthy, schemat bez zmian (0009).
Przed restartem 0 claimable jobs / 0 running workflows. Backup zapisano lokalnie:
artifacts/backups/jarvis-dev-pre-offer-resume-20261225.dump (192 pozycje).
Poprzedni obraz: jarvisbusiness-app:before-offer-resume-fix-20261225.

Nowa zgoda 260387b6-fdd6-4ed1-8ba7-dbf895ce7e5a jest pending; workflow paused,
jedyny bloker owner_budget_approval_required. Pozostaje tylko marketing/oferta,
do 0.006144 USD / 0.0350946816 PLN z buforami, w dotychczasowym limicie 1 PLN.
Znany koszt kampanii 0.01034640 USD, pozostały cap 0.16332481 USD. Termin bez
przedłużenia: 26.12.2026 00:18:31 Europe/Warsaw. Porównanie przed/po przygotowaniu
potwierdza identyczne rekordy etapów, ich wyniki, deadline i limit kosztów.
Dashboard: Decyzje → Wznowienie TEST Luna — oferta sprzedażowa → zatwierdzenie,
następnie Kampanie → Wznów przygotowanie oferty. Nie zatwierdzano i nie startowano.

### 2026-12-25 — samodzielna obsługa cyklu kampanii w dashboardzie

Centrum i Kampanie korzystają ze wspólnego WorkflowActions i odczytu
GET /workflows/{id}/actions. Backend wyznacza działania dla aktualnego stanu,
terminu, zgód i rodzaju przebiegu, zamiast wyświetlać ogólny przycisk Wznów.
Blokady zawierają polskie wyjaśnienie i wskazówkę; kody pozostają w szczegółach.
Wstrzymanie blokuje kolejne etapy, a rozpoczęte wywołanie może się zakończyć.
Zatrzymanie wymaga dodatkowego potwierdzenia w interfejsie.

Dodano opcjonalne start_paused do istniejącego WorkflowCreate; domyślne false
zachowuje poprzednią semantykę i hash idempotencji. Nowy formularz zapisuje
bezpłatne kampanie Mock jako wersje robocze, bez uruchamiania. Użytkownik osobno
wybiera start, cel, nisze i limity; parametry techniczne są opcjonalne. Kopia
założeń tworzy nową kampanię, nie jest kontynuacją ani zgodą na płatny przebieg.
Kampanie API nadal korzystają z istniejącego zatwierdzanego planu pilota;
formularz Mock nie jest kreatorem dowolnych płatnych kampanii.

POST /workflows/{id}/retry wymaga tokena właściciela i dotyczy technicznie
nieudanych zadań Mock. Tworzy nowy job przez istniejący admission i aktualne
kontrole uprawnień, a nie resetuje starego Run/Job, fencing tokena ani kosztów.
W grafie adaptacyjnym pozostawia TeamTask i zamrożone wejście pierwszej oceny;
zmienia wskazanie WorkflowStage na nowy job. Poprawne zadania pozostają.
Nie ponawia negatywnego QA, weta ani ewaluacji ulepszeń. Produkcja nadal wymaga
ważnej zgody. Niepewne koszty, rezerwacje i aktywne zadania blokują ponowienie.
Limit wszystkich jobów, łącznie z historycznymi próbami, nie jest zwiększany.
Przygotowana próba pozostaje w paused do osobnego startu z dashboardu.
Kontynuacje LIVE pozostają w istniejącym pilot_resume, z wyceną, checkpointem
i nową zgodą; nowy endpoint nie uruchamia płatnych ponowień.

POST /workflows/{id}/continue pozwala przygotować ponowną ocenę blokady
admission w Mock, jeśli dotychczasowe zadania zakończyły się poprawnie i koszty
są znane. Nie omija terminu, budżetu, limitów ani reguł wyboru modeli. Nie służy
do reaktywowania ręcznie zatrzymanych przebiegów. Nieuruchomiony pilot może
skorzystać z istniejącego odświeżenia planu; rozpoczęte zgody nie są przedłużane.

Lista ma wyszukiwanie, rozdzielenie Testowe/Biznesowe i oddzielną historię.
Historia prób pokazuje także zastąpione joby, bez surowych identyfikatorów w
głównym widoku. Zachowano powiązania produktów i istniejące decyzje właściciela.

Wdrożenie DEV: nowy obraz API/workera, schema nadal 0009, bez migracji i płatnych
wywołań. Backup: artifacts/backups/jarvis-dev-pre-campaign-controls-20261225.dump,
192 pozycje w spisie pg_restore; poprzedni obraz
jarvisbusiness-app:before-campaign-lifecycle-20261225. Preflight: 0 claimable,
0 running workflows, 0 running jobs. Build TypeScript/React i Ruff poprawne;
API i worker healthy, /health/ready HTTP 200. Odczyt akcji ośmiu istniejących
kampanii poprawny, bez uruchamiania. Nie wykonywano testów automatycznych ani
próbnej kampanii; pełny cykl nowych kontrolek wymaga późniejszej weryfikacji.
