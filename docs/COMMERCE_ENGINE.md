# Commerce Engine

**Zmiana P0 w kodzie, jeszcze niewdrożona:** praca nad ofertą i wynikami dziedziczy
kampanię z artefaktu. Zgoda ręcznego wydatku rezerwuje jej wspólne konto USD według
przypiętego konserwatywnego kursu właściciela. Potwierdzenie rozlicza koszt raz;
przekroczenie blokuje konto. Nierozliczona rezerwacja nie znika po wygaśnięciu zgody.
Owner-only `POST /v1/commerce/publications/{id}/reconcile` przyjmuje `outcome`
(`not_executed` albo `failed_action`), `actual_manual_spend` w walucie intentu i
`provenance_note`. Dla niewykonanej akcji koszt musi być zero. Nie jest to potwierdzenie
publikacji ani zgoda na automatyczne wydatki. Oferty samodzielne/historyczne bez kampanii
zachowują poprzedni zakres, bez fikcyjnej rezerwacji wstecz. [MASTERMIND](MASTERMIND.md).

Wdrożono w DEV/8100 **2026-12-24**, schemat `0007`, po backupie i odtworzeniu na
izolowanej bazie `test-db`. Kontrola migracji, zgodności ORM, zachowania danych,
build runtime, Ruff i odczytowe HTTP/auth przeszły. Pełnej regresji ani funkcjonalnego
cyklu ofert/publikacji/sprzedaży nie uruchamiano. Mock, płatne wywołania wyłączone,
UX/UI bez zmian. Dowody i ograniczenia: [MASTERMIND](MASTERMIND.md).

## Zakres

Silnik przygotowuje rzeczywiste, wersjonowane oferty i paczki ZIP dla użytkowych modeli
3D, szablonów, dokumentów, grafik, fotografii i automatyzacji. Porównuje dopuszczone
platformy, proponuje cenę, przygotowuje tekst oferty, anglojęzyczny marketing, metadane,
licencję i istniejące pliki produktu. Nie generuje fikcyjnych klientów, opinii ani wyników.

Adaptery Etsy, Gumroad i Payhip działają **lokalnie**. Mają własne formaty szkiców,
ograniczenia i walidację pochodzenia ręcznych potwierdzeń. Nie mają skonfigurowanych
kont, transportu publikacji, transportu odczytu sprzedaży ani automatycznego OAuth.
Nie wystarczy wpisać nazwy platformy lub klucza, aby uznać integrację za aktywną.
`GET /v1/commerce/platforms` pokazuje oddzielnie dostępny adapter szkiców,
`connected=false`, `automatic_publication=false` i niezaimplementowane transporty.
Publiczne źródła zweryfikowano przy przygotowaniu konfiguracji; nie sprawdzano kont.

## Platformy i polityki

`config/commerce_platforms.json` wersjonuje źródła, ograniczenia i referencje kosztowe.
Referencje są niekompletne i wygasają; nie zastępują profilu faktycznych opłat konta.

| Platforma | Zweryfikowany zakres dokumentacji | Ograniczenia przygotowania |
| --- | --- | --- |
| Etsy | API ofert wymaga aplikacji i OAuth; podstawowe opłaty 0,20 USD za wystawienie i 6,5% transakcji | Dodatkowe opłaty zależą od kraju i kanału. Pliki cyfrowe: do 5 plików po 20 MB; wymagane prawa, oryginalność, poprawne przedstawienie produktu, ustawienia sklepu i taxonomy |
| Gumroad | Dokumentuje API i różne stawki sprzedaży bezpośredniej oraz Discover | Zakres konkretnych operacji API wymaga osobnego przeglądu integracji. Referencje opłat rozdzielają kanał, procesor i możliwe stawki konta; nie zakładają darmowej obsługi płatności |
| Payhip | Publiczne API opisuje kupony i klucze licencyjne; plan bez abonamentu ma 5% prowizji plus opłaty procesora | Przygotowanie produktu do ręcznego wystawienia; nie deklarujemy publicznego API publikacji lub sprzedaży. Obowiązują warunki platformy i operatora płatności |

Źródła pierwotne:

- Etsy: [opłaty](https://www.etsy.com/legal/fees/),
  [oryginalność i zasady twórczości](https://www.etsy.com/legal/creativity/),
  [API ofert](https://developers.etsy.com/documentation/tutorials/listings/),
  [pliki cyfrowe](https://help.etsy.com/hc/en-us/articles/115015628347-How-to-Manage-Your-Digital-Listings).
- Gumroad: [API](https://gumroad.com/api), [cennik](https://gumroad.com/pricing),
  [szczegóły opłat i procesorów](https://gumroad.com/help/article/66-gumroads-fees).
- Payhip: [API](https://payhip.com/api-reference), [cennik](https://payhip.com/pricing),
  [warunki](https://payhip.com/terms),
  [niedozwolone produkty](https://help.payhip.com/article/205-what-products-are-not-allowed-on-payhip).

Katalog nie stanowi automatycznej oceny zgodności prawnej. Właściciel potwierdza prawa,
licencję, ujawnienie użycia AI oraz właściwe warunki konta, podatków i dostawy.
Nie stosujemy nieudokumentowanych endpointów ani obejścia ograniczeń platform.

## Wybór platformy, ceny i wersje

`OfferCreate` wskazuje artefakt, kategorię, cel produktu, odbiorcę, prawa, licencję,
ujawnienie AI, źródła i ograniczony zbiór cen kandydackich. Silnik sam wybiera platformę
według zgodności kategorii, ograniczeń plików, kompletności ekonomiki i kosztów wejścia.
Ranking ujawnia podstawę wyboru; nie szacuje zasięgu, popytu ani sprzedaży bez danych.
Referencja braku opłaty za wystawienie może rozstrzygać remis szkiców; nie zastępuje
aktualnych kosztów konta i nie aktywuje platformy.

Do propozycji ceny potrzebny jest jawny, sprawdzony przez właściciela `FeeProfile`:
waluta, łączna stawka transakcyjna, opłata stała, wejściowa, przypisana część abonamentu,
zakres konta/kraju/kanału, źródła i ważność do 31 dni. Profil uwzględnia procesor,
reklamy i opłaty regulacyjne, jeśli mają zastosowanie. Nie ma domyślnego zerowania
nieznanych prowizji, podatków lub kosztów pracy.

Obliczenia korzystają z istniejącego `calculate_finance`: marża, koszt stały i próg
rentowności. Proponowana cena to najniższa z podanych, która ma dodatnią marżę i spełnia
cel marżowy. Wyliczany jest także warunkowy poziom minimalny. Przy brakach cena pozostaje
nieustalona. Wspierane USD/EUR/PLN/GBP mają dwa miejsca ceny detalicznej; nie ma implicit FX.
Prowizje liczone od ceny brutto i rezerwa na zwroty są założeniem modelu, nie wynikiem sprzedaży.

`CommerceOffer` to niezmienny snapshot: artefakt i hashe plików, teksty, ekonomika,
platforma, wersja adaptera, hash polityki i poprzednia wersja. Wersje są odrębne dla
produktu i platformy, z blokadą transakcyjną i idempotencją tworzenia. Zmiana tekstu,
ceny lub warunków wymaga nowej wersji. Stare zgody nie autoryzują nowszej oferty.

## Agenci i materiały

Kontroler admission korzysta z istniejącego rejestru, routingu, budżetów i kolejki:

1. Financial Analyst i Marketing analizują ofertę; Marketing otrzymuje fakty o plikach,
   warunki, odbiorcę i ograniczenia twierdzeń.
2. Po sukcesie obu zadań Manager oraz Independent Reviewer dostają identyczny,
   zamrożony pakiet. Żaden nie widzi pierwszej decyzji drugiego.
3. Rozbieżność, blokery lub nierozstrzygnięte twierdzenia zatrzymują dopuszczenie do
   publikacji. Potrzebna jest poprawiona wersja; nie ma automatycznych pętli poprawek.

To maksymalnie 4 zadania na wersję, deadline 24 h i jedna próba na zadanie. Worker
sam przesuwa rozpoczętą analizę przez dwa etapy; nie tworzy następnych wersji ani zgód.
Domyślnie Mock/0 USD. Wybór OpenAI jedynie korzysta z dotychczasowej wyceny i osobnych
zgód zadań; nie omija trybu LIVE, blokady płatnych wywołań ani rezerwacji budżetu.
Sama implementacja nie uruchamia tych zadań.

Paczka ZIP zawiera `listing.json`, `listing.md`, `marketing.md`, `pricing.json`,
`license.txt`, instrukcje i istniejące pliki produktu. Sprawdzane są nazwy, rozmiary
i hashe; limit eksportu wynosi 64 MiB. Nie powstaje drugi magazyn produktów.
Wynik Marketing Agenta może być dołączony jako osobna, oznaczona propozycja analizy;
nie podmienia samodzielnie zatwierdzonego snapshotu ani materiałów oferty.

## Publikacja i wydatki

Publikacja automatyczna jest niedostępna. Działa kontrolowany proces przygotowania
**ręcznej** publikacji, aktualizacji i wycofania:

- Publikacja wymaga produktu poza Mock, aktualnej akceptacji produktu i Quality,
  kompletnej ceny, ważnych opłat/polityki oraz pozytywnych rzeczywistych ocen obu agentów.
  Mock pozostaje przygotowaniem, a nie dowodem gotowości do sprzedaży.
- Właściciel inicjuje intent z kontem, akcją, wersją oferty, limitem ręcznego wydatku
  w jej walucie i potwierdzeniem przeglądu warunków/praw. Istniejący Approval Engine
  obsługuje zgodę, odrzucenie i wygaśnięcie. Intenty są ograniczone i idempotentne.
- Zgoda dotyczy dokładnego snapshotu i limitu; nie rezerwuje systemowego budżetu API,
  nie wykonuje wydatku, reklamy, zakupu, uploadu ani innej operacji zewnętrznej.
  To upoważnienie do oznaczonego działania właściciela, nie transport płatniczy.
- Dopiero po zgodzie można pobrać pakiet oznaczony jej identyfikatorem. Właściciel
  wykonuje działanie na platformie i zapisuje czas, zewnętrzny ID, URL i koszt.
  Czas musi mieścić się w oknie zatwierdzenia, koszt w limicie, URL w obsługiwanej domenie.
  Wynik to `owner_reported_live` albo `owner_reported_withdrawn`, nigdy potwierdzenie API.
- Aktualizacja i wycofanie wskazują istniejącą publikację i jej zewnętrzny produkt.
  Wycofanie starej, wcześniej wycenionej oferty nie wymaga nowych dodatnich prognoz
  ani świeżych prowizji. Historia pozostaje zachowana.

Prawdziwy transport publikacji lub wydatków musi w kolejnym etapie dołączyć istniejący
Budget Manager, aktualny FX i limit pilotażu, outbox, fencing, autoryzację platformy
i uzgadnianie niepewnego efektu. Nie deklarujemy tych mechanizmów jako wdrożonej integracji.
Nie ponawiamy płatnej publikacji, ponieważ obecna wersja w ogóle jej nie wykonuje.

## Sprzedaż, Performance i Learning

Obsługiwany jest import kanonicznego raportu właściciela, a nie niepodłączony konektor.
Raport wymaga powiązania z ręcznie zgłoszoną publikacją rzeczywistego produktu, ID raportu,
okresu UTC, waluty, liczby zamówień, przychodu, opłat, zwrotów, innych kosztów i źródła.
Widoki są opcjonalne: bez porównywalnego licznika konwersja pozostaje nieznana.
Zwroty mogą przewyższać przychód okresu, co ujawnia ujemny wynik zamiast go ukrywać.

Raporty są niezmienne. Powtórzenie nie nalicza ponownie danych, sprzeczna treść odrzuca
duplikat, a wspólna blokada konta/platformy/produktu odrzuca nakładające się okresy,
również między wersjami ofert. Importuje się delty okresów, nie kolejne kumulacyjne
liczniki. Nie sumuje się różnych walut i nie prognozuje przychodów z popularności.

`SourceObservation` przechowuje pojedynczy kanoniczny `commerce_outcome`; SharedExperience
zapisuje wyłącznie odnośnik. Metryki wykorzystują istniejący `performance_metrics`,
a brakujące widoki mają osobną obsługę. Wynik finansowy odnosi się tylko do zadeklarowanych
kosztów. Limit odczytu 1000 raportów jest jawny; przekroczenie oznacza niepełną agregację.

Performance oraz Learning mogą analizować te źródła przez istniejącą kolejkę. Learning
otrzymuje także zbiorczy kontekst `learning_analysis.commerce`, rozdzielony od symulacji.
Raport jest oświadczeniem właściciela, bez niezależnej weryfikacji platformy lub dowodu
przyczynowej poprawy. Nie zastępuje pomiarów baseline/candidate wymaganych do aktywacji
ulepszeń. Niezależny Reviewer, zgody na zmiany strategiczne, wersje i rollback pozostają
w istniejących mechanizmach; Commerce nie zmienia promptów, uprawnień ani limitów.

## API

Wszystkie endpointy dziedziczą autoryzację `/v1`. Operacje zmieniające stan i paczka
z upoważnieniem wymagają dodatkowego tokena właściciela.

| Endpoint | Zakres |
| --- | --- |
| `GET /v1/commerce/platforms` | Profile, źródła, ograniczenia i faktyczne statusy |
| `POST /v1/commerce/offers` | Oferta i wybór platformy; nagłówek Idempotency-Key |
| `GET /v1/commerce/offers` | Lista ofert |
| `GET /v1/commerce/offers/{id}` | Snapshot, zadania, decyzje, publikacje i wyniki |
| `POST /v1/commerce/offers/{id}/coordinate` | Rozpoczęcie ograniczonej analizy agentów |
| `GET /v1/commerce/offers/{id}/package` | Paczka szkicu, bez prawa publikacji |
| `POST /v1/commerce/offers/{id}/publications` | Wniosek o zgodę na ręczne działanie; Idempotency-Key |
| `GET /v1/commerce/publications/{id}/package` | Paczka po sprawdzeniu zgody |
| `POST /v1/commerce/publications/{id}/receipt` | Oświadczenie o wykonanym ręcznym działaniu |
| `POST /v1/commerce/sales/import` | Raport sprzedaży właściciela |
| `POST /v1/commerce/offers/{id}/performance` | Analiza danych przez Performance i Learning |

## Dalszy rozwój

Po ograniczonej kontroli wdrożenia pozostaje uzgodniona walidacja funkcjonalna,
konkurencji transakcji, cen, uprawnień i kolejki. Następnie rzeczywiste autoryzacje platform,
zatwierdzony zakres API, pełna rezerwacja kosztu/outbox i ograniczony konektor wyników.
Weryfikacja konkretnych operacji Gumroad i zakresów kont pozostaje przed implementacją
transportu; Payhip nie otrzyma nieudokumentowanej automatyzacji publikacji.
UX/UI i pełna regresja pozostają na końcu.

## Zmiana analizy wyników — kod przed walidacją i wdrożeniem

Endpoint performance zachowuje listowy wynik jobów i dodaje feedback_id. Learning
uruchamia się po Performance, a osobny Reviewer po Learning. Trace raportu obejmuje
decyzje/wersje produktu/QA/koszty; commerce_source_id pozwala użyć tej samej obserwacji
w eksperymencie Learning bez drugiego importu metryk. Brak danych nie daje potwierdzonego
zysku ani poprawy strategii. Zgody na wydatki i publikację pozostają obowiązkowe.
Nie uruchomiono tej ścieżki, testów, buildów ani API. [Szczegóły](LEARNING_LOOP.md).
