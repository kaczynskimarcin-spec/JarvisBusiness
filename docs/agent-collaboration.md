# Adaptacyjna współpraca agentów

Stan: 2026-12-26. Schemat do `0009`. Aktualny stan i wyniki kontroli:
[MASTERMIND](MASTERMIND.md). Historyczne odbiory nie potwierdzają jakości nowego E2E.

## Zadania zamiast obowiązkowej sekwencji

Nowe kampanie używają `orchestration: adaptive`. Dawne szablony są propozycjami
etapów dla tego samego grafu, a nie osobnym schedulerem. Wyniki i warunki dawnych
zgód pozostają zachowane. Formularz dashboardu przygotowuje `autonomous=true`:
jedna zgoda obejmuje płatne zadania, prywatną produkcję, QA, poprawki i ofertę.
Po zatwierdzeniu właściciel uruchamia kampanię. Mock pozostaje bezpłatną symulacją.

`TaskProposal` określa klucz, agenta, typ, cel, zależności, kryteria akceptacji i złożoność.
Typy: planning, research, finance, assessment, creation, quality, marketing, performance,
learning, reconciliation, communication. Role określają kompetencje, a nie hierarchię
komunikacji. Host sprawdza istniejących agentów, uprawnienia, provider, unikalność kluczy,
brak cykli i zależności w obrębie jednej kampanii. Cały pakiet jest transakcyjny.

Manager proponuje plan i kolejne zmiany przez `collaboration.tasks`; pozostali agenci
także mogą proponować zadania. Zakończenie wymaga zaakceptowanych wyników i jawnego
`collaboration.complete` od Managera. Pusty plan bez zakończenia lub oczekiwanej odpowiedzi
kończy autonomiczny przebieg jawnym raportem blokady, bez zgody na samo zatrzymanie.

Każde zadanie korzysta z istniejącego `enqueue_agent`, routingu, rezerwacji budżetu,
workerów i transakcyjnego finalize z fencingiem. Nie ma dodatkowej kolejki, frameworka,
wywołań modelu poza Job/Run ani uprawnień wynikających z tekstu planu.

## Niezależność i konflikty

Pierwsze zadanie typu assessment tworzy parę Manager + Independent Reviewer, jeśli
drugi oceniający nie został wskazany. Oba zadania mają te same zależności, ograniczone
do research/finance/performance także pośrednio. Host zamraża identyczny pakiet przed
wykonaniem: bez wcześniejszych decyzji Managera, pamięci i wiadomości do oceniających.
Wiadomości oraz propozycje reanalizy z pierwszych ocen są dostarczane dopiero po obu wynikach.

`research_more`, `reject` lub blokery uniemożliwiają przejście produktu przez bramkę.
Reviewer wysyła rekomendację bezpośrednio do właściciela, może odrzucać decyzje i zlecać
ponowną analizę. Manager przedstawia rozwiązanie konfliktu, a Reviewer je ocenia.
Reanalizy zajmują zwykłe miejsca w grafie i otrzymują nowe wyniki oraz historię sporu.
Manager nie może sam unieważnić weta Reviewera.

`max_conflict_rounds` wynosi domyślnie i maksymalnie **3**. Wyczerpanie kroków, czasu
lub kosztów może zakończyć dialog wcześniej. W autonomicznym zakresie nierozwiązany
konflikt kończy przebieg raportem; nie wymaga pośredniej decyzji właściciela.
W historycznym zakresie ręcznym po limicie rund powstaje osobna decyzja
`collaboration_resolution` właściciela, związana z konkretnym konfliktem i listą zadań.
Może ona dopuścić dalsze przygotowanie offline albo zatrzymać kampanię; nie zwiększa
budżetu, uprawnień i deadline ani nie zastępuje zgody na prototyp lub płatne wykonanie.
Niepewny koszt blokuje kontynuację. Odrzucenie lub wygaśnięcie zatrzymuje kampanię.
Eskalacje spowodowane awarią lub brakiem limitu pozwalają wyłącznie zatrzymać kampanię.

## Komunikacja i poprawki produktów

`collaboration.messages` obsługuje question, answer, feedback, reanalysis, decision
i owner_recommendation. Nadawcę ustala host. `reply_to` musi wskazywać wiadomość z tej
samej kampanii i zachowywać kierunek odpowiedzi. Klucze zdarzeń zapobiegają duplikatom.
Pytanie do innego agenta tworzy ograniczone zadanie communication; odpowiedź jest
zapisywana trwale. Nie uruchamia ono generowania produktu ani aktywacji instrukcji.
Zasadnicze reanalizy wymagają typowanego zadania, nie samej wiadomości.

Kontekst zadania zawiera jego kryteria akceptacji, zależności, ostatnie wiadomości
i dostępny zakres delegowania. Wiadomości i historyczne wyniki są niezaufanymi danymi.
Wiadomość właściciela nie zastępuje formalnej akceptacji. Wstrzymaną kampanię wznawia
się istniejącym sterowaniem po uzupełnieniu informacji.

Nieudane Quality tworzy poprawkę Creator i nowe sprawdzenie Quality, z zachowaniem
poprzednich plików, opinii i kryteriów. Przekierowywani są jedynie niewysłani konsumenci.
`max_revision_rounds`: domyślnie **2**, zakres **0–3**. Poprawki zachowują zatwierdzone
wymagania i zakres generowania; projekt może korzystać z dostępnych technologii,
bez wykonywania dowolnego kodu. Brak możliwości usunięcia wady daje jawny raport
ograniczeń. Marketing zależny od produktu wymaga zależności
od jego kontroli jakości. Publikacja pozostaje poza autonomicznym wykonaniem.

## Limity i pamięć

Istniejące `max_steps`, deadline, cap zadania, budżety agenta/systemu, limity tokenów,
kontrola uprawnień i zgody na płatne API pozostają obowiązujące. Planowane zadania,
pytania, nadzór, reanalizy i poprawki współdzielą jeden limit kroków. Głębokość
delegowania: domyślnie **3**, zakres **1–4**. Maksimum wiadomości: **128** na kampanię.
Nowe zadania mają jedną próbę; niepewny koszt nie zwalnia rezerwacji ani nie powoduje
automatycznego ponowienia. Niedopasowanie do istniejącego routingu nie zwiększa limitów.
Zatwierdzony zakres autonomiczny może dopuścić jeden nowy Job naprawczy po znanym
błędzie kontraktu i rozliczeniu kosztu, z feedbackiem dla agenta. API/timeout i niepewne
koszty są wykluczone. Próba naprawcza zużywa wspólny budżet i limit zadań.

Migracja dodaje `team_tasks`, `task_dependencies`, `agent_messages`, `task_conflicts`
i `shared_experiences`. Dotychczasowe Job/Run/AgentMemory/Artifact i historia promptów
pozostają źródłami pełnych wyników. Wspólne doświadczenia przechowują doświadczenia,
plany, decyzje, konflikty, wyniki, wnioski i awarie, z odnośnikami do źródłowych zadań,
promptów oraz pomiarami kosztu i tokenów. Zapis wyniku następuje w istniejącym finalize;
unikalny klucz zdarzenia chroni pamięć przed duplikatami.

Odczyt używa PostgreSQL full-text oraz ograniczonego, aktualnego kontekstu kampanii.
Learning otrzymuje do 6 wpisów; inne role do 2, tylko z istniejącym prawem memory.read.
Gdy pakiet nie mieści się w istniejącej trasie, opcjonalne wpisy historii i powtórzone
fragmenty zależności są ograniczane; snapshot zapisuje `omitted_context`. Dowody, jawne
blokery i kryteria akceptacji pozostają. Zamrożony pierwszy pakiet nie jest dopasowywany
osobno dla oceniających. Brak dostępnej trasy nadal blokuje wykonanie.
Pierwsze oceny ich nie otrzymują. Wykonanie rzeczywiste nie pobiera historii Mock.
Symulacje są oznaczone także w wiadomościach i pamięci; ukończony graf nie dowodzi
sprzedaży ani rentowności. Propozycje Learning nadal wymagają niezależnego review,
ewaluacji i osobnej aktywacji przez właściciela.

## API i pliki

Trasy poniżej mają prefiks `/v1` i istniejącą autoryzację Bearer:

| Trasa | Zakres |
|---|---|
| GET /workflows/{id}/tasks | Zadania oraz zależności |
| POST /workflows/{id}/autonomy | Nowy zakres dla zatrzymanej kampanii; token właściciela; bez startu |
| POST /workflows/{id}/tasks | Pakiet propozycji, dodatkowy token właściciela |
| GET/POST /workflows/{id}/messages | Historia; zapis właściciela z Idempotency-Key |
| GET /workflows/{id}/conflicts | Rundy i rozstrzygnięcia |
| GET /owner/recommendations | Bezpośrednie rekomendacje, token właściciela |
| GET /shared-experiences | Historia z filtrami; Mock domyślnie pomijany |

Zmiany nie obejmują UX/UI. Istniejący endpoint centrum operacyjnego odczytuje pierwsze
decyzje i liczbę kroków z nowego grafu. Szczegóły: [struktura projektu](PROJECT_STRUCTURE.md).
Pliki `prompts/` zawierają kandydatów nowych instrukcji; nie aktywowano ich w działającej
bazie. Polityka koordynacji jest wersjonowana i hashowana osobno w snapshotach nowych zadań.

Wykonano sprawdzenie migracji na odtworzonej kopii DEV oraz smoke niezależnych ocen
i limitu rund. Nadal wymagane są szersze testy równoległych kontrolerów, wznowień po
awarii, komunikacji, limitów kosztów, poprawek, akceptacji i zgodności legacy.
