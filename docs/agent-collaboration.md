# Przebieg kampanii i współpraca agentów

Stan: 2026-12-27, gałąź `nowy-proces` (jeszcze niewdrożona). Schemat bazy bez zmian: `0009`.
Poprzedni, adaptacyjny graf z delegowaniem i rundami konfliktów opisuje
[wersja historyczna](history/agent-collaboration_2026-12-26.md); jego kod usunięto.

## Stały proces

Kolejność ustala host w `app/process.py`. Agenci nie dodają ani nie przestawiają kroków.

```mermaid
flowchart TD
 N["niches: Market Research podaje kilka nisz"] --> S["Host: bezpłatne, ograniczone wyszukiwanie źródeł"]
 S --> R["research: porównanie nisz i wybór najlepszej"]
 R -- "żadna nisza nie ma potwierdzonej potrzeby" --> N2["niches-2, research-2: jedna druga próba"]
 N2 --> F
 R --> F["finance: obliczenia na oznaczonych założeniach"]
 F --> M["manager: ocena"]
 F --> V["reviewer: niezależna ocena"]
 M --> O["order: zlecenie Managera dla Product Creatora"]
 V --> O
 O --> P["product: rzeczywiste pliki"]
 P --> Q["quality: kontrola plików"]
 Q -- "usterki" --> P
 Q --> A["acceptance: końcowa ocena Managera"]
 A -- "poprawki" --> P
 A --> W["Właściciel decyduje o publikacji"]
```

- Nisze podane przez właściciela pomijają `niches`; gotowe zlecenie generowania pomija `order`.
- Poprawki mają etapy `product-rN`, `quality-rN`, `acceptance-rN`. Limit
  `max_revision_rounds`: domyślnie **2**, najwyżej **3**.
- Cel `research` kończy się po ocenach. Cel `strategy` ma etapy performance → learning →
  learning_review. Marketing i pomiar sprzedaży należą do modułu Commerce, nie do kampanii.

## Wyszukiwanie źródeł

`app/niche_search.py` wykonuje krótkie zapytania do bezpłatnych, publicznych źródeł:
najwyżej 5 nisz (10, jeśli podał je właściciel), 30 zapytań i 8 minut. Źródło niedostępne
lub z limitem jest pomijane i nie wstrzymuje kampanii. Zapytania i ich wyniki pozostają
w zapisie kampanii (`brief.search`).

## Co blokuje, a co jest tylko ryzykiem

Kampanię zatrzymuje wyłącznie jawny `hard_blockers` od oceniającego: brak potrzeby (`need`),
prawa (`rights`), bezpieczeństwo (`safety`) albo niewykonalność (`feasibility`).
Brak dowodu ceny lub płatności, niska pewność i rekomendacja `research_more` albo `reject`
bez takiego powodu są zapisywane jako ryzyko. Pozwalają na prywatny prototyp, ale nie są
zgodą na publikację. Finanse oznaczają założenia agenta jako `agent_assumptions`.

Manager i Reviewer otrzymują identyczny zamrożony pakiet i nie widzą wzajemnych ocen.

| Zakończenie | Znaczenie |
|---|---|
| succeeded | Końcowa akceptacja Managera; pliki czekają na decyzję właściciela |
| `no_supported_niche` | Dwie próby nie potwierdziły potrzeby żadnej niszy |
| `blocked_need`, `blocked_rights`, `blocked_safety`, `blocked_feasibility` | Jawny twardy powód |
| `product_revision_limit` | Wykorzystano poprawki |
| `visual_review_not_available` | Wymagana ocena obrazu nie jest dostępna |

## Bezpieczeństwo

Kroki korzystają z istniejącego `enqueue_agent`, routingu, rezerwacji budżetu, workerów
i transakcyjnego finalize z fencingiem. Bez zmian pozostają: zgoda właściciela na płatny
zakres, `max_steps`, deadline, limity kosztów i tokenów. Niepewny koszt nie zwalnia rezerwacji
i nie powoduje ponowienia. Znany, rozliczony błąd formatu odpowiedzi może dostać jedną
próbę naprawczą w tym samym budżecie. API i timeout są z niej wykluczone.

Kampanii rozpoczętych starym silnikiem nie można wznowić; dostają status `stopped`
z kodem `legacy_campaign_requires_new_workflow`. Ich wyniki, koszty i zgody pozostają do wglądu.

## API

Trasy mają prefiks `/v1` i autoryzację Bearer.

| Trasa | Zakres |
|---|---|
| GET /workflows/{id}/tasks | Kroki oraz zależności |
| POST /workflows/{id}/tasks | Adres zachowany; zwraca 409 `process_steps_are_fixed` |
| POST /workflows/{id}/autonomy | Nowy zakres dla zatrzymanej kampanii; token właściciela; bez startu |
| GET/POST /workflows/{id}/messages | Historia; zapis właściciela z Idempotency-Key |
| GET /workflows/{id}/conflicts | Historia konfliktów dawnych kampanii |
| GET /owner/recommendations | Rekomendacje, token właściciela |
| GET /shared-experiences | Historia z filtrami; Mock domyślnie pomijany |

Pola `orchestration`, `max_conflict_rounds` i `max_delegation_depth` są przyjmowane dla
zgodności, ale nie zmieniają procesu. Politykę procesu (`campaign-process-v6`) wersjonuje
`app/process_contracts.py`; jest nadrzędna wobec opisu współpracy w instrukcjach ról, których
nie aktywowano ponownie.
