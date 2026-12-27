# JARVIS Business: zasady pracy

## Cel
1. Prawdziwa kampania AI dochodzi do gotowego produktu.
2. Potem powstaje Jarvis: asystent całego systemu i właściciela.

## Jak pracować
- Wybieraj najprostsze rozwiązanie. Naprawiaj przyczyny, nie objawy.
- Działaj sam. Pytaj tylko o: płatne wywołania AI, usuwanie danych, publikację i scalanie do `main`.
- Przed wdrożeniem testy muszą przechodzić. Nie pisz, że test przeszedł, jeśli go nie uruchomiono.
- Pisz do właściciela krótko, po polsku, bez żargonu.
- Rób małe, logiczne commity. Po zmianie działania popraw dokumentację.

## Kampania
- Stały proces: nisze → źródła → porównanie → finanse → ocena Managera i Reviewera → zlecenie →
  produkt → jakość → akceptacja → wnioski Learningu. Opis: `docs/agent-collaboration.md`.
- Brak dowodu, że ktoś zapłaci, to ryzyko, a nie blokada. Zatrzymują tylko: brak potrzeby, prawa,
  bezpieczeństwo i niewykonalność.
- Nie zmyślaj źródeł, cen ani sprzedaży. Założenia i wyniki Mock oznaczaj.
- Agenci nie publikują, nie kupują i nie uruchamiają dowolnego kodu.
- Strategia: `config/business_strategy.json`. Produkty: `docs/PRODUCT_STUDIO.md`.

## Pieniądze i zgody
- Zgoda na płatną kampanię dotyczy tylko jej zakresu i limitu.
- Niepewnego kosztu nie zwalniaj i nie ponawiaj automatycznie.
- Limity, zasady, instrukcje agentów i wnioski aktywuje w systemie tylko token właściciela.
  Jarvis go nie dostaje.

## Technika
- Sekrety trzymaj tylko w `.env`. Nie loguj haseł, tokenów, treści zapytań ani wyników.
- Schemat bazy zmieniaj przez Alembic. Kolejka wymaga PostgreSQL: zachowaj transakcje, blokady,
  ochronę przed starą próbą (fencing) i klucze idempotencji.
- Testy używają tylko bazy `jarvis_test`. Nie czyść bazy DEV ani wolumenów.
- Przed commitem: Ruff i testy. Po zmianie panelu lub Compose także testy przeglądarkowe.
- Compose: `jarvisbusiness`, porty 8100 i 5688. Nie ruszaj ResolveAI ani innych projektów.
- Struktura kodu: `docs/PROJECT_STRUCTURE.md`. Decyzje i plan: `docs/MASTERMIND.md`.
