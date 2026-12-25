# JARVIS Command OS — frontend

Aktualizacja: 2026-12-25. Wzorzec wizualny: dostarczony przez właściciela
`JARVIS_Command_OS_Wzorzec.html`. Odwzorowano go w istniejącym React/TypeScript;
nie osadzono demonstracyjnego skryptu ani danych prototypu. Na osobne polecenie
właściciela wykonano build (`tsc --noEmit` i Vite) oraz wdrożenie API/workera
na http://localhost:8100. Nie wykonano weryfikacji przeglądarkowej ani pełnej regresji.

## Nawigacja i układ

Pięć głównych kategorii: Centrum, Kampanie, Produkty, Decyzje, Konfiguracja.
Konfiguracja udostępnia research, zespół, modele/routing, instrukcje, finanse,
Learning, harmonogramy, dziennik i informacje o środowisku. Zachowano wszystkie
istniejące widoki i formularze; strzałka w nagłówku wraca do konfiguracji.
Na mniejszych ekranach panel boczny zwija się do ikon, a na telefonie do dolnej
nawigacji. Rozłączenie sesji pozostaje dostępne również w nagłówku.

Centrum zawiera kompaktowy pasek statystyk, mapę dziewięciu agentów wokół rdzenia
JARVIS, postęp researchu/analiz/produktów oraz boczną kolumnę z oczekującą decyzją,
ostatnimi zdarzeniami i rozwijanym stanem systemu. Sterowanie wybranym procesem
i niezależne rekomendacje Managera/Reviewera są w rozwijanym panelu pod lejkiem.
Pełna kolejka decyzji i historia pozostają w oddzielnych widokach.

Kliknięcie agenta otwiera istniejący modalny panel szczegółów: zadanie, instrukcje,
historia, wyniki i konfiguracja. Narzędzia/uprawnienia przeniesiono do zakładki
Konfiguracja. Zachowano wybór wersji instrukcji, kontrolę zadań i odnośnik do
zarządzania instrukcjami. Portfolio, podglądy, pliki, QA i akceptacje produktów
korzystają z istniejącego komponentu Products; zmieniono jedynie paletę otoczenia.

## Dane i animacje

- `GET /v1/command-center[?workflow_id=…]`: mapa, statusy, aktualny model/provider,
  statystyki, infrastruktura, postęp, zdarzenia i niezależne decyzje.
- `GET /v1/command-center/agents/{id}`: szczegóły agenta, instrukcje, wykonania i wyniki.
- Dotychczasowy klient `/v1/*`: rejestry, finanse, produkty, research, harmonogramy,
  zmiany polityk, kontrola jobów/workflow oraz decyzje właściciela.

Zachowano odpytywanie centrum co 2 sekundy. Ruch po krawędzi występuje wyłącznie
po nowym `agent.handoff` i wygasa po 5 sekundach; brak losowych zdarzeń, wzrostów
liczników i demonstracyjnej sprzedaży. Pierwszy odczyt, zmiana procesu i reconnect
nie odtwarzają animacji historii. Obok statycznego przewodnika relacji renderowane
są zaobserwowane krawędzie, również odwrotne przekazania i delegowanie.
Utrata połączenia zatrzymuje animacje i oznacza snapshot jako nieaktualny.
`prefers-reduced-motion` wyłącza animacje i przejścia.

Lejek wyświetla pola i cele `campaign` z istniejącego API, oddzielnie od wybranego
workflow. Identyfikator kampanii jest jawny; wyniki Mock nie zwiększają postępu
rzeczywistej kampanii. Nie dodano licznika sprzedaży ani fikcyjnych przychodów.
Koszt API nadal jest prezentowany w USD, zgodnie z kontraktem backendu.
Brak telemetrii n8n pozostaje oznaczony jako brak telemetrii.

## Granice zmian i odbiór

`command-os.css` jest ograniczony do `.command-shell`, czyli zalogowanej aplikacji.
Nie zmieniono formularza logowania, `login.css`, backendu, kontraktów API, tokenów,
kluczy idempotencji, uprawnień, budżetów ani zgód. Dotychczasowe operacje wymagające
właściciela zachowują `owner`/`busy` oraz weryfikację backendu. Nowa kampania w UI
nadal jawnie używa Mock Provider i zerowego budżetu; niczego nie uruchomiono.

Po implementacji wykonano osobno zlecony build i wdrożenie; usługi zgłosiły healthy.
Nie wykonano testów automatycznych interfejsu, audytu, pełnej regresji ani płatnego API.
Do późniejszego odbioru pozostają responsywność w przeglądarce,
nawigacja klawiaturą/modal, filtry mapy, przekazania po reconnect, kontrola procesów,
operacje właściciela, portfolio i rozróżnienie Mock/realnych danych.

## Podgląd produkcji w DEV

Przez istniejący endpoint `products/build` i kolejkę Mock przygotowano niezależny,
prywatny prototyp **Technical preview - Blender tray (Mock)**, widoczny po zalogowaniu
w kategorii Produkty. Zawiera rzeczywiste pliki STL, GLB, BLEND i PNG; oznaczenie Mock
dotyczy decyzji modelu. Pliki można oglądać i pobierać w istniejącym widoku produktu.
Lokalne kopie modelu i renderu są w ignorowanym `artifacts/dev-preview/`.
Nie wznowiono Pilota 001, nie zatwierdzono publikacji i nie zwiększono budżetu API.

## Dopracowanie UX/UI — 2026-12-25

Mapa używa wymiarów faktycznie wyświetlanych kart: połączenia biegną wolnymi
korytarzami, mają zaokrąglone narożniki i kończą się przy krawędziach agentów.
Zachowano kierunki przekazań, dotychczasowe zdarzenia i animacje wyłącznie nowych
handoffów. Na telefonie Manager i Reviewer są obok siebie. Nazwy agentów zawijają
się bez ucinania; oznaczenie Mock pozostaje jawne. Usunięto powtórzony podpis mapy,
a identyfikator kampanii przeniesiono do rozwijanych szczegółów.

Ujednolicono wyrównanie ikon/przycisków, focus klawiatury, odstępy, nagłówek mobilny,
zakładki i szczegóły. Dodano czytelne etykiety statusów i zdarzeń, dopasowanie renderu
do miniatury oraz przewijane długie tabele z nieruchomym nagłówkiem. Tabele zachowują
czytelne szerokości kolumn na telefonie. Nie zmieniono logowania ani kontraktów API.

Odbiór celowany w Chromium/Playwright obejmował istniejące dane DEV, nawigację,
mapę/listę, zakładki agenta, focus, Escape/powrót focusu oraz portfolio i podgląd STL.
Przy szerokościach 320, 390, 768, 1024, 1440 i 1920 px nie stwierdzono uciętych nazw
ani kolizji ścieżek z kartami. Przejrzano wizualnie zrzuty desktop/tablet/mobile;
sprawdzono pozostałe kategorie i widoki konfiguracji. Brak błędów JavaScript
w sprawdzonych przebiegach. Skrypty blokowały zapisy do `/v1/`; nie testowano mutacji
właściciela, nowych przekazań na żywo ani reconnect. To nie pełna regresja.

Build TypeScript/Vite i obrazu Docker wykonano do wdrożenia API/workera w DEV/8100.
Zachowano Mock, budżet 0 i wyłączone płatne wywołania. Bez migracji i kosztów API.
Lokalne zrzuty odbioru: `.tools/ui-polish/` (ignorowane przez Git).

## Uproszczenie widoków produktu — 2026-12-25

Usunięto powtarzane oznaczenia Mock/mock-v1 z centrum, list kampanii, portfolio i
aktywności. Tryb systemu pozostaje w konfiguracji; pochodzenie ocen, kampanii oraz
produktów w rozwijanych szczegółach, wraz z oryginalnymi wartościami API. Filtry
researchu nadal oddzielają wyniki rzeczywiste i testowe. Warstwa prezentacji skraca
wyłącznie nazwy testowe; nie zmienia zapisanych tytułów, wyników ani kontraktów.

Kampanie mają wyrównany do lewej tytuł i datę, osobną rozwijaną historię i tylko akcje
odpowiadające uprawnieniom/statusowi. Przed pierwszym startem pilota nie pokazujemy
zwykłego „Wznów”; bramki budżetowe i dedykowany launcher pozostają bez zmian.
Przyciski zamknięcia używają tej samej ikony SVG, wymiaru 34×34 i obramowania 1 px.
Komunikat błędu ma czytelny opis, a szczegóły pozostają rozwijane.

Build TypeScript/Vite/Docker zaliczony. Odczytowy przegląd Chromium na 1440 i 390 px:
centrum bez widocznych etykiet Mock, X szczegółów agenta i błędu wyśrodkowane
(przesunięcie środka SVG 0 px), zamykanie działa, brak niedostępnych przycisków
kampanii, historia dostępna, pochodzenie produktu zachowane. Brak błędów JavaScript
w sprawdzonym przebiegu i poziomego przepełnienia widoków mobilnych. Błąd komunikatu
wywołano lokalnym przechwyceniem odczytu, bez zmiany danych. Zrzuty `.tools/ui-final/`.
Wdrożenie DEV/8100 zachowuje MOCK, budżet API 0 i paid=false. Bez pełnej regresji,
uruchamiania kampanii, zmian backendu, logowania, uprawnień i akceptacji.

## Karty decyzji — 2026-12-25

Zakładka Decyzje prezentuje cel, zakres, limity kosztów PLN/USD, ograniczenia,
ryzyka/uwagi, dostępne rekomendacje agentów i termin ważności. Osobne opisy obejmują
kampanie, zadania AI, produkcję/akceptację produktów, instrukcje i rollback,
harmonogramy, eskalacje zespołu, ręczne działania Commerce oraz pilotaże,
aktywacje, wycofania ulepszeń i wnioski Learning. Nieznany typ ma zachowawczy opis
z jawnym brakiem danych, bez domyślnie przyznawanego zakresu.

Powiązane instrukcje, produkty, oferty, wnioski i oceny są pobierane wyłącznie
istniejącymi odczytowymi endpointami. Rekomendacje pochodzą z dostępnych zakończonych
zadań; nie są generowane ani zastępowane oceną UI. Brak danych i błędy odczytu są
jawne. Opisy ryzyk wynikające z rodzaju zgody są oznaczone jako „Ryzyka i uwagi”,
odrębnie od rekomendacji agentów. Teksty źródłowe pozostają w oryginalnym języku.

Kwoty oznaczają limit zgody, nie koszt poniesiony. PLN przeliczamy jedynie przy
kursie przypisanym do zgody/jej kampanii, z jawnymi buforami i informacją o wygasłej
wycenie. Brak kursu/kwoty to „Nie określono”, nigdy domyślne zero. Dla zatwierdzeń
bez wywołania modelu osobno opisano zerowy koszt samego zatwierdzenia i osobne
limity późniejszych zadań. Ręczne wydatki Commerce zachowują walutę źródłową.
JSON jest wyłącznie w zwiniętych szczegółach technicznych. Historia ładuje kolejne
karty po dziesięć, bez utraty pozycji. Przyciski, request decyzji, owner/busy/expiry
oraz autoryzacja backendu pozostają niezmienione; żadnej zgody nie zatwierdzono
ani nie odrzucono w ramach tej pracy.

Build TypeScript/Vite/Docker zaliczony. Celowany odczytowy odbiór Chromium 1440/390 px:
JSON domyślnie ukryty i dostępny po rozwinięciu, koszty w dwóch walutach, termin,
ładowanie historii i istniejące rekomendacje; brak błędów JS/odczytów i mobilnego
przepełnienia w sprawdzonym przebiegu. Lokalne zrzuty `.tools/decision-ui/`.
Wdrożenie DEV/8100 w MOCK, budżet 0, płatne wywołania wyłączone. Bez pełnej regresji,
zmian backendu i mechanizmów autoryzacji.
