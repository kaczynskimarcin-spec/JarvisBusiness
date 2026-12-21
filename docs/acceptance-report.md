# Raport akceptacyjny etapu 1 — 2026-12-21

Status: infrastruktura DEV ukończona i sprawdzona w rzeczywistych kontenerach.
Właściwi agenci biznesowi nie są zaimplementowani. Koszt API: **0,00 zł**.

## Wyniki

| Weryfikacja | Wynik |
|---|---|
| Testy lokalne Windows/Python 3.12.10 bez integracji | 22 passed |
| Pełne testy Linux/Docker z rzeczywistym PostgreSQL | 30 passed, 18.63 s, bez ostrzeżeń |
| Ruff check + format | zaliczone |
| Windows `scripts/start.ps1 -Test` | kod wyjścia 0, wszystkie usługi healthy |
| GitHub Actions — lint, 30 testów, Compose i budowa runtime | success |
| Pełny smoke z API i oddzielnymi workerami | 11/11 sprawdzeń zaliczonych |
| Specyfikacja źródłowa vs kopia w docs | identyczne bajtowo (porównanie hashy) |
| Sekrety w plikach przygotowanych do commitów | nie wykryto lokalnych sekretów; .env ignorowany |

Pierwsze pełne testy wykazały brak tokena external runner n8n i brak publikacji portów
z sieci internal. Poprawiono konfigurację i ponowiono uruchomienie. Ostrzeżenia klienta
HTTP testów oraz konfiguracji Alembic usunięto; pełna seria zakończyła się bez ostrzeżeń.

## Test całego stosu

Wykonano `python scripts/smoke.py` 21 grudnia 2026, 12:41:12–12:43:46 czasu Europe/Warsaw.
Surowy lokalny raport: `artifacts/smoke.json`. Sprawdzenia:

1. Readiness API z rzeczywistą bazą PostgreSQL.
2. `alembic check`: brak rozbieżności schematu i modeli.
3. UI n8n, gotowość jego bazy i połączenie n8n → API wewnątrz Docker.
4. Utworzenie joba przez API, wykonanie przez niezależny worker, odczyt wyniku,
   ponowienie tego samego requestu bez utworzenia nowego joba.
5. Dwa kontenery workerów wykonały 16 jobów: po jednej próbie na job, bez duplikatów.
   Potwierdzono dwa różne worker_id w historii wykonań.
6. Kontrolowany błąd providera: retry, a potem sukces w drugiej próbie.
7. Twardy timeout procesu i zakończenie joba po wyczerpaniu dwóch prób.
8. SIGKILL kontenera workera: odzyskanie wygasłej dzierżawy, kolejna próba zakończona sukcesem.
9. Import workflow `JarvisHealth0001`; w bazie n8n potwierdzono `active=false`.
10. `docker compose down` i ponowne `up`: job, jego wynik, jedna historia wykonania
    oraz nieaktywny workflow przetrwały odtworzenie kontenerów i sieci.
11. Suma kosztów 0 PLN i brak powielonych lokalnych efektów.

Stan bazy po scenariuszach: **20 jobów, 19 succeeded, 1 failed**, 23 próby,
23 wpisy kosztowe o sumie 0, 19 zatwierdzonych efektów. Jeden failed jest zamierzonym
wynikiem testu timeoutu, a nie usterką infrastruktury.
Przykładowy zachowany job: `30fd01e9-d026-4ed7-80ba-e7e14ee0df74`.

Testy integracyjne dodatkowo sprawdziły równoległe claimy 24 jobów, równoczesne żądania
z tym samym kluczem, konflikt HTTP 409, backoff, fencing starej próby, powtórzenie finalize,
atomowy rollback zapisu efektu oraz migrację upgrade/downgrade/upgrade na pustej bazie.

## Uruchomione usługi

| Usługa | Stan końcowy | Dostęp |
|---|---|---|
| API | healthy | http://localhost:8100/docs |
| Worker | healthy, 1 kontener po zakończeniu smoke | kolejka PostgreSQL |
| PostgreSQL | healthy, osobne bazy jarvis i n8n | bez portu hosta |
| n8n 3.6.8 | healthy | http://localhost:5688 |
| Migrator | exited 0 — oczekiwane | Alembic revision 0001 |
| Test PostgreSQL | zatrzymany — oczekiwane | izolowana baza tmpfs |

ResolveAI pozostał nietknięty. Po teście jego n8n i PostgreSQL nadal działały healthy,
na niezmienionych portach 5678 i 5432, z ciągłym uptime wynoszącym osiem dni.

## Repozytorium i CI

Docelowe, początkowo puste repozytorium było publiczne; przed pierwszym pushem ustawiono
je jako prywatne i potwierdzono widoczność przez niezależny odczyt GitHub connectora.
[Repozytorium prywatne](https://github.com/kaczynskimarcin-spec/JarvisBusiness).

Logiczne commity implementacji:

- `4f107b4` — audyt środowiska i granice etapu.
- `62d3881` — infrastruktura, kolejka, worker, migracje i testy.
- `e9172b8bcb7e2ea8ab5acfe105e9e12ecd408f05` — dokumentacja i CI.

[Pierwszy zaliczony przebieg GitHub Actions](https://github.com/kaczynskimarcin-spec/JarvisBusiness/actions/runs/50792859837)
sprawdza commit `e9172b8`. Kolejny commit dodaje ten raport; aktualny identyfikator końcowy:
`git rev-parse HEAD`. Pełny SHA jest również podawany w końcowej odpowiedzi.

GitHub CLI nie był zainstalowany. Odczyty wykonano connectorami GitHub, zmianę widoczności
przez REST z istniejącą autoryzacją Git Credential Manager, a commity i push przez Git.
Nie instalowano dodatkowego CLI ani nie wyświetlano tokena.

## Wersje obrazów faktycznie użytych

- Python: `3.12.12-slim-bookworm`, digest
  `sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c`.
- PostgreSQL: `18.7-bookworm`, digest
  `sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0`.
- n8n: `3.6.8`, digest
  `sha256:e58f2e66fe8f22ddc13445a3eb7bdbb9417e68fb24565fd680b1db87767ede04`.

Dokładne wersje Pythonowych zależności i hashe zawierają `requirements*.txt`.
Struktura projektu i odtworzenie środowiska: [README](../README.md).

## Ograniczenia i rekomendacja

- To lokalne DEV. Brak dashboardu React, agentów biznesowych, realnego providera,
  aktywnego harmonogramu i wdrożenia na PC.
- n8n udostępnia pierwszy ekran konfiguracji konta właściciela. Nie ustawiono za właściciela
  hasła konta aplikacyjnego. Code nodes wymagają osobnego task runnera w późniejszym etapie.
- Idempotencja obejmuje zapis lokalnego efektu mock. Przyszłe zewnętrzne działania wymagają
  obsługi kluczy u odbiorcy, outboxa/uzgadniania i oddzielnych testów awarii.
- Sekrety są w lokalnym ignorowanym `.env`. Brak produkcyjnego vaulta, TLS i dostępu z telefonu.
- Trwałość po odtworzeniu kontenerów została sprawdzona. Osobny backup/restore drill
  nie był wykonywany; [runbook](runbook.md) zawiera procedurę do dalszej walidacji.
- Tagi obrazów są przypięte do wersji, lecz mogą być przebudowane; digesty zapisano powyżej.
- Docker restartuje zakończony proces; sam status unhealthy wymaga reakcji operatora.

Rekomendowany następny etap po akceptacji: routing providerów, wersjonowane instrukcje,
trwałe rezerwacje budżetu i mechanizm decyzji właściciela. Nadal używać mocka, dopóki
właściciel nie zatwierdzi konkretnego limitu dla małego testu realnego API.
