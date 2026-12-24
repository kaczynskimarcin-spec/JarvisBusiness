# Pilot 001 — raport operacyjny

Data: **2026-12-24**. DEV: **http://localhost:8100**. Wynik: **zakończony na analizie
decyzją właściciela**, bez produkcji, publikacji i wydatków.

## Zakres i decyzje właściciela

Pierwotne zlecenie obejmowało pięć hipotez, jedną analizę, najwyżej jeden rzeczywisty
produkt, QA, ofertę i Learning. Właściciel osobno zaakceptował wznowienie tego samego
workflow po naprawie `no_affordable_route`, pozostawiając kolejne zgody.
Na bramce `workflow_product` odrzucił tworzenie prywatnego prototypu i polecił zakończyć
na analizie. Odrzucenie zapisano przez standardowy endpoint decyzji; workflow
i nadrzędny portfel mają status **stopped**. Nie utworzono drugiej kampanii.

| Obiekt | Identyfikator / wynik |
|---|---|
| Portfel | `704ccd4a-b466-4b0a-a3c5-5a5779772238` |
| Workflow | `da43175c-1c7b-4d81-a45f-ea1182af7ad3` |
| Idempotency key | `pilot-001-20261224` |
| Zastąpiona techniczna bramka stop | `63151e4a-5089-4219-beda-ba8463c99fcc` |
| Odrzucona bramka produktu | `9a2659ef-ce39-4984-9f80-92b6c62dff05` |
| Zadania | **11 succeeded**, wyłącznie Mock |
| Wykonane role | Manager, Independent Reviewer, Market Research, Financial Analyst |
| Produkty / oferty / publikacje | **0 / 0 / 0** |
| Koszt API | **0**, 11 znanych wpisów kosztowych, 0 niepewnych |
| Tokeny Mock | 0; nie jest to pomiar tokenów prawdziwego modelu |

Limity portfela: **5 → 1 → 1**, maksymalnie 40 zadań, 30 żądań źródeł, 24 godziny,
provider Mock i budżet API 0. Zawężenie dotyczy tylko portfela; globalna strategia
100 → 10 → 3 pozostaje bez zmian. Wykonano 8 żądań w 12 ograniczonych krokach
zbierania danych, z respektowaniem backoff źródeł.

## Rzeczywiste źródła i ograniczenia researchu

Pięć rekordów to **hipotezy wyodrębnione z dyskusji**, nie zweryfikowane nisze.
Wszystkie mają niską wiarygodność, ranking **5.0** i `product_eligible=false`.
Remis nie dowodzi przewagi pierwszego tematu. Odczytano je 2026-12-24;
daty publikacji ujawniają słabą aktualność.

| Hipoteza / dyskusja | Publiczne źródło | Publikacja |
|---|---|---|
| Projektowanie części wsuwanych w siebie — wybrana analiza wykonalności | [3D Printing, pytanie 21513](https://3dprinting.stackexchange.com/questions/21513) | 2023 |
| Adaptery USB-C MacBook 12″ | [Hacker News, 9360109](https://news.ycombinator.com/item?id=9360109) | 2015 |
| Ogólna dyskusja „What are you working on?” | [Hacker News, 9705559](https://news.ycombinator.com/item?id=9705559) | 2015 |
| Diagnostyka grzałki Tevo Tarantula | [3D Printing, pytanie 7196](https://3dprinting.stackexchange.com/questions/7196) | 2018 |
| Zbyt niskie opuszczanie osi Z | [3D Printing, pytanie 7179](https://3dprinting.stackexchange.com/questions/7179) | 2018 |

To rzeczywiste bezpłatne odczyty StackExchange i Hacker News. Nie deklarujemy
uzyskania dowodów GitHub dla tych hipotez. Ogólne i historyczne dyskusje pokazują
potrzebę lepszego doboru zapytań i grupowania; nie potwierdzają obecnego rynku,
cen, skali konkurencji ani gotowości do zapłaty. Nie kopiowano projektów autorów.

## Analiza i niezależność decyzji

Market Research zwrócił oznaczoną symulację z brakami dowodów. Financial Analyst
zwrócił **insufficient_data**, wskazując brak ceny, prowizji, kosztów zmiennych,
marketingu, zwrotów, podatków, kosztów stałych i czasu pracy. Nie wyliczono fikcyjnego zysku.

Pierwsze oceny Managera i Reviewera otrzymały identyczne zamrożone wejście
(dwa zadania `initial_assessment`, potwierdzona równość `frozen_input`). Obaj
zwrócili **research_more**, niską pewność i brak potwierdzenia popytu. Są to
deterministyczne odpowiedzi Mock, nie niezależne rozumowanie prawdziwych modeli.
Wykonano ograniczone rundy koordynacji i eskalację, bez przepisania negatywnych ocen.

Product Creator, Quality, Marketing, Performance i Learning **nie zostały uruchomione**
po decyzji zakończenia na analizie. Nie ma raportu Learning wygenerowanego przez agenta,
pliku produktu, QA ani oferty. Ten dokument jest raportem operatora.
Zapisane decyzje, źródła i przebieg pozostają w istniejącej bazie/pamięci systemu.
Nie aktywowano zmian instrukcji, routingu, narzędzi, workflow ani harmonogramów.

## Wdrożenie i ograniczona kontrola

- Zatrzymano API/worker na czas kopii DEV. Dump lokalny:
  `.tools/deployments/pilot-001/jarvis-before-pilot-001.dump`.
  SHA256: `5220b0654c062f52c6242966daddbc86db6603ff5b0edc425f41640ed4ce50a4`.
- Kopię odtworzono wyłącznie w `jarvis_restore_pilot001` na `test-db`.
  Odtworzone i pierwotne DEV: 168 zadań, 30 tabel publicznych, Alembic 0007.
  Nie czyszczono ani nie odtwarzano DEV.
- Zbudowano obraz i wykonano `upgrade head`: **0007**, bez nowej migracji DDL.
  Obraz API/worker: `sha256:c91c59ac87a606c9bda76466dd76d636d4ae44b6c63325a8a4619a00a84f0c4f`.
- API, worker, PostgreSQL, n8n i test-db healthy. `/health/ready` i `/` zwracają 200;
  API bez tokena zwraca 401. API jest podpięte do `127.0.0.1:8100`, n8n do
  `127.0.0.1:5688`; PostgreSQL nie publikuje portu hosta.
- Ustawienia usług: `MOCK`, `api_budget=0`, `paid_calls_enabled=false`.
  Zmienne procesu użyte do wdrożenia nie przepisują lokalnego `.env`.
- Szczegółowy raport: `.tools/deployments/pilot-001/report.json`.
  Sekrety i lokalne kopie nie są częścią commita.
- Wykonano Ruff. Nie uruchomiono pełnej regresji, pytest ani testów przeglądarkowych.
  Commit pomija CI z pełną regresją (`[skip ci]`) zgodnie z ograniczeniem zlecenia.
  Status healthy nie jest odbiorem odporności P0/P1.

Naprawy blokujące: porządki Ruff w zaległym kodzie, zawężalne cele portfela oraz
pomiar wejścia Mock w routerze. Mock dostaje JSON bez instrukcji/protokołu płatnego
providera, więc router nie dolicza tego nieużywanego narzutu do jego limitu wejścia.
Limit JSON Mock nadal obowiązuje; limity i koszt prawdziwych providerów nie zostały
zwiększone. Pełnego kontekstu decyzji nie usunięto.

## Wycena analogicznej kampanii z prawdziwymi modelami

To **estymacja planistyczna**, bez wywołań model API i bez weryfikacji dostępu konta.
Źródło stawek standardowych: [OpenAI API pricing](https://developers.openai.com/api/docs/pricing?latest-pricing=standard),
sprawdzone 2026-12-24. USD za milion tokenów, bez zakładania cache:

| Model / proponowane zastosowanie | Wejście | Wyjście | Pełny scenariusz: liczba wywołań |
|---|---:|---:|---:|
| gpt-6.3-astra — decyzje i review | 8 | 40 | 12 |
| gpt-6.2-sol — pogłębiona analiza | 2 | 10 | 6 |
| gpt-6-luna — ekstrakcja i marketing | 0.10 | 0.50 | 5 |
| gpt-6.1-terra — kontrola jakości | 1 | 5 | 1 |

Pełny scenariusz 24 wywołań jest założeniem obejmującym także dalsze etapy, których
Pilot Mock nie wykonał. Przy 6000 tokenów wejścia i 1000 wyjścia na wywołanie:
**1.2045 USD**; przy dwukrotnym kontekście i odpowiedzi: **2.409 USD**.
Przy planistycznym kursie **4.50 PLN/USD** daje to **5.42–10.84 PLN**,
z buforem 30% **7.05–14.09 PLN**. Kurs nie jest potwierdzonym kursem rozliczenia.

Analog samych wykonanych 11 zadań (9 decyzji, 1 research, 1 finanse; odpowiednio
9 Astra + 1 Luna + 1 Sol) przy pierwszym założeniu to **0.8151 USD**, około **3.67 PLN**
lub **4.77 PLN** z buforem. Liczba rund rzeczywistych modeli może być inna.

Konserwatywna rezerwacja dla pełnych 24 wywołań przy **65536 tokenach wejścia**,
**4096 wyjścia** i **1.25** mnożniku wejścia wynosi **11.2128 USD**, około **50.46 PLN**.
Do osobno przygotowanego pełnego pilota należałoby zaproponować twardy limit około
**60 PLN**, zamiast uznawać 10 PLN za wystarczające dla tego pesymistycznego zakresu.
10 PLN można zachować po świadomym ograniczeniu kontekstu, liczby kroków i modeli
oraz ponownym obliczeniu rezerwacji przed każdą pracą.

To nie jest zgoda na podniesienie budżetu ani gotowa konfiguracja LIVE. Duże konteksty
ze schematami wymagają osobnego sprawdzenia limitów tras, rzeczywistej tokenizacji,
dostępu do modeli i aktualnego FX. Brak quote multimodalnego blokuje automatyczne QA
obrazowe; analiza obrazów wymaga osobnego zakresu i rezerwacji. Prowizje platform,
podatki, reklama, publikacja, praca właściciela i infrastruktura nie są w tej wycenie API.

## Następne kroki po osobnym zleceniu

1. Poprawić trafność i aktualność researchu: wąskie potrzeby użytkowe 3D, współczesne
   porównywalne alternatywy, niezależne źródła, wiarygodne sygnały zapłaty.
2. Uzupełnić ekonomikę i niezależne oceny. Zero kwalifikowanych produktów jest poprawnym wynikiem.
3. Ewentualny prywatny prototyp dopiero po nowej zgodzie; później techniczne QA i szkic oferty.
4. Oddzielnie uzgodnić walidację P0/P1 i ewentualny real-AI pilot. Nie publikować
   ani nie aktywować ulepszeń bez wymaganych akceptacji.
