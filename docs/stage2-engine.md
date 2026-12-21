# Silnik etapu 2

Migracja `0002` rozszerza schemat `0001` bez kasowania zadań, wyników, kosztów i audytu.
W istniejącej bazie zachowano 20 zadań etapu 1. Readiness wymaga aktualnej migracji.
`mock.echo`, nagłówki idempotencji i dotychczasowe endpointy pozostają zgodne.

## Rejestry i kontrakty

`agents` przechowuje role, dozwolone providery, jawne uprawnienia, allowlistę narzędzi,
limity i revision polityki. `prompt_versions` zawiera niezmienny tekst, autora zmiany
w audycie, wersję, uzasadnienie i hash. Trigger PostgreSQL odrzuca UPDATE/DELETE wersji.
Nowa wersja jest kandydatem; aktywacja lub rollback to atomowa, zatwierdzana zmiana
wskaźnika. Stare równoległe wnioski wykrywa `prompt_revision`.

`model_routes` wybiera provider/model według roli, poziomu złożoności, ceny, limitu
tokenów, ważności cennika i priorytetu. Model IDs są danymi w `config/models.json`
i edytowalnym rejestrze, nie warunkami zakodowanymi w implementacji agentów.
Instrukcja, routing, ceny i polityka są przypięte w `jobs.execution_snapshot`;
run zapisuje również rzeczywisty model z odpowiedzi. Wyłączenie/zmiana modelu lub
odwołanie polityki blokuje oczekujące nieaktualne wykonania.

## Budżet i awarie

Każda próba posiada rezerwację w `budget_reservations`. Blokady kont `agent:…`, `job:…`
i `system` pobierane są w stałej kolejności. Sprawdzenie i zwiększenie held są atomowe.
Koszt zadania obejmuje sumę jego prób, a nie osobny odnawiany limit dla każdego retry.
Kwoty są Decimal/Numeric, waluta USD. Istniejące koszty PLN z etapu 1 pozostają osobne.

Estymacja rezerwuje górną granicę wejścia i wyjścia, z limitem bajtów UTF-8 i narzutem
protokołu; cennik standardowy jest przypięty i wygasa. Rozliczenie używa rzeczywistych
input/output/cached/reasoning tokens. Jest to koszt wyliczony z usage i cennika, nie
potwierdzenie późniejszej faktury, opłat banku czy zmiany kursu. Dodatkowe narzędzia
płatne, obrazy i długie konteksty wymagają osobnej zweryfikowanej wyceny.

Przed siecią commitowany jest `call_started`. Awaria/timeout/HTTP 5xx lub utrata
wyniku po tym punkcie może oznaczać naliczony koszt: rezerwacja pozostaje held/uncertain,
koszt ma null, job kończy się bez automatycznego retry. Właściciel uzgadnia koszt z
dowodem przez `/v1/budget-reservations/{run_id}/reconcile`. Znane odmowy HTTP przed
wykonaniem zwalniają rezerwację. 429 rate-limit może planować ograniczone retry;
błędy quota, odmowa modelu i niepełny wynik nie są ślepo ponawiane.

Przekroczenie estymacji jest rejestrowane w pełnej wysokości i blokuje konta, zamiast
ukrywać koszt. Fencing próby i receipt nadal chronią efekt lokalny. Zewnętrznego API
nie nazywamy exactly-once. Ponowienie po niepewnym koszcie wymaga uzgodnienia.

Plan 500 PLN nie zasila kont. Izolowane LIVE wymaga świeżego FX, limitu USD, 10% buforu
FX, jawnego przełącznika, klucza i zatwierdzonego snapshotu. Zwykły worker MOCK nie
pobiera płatnych zadań. SDK ma `max_retries=0`, stały endpoint HTTPS, `store=False`,
wyłączone automatyczne obcinanie wejścia i walidację structured outputs.

## Autoryzacja

Bearer caller może czytać i zlecać ograniczone zadania; nie może zmieniać polityk,
cen, limitów, instrukcji ani zatwierdzać decyzji. Wymaga to osobnego X-Owner-Token.
Token właściciela nie jest przekazywany do workera/n8n. Modele nie mają narzędzi do
administracji, sieci arbitralnego URL, shella, sekretów ani nieograniczonej delegacji.
Narzędzia finansów, plików i wyników mają typowane wejścia i wymagają przypisanych praw.
Odwołanie polityki jest sprawdzane przed wykonaniem i przed zapisaniem efektu.

Approval ma status pending/approved/rejected/expired, termin, zakres i audyt. Płatna
zgoda obejmuje hash wejścia, model, instrukcję, stawki i limit. Aktywacja Learning
wymaga również niezależnego review i rzeczywistej zaliczonej ewaluacji. Stary wniosek,
wygasła zgoda i ponowne użycie decyzji nie nadają nowych uprawnień.

Testy używają wyłącznie izolowanego `jarvis_test`. Reset schematu w fixture jest
zablokowany dla innych nazw. Downgrade z istniejącymi danymi etapu 2 jest świadomie
zablokowany; rollback instrukcji działa niezależnie, a odtworzenie bazy wymaga backupu.
