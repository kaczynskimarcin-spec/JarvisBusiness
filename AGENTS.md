# JARVIS Business — instrukcje pracy

- Zakres etapu 2: wspólny silnik agentów, rejestry, routing, budżety, akceptacje i provider SDK.
- Domyślnie MOCK, rzeczywisty koszt API 0 zł. Nie wykonuj płatnych wywołań bez osobnej zgody właściciela.
- Aktualny zakres obejmuje wszystkie dziewięć ról, współpracę i dashboard. Bez automatycznej publikacji ani zakupów.
- Zaakceptowana strategia: `config/business_strategy.json`, rynek globalny i anglojęzyczny, lejek 100 nisz → 10 analiz → 3 dopracowane produkty. Priorytet: użytkowe 3D, szablony, automatyzacje, zasoby fotograficzne i skalowalne produkty cyfrowe; wybór nisz/platform według danych.
- Preferuj bezpłatne narzędzia i deterministyczne generowanie kodem. Product Creator używa kontrolowanych receptur Blender/OpenSCAD/CadQuery, openpyxl, PDF/SVG i n8n przez product.build; bez dowolnego kodu/shella. Quality ponownie waliduje zapisane pliki. Learning optymalizuje biznes na podstawie rzeczywistych wyników sprzedaży.
- Agenci samodzielnie przygotowują research, analizy, projekt, testy i marketing w przyznanym zakresie. Właściciel zatwierdza publikację, budżet i strategiczne zmiany systemu. Strategia nie zwiększa limitów wykonania ani nie aktywuje kampanii.
- Plan pilotażu 500 PLN nie jest zgodą na wydatki. Test API do 10 PLN wymaga osobnej jednorazowej akceptacji po przygotowaniu i bezpłatnej walidacji.
- Zmiany polityk, aktywacja promptów, limity i akceptacje wymagają osobnego tokena właściciela.
- Rezerwacje budżetu blokuj atomowo w stałej kolejności. Nie zwalniaj niepewnego kosztu po awarii płatnego wywołania i nie ponawiaj go automatycznie.
- Nie modyfikuj ResolveAI ani innych projektów. Compose: `jarvisbusiness`, porty 8100 i 5688, baza bez portu hosta.
- Sekrety tylko w ignorowanym `.env`. Nie loguj nagłówków autoryzacji, haseł, payloadów i wyników.
- Schemat zmieniaj przez Alembic. Kolejka wymaga PostgreSQL; SQLite nie dowodzi poprawności blokad.
- Zachowuj transakcyjność claim/finalize, fencing token próby i klucze idempotencji.
- Testy integracyjne używają wyłącznie bazy `jarvis_test`; backup/restore wyłącznie oddzielnych baz na serwisie test-db. Nie czyść bazy DEV.
- Przed commitem: Ruff, testy jednostkowe/API/integracyjne. Po zmianach Compose: test całego stosu.
- Weryfikuj aktualną dokumentację i dostępność wersji; aktualizuj lockfile i dokumentację.
- Zapisuj logiczne commity. Nie deklaruj testu jako zaliczonego, jeśli go nie wykonano.
- Specyfikacja operacyjna jest aktualizowana w `docs/JARVIS_AGENT_SPEC_v0.1.md`; historia wcześniejszych wersji pozostaje w Git.
