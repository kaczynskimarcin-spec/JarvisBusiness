# Zespół i współpraca

Role instalowane są z `config/team.json`, wspólnej polityki `prompts/common.md`
i osobnej szczegółowej instrukcji. Pydantic w `app/role_contracts.py` definiuje schematy
wyników, a `agent_memories` utrwala wynik, workflow i wersję. Model nie może delegować
dowolnych zadań ani dodawać etapów. W wersji MOCK nie udajemy biznesowych wyników.

Każda rola ma osobny walidowany kontrakt wejścia w `app/role_inputs.py`.
`GET /v1/agents/{id}/contracts` publikuje schematy wejścia/wyjścia. Kolejne zadania
odczytują maksymalnie dwa własne wpisy pamięci po 500 znaków, wyłącznie z prawem
`memory.read`. Dane historyczne są oznaczone jako niezaufany kontekst, nie nowe dowody.
Właściciel nie może podszyć się pod pamięć przez payload: host zastępuje to pole.
Pierwsze decyzje Managera i Reviewera nie otrzymują historii decyzji; Learning analizuje
historię jawnie w dedykowanym pakiecie. Ewaluacje nie zasilają kontekstu kolejnych zadań.

| Rola | Ustrukturyzowany wynik / rzeczywista integracja |
|---|---|
| Market Research | findings, source IDs, pewność i brakujące dane; ekstrakcja i analiza osobno, cache/deduplikacja |
| Financial Analyst | interpretacja oraz dołączony deterministyczny kalkulator Decimal i próg rentowności |
| Manager | proceed/research_more/reject, dowody, pewność i blokady |
| Independent Reviewer | ten sam kontrakt decyzyjny, oddzielne wejście i kontekst; review Learning |
| Product Creator | oryginalne sekcje, instrukcja użycia, pochodzenie; renderer HTML i ZIP |
| Quality | pass/fail, ciężar usterek, testy pliku i jawne ograniczenia analizy wizualnej |
| Marketing | szkic tytułu/opisu/tagów/kanałów i twierdzenia do weryfikacji; bez publikacji |
| Performance | rzeczywiste importy i KPI; brak danych nie jest zerową sprzedażą |
| Learning | hipoteza, pełny kandydat instrukcji, minimum 20 przypadków, ryzyka i plan oceny |

## DAG

```mermaid
flowchart TD
 R[Ekstrakcja źródeł] --> A[Analiza nisz]
 A --> F[Deterministyczna ekonomika + analityk]
 F --> M[Manager: pierwsza ocena]
 F --> V[Reviewer: niezależna pierwsza ocena]
 M --> O[Decyzja właściciela o prototypie]
 V --> O
 O --> P[Creator + oryginalny plik]
 P --> Q[QA: plik + niezależny raport]
 Q --> K[Szkic marketingu]
 K --> S[Własne wyniki i KPI]
 S --> L[Learning: kandydaci]
 L --> LV[Niezależny review propozycji]
 LV --> E[Ewaluacja baseline/candidate]
 E --> OA[Osobna decyzja o aktywacji / rollback]
```

Manager i Reviewer mają identyczne bajtowo pakiety źródeł, researchu i obliczeń.
Pierwszy Reviewer nie otrzymuje rekomendacji Managera. Żadne wyjście modelu nie dodaje
nowych węzłów DAG. Etapy mają unikalność `(workflow_id, stage)`, zadania są idempotentne,
liczba etapów i deadline są ograniczone. Pauza blokuje nowe claimy workflow; aktualny
ograniczony krok może się zakończyć. Stop żąda zakończenia procesu i blokuje kolejne
efekty; nie cofa zapytania już przyjętego przez zewnętrzne API.

Brak akceptacji nie tworzy produktu. Krytyczna usterka lub niezaliczony test pliku
blokuje marketing. Marketing pozostaje szkicem nawet po pass. Wyniki mock są jawnie
oznaczone w pamięci, artefakcie i odpowiedzi. Performance bez importów zwraca no_data.

Codzienny/cotygodniowy cel `research` kończy się po pięciu etapach i nie tworzy produktu.
Miesięczny cel `strategy` analizuje performance, historię wykonań i propozycje, z osobnym
Reviewerem. Oba szablony są nieaktywne i wymagają autoryzacji oraz budżetu.

## Samodoskonalenie

Learning zapisuje nowy nieaktywny prompt i propozycję, nie modyfikuje aktywnego promptu,
polityk, testów czy budżetu. Nie musi tworzyć propozycji przy braku dowodów. Reviewer
ocenia plan niezależnie. Właściciel może uruchomić 20–30 par baseline/candidate przez
`POST /v1/learning/{id}/evaluate`; koszt każdej próby podlega zwykłym rezerwacjom i zgodom.
Ewaluacja nie tworzy skutków produktowych. Te same wejścia, przypięte wersje, zmierzone
usage/koszt/czas i oceny właściciela są wymagane przez `/grades`.

Do aktywacji potrzebna jest poprawa ocen, brak krytycznej regresji, zgodność limitów
kosztu/latencji, niezależny review i właściciel. Test mock zawsze ma passed=false jako
dowód jakości: sprawdza mechanikę, nie skuteczność modelu. Pełny rollback to zatwierdzenie
wcześniejszej niezmiennej wersji. Nie ma automatycznego trenowania wag.
