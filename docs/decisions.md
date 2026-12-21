# Decyzje techniczne

## ADR-001: PostgreSQL jako kolejka

Na etapie infrastruktury ograniczamy liczbę usług. PostgreSQL zapewnia trwałość,
transakcje, unikalność i `SKIP LOCKED`; osobny worker izoluje wykonanie od API.
Nie dodajemy Redis/Celery. Koszt: polling, konieczność własnych testów retry/recovery.
Przy dużej skali ponownie ocenimy gotowy broker, zachowując kontrakt API i idempotencji.

## ADR-002: Proces do timeoutów

Przerwanie wątku nie zatrzymuje pracy. Provider działa w osobnym procesie, który można
zakończyć. Limity nie zależą od kooperacji providera. Koszt: rozruch procesu na każde
zadanie; akceptowalny w laptopowym DEV. Timeout nie obejmuje skutków zewnętrznych,
których w tym etapie nie ma. Klucz idempotencji jest przekazywany providerowi.

## ADR-003: Minimalny, zamknięty tryb MOCK

Brak SDK OpenAI i sekretów chmurowych. Walidacja odrzuca LIVE, realne modele i budżet != 0.
Worker i baza pracują w sieci bez internetu. API/n8n mają dodatkową sieć do lokalnej publikacji
portów; nie otrzymują płatnego providera. Nie tworzymy atrap agentów ani pozornie działającego silnika
akceptacji — te funkcje wymagają osobnego etapu i testów.

## ADR-004: Jedna instancja PostgreSQL, osobne role/bazy

Trwałe wolumeny `postgres_data` oraz `n8n_data`; bazy jarvis i n8n mają osobnych właścicieli.
Wersja PostgreSQL 18 używa wolumenu `/var/lib/postgresql`, obejmującego nową ścieżkę PGDATA.
Testy mają osobną instancję. ResolveAI nie dzieli sieci, baz, wolumenów ani portów JARVIS.

## ADR-005: Wersje i powtarzalność

Python 3.12 to dostępny lokalnie, wspierany wspólny mianownik. Obrazy mają konkretne tagi;
odczytane digesty są rejestrowane w raporcie (tagi mogą zostać przebudowane).
Zależności runtime i testów mają dokładne wersje oraz hashe z pip-tools. Po aktualizacji
ponawiamy testy zarówno Windows, jak i Linux/Docker. Starlette 1.11 wymaga preferowanego
klienta `httpx2`; użyto zweryfikowanego 2.18.1, aby usunąć deprecation warning HTTPX.

## Źródła zweryfikowane podczas implementacji

- [FastAPI: własny obraz kontenera](https://fastapi.tiangolo.com/deployment/docker/)
- [PostgreSQL: blokady SKIP LOCKED i kolejki](https://www.postgresql.org/docs/18/sql-select.html)
- [SQLAlchemy: transakcje](https://docs.sqlalchemy.org/en/21/orm/session_transaction.html)
- [Compose: zależności i gotowość usług](https://docs.docker.com/compose/how-tos/startup-order/)
- [n8n: instalacja Docker Compose](https://docs.n8n.io/deploy/host-n8n/install-options/install-using-docker-compose.md)
- [n8n: health i readiness](https://docs.n8n.io/deploy/host-n8n/keep-n8n-running/monitor-n8n.md)
- [n8n: wydania](https://github.com/n8n-io/n8n/releases)
- [PyPI: metadane wersji](https://pypi.org/)

Przykłady n8n z AI Assistant/sandbox nie są potrzebne dla health schedule. Nie uruchamiamy
uprzywilejowanego Docker-in-Docker ani asystenta wymagającego płatnego providera.
