# Struktura projektu JARVIS Business

```text
app/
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
  workflows.py                Kontroler adaptive oraz zgodny kontroler legacy
  execution.py                Snapshot, routing, uprawnienia, budżet i enqueue
  capabilities.py             Katalog kompetencji, wybór narzędzi i kontrola adapterów
  model_router.py             Ranking modeli: trudność, kompetencje, jakość i koszt
  queue.py                    Claim/finalize, dzierżawa, fencing i idempotencja
  worker.py                   Ograniczony czasowo proces wykonania
  agent_results.py            Walidacja i zapis wyników, plików oraz pamięci
  approvals.py                Decyzje właściciela i wygaśnięcia
  budget.py                   Atomowe rezerwacje i rozliczenia
  models.py                   Modele SQLAlchemy istniejącej bazy PostgreSQL
  command_center.py           Dane istniejącego centrum operacyjnego
config/                       Strategia, role, modele i ceny
  capabilities.json           Wersjonowane kompetencje i stan integracji narzędzi
  routing_policy.json         Wagi, ograniczenia trudności i profile modeli
prompts/                      Wspólna polityka i instrukcje ról
migrations/versions/0005_team_collaboration.py
                              Addytywny schemat współpracy po migracji 0004
frontend/                     Istniejący React/TypeScript; bez zmian w tym etapie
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
