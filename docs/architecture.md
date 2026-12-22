# Architektura etapu 1

Opis historycznej infrastruktury. Aktualne rozszerzenie korzysta z tej samej kolejki
i PostgreSQL: [adaptacyjna współpraca](agent-collaboration.md) oraz
[struktura projektu](PROJECT_STRUCTURE.md). Schemat współpracy wymaga migracji `0005`.

```mermaid
flowchart LR
    Owner[Właściciel / lokalny klient] -->|Bearer token, 8100| API[FastAPI]
    API -->|enqueue + audyt w transakcji| DB[(PostgreSQL: jarvis)]
    Worker[Worker: niezależny proces] -->|SKIP LOCKED + dzierżawa| DB
    Worker --> Child[Ograniczony czasowo proces MockProvider]
    Worker -->|fenced finalize: wynik + receipt + koszt + audyt| DB
    Owner -->|5688| N8N[n8n: harmonogram nieaktywny]
    N8N --> NDB[(PostgreSQL: n8n, oddzielna rola)]
    N8N -.->|przyszły health schedule| API
```

Jeden PostgreSQL obsługuje dwie bazy i dwie role bez superusera (`jarvis`, `n8n`).
Rola bootstrap `postgres` służy wyłącznie inicjalizacji/administracji. Publiczny dostęp
do obu baz jest odebrany. Baza nie ma mapowania portu hosta. Sieć `private` jest internal:
worker i PostgreSQL nie mają trasy do internetu. API i n8n są dodatkowo w sieci `local`,
ponieważ publikacja portów na hoście wymaga sieci z mostem. Ich porty są związane tylko
z loopback. Blokada płatnych wywołań wynika z walidacji MOCK, braku providera sieciowego,
SDK i kluczy API; samo API i n8n mogą mieć ruch wychodzący.

## Kolejka

1. API waliduje wyłącznie kontrakt `mock.echo`, zapisuje job oraz audit w jednej transakcji.
2. Unikalny klucz idempotencji serializuje równoczesne żądania. Skrót kanonicznego body
   wykrywa konflikt ponownego użycia klucza. Jest to mechanizm funkcjonalny deduplikacji.
3. Worker zajmuje dostępny job poprzez `SELECT … FOR UPDATE SKIP LOCKED`, ustawia
   dzierżawę i tworzy `run` atomowo. Nie utrzymuje transakcji podczas wykonania providera.
4. Osobny proces wykonawczy ma twardy deadline. Timeout obejmuje rozruch i jest egzekwowany
   terminate/kill. Rodzic odświeża heartbeat także podczas oczekiwania na wynik.
5. Finalize blokuje job i porównuje `active_run_id`, status i dzierżawę. Stara próba
   po timeout/utracie dzierżawy nie zapisze wyniku ani efektu.
6. Sukces zapisuje jeden `effect_receipt` na job, wynik, run, audyt i koszt w jednej
   transakcji. Awaria commita wycofuje cały zapis; ponowny finalize nie powiela efektu.
7. Porażka planuje retry z backoff 1, 2, 4… maks. 30 sekund, do `max_attempts`.
   Reaper odzyskuje wygasłe dzierżawy (również z `SKIP LOCKED`), oznacza run błędem
   `lease_expired` i planuje następną próbę. Ostatnia nieudana próba kończy job jako failed.

Statusy: `queued → running → succeeded` lub `running → retrying → running`; po
wyczerpaniu prób `failed`. Dzierżawa = timeout + 10 sekund marginesu (konfigurowalny).
Nie jest odnawiana bez końca. Po SIGTERM worker kończy aktualną, ograniczoną czasowo
pracę; Compose daje 315 sekund. Po SIGKILL odzyskanie następuje po wygaśnięciu dzierżawy.

Gwarancja: at-least-once computation z jednym zatwierdzonym **lokalnym efektem** na job.
Przy zwykłej konkurencji tylko jeden worker zajmuje job. Nie deklarujemy exactly-once
dla przyszłych zewnętrznych usług: potrzebują własnego klucza idempotencji oraz outboxa
lub uzgadniania stanu. Mock nie ma skutków zewnętrznych; samo obliczenie może się powtórzyć.

## Pamięć i audyt

Minimalne tabele: `jobs`, `runs`, `effect_receipts`, `cost_entries`, `audit_events`.
Run rejestruje provider, model, `instruction_version=infra-v1`, próby i czasy. Koszt MOCK
jest dokładnie 0 PLN (również ograniczenie CHECK w bazie). Zużycie tokenów przy sukcesie
wynosi 0; nieudane próby mają pusty obiekt usage. Brak baz dla niezaimplementowanych agentów.
Audyt jest trwałą historią aplikacyjną; administrator bazy może go zmienić — nie jest WORM.

`Settings` dopuszcza wyłącznie MOCK / mock / mock-v1 i budżet 0. `AIProvider` to kontrakt
rozszerzeń; nie ma SDK ani implementacji sieciowej. Routing realnych modeli, rezerwacje
budżetowe i akceptacje pojawią się w etapie 2, przed jakimkolwiek płatnym wywołaniem.

## Gotowość i izolacja

Liveness nie wymaga bazy. Readiness sprawdza połączenie, wersję migracji i tabelę jobs.
Health workera sprawdza heartbeat (30 s) oraz bazę. Docker restart policy odtwarza
zakończony proces, ale sam status unhealthy nie restartuje kontenera — wymaga reakcji
operatora. Worker po błędzie DB próbuje ponownie, bez uznawania zadania za zakończone.

Testy używają osobnej sieci i bazy `jarvis_test` z tmpfs, bez portów hosta.
GitHub Actions uruchamia rzeczywisty PostgreSQL. DEV app pracuje jako UID 10001,
z read-only filesystem, tmpfs, bez capabilities i bez Docker socket. n8n nie dostaje
sekretu API JARVIS; przykładowy harmonogram sprawdza tylko publiczny endpoint readiness.
