# Eksperyment adaptacyjny Luna 001

Aktualizacja po starcie przez właściciela: kampania zatrzymała się na Learning
z `campaign_reflection_evidence_not_in_context`. Dodano wiązanie dozwolonych
odwołań per raport w schemacie odpowiedzi. Dashboard udostępnia przygotowanie
ponowienia nieudanego etapu; nie wykonano go automatycznie. Koszt poprzedniej
próby pozostaje w księdze. Poniższe wartości zerowe i stan paused opisują
wcześniejszą kontrolę przygotowania, przed uruchomieniem przez właściciela.

Stan potwierdzony 2026-12-26: DEV na `http://localhost:8100`, workflow
**paused**, brak blokad uruchomienia według API. Nie uruchomiono żadnego zadania
tej kampanii i nie wykonano płatnego wywołania w ramach przygotowania.

## Cel i zakres

Sprawdzenie docelowej orkiestracji adaptacyjnej przy rzeczywistych odpowiedziach
modelu, legalnym bezpłatnym researchu i warunkowej produkcji prywatnego produktu.
Nie wybrano niszy, produktu, technologii ani ceny. Obowiązuje zatwierdzona
strategia globalnego rynku anglojęzycznego i użytkowych produktów cyfrowych.
Zmniejszony zakres eksperymentu nie zastępuje strategii 100 → 10 → 3.

Przygotowano trzy zadania bez utworzenia wpisów w kolejce:

1. Learning analizuje raporty ostatniej zatrzymanej kampanii Mock oraz ostatniej
   zakończonej kampanii integracyjnej Luna. Zachowuje oznaczenia symulacji i
   niepewności źródeł; rzeczywiste użycie modelu nie czyni ich dowodami sprzedaży.
2. Independent Reviewer niezależnie ocenia diagnozę Learninga. Jest to review
   doświadczeń, odrębne od pierwszej niezależnej oceny okazji biznesowej.
3. Manager planuje dalszą współpracę z otwartego celu. Otrzymuje diagnozę i
   review jako kontekst, bez aktywowania proponowanych zmian systemu.

Dalszy graf jest dynamiczny: do pięciu hipotez, jedna pogłębiona analiza,
badania kierowane lukami dowodowymi, analiza finansowa, niezależne pierwsze
oceny Managera i Reviewera oraz, jeśli dowody i zgody to uzasadnią, maksymalnie
jeden produkt. Dostępne są niezależne QA i najwyżej dwie rundy Creator ↔ Quality.
Planowanie powinno pozostawić zadania na przygotowanie treści oferty,
Performance oraz końcowe Learning/review. Nie jest to sztywna lista wymuszająca
produkcję lub sukces: brak dowodów, budżetu albo wymaganych zdolności uzasadnia
zakończenie bez produktu. Nie utworzono oferty ani publikacji.

## Limity i wycena

| Parametr | Wartość |
| --- | --- |
| Routing | TEST, wyłącznie `gpt-6-luna`, bez eskalacji |
| Proponowany limit | 2,00 PLN |
| Twardy limit kampanii | 0,43 USD |
| Limit pojedynczego zadania | 0,0215 USD |
| Liczba zadań API | maksymalnie 20, wliczając nieudane próby |
| Maksima użyte do wyceny | 65 536 tokenów wejścia i 16 384 wyjścia na zadanie |
| Domyślne wyjście zadań adaptacyjnych | 4096 tokenów, dodatkowo ograniczone trasą |
| Zewnętrzny research | maksymalnie 24 bezpłatne zapytania źródłowe |
| Produkty / poprawki | maksymalnie 1 produkt / 2 rundy |
| Konflikty | maksymalnie 3 rundy przed eskalacją |
| Ważność zgody i zakresu | 27.12.2026, 01:56 czasu polskiego (00:56 UTC) |

Oficjalne [dane modelu](https://developers.openai.com/api/docs/models/gpt-6-luna)
i [cennik](https://developers.openai.com/api/docs/pricing) sprawdzono 26.12.2026:
standardowe krótkie wejście 0,10 USD/mln tokenów, wyjście 0,50 USD/mln.
W rezerwacji przyjęto konserwatywnie 0,125 USD/mln wejścia, uwzględniając
możliwy zapis cache 30 min. Bez zakładania rabatów za odczyt cache:

`20 × (65 536 × 0,125 + 16 384 × 0,50) / 1 000 000 = 0,32768 USD`.

To górna wycena tokenów w przyjętych limitach, nie prognoza wartości produktu.
Pozostałe 0,10232 USD jest rezerwą do twardego limitu; nie zwiększa liczby
zadań ani limitów wejścia/wyjścia. Nie obejmuje płatnych narzędzi, których
nie dopuszczono w tym eksperymencie.

Ostatni dostępny [kurs NBP](https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json)
to 4,1542 PLN/USD z 23.12.2026. Przy tym kursie wycena tokenów wynosi około
1,36 PLN, a twardy limit 0,43 USD odpowiada około 1,79 PLN. Bankowy kurs i opłaty
mogą się różnić; technicznie egzekwowany jest limit w USD. Po wygaśnięciu
zakresu/kursu potrzebna będzie aktualna wycena i zgoda, nie automatyczne odnowienie.

## Gotowość, ograniczenia i zabezpieczenia

- Bezpłatne metadane API potwierdziły dostęp konta do `gpt-6-luna` (HTTP 200).
  Nie sprawdzano płatnej generacji. Runtime ma lokalnie przekazany klucz;
  dokumentacja i artefakty operacyjne go nie zawierają.
- API i worker mają stan healthy. Runtime LIVE został przygotowany dla startu
  z dashboardu; nie zastępuje to zgód na kampanię ani poszczególne zadania.
- Istniejące narzędzia HTML, XLSX, PDF, SVG, n8n, OpenSCAD, CadQuery i Blender
  są dostępne według lokalnej kontroli. Wybór produkcyjny musi nadal wynikać
  z wymagań i rzeczywistych możliwości adaptera. Brak dowolnego shella/kodu.
- Wizualna analiza AI nie jest aktywna w obecnej polityce. Wymaganego kryterium
  wizualnego nie wolno uznać za spełnione na podstawie samego poprawnego pliku.
  Brak takiej zdolności może zatrzymać produkt; nie jest pozorowany jako QA.
- Produkcja wymaga istniejącej osobnej zgody właściciela. Publikacja, reklamy,
  zakupy i automatyczna aktywacja instrukcji, routingu lub strategii są wykluczone.
- Każde płatne zadanie przechodzi istniejącą akceptację wykonania. Nie ma
  automatycznych płatnych ponowień, eskalacji do innych modeli ani zwalniania
  niepewnego kosztu. Niezależność pierwszych ocen biznesowych pozostaje zachowana.

## Stara kolejka i rzeczywisty stan zgód

Jedno stare zadanie Managera było queued, miało zero prób i nie miało
niepewnej rezerwacji. Zostało zatrzymane istniejącą akcją właściciela.
Poprzednich wyników i kosztów nie usunięto ani nie przeliczono na zero.
Historyczny wydatek systemu pozostaje **0,12606893 USD**.

W trakcie przygotowania właściciel zatwierdził budżet w dashboardzie
(26.12, 10:38 UTC) i podjął próbę startu. Poprzedni runtime Mock odrzucił
wykonanie przed utworzeniem zadania: `paid_execution_disabled`. Powstała
techniczna decyzja zatrzymania, również zatwierdzona przez właściciela.
Zachowano oba zdarzenia i zatwierdzony zakres bez modyfikowania zgody.

Po przygotowaniu runtime LIVE istniejący endpoint kontynuacji ustawił workflow
na **paused**, bez wykonania, odtwarzania wyników lub ponownego naliczania.
API zwraca przycisk **Uruchom kampanię** i pustą listę blokad.
Koszt i rezerwacje tej kampanii wynoszą zero. Nie ma aktywnych zadań,
niepewnych rezerwacji ani włączonych harmonogramów.

Globalny runtime cap wynosi **0,55606893 USD**: historyczny koszt systemu
0,12606893 USD + nowy limit kampanii 0,43 USD. Jest to konieczne, ponieważ
globalny limit jest porównywany ze skumulowanym wydatkiem. Nowa kampania
nadal ma osobny, niższy limit 0,43 USD; nie przyznano jej dodatkowych środków.

## Uruchomienie przez właściciela

1. Otwórz `http://localhost:8100` → **Procesy** →
   **Eksperyment adaptacyjny Luna 001**.
2. Przejrzyj zakres i ważność zatwierdzonego budżetu w **Decyzjach**.
   Zgoda budżetowa jest obecnie approved — nie utworzono drugiej kampanii.
3. Wybierz **Uruchom kampanię**, kiedy zdecydujesz o rozpoczęciu.
4. Zatwierdzaj wymagane wykonania zadań API w **Decyzjach**. Osobna bramka
   produkcyjna nadal obowiązuje. Wyniki i blokady są dostępne w szczegółach kampanii.
5. Jeśli zabraknie dowodów lub zostanie przekroczony limit, przejrzyj przyczynę.
   Kontynuacja nie odnawia budżetu, nie omija weta ani nie powtarza poprawnych etapów.

Identyfikatory do diagnostyki: workflow `996c265a-18d1-4663-a78b-da78ece76fc8`,
portfolio `5da3653e-e1a9-4dee-b6a9-bb0b36091d5a`, zgoda budżetowa
`ed8f3ad2-f5a4-4b23-87bf-49fa467ba8a8`.

## Wykonane sprawdzenia

Ruff dla zmienionego kodu; 7 celowanych testów lokalnych zaliczonych
(29 pominiętych przez selekcję), PostgreSQL `jarvis_test`, Mock. Obejmują
otwarty cel bez narzuconej niszy, raporty Learning z zachowaniem kohort,
ograniczenie produktu, przypięcie modelu i limitów, odzyskiwanie odrzuconego
admission oraz syntetyczny przebieg wszystkich dziewięciu ról.

Bezpłatny preflight tras dla dziewięciu ról; Learning zachowuje oba wybrane
raporty, po pominięciu opcjonalnych szczegółów historii: oszacowane wejście
64 261 tokenów, poniżej limitu 65 536. To kontrola konfiguracji i kontekstu,
nie test jakości rzeczywistej odpowiedzi modelu. Po wdrożeniu sprawdzono
health API/workera i rzeczywistą listę akcji kampanii z backendu.
Pełnej regresji i rzeczywistego przebiegu biznesowego nie wykonywano.
