# Przebieg kampanii i współpraca agentów

Stan: 2026-12-27, wdrożony w DEV na 8100. Schemat bazy bez zmian: `0009`.

## Stały proces

Kolejność ustala host w `app/process.py`. Agenci nie dodają ani nie przestawiają kroków.

```mermaid
flowchart TD
 N["niches: Market Research podaje kilka nisz"] --> S["Host: bezpłatne, ograniczone wyszukiwanie źródeł"]
 S --> R["research: porównanie nisz i wybór najlepszej"]
 R -- "nikt by za to nie zapłacił" --> N
 R --> F["finance: obliczenia na oznaczonych założeniach"]
 F --> M["manager: ocena"]
 F --> V["reviewer: niezależna ocena"]
 M --> O["order: zlecenie Managera dla Product Creatora"]
 V --> O
 O --> K["questions: Twórca pyta o niejasności, raz"]
 K -- "są pytania" --> OF["order-final: Manager odpowiada poprawionym zleceniem"]
 K -- "brak pytań" --> P
 OF --> P["product: rzeczywiste pliki"]
 P --> Q["quality: pomiary hosta i ocena zgodności"]
 Q -- "usterki" --> P
 Q --> A["acceptance: końcowa ocena Managera"]
 A -- "poprawki" --> P
 A --> L["learning: wnioski z tej kampanii"]
 L --> LV["learning_review: niezależna kontrola wniosków"]
 LV --> W["Właściciel decyduje o publikacji i wnioskach"]
```

- Nisze podane przez właściciela pomijają `niches`; gotowe zlecenie generowania pomija `order`
  i pytania. Inaczej host próbuje najwyżej trzech zestawów nisz.
- Runda pytań jest jedna i ma najwyżej trzy pytania. Odpowiedzią Managera jest pełne ostateczne
  zlecenie, więc ustalenie od razu trafia do pomiarów. Swobodnych rozmów agentów nie ma.
- Poprawki mają etapy `product-rN`, `quality-rN`, `acceptance-rN`. Limit
  `max_revision_rounds`: domyślnie i najwyżej **3**. Potem wygrywa sprawna wersja, którą Manager jako klient
  ocenił najwyżej (`appeal`, 1–10), Manager ocenia ją taką, jaka jest, i kampania się kończy. Zaległe uwagi są w `brief.open_issues`, a panel pokazuje
  „Produkt wadliwy”;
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
  wspólnym oglądaniem i Learningiem to 20–24 kroki; limit i wartość domyślna to 30.
- Wnioski trafiają do agentów następnych kampanii dopiero po pozytywnej kontroli Reviewera
  i zatwierdzeniu przez właściciela (Konfiguracja → Wnioski i rozwój). Bez sprzedaży dotyczą tylko przebiegu pracy.

## Wyszukiwanie źródeł

`app/niche_search.py` wykonuje krótkie zapytania do bezpłatnych, publicznych źródeł:
najwyżej 5 nisz (10, jeśli podał je właściciel), 50 zapytań i 8 minut. Źródło niedostępne
lub z limitem jest pomijane i nie wstrzymuje kampanii. Zapytania i ich wyniki pozostają
w zapisie kampanii (`brief.search`).

Pierwsze są serwisy z praktycznymi pytaniami (druk 3D, dom, stolarstwo, domowe sposoby). Host
odrzuca wynik, w którym słowa niszy nie występują blisko siebie (`on_topic`, licznik `off_topic`).
Market Research nie dostaje pamięci swoich dawnych pomysłów, tylko wnioski zatwierdzone przez
właściciela. Kartotekę zrobionych nisz prowadzi host (`past_niches`: wybrane nisze prawdziwych kampanii).
Agent jej nie dostaje; podobna propozycja odpada przed wyszukiwaniem.
Darmowe serwisy obejmują mało tematów, więc źródło wzmacnia niszę, ale jego brak jest ryzykiem.
O wyborze decyduje `purchase`: kupujący, okazja, cena, darmowy odpowiednik i powód zapłaty.
Host odrzuca niszę z oceną `same_or_worse` wobec darmowego odpowiednika i zespół szuka dalej. To osąd agenta, a nie dowód sprzedaży. Manager i Reviewer sprawdzają go osobno.
Nisz podanych przez właściciela ta zasada nie odrzuca. Dalej idą tylko wskazane źródła.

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
**Funkcje mierzone w pliku.** Dla każdej bryły Manager podaje w `checks.fits`, jakie prawdziwe
przedmioty część ma przyjąć i jaki mają wymiar: otwór przelotowy lub ślepy, szczelina, czop, ścianka.
Twórca wskazuje miejsce (`fit_locations`), a `app/design_geometry.py` mierzy je w gotowej siatce.
Zlecenie bryły bez takiej funkcji wraca do poprawy. Cięcie, które nic nie usuwa, odrzuca plik.
Zmierzona wartość i powód wracają do Twórcy automatycznie. To ogólna zasada, bez reguł dla
konkretnych produktów. Twórca podaje środek części (`center_mm`) albo relację (`attach`);
współrzędne liczy host. Otwór powstaje jako wycięcie w bloku, a poprawka podaje, o ile milimetrów
zmienić wymiar i gdzie naprawdę leżą części. Limit wymiarów nie zależy od obrócenia bryły.
Zlecenie, w którym otwór nie mieści się w limicie, wraca do Managera. Zlecenie musi zachować rodzaj
produktu wybranej niszy (część 3D nie zmieni się w dokument), a narzędzia dobiera host.

Kształty (`app/solid_shapes.py`): oprócz prostych brył Twórca ma do wyboru `rounded_box`,
`ellipsoid`, `extrude` (sylwetka, skręt, zwężenie), `revolve` (profil toczony), `hull`, `ring`
i `row`. Zaokrąglenia są opcją, nie regułą. Figurka lub ozdoba ma funkcję `stand`: host mierzy
płaską podstawę i kąt przewrócenia. Host nie podsuwa pomysłów: Manager z badań ustala, dlaczego
klient miałby wybrać tę część, Twórca sam wymyśla i porównuje różne formy, a Quality ocenia
wybraną. Cudzych postaci i marek nie wolno kopiować.
Pojedyncze bryły buduje OpenSCAD, a łączy je biblioteka Manifold (sekundy zamiast minut). Gdy jej
się nie uda, całość liczy sam OpenSCAD, do 10 minut. STEP robi CadQuery, tylko z prostych brył.
Blender dokłada cztery zdjęcia gotowego pliku. Awaria narzędzia oznacza darmową drugą próbę na tym
samym projekcie; dopiero potem płatną poprawkę. Etap tworzenia ma łącznie 30 minut, inne po 5.
Zlecone teksty, których Twórca nie napisał, host sam dopisuje do PDF i HTML. Przy części 3D odpowiedź bez bryły jest niemożliwa już w schemacie.
W profilu testowym tylko Twórca ma wysoki poziom namysłu (`role_reasoning_effort`). Namysł liczy
się do limitu odpowiedzi, dlatego Twórca potrzebuje 32768 tokenów; limit aktywuje właściciel.

Wspólne oglądanie: gdy powstanie pierwsza wersja części 3D, Quality, Manager (oczami klienta) i
Reviewer (oczami użytkownika) oglądają jednocześnie te same zdjęcia. Ich uwagi i zdjęcia wracają
do Twórcy, który dopracowuje **jeden** produkt. Każdą kolejną wersję sprawdza Quality i jeszcze raz
Manager jako klient: mówi, za co obcy wziąłby tę rzecz i czy kupujący chętnie by ją kupił. Ocenia obraz, nie brak dowodu na cenę.
Jeśli nie, produkt wraca do poprawki. Po wyczerpaniu limitu poprawek (bez zmian) kampania kończy
się, a wynik dostaje w panelu ocenę „Nie do sprzedaży” z powodem. Wynikiem jest
najładniejsza wersja, która przeszła kontrolę, a gdy żadna nie przeszła, najładniejsza ze sprawnym
plikiem. Przy równych ocenach zostaje wcześniejsza. Jej numer jest w uwagach, jeśli nie jest ostatnia.
Przy pierwszym projekcie Twórca widzi do dwóch zdjęć prawdziwych przedmiotów z Wikimedia Commons;
hasła układa Manager (`reference_queries`), a zdjęcie musi mieć w tytule co najmniej połowę słów hasła. Wikimedia wymaga kontaktu do
operatora: `JARVIS_PUBLIC_CONTACT` w `.env`. Bez niego system zdjęć nie szuka, a ich brak
niczego nie zatrzymuje. Obrazy włącza `config/vision_policy.json`; bez ważnej wyceny proces działa bez
nich. Host mierzy też, czy ściany nie są za cienkie do druku (`walls_printable`) i czy inna bryła
nie zasłania małego otworu na śrubę (`holes_reachable`). O wymiarach decyduje pomiar, zdjęcie
tylko o wyglądzie. Pomysł na bryłę podaje sposób budowy (`construction`: proste bryły, krzywe
albo rzeźba), a nie narzędzie. Istoty żywe i rośliny powstają jako rzeźba.

W poprawce Twórca zwraca tylko to, co zmienia. Resztę części i formy z `keep_forms` system bierze
bez zmian z poprzedniej wersji.

Bryła musi być jednym połączonym kawałkiem (`one_piece`). Gdy nie jest, Product Creator dostaje
w poprawce liczbę kawałków, ich położenie i odstępy zmierzone w pliku.
Manager zamawia tylko to, co opisuje `coordination.production`.

Manager i Reviewer otrzymują identyczny zamrożony pakiet i nie widzą wzajemnych ocen.

| Zakończenie | Znaczenie |
|---|---|
| succeeded | Końcowa akceptacja Managera; pliki czekają na decyzję właściciela |
| `no_supported_niche` | W trzech zestawach nisz nikt nie zapłaciłby zamiast wziąć coś darmowego |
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
zgodności, ale nie zmieniają procesu. Politykę procesu (`campaign-process-v15`) wersjonuje
`app/process_contracts.py`; jest nadrzędna wobec opisu współpracy w instrukcjach ról, których
nie aktywowano ponownie.
