# Struktura projektu JARVIS Business

```text
app/
  campaign_policy.py          Wspólny zakres portfela, provider, zgody i konto kampanii
  controller_runtime.py       Izolacja kontrolerów i ich importów; bez nowego grafu
  agent_api.py                 API rejestrów i zespołu; istniejąca autoryzacja
  agent_schemas.py             Kontrakty silnika, konfiguracji i akceptacji
  role_inputs.py              Wejścia dziewięciu ról
  role_contracts.py           Wyniki ról i opcjonalna współpraca
  collaboration_contracts.py  Typy zadań, wiadomości, limity pakietów, polityka
  collaboration.py            Graf, delegowanie, nadzór, konflikty i poprawki
  team_api.py                 Zadania, komunikacja, konflikty i doświadczenia
  team_memory.py              Trwała wspólna pamięć i odczyt PostgreSQL full-text
  learning_analysis.py        Agregaty doświadczeń, błędów, konfliktów i strategii
  learning_contracts.py       Wnioski, mierzalne kryteria i obserwacje biznesowe
  learning_memory.py          Indeksy wniosków, niezależny review, zgody i wycofanie
  learning_outcomes.py        Obserwacje właściciela w istniejącym rejestrze źródeł
  learning_api.py             Raporty, akceptacje, obserwacje i rollback
  evaluations.py             Pary baseline/candidate i automatyczny scorer workera
  mock_coordination.py        Jawny, bezpłatny fixture planowania
  workflow_schemas.py         Parametry kampanii i ograniczenia współpracy
  workflows.py                Jeden scheduler adaptive; szablony zgodności dla zapisanych kampanii
  workflow_controls.py        Akcje dashboardu, retry/odzyskiwanie, kosz i kontrola rozliczeń
  pilot_campaign.py           Zgodność zakresów i zgód istniejących pilotów
  pilot_resume.py             Przygotowanie autoryzowanej kontynuacji dawnych przebiegów
  research_engine.py          Trwały portfel hipotez i handoffy 100 → 10 → 3
  research_contracts.py       Ograniczone wejścia kampanii i sygnały rynkowe
  research_sources.py         Rejestr adapterów, cache i backoff PostgreSQL
  market_intelligence.py      Triage dowodów, analiza konkurencji/trendów i ranking
  research_api.py             Autoryzowane operacje portfela i kontynuacja harmonogramu
  commerce_contracts.py       Oferty, opłaty, zgody i kanoniczne raporty sprzedaży
  commerce_adapters.py        Lokalne buildery Etsy/Gumroad/Payhip; bez aktywnych kont
  commerce_pricing.py         Ceny i marże przez istniejący kalkulator finansowy
  commerce_engine.py          Wersje ofert, eksporty ZIP i intenty ręcznych publikacji
  commerce_coordination.py    Ograniczony admission agentów i niezależne pierwsze oceny
  commerce_results.py         Raporty w SourceObservation, Performance i Learning
  commerce_api.py             Autoryzowane operacje Commerce
  execution.py                Snapshot, routing, uprawnienia, budżet i enqueue
  prompt_bundle.py            Budowanie promptów i stałe instrukcje kontraktów hosta
  capabilities.py             Katalog kompetencji, wybór narzędzi i kontrola adapterów
  model_router.py             Ranking modeli: trudność, kompetencje, jakość i koszt
  product_engine.py           Planowanie i orkiestracja adapterów produkcyjnych
  product_design.py           Typowany język projektów i niezmienne kryteria odbioru
  dynamic_products.py         Zaufane kompilatory kompozycji CAD, arkuszy, grafiki i workflow
  native_design.py            Interpreter danych CAD wewnątrz ograniczonego procesu
  design_validation.py        Niezależne kontrole według wymagań dynamicznego produktu
  visual_quality.py           Obrazy z artefaktów, quote tokenów i multimodalne QA
  product_adapters.py         Jawny rejestr technologii, zależności i wyjść
  product_recipes.py          Istniejące kontrolowane receptury dokumentów i arkuszy
  product_sandbox.py          Ograniczone polecenia natywne i katalog roboczy
  product_storage.py          Niezmienne wersje w Artifact/ArtifactFile, zapis atomowy
  product_factory.py          Zgodna fasada dotychczasowego generatora
  product_response.py         Wiązanie odpowiedzi Creatora z zatwierdzoną specyfikacją
  quality_gate.py             Wspólna ocena kryteriów produktu i dowodów QA
  product_specs.py            Typowane parametry, wymagania i wybór technologii
  product_validation.py       Walidacja rzeczywistych plików i kompletności paczki
  products.py                 Istniejące portfolio, wersje, Quality i akceptacje
  queue.py                    Claim/finalize, dzierżawa, fencing i idempotencja
  worker.py                   Ograniczony czasowo proces wykonania
  agent_results.py            Walidacja i zapis wyników, plików oraz pamięci
  approvals.py                Decyzje właściciela i wygaśnięcia
  budget.py                   Atomowe rezerwacje i rozliczenia
  models.py                   Modele SQLAlchemy istniejącej bazy PostgreSQL
  command_center.py           Dane istniejącego centrum operacyjnego
config/                       Strategia, role, modele i ceny
  vision_policy.json          Wyłączona do czasu właścicielskiej weryfikacji limitów obrazów
  commerce_platforms.json      Oficjalne źródła zasad/opłat, limity i stan integracji
  research_engine.json        Źródła, limity frontier, TTL i wersja rankingu hipotez
  capabilities.json           Wersjonowane kompetencje i stan integracji narzędzi
  routing_policy.json         Wagi, ograniczenia trudności i profile modeli
prompts/                      Wspólna polityka i instrukcje ról
migrations/versions/0005_team_collaboration.py
                              Addytywny schemat współpracy po migracji 0004
migrations/versions/0006_market_research.py
                              Portfele i cache researchu; migracja zastosowana w DEV
migrations/versions/0007_commerce_engine.py
                              Oferty i intenty; zastosowana w DEV po backupie i kontroli kopii
migrations/versions/0008_learning_improvement_kind.py
                              Typy doświadczeń ulepszeń Learning
migrations/versions/0009_commerce_feedback_kind.py
                              Typy doświadczeń pętli Commerce/Performance/Learning
frontend/                     Istniejący React/TypeScript, interfejs Command OS
  src/main.tsx                Pięć kategorii, konfiguracja i istniejący klient API
  src/CommandCenter.tsx       Mapa dziewięciu agentów, zdarzenia, decyzje i sterowanie
  src/CampaignCreate.tsx      Formularz kampanii i walidacja zakresu
  src/WorkflowActions.tsx     Dostępne akcje pobierane z backendu
  src/BusinessViews.tsx       Kampanie, research i decyzje
  src/command-os.css          Wzorzec Command OS; style tylko zalogowanej aplikacji
  src/login.css               Osobny ekran logowania, bez zmian
docs/                         Specyfikacja, architektura i historyczne odbiory
tests/, scripts/, n8n/         Istniejąca walidacja i obsługa środowiska
scripts/verify_team_migration.py
                              Ograniczony drill migracji na kopii DEV w test-db
```

Granica wykonania pozostaje w `execution.py` i `queue.py`: propozycja modelu nie uruchamia
narzędzia ani nie udziela uprawnień. `collaboration.py` działa transakcyjnie na istniejącej
kolejce. Pełny protokół, kompatybilność i stan wdrożenia opisuje
[adaptacyjna współpraca](agent-collaboration.md).
Wizja, decyzje, stan wdrożenia i roadmapa: [MASTERMIND](MASTERMIND.md).

### Research i Learning — istniejące moduły

- app/finance_contracts.py — wspólny EconomicsInput, datowane założenia i pochodzenie pól.
- app/research_viability.py — ekonomika bazowa/stresowa przez istniejący kalkulator,
  dopasowanie do aktualnego Product Engine i blokady rekomendacji.
- app/public_research.py / research_sources.py — publiczne dyskusje, issues,
  repozytoria i porównywalne miary uwagi; wspólny cache i backoff PostgreSQL.
- app/market_intelligence.py — kotwice zapytań, aktualność, wieloźródłowa weryfikacja,
  oddzielenie wzmianki cenowej od oferty/sprzedaży.
- docs/RESEARCH_EVIDENCE.md — kontrakty i ograniczenia dowodów.


- app/commerce_feedback.py — zależny przebieg Performance/Learning/Reviewer i trace decyzji.
- app/learning_changes.py — wersje konfiguracji w istniejącej pamięci, ograniczone pilotaże,
  hostowe pomiary, aktywacja i rollback przez istniejące zgody.
- app/learning_review.py — finalne niezależne review dowodów dla promptów i konfiguracji.
- app/learning_outcomes.py — przypisanie kanonicznego raportu Commerce do eksperymentu.
- docs/LEARNING_LOOP.md — zakres wykonawczy, endpointy i ograniczenia.
