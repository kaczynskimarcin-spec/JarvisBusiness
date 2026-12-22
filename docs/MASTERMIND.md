# JARVIS Business — MASTERMIND

Żywy zapis wizji, decyzji i kierunku projektu. Aktualizacja: **2026-12-22**.
Specyfikacja operacyjna: [JARVIS_AGENT_SPEC_v0.1.md](JARVIS_AGENT_SPEC_v0.1.md).

## Wizja

Prywatny zespół dziewięciu agentów prowadzi biznesowe eksperymenty: odkrywa potrzeby,
weryfikuje ekonomikę, tworzy oryginalne produkty, sprawdza jakość i przygotowuje marketing.
Uczy się na rzeczywistych wynikach, zachowując możliwość odtworzenia każdej decyzji.
Właściciel kontroluje wydatki, publikację i strategiczne zmiany zachowania systemu.

Strategia [global-digital-products-v1](../config/business_strategy.json): rynek globalny,
domyślnie anglojęzyczny; priorytet użytkowych modeli 3D, szablonów, automatyzacji,
zasobów fotograficznych i innych skalowalnych produktów cyfrowych. Lejek **100 nisz →
10 pogłębionych analiz → 3 dopracowane produkty** jest celem kampanii portfelowej.
Nisze i platformy wybiera się na podstawie danych. Liczników nie uzupełniamy symulacją.

## Przyjęte decyzje

- Rozwijamy obecną infrastrukturę FastAPI, PostgreSQL, Alembic, kolejki i workerów.
  Bez nowego frameworka agentowego i bez przebudowy UX/UI w tym etapie.
- Nowe kampanie używają `adaptive`: typowanych zadań i zależności zamiast obowiązkowej
  sekwencji ról. Starsze kampanie i jawne `legacy` zachowują poprzedni kontroler.
- Manager planuje, deleguje i nadzoruje. Kompetencje ról ograniczają rodzaje pracy,
  ale nie tworzą obowiązkowej hierarchii komunikacji. Każdy agent może zgłaszać zadania
  oraz pytania do innych; host waliduje propozycje przed wykonaniem.
- Pierwsze oceny Managera i Reviewera mają identyczne zamrożone wejście i nie korzystają
  z wzajemnych decyzji ani pamięci. Pierwsze wiadomości czekają na oba wyniki.
- Reviewer ma niezależne weto, może zlecać reanalizy i rekomendować bezpośrednio
  właścicielowi. Najwyżej 3 rundy konfliktu; limity mogą zatrzymać dialog wcześniej.
  Manager nie może sam unieważnić weta.
- Creator ↔ Quality: domyślnie 2, maksymalnie 3 poprawki. Nowe pliki i oceny zachowują
  historię. Marketing produktu wymaga jego kontroli jakości. Receptury są kontrolowane;
  agent nie otrzymuje dowolnego shella ani wykonywania kodu.
- Każde pytanie wymagające odpowiedzi, reanaliza, poprawka i nadzór zużywa zwykłe kroki,
  czas i budżet. Nie zwiększamy limitów, aby zmieścić plan. Opcjonalna historia może
  zostać ograniczona do rozmiaru istniejącej trasy; pominięcia są zapisane w snapshotach.
  Dowody, jawne blokery oraz kryteria akceptacji nie są w ten sposób usuwane.
- Pamięć i wiadomości są danymi, nie źródłem uprawnień. Learning tworzy kandydatów
  instrukcji; niezależny review, ewaluacja i zgoda właściciela poprzedzają aktywację.
- Plan pilotażu **500 PLN** nie upoważnia do wydatków. Próba realnego API do **10 PLN**
  wymaga osobnej jednorazowej zgody. W bieżącym wdrożeniu płatne wywołania są wyłączone.

## Architektura

`collaboration_contracts.py` definiuje zadania i wiadomości. `collaboration.py` zarządza
grafem, niezależnymi ocenami, konfliktem i poprawkami, wykorzystując istniejący
`execution.py → queue.py → worker.py → agent_results.py`. Modele wybiera obecny router.
Snapshot obejmuje prompt, model oraz wersję i hash polityki koordynacji.

PostgreSQL przechowuje Job/Run, rezerwacje i rozliczenia, akceptacje, artefakty oraz
pamięć agentów. Migracja **0005** dodaje `team_tasks`, `task_dependencies`,
`agent_messages`, `task_conflicts` i `shared_experiences`. Nowe doświadczenia zawierają
decyzje, konflikty, wyniki, wnioski, awarie i pomiary wykonania z pochodzeniem.
Learning otrzymuje ograniczony kontekst z wyszukiwaniem PostgreSQL full-text.
Historia Mock jest oznaczona i pomijana przez wykonania rzeczywiste.

Zachowane granice: atomowe blokady budżetu, fencing próby, idempotencja efektów,
brak automatycznego ponowienia niepewnego płatnego wywołania, token właściciela dla
decyzji i konfiguracji. Akceptacja konfliktu nie aktywuje budżetu ani publikacji.
API obsługuje podgląd grafu, komunikację, konflikty, rekomendacje i wspólne doświadczenia.

Dokumenty szczegółowe: [struktura projektu](PROJECT_STRUCTURE.md),
[protokół współpracy](agent-collaboration.md), [silnik](stage2-engine.md),
[narzędzia produktów](PRODUCT_STUDIO.md), [runbook](runbook.md).

## Aktualny stan i weryfikacja

**Wdrożono w DEV: migracja 0005, aktualne API i worker, port 8100.**
API, worker, PostgreSQL i n8n są healthy. Oba procesy aplikacji używają obrazu
`sha256:c066fa9741b6dd7fa3c784638079426c49db1d8153f7d688b916f66ed2c6da8b`.
PostgreSQL i n8n nie były odtwarzane ani wymieniane. Nie uruchomiono kampanii w DEV.
Kopia DEV z wersji `0004`: ignorowany katalog
`.tools/backups/20261222184037/jarvis-dev-0004.dump`.
SHA-256: `4428c36966fa6816259827d404b93914dab38d0b12616a58b92e44ad1e7186f2`.
Kopii i lokalnych metadanych wdrożenia nie umieszczamy w Git.

Odtworzenie na oddzielnej bazie `test-db` zachowało dane DEV; porównano fingerprint
20 dotychczasowych tabel, łącznie 2681 rekordów. Sprawdzono upgrade `0004 → 0005`,
zgodność nowych tabel z ORM, downgrade wyłącznie izolowanej kopii, ponowny i idempotentny
upgrade oraz niezmienność wszystkich dotychczasowych rekordów.
Powtarzalna procedura: `scripts/verify_team_migration.py`; odmawia pracy poza oddzielną
bazą odtworzeniową na `test-db`. Nigdy nie wykonuje downgrade DEV.

Smoke Mock ujawnił przekroczenie limitu wejścia po dołączeniu historii. Poprawka
ogranicza opcjonalny kontekst i usuwa powtórzone fragmenty narracji; nie zwiększa limitu
routingu. Ponowiony smoke na izolowanej kopii przeszedł **11 zadań Mock**, identyczne
rzeczywiste wejścia pierwszych ocen, **3 rundy konfliktu** i eskalację do właściciela.
Koszt API: **0 zł**. Ruff przeszedł dla wdrażanych plików Python.

Po wdrożeniu sprawdzono readiness/liveness, stronę i zasób JS, odczyt dziewięciu agentów,
nowe trasy zadań/wiadomości/konfliktów/pamięci/rekomendacji oraz odmowę dostępu bez
tokena API i właściciela. Frontend nadal serwuje `index-CFiT3pMo.js`; brak zmian UX/UI.
API i worker mają `APPROVAL_REQUIRED`, budżet API 0 i wyłączone płatne wywołania;
nie wstrzyknięto klucza OpenAI. Worker nie otrzymuje tokena właściciela.

Pełna regresja jest odroczona na polecenie właściciela. Commit używa `[skip ci]`, aby
push nie uruchomił automatycznie pełnego zestawu. Niezwiązane lokalne zmiany CI/n8n
pozostawiono poza commitem. Wyniki nie stanowią akceptacji produkcyjnej ani biznesowej.

Rollback: lokalne metadane `.tools/team-deployment.json` wskazują kopię i zachowane
obrazy `before-team-api-20261222184037` oraz `before-team-worker-20261222184037`.
Schemat 0005 jest addytywny. Ewentualny rollback kodu wymaga uwzględnienia migracji
i nowych zadań; odtwarzanie kopii oznacza utratę późniejszych zapisów i wymaga osobnej
decyzji. Downgrade został wykonany wyłącznie na izolowanej kopii, nigdy na DEV.

## Ograniczenia

Adaptacyjny kontroler umożliwia planowanie; fixture Mock pozostaje deterministycznym
scenariuszem technicznym. Nie dowodzi samodzielnego prowadzenia biznesu. Dotychczasowe
raporty odbioru dotyczą wcześniejszych wersji. Nie potwierdzają nowej koordynacji.
Ograniczone testy migracji i smoke nie zastępują regresji ani prób odporności.

Cel 100 → 10 → 3 nie jest jeszcze pełnym kontrolerem portfela. Jeden brief obejmuje
maksymalnie 10 nisz; kampanie nadal mają ograniczony zakres kroków. Wspólna pamięć
nie zamienia ocen agentów w zweryfikowane dane sprzedażowe. Dostępność narzędzi
zależy od istniejących integracji, autoryzacji źródeł i bezpiecznych receptur.
Nowe instrukcje w `prompts/` są kandydatami; wdrożenie kodu nie aktywuje ich automatycznie
w istniejącej bazie. Realne eksperymenty i aktywacja instrukcji wymagają osobnego etapu.

## Roadmapa

1. **Walidacja koordynacji:** celowane testy równoległości, wznowień po awarii,
   eskalacji, zależności, komunikacji, niezależności ocen, pętli poprawek i kosztów;
   następnie uzgodniona pełna regresja. Odtworzenie kopii zawierającej nowe tabele.
2. **Jakość planowania:** ocena kandydatów instrukcji, aktywacja przez właściciela,
   porównania baseline/candidate, stabilne pakiety kontekstu i mierzalne kryteria zadań.
3. **Research i portfel:** autoryzowane źródła odpowiednie dla użytkowych produktów 3D,
   deduplikacja okazji, porównywalne dowody i kontrolowane partie realizujące 100 → 10 → 3
   bez automatycznego rozszerzania limitów.
4. **Pierwszy realny eksperyment:** potwierdzone integracje i cenniki, estymacja,
   jednorazowa zgoda na limit do 10 PLN; niezależny review i prywatny prototyp.
   Publikacja dopiero po odrębnej akceptacji.
5. **Uczenie na biznesie:** import rzeczywistych wyników sprzedaży, marży, zwrotów
   i feedbacku; propozycje Learning, niezależna ocena, ewaluacja oraz kontrolowany rollback.

Aktualizując dokument, oddzielaj wdrożone zachowanie, faktycznie wykonane sprawdzenia
i zamierzenia. Nie zapisuj sekretów, surowych danych klientów ani treści autoryzacji.
