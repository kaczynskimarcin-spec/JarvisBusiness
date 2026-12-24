# Roadmapa: fundamenty → autonomia → technologie → funkcjonalności

## Aktualizacja po wdrożeniu i Pilot 001

Zaległe P0/P1 wdrożono w DEV/8100 z backupem, restore na oddzielnej bazie test-db,
migracją do 0007 i podstawową kontrolą. Pilot Mock zakończył 11 zadań analitycznych;
właściciel odrzucił prototyp i zakończył przebieg. Nie wykonano QA, oferty ani Learning.
[Raport i wycena](PILOT_001.md). Opisy poniżej zachowują stan wcześniejszych iteracji.

Najbliższy zakres: trafne i aktualne dane researchu oraz ekonomika, osobno zlecona
walidacja P0/P1 i nowa zgoda przed prototypem lub kosztem API. Dalej kontrolowany
pełny cykl biznesowy. Docelowy Core/Business/Personal opisano w MASTERMIND;
Personal nie jest implementowany. Pełna regresja pozostaje odłożona.

## Plan po audycie — 2026-12-24

Poprawki P0 są w kodzie, **bez testów, buildów i wdrożenia**. Obejmują atomowość
efektów przy zachowaniu rozliczeń, izolację awarii kontrolerów, wspólną politykę
kampanii i jej konto budżetowe, dziedziczenie providera oraz zgody właściciela.
Najpierw osobno zlecona walidacja tych ścieżek, potem bezpieczne wdrożenie DEV.
Historia odbiorów poniżej nie stanowi walidacji tych zmian.

Dynamiczny Product Creator ma nowy, niewdrożony kod: język kompozycyjny, dobór adapterów,
niezmienny brief, walidację zależną od wymagań i ograniczone poprawki. Przygotowano
multimodalne QA; quote obrazów nadal wyłączony, bez płatnych wywołań lub potwierdzenia
wykonania. Najpierw walidacja kontraktów, eksportów, izolacji, pętli i budżetów oraz
zgodności artefaktów legacy. Szczegóły: [dynamiczne produkty](DYNAMIC_PRODUCTS.md).

Market Research P1 ma nowy kod bez walidacji: publiczne issues/repozytoria, pełniejsze
dyskusje, porównywalne okresy HN, wieloźródłowe bramki, datowanie, udokumentowane
scenariusze finansowe oraz kwalifikację według Product Engine. Brak danych nie wymusza
wyboru. Najpierw osobno zlecony odbiór adapterów i limitów, cross-postów, starych dat,
sprzeczności, brakującej ekonomiki/technologii i ponownej niezależnej oceny po zmianie
założeń. Nie podłączono danych ofertowych/transakcyjnych marketplace.
[Kontrakty i ograniczenia P1](RESEARCH_EVIDENCE.md).

Domknięta w kodzie pętla Commerce → Performance → Learning → Independent Reviewer
oraz wersje ulepszeń są **niewdrożone i niezweryfikowane wykonaniem**. Do odbioru:
zależności i idempotencja, trace decyzji/QA/kosztów, kanoniczne raporty eksperymentów,
zamrożone kryteria pilotażu, aktualność finalnego review, aktywacje pod blokadą,
rollback i odmowa aktywacji Mock/brakujących pomiarów. Zakres zmian wykonawczych jest
ograniczony; nowe technologie/strategia nadal wymagają osobnej implementacji i zgody.
[Kontrakty i ograniczenia Learning](LEARNING_LOOP.md).

P1: wykonalny typ produktu i zweryfikowane użytkowe QA, walidacja nowych dowodów/ekonomiki
oraz odbiór zależnej analizy Commerce i przypisania sprzedaży do eksperymentów Learning.
Następnie kontrolowany eksperyment do 10 PLN po osobnej zgodzie. Transporty sprzedaży,
elastyczniejszy podział budżetu i dalsze technologie dopiero po sprawdzeniu fundamentów.
Pełny zakres i kryteria odbioru: [MASTERMIND](MASTERMIND.md).

## Wdrożona baza przed poprawkami P0

Aktualizacja: **2026-12-24**. DEV obejmuje istniejący silnik, dziewięć ról, adaptacyjny
graf, wspólną pamięć i Learning. Najnowszy katalog kompetencji, rozszerzenie routingu,
wybór narzędzi i mierzalne plany ulepszeń są **wdrożone z podstawową kontrolą uruchomienia**.
Nie wykonano pełnej walidacji funkcjonalnej ani regresji. Historyczne odbiory ich nie
zastępują. Stan środowiska: [MASTERMIND](MASTERMIND.md).

Commerce Engine wdrożono w DEV/8100 z podstawową kontrolą uruchomienia: adaptery lokalnych szkiców Etsy/Gumroad/Payhip,
dobór platform i ceny, wersjonowane oferty, paczki marketingu/plików, zgody na ręczne działania
i import raportów do wspólnej pamięci. Brak podłączonych kont i zdalnych transportów;
nie traktujemy katalogu API jako autoryzacji. Migracja `0007` zastosowana po backupie,
odtworzeniu i kontroli izolowanej kopii; dane DEV zachowano. Build/Ruff i odczytowe
HTTP/auth przeszły. Bez pełnej regresji, publikacji, płatnego API i zmian UX/UI.
Najpierw uzgodniona walidacja funkcjonalna. Dalej autoryzacje, potwierdzony zakres API,
rezerwacje kosztu/FX, outbox, fencing i uzgadnianie efektów; dopiero potem zdalna publikacja
lub wydatki po zgodzie właściciela. [Szczegóły Commerce](COMMERCE_ENGINE.md).

Market Research Engine ma nową implementację: trwałe portfele hipotez, bezpłatne adaptery,
cache i backoff PostgreSQL, triage potrzeb, konkurencji, trendów i gotowości do zapłaty,
dynamiczny ranking oraz handoffy do istniejących agentów i Product Engine.
**Wdrożono w DEV/8100 z podstawową kontrolą uruchomienia.** Migracja `0006` zastosowana,
harmonogramy n8n nieaktywne, nowe analizy i prototypy wyłącznie Mock/0 USD.
Najbliżej: uzgodniona walidacja funkcjonalna tej ścieżki; potem autoryzowane oferty/transakcje,
pokrycie rynku, lepsze grupowanie nisz i kalibracja rankingu na rzeczywistych wynikach.
Wykonano backup/restore na kopii, kontrolę migracji i danych DEV, build, scoped Ruff
oraz odczytowe HTTP/auth i zdrowie usług. Bez pełnej regresji, kampanii, źródeł i płatnego API.
Szczegóły: [Market Research Engine](MARKET_RESEARCH_ENGINE.md).

Modularny Product Engine wdrożono 2026-12-24: adaptery, dobór technologii, ograniczone
wykonanie, niezmienne wersje, Quality i metryki Learning. Podstawowy smoke potwierdził
dwie wersje małego STL OpenSCAD i odrębne kontrole Quality (4 zadania Mock).
To ograniczona kontrola uruchomienia, nie pełna walidacja adapterów i odporności.

1. **Fundamenty inteligencji:** dopracować pomiary kompetencji i jakości, konfigurację
   kandydatów modeli oraz wyjaśnialny routing z twardymi limitami. Nowy katalog narzędzi
   musi wskazywać rzeczywisty adapter i stan integracji. Kolejka, akceptacje i PostgreSQL
   pozostają wspólnym fundamentem; nie dodajemy równoległego frameworka ani pamięci.
2. **Autonomia zespołu:** rozwijać planowanie na podstawie wyników, mierzalne kryteria
   zadań, wybór narzędzi i receptur, pytania między agentami, nadzór i zakończenie pracy.
   Zachować niezależność pierwszych ocen, weto Reviewera, ograniczone poprawki i eskalację.
   Rozwinąć propozycje Learning w kontrolowane eksperymenty procesów i konfiguracji,
   z niezależnym review, zgodą właściciela oraz odwracalnym wdrożeniem.
3. **Technologie:** podłączać autoryzowane źródła researchu i danych rynkowych, rozszerzać
   istniejące receptury Blender/OpenSCAD/CadQuery, openpyxl, PDF/SVG i n8n oraz kontrolę
   plików i obrazu. Następnie konektory rzeczywistych wyników sprzedaży. Zewnętrzne zapisy
   wymagają idempotencji/outboxa i uzgodnienia po awarii; publikacja pozostaje zatwierdzana.
   Dla wdrożonego Product Engine uzgodniona kontrola pozostałych adapterów, zależności,
   sandboxu, równoległych wersji i zgodności starszych artefaktów; następnie nowe receptury.
   Rozszerzać rzeczywistą produkcję użytkowych 3D, szablonów, dokumentów, grafiki i n8n.
   Arbitrary CAD, fotografia i obrazy AI nie są gotowymi integracjami tego silnika.
4. **Funkcjonalności biznesowe:** wdrożenie i walidacja kontrolera portfela 100 → 10 → 3, deduplikacja okazji,
   porównywalne dowody, ranking i prywatne prototypy użytkowych produktów 3D oraz innych
   skalowalnych produktów cyfrowych dla rynku globalnego i anglojęzycznego. Uczenie na
   rzeczywistych wynikach, bez traktowania dyskusji, symulacji czy hipotez jako sprzedaży.
   Pierwszy realny eksperyment dopiero po uzgodnionej walidacji, sprawdzeniu modeli/cen
   i jednorazowej zgodzie na limit do 10 PLN; 500 PLN pozostaje planem, nie autoryzacją.
5. **Etap końcowy:** osobowości agentów, optymalizacja instrukcji na podstawie pomiarów,
   UX/UI, a następnie uzgodniona pełna regresja i raport gotowości. Do tego czasu nie
   przebudowujemy interfejsu ani nie stroimy osobowości kosztem fundamentów.

Wdrożenie z 2026-12-24 obejmowało Ruff, build runtime, inicjalizację i podstawowe kontrole
uruchomienia. Nie uruchomiono pełnej regresji ani płatnego API.
Odłożona regresja nie oznacza potwierdzonej gotowości nowych ścieżek do pracy rzeczywistej.
Walidację bezpieczeństwa i ograniczeń przed skutkami zewnętrznymi należy osobno uzgodnić.
Aktywacja harmonogramów i wydatków nadal wymaga decyzji właściciela.

## Pierwotna kolejność etapów (historyczna)

1. Zatwierdzenie fundamentu DEV i wyników testów, ustalenie backupów oraz retencji.
2. Provider routing, wersjonowane instrukcje, trwałe rezerwacje budżetu, jawne uprawnienia
   i proces zatwierdzania. Osobny mały test realnego API dopiero po przyznaniu limitu;
   implementację oraz dostępność modeli zweryfikować w aktualnej oficjalnej dokumentacji.
3. Research MVP na danych testowych: schemat dowodów, metadane źródeł, deterministyczne
   obliczenia oraz niezależna ocena. Bez automatycznej publikacji.
4. Responsywny dashboard React/TypeScript: zadania, historia, koszty i zatwierdzenia.
5. Kolejno Creator/Quality, kontrolowane eksperymenty, Performance/Learning i ewaluacje.
6. Osobny projekt PROD na PC: TLS, prywatny dostęp z telefonu, kopie i restore drills,
   monitoring, migracje wdrożeniowe, zewnętrzne sekrety i osobne polityki uprawnień.

Przed skutkami zewnętrznymi: outbox, klucze idempotencji po stronie odbiorców,
uzgadnianie po awarii sieci, rezerwacje kosztu przed wykonaniem, limity również dla retry.
Ograniczenie kosztów do zera z etapu 1 zastępuje migracja 0002 i kontrolowane rezerwacje.
