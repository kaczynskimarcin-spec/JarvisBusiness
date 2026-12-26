> Zapis historycznej procedury lub kontroli. Datowane statusy, limity i zgody
> nie oznaczają bieżącej gotowości. Opisane skrypty i profile Compose usunięto 26.12.2026. Aktualny stan: [MASTERMIND](MASTERMIND.md).

# Pierwszy rzeczywisty cykl — gotowość kampanii

Stan na 2026-12-21: dashboard i backend działają, zebrano rzeczywiste źródła publiczne,
przygotowano ograniczoną kampanię researchową. **Nie wykonano generacji OpenAI ani
płatnego wywołania.** Klucza nie ma jeszcze w lokalnym `.env`; właściciel zapowiedział
jego dodanie. Dostęp konta do modeli i rzeczywiste rozliczenie odpowiedzi pozostają
do sprawdzenia. Budżety DEV wynoszą zero, wszystkie trasy OpenAI są nieaktywne.

## Materiał biznesowy

`config/campaigns/pilot-001.json` zawiera 100 początkowych hipotez operatora: 70 użytkowych
modeli 3D i 30 szablonów, automatyzacji i zasobów fotograficznych. Rynek globalny,
język angielski. To lista do zbadania, nie 100 potwierdzonych okazji biznesowych.

Collector wykonał rzeczywiste zapytania do Stack Exchange (3D Printing, Photography,
Super User) i HN/Algolia. Zapisano 574 obserwacje z 532 unikalnych URL, w tym oficjalne
materiały platform. Po konserwatywnym filtrze tytułu/kontekstu pozostały 234 obserwacje
dla 75 hipotez i warunków platform. 340 wykluczono z wejścia modeli, zachowując je do
audytu. Brak danych dla pozostałych hipotez jest jawny. Filtr nie potwierdza trafności
semantycznej, zamiaru zakupu ani wielkości rynku.

Źródła zachowują adres, zapytanie, datę, autora/licencję, gdy dostawca je udostępnia,
oraz ograniczenia. Rejestr deduplikuje importy, cache zapytań ma 24 godziny. Collector
respektuje backoff i quota, ogranicza odpowiedzi i korzysta z ustalonych publicznych
endpointów. Tytuły dyskusji nie zastępują danych sprzedaży, wywiadów ani analizy
konkurencji na platformach sprzedaży. Gumroad opisuje warunki i ograniczenia Discover;
historyczna publikacja Prusa nie jest aktualnym cennikiem. Brak autoryzacji marketplace API.

Przegląd:

- Dashboard: <http://127.0.0.1:8100>, **Research i źródła**, kolejne strony po 100.
  Rejestr zawiera również surowe, niezweryfikowane obserwacje.
- `artifacts/pilot-001/sources.html`: 100 hipotez i źródła dopuszczone filtrem.
- `sources.json`: materiał surowy; `plan.json`: dopuszczone ID, wykluczenia, hashe,
  aktywne instrukcje i polityki; `readiness.json`: routing, dostęp i wycena.

Raporty `artifacts/` pozostają lokalne i ignorowane przez Git.

Pakiety modeli zawierają ograniczone streszczenia, ID źródeł i domeny. Pełne adresy
i treść zapisanych obserwacji pozostają w rejestrze, dashboardzie i raportach.
Także długi wynik screeningu jest ograniczany przed kolejnym zadaniem. Nie zmieniono
limitów tras ani aktywnych instrukcji, aby zmieścić wejście finansów i niezależnych ocen.

## Routing i klucz

Sprawdzono zgodność wszystkich 27 tras: dziewięć ról × trzy złożoności.
Modele, ceny, reasoning i cache są konfigurowalne w `config/models.json` i rejestrze.
Dokumentacja zweryfikowana 2026-12-21. Brak automatycznej zamiany modelu lub fallbacku.

| Rola | Model tekstowy | USD za 1M input / output |
|---|---|---|
| Manager, Independent Reviewer, Learning | gpt-6.3-astra | 8 / 40 |
| Research — analiza, Financial Analyst, Product Creator | gpt-6.2-sol | 2 / 10 |
| Research — ekstrakcja, Marketing, Performance | gpt-6-luna | 0.10 / 0.50 |
| Quality | gpt-6.1-terra | 1 / 5 |

Modele obsługują Responses, structured outputs i wejście wizualne; możliwości
narzędzi zapisano w katalogu. Dostęp konta wymaga osobnego sprawdzenia. W tej kampanii
nie uruchamiamy płatnego web search, obrazów ani renderera 3D.

Klucz dodaje właściciel lokalnie:

```powershell
.\set-openai-key.cmd
```

Wrapper uruchamia skrypt z ukrytym wpisywaniem klucza i ustawia ograniczone ACL
wyłącznie `.env`. Nie zmienia systemowej polityki PowerShell. Klucz trafia do
`JARVIS_OPENAI_API_KEY`; nie podawaj go w czacie, dashboardzie ani argumentach polecenia.
Użyj osobnego projektu OpenAI z ograniczonym kluczem: odczyt modeli, zapis Responses
i limit projektu. Główny backend i worker nie otrzymują tego klucza.

Po dodaniu klucza bezpłatne przygotowanie sprawdza metadane czterech modeli oficjalnym
SDK (`GET /models/{id}`), bez generacji i retry:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_campaign
```

Metadane nie dowodzą uprawnień do generacji ani jakości odpowiedzi. Każde przygotowanie
odświeża plan, hash i termin ważności. Akceptacja dotyczy aktualnego planu. `--collect`
ponawia rzeczywisty publiczny research; nie uruchamia LLM i nie podnosi budżetu.

## Plan do osobnej akceptacji: maksymalnie 10 PLN

Kampania obejmuje maksymalnie 23 odpowiedzi:

1. Dziesięć partii po dziesięć hipotez — ekstrakcja ekonomicznym modelem.
2. Dziesięć pogłębionych analiz hipotez wspartych dostarczonymi źródłami.
3. Analiza finansowa portfela, z deterministycznym kalkulatorem. Nieznane ceny,
   koszty i sprzedaż pozostają `insufficient_data`.
4. Oddzielne pierwsze oceny Managera i Reviewera na identycznych danych,
   bez wzajemnego wyniku i bez pamięci poprzednich decyzji.

Wybór dziesiątki uwzględnia priorytet 3D i pokrycie źródłami; nie jest rankingiem
rentowności. Referencje muszą istnieć w rejestrze i w wejściu danego zadania. Mniej niż
dziesięć popartych hipotez zatrzymuje kampanię. Celem decyzji jest wskazanie do trzech
hipotez produktowych albo dalszych badań. Tworzenie trzech dopracowanych produktów,
ich formaty, QA i publikacja są kolejnym krokiem strategii 100 → 10 → 3. Zgoda nie
obejmuje produkcji, publikacji, reklam ani harmonogramów.

Wycena przy kursie NBP 4,1420 PLN/USD z 2026-12-21:

| Parametr | Wartość |
|---|---|
| Górny koszt tokenów 23 zadań, w tym zapis cache 30m | 1,372160 USD |
| Bufor FX / dodatkowy bufor rozliczeniowy | 10% / 25% |
| Górne oszacowanie po buforach, zaokrąglone w górę | 7,82 PLN |
| Limit wykonania w USD odpowiadający 10 PLN po buforach | 1,75584917 USD |
| Ważność konkretnej wyceny | do 6 godzin; nie dłużej niż cennik |

Bufor nie jest ustaleniem podatku ani gwarancją kursu na fakturze/banku. Rezerwujemy
pełne 16 384 tokeny wejścia na zadanie, limity wyjścia i droższy zapis cache. Końcowy
koszt USD pochodzi z faktycznego usage i cen snapshotu. Cached reads i writes są
rozdzielone; reasoning zawiera się w output i nie jest naliczany drugi raz. Niespójne
usage lub nieznany koszt pozostawiają blokadę. Panel tokenów pokazuje wyłącznie OpenAI.

Przed płatnym uruchomieniem potrzebna jest **osobna, jednoznaczna zgoda właściciela
na aktualny plan i łączny limit 10 PLN**. Dodanie klucza nie jest zgodą.
Po zgodzie dedykowany wrapper wymaga jawnych parametrów:

```text
python -m scripts.run_campaign --approved-limit-pln 10
  --approved-plan-sha256 <hash-z-aktualnego-readiness.json>
  --approval-ref <identyfikator-rzeczywistej-zgody-właściciela>
```

Nie wykonywać przed zgodą. Wrapper uruchamia tylko `compose.campaign.yaml`, przekazując
sekret przez środowisko procesu. Główny stos pozostaje w `APPROVAL_REQUIRED`, paid=false,
budget=0 (`compose.prepare.yaml`). Zwykły Compose nadal domyślnie używa MOCK.
Nie zmieniono baz, wolumenów ani n8n.

Runner używa istniejącej trwałej kolejki, rezerwacji i workera. Sprawdza hash źródeł,
cennika i planu, termin wyceny i niezmienność promptów/polityk. Tymczasowo udostępnia
tylko pięć tras czterech potrzebnych ról, zapisuje zgodę do audytu i każdego zadania.
Jedna próba bez retry; blokada identyfikatora zgody i idempotencja chronią przed
podwójnym uruchomieniem. Limit: 23 zadania i 15 minut. Błąd zatrzymuje kampanię;
poprzednie limity/trasy są przywracane z zachowaniem wydatków i blokad. Awaria procesu
może wymagać uzgodnienia zarezerwowanego kosztu; nie ponawiaj kampanii pod nowym
identyfikatorem przed wyjaśnieniem poprzednich kosztów i zadań.

Po powodzeniu `artifacts/pilot-001/result.json` zawiera obie niezależne oceny,
analizę finansową, shortlistę, ID zadań i koszt. Wyniki jednostkowych zadań i audyt
są dostępne przez API. Widok **Research i źródła** porównuje oceny i pokazuje wyniki
ostatniego uruchomienia kampanii, bez mieszania różnych zgód ani wykonania MOCK.
Odkrycia trafiają do pamięci i przeglądu researchu.
Nie zapisuje się informacji o nieistniejącej sprzedaży ani wykonanych produktach.

## Walidacja i granice odbioru

Wykonano regresję backendu na izolowanym PostgreSQL, testy SDK z transportem testowym,
cache read/write, błędnego usage, zatwierdzeń, limitów, pamięci i wejść niezależnych
decyzji. TypeScript/Vite zbudowane. Rzeczywisty dashboard z backendem sprawdzono
Playwrightem na desktopie i telefonie, z paginacją i odświeżaniem źródeł. Testy lokalnego
dashboardu nie uruchamiają jobów ani symulowanego eksperymentu.

Lokalny wynik: **96 testów backendu zaliczonych**, **2 testy przeglądarkowe zaliczone**,
Ruff i walidacja Compose poprawne. Rzeczywisty `pg_dump`/`pg_restore` na dwóch osobnych
bazach serwisu `test-db` zakończył się zgodnością liczników i hashy wszystkich tabel;
baza DEV nie była odtwarzana ani czyszczona. Raport: `artifacts/backup-restore.json`.

Odbiór rzeczywistego API pozostaje otwarty do dodania klucza, akceptacji i otrzymania
pierwszego płatnego usage. Testy oprogramowania nie dowodzą wyników biznesowych.
Brak sprzedaży, walidacji cen, rendererów 3D i autoryzowanych danych marketplace
ogranicza obecne decyzje produktowe.

Źródła: [cennik OpenAI](https://developers.openai.com/api/docs/pricing),
[cache](https://developers.openai.com/api/docs/guides/prompt-caching),
[Models retrieve](https://developers.openai.com/api/reference/resources/models/methods/retrieve),
[bezpieczne wdrożenie](https://developers.openai.com/api/docs/guides/production-best-practices),
[Stack Exchange search](https://api.stackexchange.com/docs/advanced-search),
[limity](https://api.stackexchange.com/docs/throttle),
[NBP](https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json).
