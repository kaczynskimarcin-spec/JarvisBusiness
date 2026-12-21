# JARVIS Business — instrukcje pracy

- Zakres etapu 1: infrastruktura DEV, wyłącznie MOCK, koszt API 0 zł.
- Nie implementuj logiki agentów biznesowych, publikacji, zakupów ani płatnych integracji.
- Nie modyfikuj ResolveAI ani innych projektów. Compose: `jarvisbusiness`, porty 8100 i 5688, baza bez portu hosta.
- Sekrety tylko w ignorowanym `.env`. Nie loguj nagłówków autoryzacji, haseł, payloadów i wyników.
- Schemat zmieniaj przez Alembic. Kolejka wymaga PostgreSQL; SQLite nie dowodzi poprawności blokad.
- Zachowuj transakcyjność claim/finalize, fencing token próby i klucze idempotencji.
- Testy integracyjne używają wyłącznie bazy o nazwie `jarvis_test`; nie czyść bazy DEV.
- Przed commitem: Ruff, testy jednostkowe/API/integracyjne. Po zmianach Compose: test całego stosu.
- Weryfikuj aktualną dokumentację i dostępność wersji; aktualizuj lockfile i dokumentację.
- Zapisuj logiczne commity. Nie deklaruj testu jako zaliczonego, jeśli go nie wykonano.
- Specyfikacja źródłowa jest zachowana w `docs/JARVIS_AGENT_SPEC_v0.1.md`.
