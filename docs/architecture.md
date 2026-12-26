# Architektura JARVIS Business

Stan kodu: 26.12.2026. [Bieżące decyzje i ograniczenia](MASTERMIND.md).
[Historia architektury](history/architecture_2026-12-26.md) zawiera wcześniejsze
opisy etapów i kontroli; nie jest instrukcją aktualnego uruchomienia.

## Przepływ wykonania

```mermaid
flowchart LR
  Owner[Właściciel / dashboard] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  Controllers[Kontrolery] --> DB
  Worker[Worker / claim] --> DB
  Worker --> Child[Ograniczony proces wykonania]
  Child --> Provider[Mock lub zatwierdzone API]
  Child --> Tools[Zaufane adaptery narzędzi]
  Worker --> Finalize[Walidacja i fenced finalize]
  Finalize --> DB
  DB --> API
```

API i React/TypeScript mają wspólny origin na porcie 8100. n8n na 5688
obsługuje autoryzowane harmonogramy. PostgreSQL nie ma portu hosta. Bazowy
Compose działa w Mock; jawny override LIVE dodaje workerowi dostęp sieciowy.
Konfiguracja runtime nie zastępuje zgody właściciela na koszt.

## Jeden graf, jedna kolejka

`workflows.create_workflow` zapisuje nowe kampanie jako adaptive. Manager
proponuje zadania, zależności, pytania i plany researchu, ale nie otrzymuje
uprawnień do bezpośredniego wywołania providera lub shella. `collaboration`
waliduje delegowanie i admission; `execution` tworzy niezmienny snapshot
instrukcji, schematu, modelu, narzędzi, limitów i pochodzenia kampanii.

`queue` atomowo claimuje zadanie z dzierżawą i fencing tokenem próby.
`worker` wykonuje ograniczony proces. Finalizacja rozlicza próbę, a poprawny
wynik zapisuje artefakty, pamięć i audyt w kontrolowanej transakcji.
Awaria lokalnego narzędzia nie usuwa naliczonych tokenów providera.

`controller_runtime` izoluje awarie workflow, Commerce, ewaluacji, feedbacku,
raportowania Learning i recovery. To kontrolery nad wspólną kolejką,
nie osobne silniki wykonania. Szablony legacy tworzą propozycje dla tego samego
grafu. Pozostają potrzebne zapisanym kampaniom, pilotom i ich zgodom.

## Kontrakty, modele i instrukcje

- `role_inputs`, `role_contracts`, `collaboration_contracts`: typowane wejścia,
  wyniki, wiadomości i ograniczenia dziewięciu ról.
- `registry`, `prompt_bundle`, `prompts/`: wersjonowane instrukcje oraz oddzielne
  stałe kontraktu hosta. Przeniesienie stałej nie aktywuje promptu w bazie.
- `capabilities`, `model_router`, `routing_baseline`: katalog kompetencji i narzędzi,
  dopasowanie trudności, jakości i kosztu w zatwierdzonej konfiguracji.
- `openai_provider`, `ollama_provider`, `mock_agents`: adaptery o jawnych granicach;
  obecność pliku adaptera nie oznacza aktywnej integracji.

Pierwsze biznesowe oceny Managera i Reviewera mają identyczne zamrożone dane,
bez podglądu wzajemnych decyzji. Ograniczenia zadań, czasu, konfliktów, produktów
i poprawek są sprawdzane przez hosta. Nowa analiza wymaga nowych dowodów.

## Moduły biznesowe

**Research** (`research_engine`, `research_sources`, `market_intelligence`,
`research_viability`): źródła, cache, deduplikacja, hipotezy, luki dowodowe,
aktualność i porównywalność danych. Brak sygnału nie staje się wynikiem sprzedaży.
Ekonomika korzysta z typowanych danych i deterministycznego kalkulatora.

**Produkcja** (`product_engine`, `product_adapters`, `product_design`): adaptery
i deklaratywne projekty z niezmiennymi kryteriami. `product_sandbox` ogranicza
czas, pliki i polecenia. `product_storage` zapisuje wersje i pochodzenie;
`design_validation` i Quality niezależnie sprawdzają pliki i wymagania.
`product_factory` jest wyłącznie zgodnością dawnych importów. Storage i worker
korzystają z modułów kanonicznych. Wymaganego QA wizualnego nie zastępuje parser.

**Commerce i wyniki** (`commerce_engine`, `commerce_coordination`,
`commerce_results`, `commerce_feedback`): wersje ofert, kalkulacja cen,
intenty publikacji, Performance, Learning i Reviewer. Integracja bez konta/API
nie udaje aktywnej sprzedaży. Publikacja i wydatki wymagają zgód.

**Learning** (`learning_analysis`, `learning_memory`, `learning_changes`,
`learning_review`, `evaluations`): raporty zakończonych kampanii, udokumentowane
lekcje, mierzalne porównania, niezależny review, wersje i rollback. Wspólna pamięć
pozostaje w PostgreSQL; nie ma drugiej bazy wiedzy. Wnioski są kontekstem,
nie instrukcją omijającą polityki. Symulacje i realne obserwacje mają osobne kohorty.

## Budżet, bezpieczeństwo i odzyskiwanie

`campaign_policy` wiąże providera, zakres i zgodę z kontem kampanii.
Nowy formularz używa `autonomous=true`: jedna zgoda obejmuje agentów, prywatną
produkcję, QA, poprawki i ofertę. Nie generujemy osobnych zgód na każdy Job
ani produkcję w tym zakresie. Snapshot ma hash konfiguracji i wejścia; przed
dispatch sprawdzana jest nadal aktualna zgoda, polityka i niezależna ocena.
Publikacja, zakupy, reklamy i aktywacja zmian systemu wymagają odrębnej autoryzacji.
Istniejąca akcja przygotowania autonomii nie rozszerza historycznej zgody:
tworzy nowy wniosek, zachowując wyniki, koszty i deadline. Bez nowego modułu/schedulera.
`budget` blokuje konta w stałej kolejności i rezerwuje koszt przed dispatch.
Rozliczenie opiera się na użyciu providera i przypiętym cenniku. Niepewnego
kosztu nie zwalniamy i nie ponawiamy automatycznie. SDK nie wykonuje retry.
Znany, rozliczony błąd odpowiedzi może otrzymać jedną naprawczą próbę zadania,
wyłącznie jeśli zatwierdzony zakres autonomii to dopuszcza. Używa istniejącego
retry/admission i tych samych limitów. Błędy API i timeout nie kwalifikują się.
Nierozwiązywalny konflikt lub brak nowych dowodów kończy autonomiczny przebieg
z raportem ograniczeń; nie tworzy decyzji właściciela potwierdzającej zatrzymanie.

`workflow_controls` oblicza dostępne akcje i stosuje te same zabezpieczenia
przy ich wykonaniu. Retry i odzyskiwanie korzystają ze wspólnej kontroli
rozliczeń. Ukończone etapy i stare próby pozostają w historii. Wznowienie
nie odnawia wygasłej zgody, nie resetuje budżetu i nie omija weta.

Kosz produktów/kampanii jest odwracalnym oznaczeniem JSONB, bez usuwania
pliku, wyników, powiązań i kosztów. Domyślne listy go pomijają. Przywrócenie
nie wykonuje zadania. Usuwanie i sterowanie wymagają tokena właściciela.

Sekrety tylko w ignorowanym `.env`, bez payloadów i nagłówków autoryzacji
w logach. Migracje przez Alembic do `0009`. Testy i backup drill używają
izolowanego `test-db`; nie resetują DEV.

## Dokumentacja szczegółowa

[Struktura](PROJECT_STRUCTURE.md) · [Współpraca](agent-collaboration.md) ·
[Produkty](PRODUCT_STUDIO.md) · [Research](RESEARCH_EVIDENCE.md) ·
[Commerce](COMMERCE_ENGINE.md) · [Learning](LEARNING_LOOP.md) ·
[Runbook](runbook.md).
