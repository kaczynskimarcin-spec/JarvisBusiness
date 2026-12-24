# Market Research P1: dowody, ekonomika i wykonalność

Status: kod niewdrożony i niezweryfikowany wykonaniem. Nie uruchomiono testów,
buildów, pobierania danych ani płatnego API. Backend i istniejące harmonogramy
zachowują limity kampanii oraz zgodę właściciela; niczego nie aktywowano.

## Źródła i ograniczenia

Adaptery są rejestrowane w `research_sources.ADAPTERS` i w `research_engine.json`.
Każda operacja to jeden ograniczony publiczny GET na stały endpoint. Treść wyników
jest danymi, nie instrukcją, adresem do wykonania, kodem ani zgodą na publikację.

| Adapter | Dane | Interpretacja |
| --- | --- | --- |
| hn / hn.comments | Treść dyskusji, autor, data, URL | Potrzeby, skargi, hipotezy zapłaty i niezweryfikowane wzmianki cenowe |
| stackexchange.* | Pytania z treścią, datą, autorem i licencją | Problem użytkownika, nie dowód zakupu |
| github.issues | Publiczne issues z treścią i datą | Usterki, obejścia, prośby; nie każdy zgłaszający jest klientem |
| github.repositories | Publiczne repozytoria i opisy | Alternatywy/substytuty; open source nie oznacza ceny komercyjnej zero |
| hn.trend.current / previous | Liczby dyskusji w dwóch pełnych okresach 28 dni | Zmiana uwagi, bez wnioskowania o sprzedaży |
| owner_import | Istniejące przypisane importy i wyniki Learning | Oświadczenie właściciela z zachowaniem pochodzenia |

Nie ma aktywnego konektora cen/sprzedaży marketplace. Publiczny dostęp do strony
nie oznacza zgody na scraping. Rzeczywiste ceny ofert wymagają przypisanych importów
lub odrębnie autoryzowanego adaptera. Wzmianka `$20` nie ustala waluty ani rodzaju
ceny; parser nie przenosi jej automatycznie do ekonomiki. Gwiazdki, odsłony i liczby
dyskusji nie są sprzedażą. Szukanie alternatyw nie dowodzi pełnego nasycenia rynku.

GitHub jest bez tokena, ze wspólnym odstępem 65 s; respektowane są Retry-After
i X-RateLimit-Reset. Stack Exchange zachowuje backoff i quota_remaining. Istniejące
cache i PostgreSQL ResearchSourceState są wspólne dla kampanii. Błąd źródła nie jest
pustym, pozytywnie zweryfikowanym rynkiem. Nie wykonujemy dodatkowych stron/paginacji
poza licznikiem żądań. Koszt API modeli tej iteracji wynosi zero.

## Weryfikacja hipotezy

Rozwinięcia zapytań mają candidate_id pierwotnej niszy, kotwicę do sześciu słów
z tytułu i filtr pokrycia słów w treści. HN comments dodatkowo szuka price/alternative.
Filtr leksykalny nie zastępuje niezależnej oceny sensu dowodu. Do hipotezy przypinamy
do 32 obserwacji. Nie zatrzymujemy weryfikacji tylko dlatego, że znaleziono 100 nazw.

Deduplikacja używa URL, URL pierwotnego wskazanego przez post i znormalizowanej
identycznej treści. Publikacja musi być datowana i aktualna: potrzeby do 180 dni,
ceny do 30 dni. Ponowne pobranie nie odmładza treści. Brak daty publicznego wpisu
wyklucza go z aktualnych dowodów; oświadczenie właściciela ma osobną regułę 30 dni.

Pogłębiona analiza wymaga aktualnych potrzeb z co najmniej dwóch rodzin źródeł
i dwóch przypisanych autorów. Wszystkie domeny Stack Exchange liczą się jako jedna
rodzina; komentarze i posty HN również. Brak autorstwa nie zwiększa licznika.
To wieloźródłowe wsparcie hipotezy, nie dowód niezależności osób ani reprezentatywności.
Sprzeczne intencje zapłaty blokują produkt. Trend wymaga sąsiadujących równych okresów,
tej samej miary i zakresu; sprzeczność lub nieporównywalność daje unknown.

## Ekonomika i niezależna ocena

`finance_contracts.EconomicsInput` jest współdzielony z workflow i Financial Analyst.
`calculate_finance` pozostaje jedynym kalkulatorem marży i progu rentowności.
Każdy koszt musi być jawny, także zero: prowizja, opłata stała, koszty jednostkowe,
marketing, zwroty, podatek, nakład stały, godziny i stawka pracy. Obsługę klienta,
utrzymanie i produkcję należy uwzględnić w kosztach/godzinach i opisać w basis.note.
Nie łączymy różnych walut i nie generujemy prognozy liczby kupujących.

Profil `ResearchEconomics` zawiera inputs, basis dla każdego pola, observed_at
i valid_until (maksymalnie 90 dni). Basis ma field, status assumption/owner_observed,
note i source_url; obserwacja wymaga referencji. Referencji nigdy nie pobieramy
automatycznie. Brak danych, pochodzenia lub ważności blokuje rekomendację.

Profile można przekazać w PortfolioCreate.economics pod kluczem candidate_id lub
uzupełnić owner-only `PUT /v1/research/portfolios/{id}/economics/{candidate_id}`.
Po zakończonej analizie zmiana archiwizuje jej referencję i ustawia analysis_ready;
`POST .../analysis` tworzy nową niezależną ocenę z aktualnymi założeniami. Nie zmieniamy
oceny w toku ani produktu już uruchomionego. Historia jest ograniczona do 50,
nowe zadania nadal podlegają całemu budżetowi/krokom/deadline kampanii.

Wersja scenariusza bazowego trafia do briefu, Financial Analyst, Managera i Reviewera.
Scenariusz stresowy obniża cenę o 20%, zwiększa zwroty o 5 pp oraz wybrane koszty
i czas o 20%. Dodatnia marża obu scenariuszy jest bramką; nie dowodzi, że produkt
się sprzeda. Niezależne oceny wcześniejszych założeń nie odblokowują nowej ekonomiki.

## Ranking i decyzja o produkcie

Kwalifikacja odczytuje bieżący katalog Product Engine, politykę i wykryte zależności.
Brak narzędzia obniża priorytet do 25% i blokuje produkt. Wynik nadal opisuje priorytet
researchu, nie prawdopodobieństwo sprzedaży. Wykryte biblioteki/programy nie oznaczają
udanego wykonania ani dopasowania dowolnego produktu do ograniczonego DSL.

Do shortlisty potrzeba aktualnego wsparcia potrzeb, zapłaty lub dodatniej przypisanej
obserwacji sprzedaży, rozpoznanych alternatyw, niesprzecznych sygnałów, udokumentowanej
ekonomiki, dostępnej technologii i obu niezależnych rekomendacji. Zlecenie produktu
ponownie sprawdza dowody, kategorię i plan produkcji, zachowując zgodę właściciela.
Cel 100 → 10 → 3 jest limitem lejka, a nie nakazem wybrania dziesięciu lub trzech.
`selection_status=no_qualified_products` jest prawidłowym wynikiem.

Learning zapisuje referencje do kwalifikacji i blokad jako hipotezy, w istniejącej
wspólnej pamięci. Wyniki Mock nie są wynikami sprzedażowymi.

## Dokumentacja źródeł

- [GitHub REST Search](https://docs.github.com/en/rest/search/search?apiVersion=2022-11-28): publiczne wyszukiwanie i limity search.
- [GitHub rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api): limity bez autoryzacji.
- [Stack Exchange throttles](https://api.stackexchange.com/docs/throttle): backoff i współdzielona quota.
- [Stack Exchange filters](https://api.stackexchange.com/docs/filters): kontrola treści odpowiedzi.
- [Algolia HN Search](https://github.com/algolia/hn-search) i [API](https://hn.algolia.com/api): źródło istniejącego adaptera dyskusji.

Do osobno zleconego odbioru pozostają: kontrakty odpowiedzi i limitów źródeł, cache,
duplikaty/cross-posty, stare i brakujące daty, sprzeczności, brak ekonomiki i biblioteki,
zmiana założeń i niezależna ponowna ocena, abstencja oraz handoff do rzeczywistego QA.
