> Zapis historycznej procedury lub kontroli. Datowane statusy, limity i zgody
> nie oznaczają bieżącej gotowości. Opisane skrypty i profile Compose usunięto 26.12.2026. Aktualny stan: [MASTERMIND](MASTERMIND.md).

# Płatne wykonanie — aktualny plan

Aktualny plan pierwszego eksperymentu to ograniczona kampania researchowa:
100 → 10 → do 3 hipotez produktowych, maksymalnie 23 odpowiedzi i **10 PLN łącznie**.
Zakres, nowa wycena z buforem rozliczeniowym, konfiguracja klucza i blokady są w
[raporcie gotowości](first-real-cycle.md). Nie ma zgody na płatne wykonanie.

## Historyczny plan pojedynczego testu diagnostycznego

Poniższe skrypty zachowano dla kompatybilności. Nie uruchamiamy ich dodatkowo ani
w ramach aktualnej kampanii. Ich osobny plan również wymaga zgody. Nie należy łączyć
obu uruchomień pod jednym zatwierdzonym limitem. Aktualny limit USD i bufor opisuje
raport gotowości powyżej; poniższa wycena dotyczy starszego zakresu diagnostycznego.

Limit proponowany: **10 PLN łącznie**, nie miesięcznie i nie jako autoryzacja całego
pilotażu 500 PLN. Aktualnie nie ma zgody i nie wykonano płatnych wywołań.

Plan: jeden mały, ustrukturyzowany test ekstrakcji na publicznym/syntetycznym wejściu,
ekonomiczna trasa z konfiguracji, do 256 output tokens, jedna próba, 30 sekund.
Sprawdzenie model access przez niegenerujący GET nie zastępuje testu jakości modelu.
SDK nie ponawia wywołania. Niepewny koszt pozostaje zarezerwowany i zatrzymuje zadanie.

Kurs NBP 2026-12-21: 4,1420 PLN/USD, tabela 247/A/NBP/2026. Przy buforze FX 10%
konserwatywny limit wynosi **2,19481146 USD**. Kurs i ceny muszą być aktualne przed
uruchomieniem; jest to limit aplikacyjny, nie gwarancja późniejszego kursu banku.

`python scripts/live_test.py` zapisuje wyłącznie plan w `artifacts/live-test-plan.json`.
Po osobnej akceptacji właściciela i konfiguracji klucza w ignorowanym `.env`, operator
może wykonać przygotowane polecenie:

```powershell
.\.venv\Scripts\python.exe scripts/live_test_run.py --approved-limit-pln 10 --approval-ref "identyfikator-jednorazowej-zgody"
```

**Nie wykonywać bez zgody.** Wrapper uruchamia tylko profil z `compose.live.yaml`.
Główny stos pozostaje MOCK. Zapisuje zgodę do dokładnego snapshotu, rezerwuje środki,
wykonuje tylko wskazany job, rozlicza wynik i przywraca poprzednie przełączniki/limity
do wartości nie mniejszej niż już wydane lub niepewne środki. Ponowne użycie tego samego
identyfikatora zgody zwraca istniejący job i nie generuje drugiego płatnego wywołania.

Nie dodawaj klucza do czatu ani repo. Jednorazowa zgoda na ten test nie pozwala aktywować
harmonogramów, generować obrazów, wysyłać wrażliwych danych, publikować ani kupować.
