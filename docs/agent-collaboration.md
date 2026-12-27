# Przebieg kampanii i współpraca agentów

Stan: 2026-12-27, wdrożony w DEV na 8100. Schemat bazy bez zmian: `0009`.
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
 A --> L["learning: wnioski z tej kampanii"]
 L --> LV["learning_review: niezależna kontrola wniosków"]
 LV --> W["Właściciel decyduje o publikacji i wnioskach"]
```

- Nisze podane przez właściciela pomijają `niches`; gotowe zlecenie generowania pomija `order`.
- Poprawki mają etapy `product-rN`, `quality-rN`, `acceptance-rN`. Limit
  `max_revision_rounds`: domyślnie i najwyżej **3**. Potem Manager ocenia ostatnią wersję taką,
  jaka jest, i kampania się kończy. Zaległe uwagi są w `brief.open_issues` i w panelu;
  taki produkt nie przejdzie do akceptacji publikacji.
- Poprawki to wersje jednego produktu. Lista produktów pokazuje tylko najnowszą.
- Cel `research` kończy się po ocenach. Cel `strategy` ma etapy performance → learning →
  learning_review. Marketing i pomiar sprzedaży należą do modułu Commerce, nie do kampanii.

## Learning po każdej kampanii

Gdy wynik autonomicznej kampanii jest już ustalony (także porażka lub zatrzymanie przez
proces), host zapamiętuje go w `brief.closing`, zapisuje bezpłatny raport i uruchamia
Learning, a potem Reviewera. Dopiero wtedy kampania dostaje swój końcowy status.

- Błąd, brak budżetu, kroków albo trasy dla Learningu nie zmienia wyniku kampanii ani produktu.
- Learning nie rusza po ręcznym zatrzymaniu, po terminie, po niepewnym lub przekroczonym
  koszcie i bez autonomicznej zgody. Raport czeka wtedy na kampanię `strategy`.
- Oba kroki zużywają ten sam limit kosztu i kroków. Pełna kampania z trzema poprawkami
  i Learningiem to 17–19 kroków; formularz proponuje 20.
- Wnioski trafiają do agentów następnych kampanii dopiero po pozytywnej kontroli Reviewera
  i zatwierdzeniu przez właściciela. Bez sprzedaży dotyczą tylko przebiegu pracy.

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

## Kontrola jakości

Host czyta zapisane pliki i pokazuje Quality ich treść (`app/quality_evidence.py`): arkusze,
nagłówki, formuły z przykładem pustego i wypełnionego wiersza, tekst dokumentów, źródło bryły.
Do poprawki odsyła tylko niezaliczony test pliku, wada krytyczna albo wymagane kryterium
z oceną `fail`. `unverifiable`, np. brak wydruku lub otwarcia w Excelu, to zapisane ryzyko.
Bryła musi być jednym połączonym kawałkiem (`one_piece`). Gdy nie jest, Product Creator dostaje
w poprawce liczbę kawałków, ich położenie i odstępy zmierzone w pliku.
Manager zamawia tylko to, co opisuje `coordination.production`.

Manager i Reviewer otrzymują identyczny zamrożony pakiet i nie widzą wzajemnych ocen.

| Zakończenie | Znaczenie |
|---|---|
| succeeded | Końcowa akceptacja Managera; pliki czekają na decyzję właściciela |
| `no_supported_niche` | Dwie próby nie potwierdziły potrzeby żadnej niszy |
| `blocked_need`, `blocked_rights`, `blocked_safety`, `blocked_feasibility` | Jawny twardy powód |
| `product_revision_limit` | Po wszystkich próbach nie powstał żaden plik produktu |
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
