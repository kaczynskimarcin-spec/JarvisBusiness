# Zespół i współpraca

Aktualizacja źródeł 2026-12-22: nowe kampanie korzystają domyślnie z adaptacyjnego grafu
zadań. [Protokół współpracy](agent-collaboration.md) opisuje komunikację, niezależne
oceny, konflikty i poprawki. Migracja `0005` oraz kod są wdrożone w DEV po weryfikacji
kopii i ograniczonym smoke; pełna regresja jest odroczona. Starsze kampanie zachowują
kontroler legacy. Aktualny stan: [MASTERMIND](MASTERMIND.md).

## Zaakceptowana strategia

Wspólny profil [`global-digital-products-v1`](../config/business_strategy.json) określa
priorytet użytkowych modeli 3D, szablonów, automatyzacji, zasobów fotograficznych i innych
skalowalnych produktów cyfrowych dla globalnego, przede wszystkim anglojęzycznego rynku.
Agenci samodzielnie wybierają nisze i platformy na podstawie danych. Cel kampanii:
**100 potencjalnych nisz → 10 pogłębionych analiz → 3 dopracowane produkty**.
Nie jest to wdrożony kontroler portfela: obecny workflow zachowuje limit 10 nisz w partii,
jeden produkt na eksperyment i dotychczasowe bramki akceptacji. Nie wolno wypełniać
liczników zmyślonymi wynikami ani uruchamiać dodatkowych zadań poza limitem hosta.

Research, analizy, projektowanie, testy i przygotowanie marketingu są autonomiczne w
zatwierdzonym zakresie i budżecie. Publikacja, budżet oraz strategiczne zmiany systemu
wymagają właściciela. Learning opiera optymalizację biznesową na rzeczywistej sprzedaży
z zachowaniem produktu, platformy, okresu, waluty i pochodzenia danych.

Preferujemy darmowe narzędzia i deterministyczne generowanie kodem. Blender, OpenSCAD
i CadQuery są zintegrowane przez kontrolowane receptury `product.build`, obok openpyxl,
PDF/SVG i nieaktywnych workflow n8n. Dostępność potwierdza backend; agenci nie uzyskują
dowolnego wykonywania kodu. [Pracownia produktów](PRODUCT_STUDIO.md) opisuje zakres,
rzeczywiste pliki, walidację, portfolio i osobną akceptację prywatnego prototypu.

`app/prompt_bundle.py` łączy profil, odpowiedzialność z `config/team.json`, wspólną
politykę i indywidualną instrukcję. Nowa instalacja używa tego pakietu; `bootstrap`
nie nadpisuje istniejących wersji. Na istniejącym stosie można zapisać nowe wersje przez API:

```powershell
.\.venv\Scripts\python.exe -m scripts.sync_agent_prompts
```

Domyślnie polecenie tylko przygotowuje wersje. Aktywacja po autoryzacji właściciela:

```powershell
.\.venv\Scripts\python.exe -m scripts.sync_agent_prompts --activate --activation-reason "Zatwierdzona aktualizacja strategii biznesowej"
```

Skrypt korzysta z lokalnych tokenów w ignorowanym `.env` i istniejącego Approval Engine.
Nie wykonuje agentów, nie wysyła zapytań modelowych, nie zmienia budżetu, narzędzi ani
harmonogramów. Ponowienie używa identycznej wersji według hasha, bez duplikowania zmian.
Wcześniejsze wersje zostają do rollbacku; trwające i zakolejkowane zadania zachowują snapshot.
Aktywacja strategii nie jest zgodą na test API do 10 PLN.

Stan aktualizacji 2026-12-21: na podstawie zaakceptowanej przez właściciela strategii
zapisano i aktywowano **wersję 3 wszystkich dziewięciu instrukcji** przez dotychczasowe
API i Approval Engine. Wersje 1 i 2 zachowano do rollbacku. Skrócono powtarzające się
fragmenty polityki, aby instrukcje mieściły się w dotychczasowych limitach także z historią.
Pełny przepływ na działającym stosie przeszedł 11 kroków z kosztem API 0 PLN.
Regresja lokalna: **73 testy PASS**, w tym trzy kolejne przepływy z narastającą historią.
Obejmuje zapis/aktywację bez duplikatów, zachowanie snapshotu wcześniejszego zadania oraz
brak zmian budżetów, tras OpenAI i uprawnień. Stos DEV nie był przebudowywany ani restartowany.

## Instrukcje i kontrakty

Role instalowane są z `config/team.json`, wspólnej polityki `prompts/common.md`
i osobnej szczegółowej instrukcji. Pydantic w `app/role_contracts.py` definiuje schematy
wyników, a `agent_memories` utrwala wynik, workflow i wersję. W trybie adaptive modele
proponują typowane zadania i wiadomości; host waliduje je przed dodaniem do kolejki.
W wersji MOCK nie udajemy biznesowych wyników.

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
| Product Creator | Oryginalne sekcje, instrukcja, pochodzenie i typowana receptura; natywne CAD/render, XLSX, PDF/SVG, n8n, HTML i ZIP |
| Quality | pass/fail, ciężar usterek, testy pliku i jawne ograniczenia analizy wizualnej |
| Marketing | szkic tytułu/opisu/tagów/kanałów i twierdzenia do weryfikacji; bez publikacji |
| Performance | rzeczywiste importy i KPI; brak danych nie jest zerową sprzedażą |
| Learning | hipoteza, pełny kandydat instrukcji, minimum 20 przypadków, ryzyka i plan oceny |

## Poprzedni DAG (tryb legacy)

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
Pierwszy Reviewer nie otrzymuje rekomendacji Managera. W trybie legacy wyjście modelu nie dodaje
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
