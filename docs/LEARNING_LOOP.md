# Commerce → Performance → Learning → Independent Reviewer

Status: implementacja w kodzie, bez uruchomienia, testów, buildów i wdrożenia.
Nie wykonano płatnego API, publikacji, aktywacji konfiguracji ani pilotażu.
Istniejące role, kolejka, koszty, zgody i wspólna pamięć pozostają źródłem prawdy.

## Zależny przebieg wyników Commerce

`POST /v1/commerce/offers/{id}/performance` tworzy Performance. Dopiero jego sukces
pozwala kontrolerowi wysłać wynik do Learning; sukces Learning uruchamia odrębne zadanie
Independent Reviewera. Reviewer może odrzucić rekomendacje albo wskazać brakujące
dowody. W obu przypadkach nie aktywujemy zmian automatycznie. Kontroler nie dodaje
pętli polemik: nowa analiza wymaga nowego, ograniczonego przebiegu/danych.

Stan trzech zależnych zadań jest zapisany jako `commerce_feedback` w istniejącym
SharedExperience. Zachowano listowy wynik endpointu performance; każdy rzeczywisty job
otrzymuje dodatkowe feedback_id. `GET /v1/learning/commerce-feedback/{id}` zwraca etap,
referencje zadań, verdict i kontekst. Żadne brakujące zadanie nie ma fikcyjnego ID.
Limit wynosi trzy zadania i 24 godziny; nadal obowiązują wspólne limity kampanii,
provider, job approvals, pauza, stop i deadline. Awaria rekordu jest izolowana
savepointem, nie blokuje innych rekordów i nie uruchamia nieograniczonych poprawek.

Kontekst łączy kanoniczne raporty SourceObservation z ofertą, wersją produktu,
Artifact/QA, workflow, kampanią i decyzjami agentów. Trace zawiera prompt/model,
politykę routingu, narzędzia, wersje ulepszeń i rekomendacje. Koszt wykonania USD
jest osobny od przychodów, opłat i kosztów raportowanych w natywnej walucie.
Niepewne koszty pozostają niepewne. Limit trace jest jawny; kompletność biznesowej
agregacji i pojedyncza waluta są wymagane. Nie liczymy niezaimportowanych kosztów jako
potwierdzonego zysku. Związek decyzji z wynikiem nie dowodzi związku przyczynowego.

Import sprzedaży zachowuje snapshot attribution. Starsze raporty bez takiego snapshotu
nadal służą do opisowej analizy, ale nie otrzymują wstecz wymyślonej atrybucji eksperymentu.
Brak zdalnego konektora oznacza `owner_attested_not_platform_verified`.

## Kanoniczne wyniki eksperymentów

BusinessOutcome przyjmuje opcjonalne commerce_source_id. Wtedy system sprawdza
zgodność produktu, platformy, waluty, okresu, views/sales, revenue/refunds i kosztu
fees+other_cost z istniejącym raportem oraz obecność job_id w jego trace decyzji.
Nie tworzy drugiej obserwacji: przypisuje learning_outcome do tej samej SourceObservation.
Raportu nie można przypisać do innego wariantu/eksperymentu ani nadpisać po zakończonej
ewaluacji. Dla nowych zmian konfiguracji ta kanoniczna ścieżka jest wymagana.

Porównania zachowują product/platform/currency/period, pary baseline/candidate i minimalną
liczbę sprzedaży. Brak views blokuje ocenę conversion. Porównanie różnych walut nie
tworzy FX ani łącznego zysku. Wyniki pozostają obserwacjami właściciela, bez deklaracji
causal uplift. Osobne importy historycznych wyników promptów zachowują dotychczasową ścieżkę.

## Propozycje i zakres wykonawczy

Learning nadal tworzy Lesson/ImprovementPlan; instrukcje używają istniejących
PromptVersion/LearningProposal. Zmiany pozostałych komponentów mają wersję w istniejącym
SharedExperience (`kind=improvement`), z hashem planu, target, baseline i patchu oraz
referencją do zadania i wniosku. Pierwsze niezależne review ocenia cały pakiet Learning.

Wykonywalny zakres jest celowo typowany i zamknięty:

| Scope | Aktywowany parametr | Ograniczenia |
| --- | --- | --- |
| instructions | Dotychczasowa wersja promptu | Istniejące testy porównawcze i bramka aktywacji |
| routing | quality_weight, cost_weight, reliability_weight | Wszystkie trzy, skończone wartości 0..1 sumujące się do 1; bez zmiany providerów, modeli, cen i limitów |
| tools | preferred_tools jako JSON list w ProposedSetting.value | Wyłącznie już dozwolone narzędzia; kontrola roli, core tools i uprawnień pozostaje |
| process | max_revision_rounds / max_conflict_rounds | Zakres 0..3 / 1..3; zastosowanie min z limitem nowego workflow, bez zwiększania granic |

Zmiany process dotyczą nowych workflow Managera. Pozostałe propozycje, np. dowolna
zmiana strategii, nowy konektor lub format, pozostają udokumentowaną rekomendacją
`executable=false`, wymagającą implementacji hosta i niezależnego odbioru.
Tekst ustawienia nigdy nie jest eval, shellem, importem ani dowolnym patchem pliku.
Nie zmieniamy uprawnień, budżetu, tokenów właściciela lub aktywacji publikacji.

## Pilotaż, pomiary i finalne review

- `GET /v1/learning/changes` — wersje i ich stany.
- Owner-only `POST .../changes/{id}/pilot` — tworzy zgodę learning_change_pilot.
  Request zawiera provider, max_cost_usd_per_job, max_total_cost_usd, 1–30 zestawów
  checks, TTL i opcjonalną business_currency dla profit_per_sale. Checks są zamrożone
  przed wykonaniem. Budżet uwzględnia 2×liczbę przypadków i dodatkowy finalny review.
  Minimalną próbę określają metryki planu; jej brak blokuje zaliczenie. Instrukcje
  zachowują dotychczasowe minimum 20 przypadków. min_case_score pilotażu domyślnie 4/5.
- Po zatwierdzeniu zgody istniejący endpoint zadań przyjmuje change_version_id oraz
  change_variant=baseline/candidate. WorkflowCreate obsługuje te same pola dla process.
  To normalne wykonania pod dotychczasowymi zabezpieczeniami. Płatne zadania nadal
  wymagają własnej zgody wykonania; sama zgoda pilotażu jej nie zastępuje.
- Owner-only `POST .../changes/{id}/outcomes` przypina kanoniczne raporty Commerce do
  wariantów. Wyniki należy przypisać przed zamknięciem ewaluacji.
- Owner-only `POST .../changes/{id}/evaluation` przyjmuje pairs z baseline/candidate
  UUID rzeczywistych jobów. Liczba par musi odpowiadać zamrożonym checks. Weryfikujemy
  wariant, prompt, uprawnienia, provider, porównywalny input, czas i znany koszt.
  Jobów nie można użyć wielokrotnie. Process wymaga odrębnych zakończonych workflow;
  koszty i czas obejmują cały workflow, a nie tylko odpowiedź Managera.
- Host używa istniejącego check_result, Run/CostEntry i business_comparison. Kryteria
  planu obejmują jakość, koszt, czas, techniczny sukces narzędzi lub realną conversion/
  profit_per_sale. Brak miernika, prób albo dopasowania baseline blokuje zaliczenie.
  Oprócz poprawy wymagane są brak regresji przypadków i limity kosztu/latencji.
  Sukces narzędzia wymaga hostowego file_checks, nie deklaracji modelu.
- Po dodatnim, rzeczywistym pomiarze kontroler uruchamia finalnego Independent Reviewera
  dla promptu lub konfiguracji. Przekazuje kryteria, wszystkie pomiary, referencje par
  i ograniczoną próbkę rzeczywistych wyjść. Hash wiąże review z konkretnymi dowodami.
  Odmowa lub błąd nie daje aktywacji. Stan blocked nie uruchamia kolejnych prób w pętli.
  Starsze ewaluacje bez zarezerwowanego budżetu review wymagają nowej wersji.

Mock pozwala ćwiczyć ścieżkę, ale nie spełnia bramki rzeczywistej poprawy i aktywacji.
Nie dodano danych testowych ani nie uruchomiono tej ścieżki w bieżącej iteracji.

## Aktywacja i rollback

Owner-only `POST .../changes/{id}/activation` tworzy osobną zgodę. Decyzja zgody
ponownie sprawdza hash, baseline, review, pomiary i brak rollbacku. Aktualizacja
aktywnej wersji odbywa się transakcyjnie, pod wspólną blokadą; zastąpiona wersja zostaje
w historii. Routing i wybór narzędzi odczytują zatwierdzoną wersję per agent. Nowe
workflow przypinają zatwierdzone ograniczenia; istniejących procesów nie przepisujemy.

Owner-only `POST .../changes/{id}/rollback` tworzy zgodę przywrócenia previous_id
lub konfiguracji bazowej. Zmiana aktywnej wersji od czasu wniosku blokuje stary rollback.
Wnioski wycofanej wersji są oznaczane jako historyczne; rollback promptów zachowuje
istniejącą ścieżkę. Zadania przypinają wersje i ich hashe. Wycofana wersja blokuje
nowe efekty finalizacji, zachowując znany/niepewny koszt zgodnie z P0.

## Odbiór do osobnego zlecenia

Routing v1: [dobór i pomiary modeli](ROUTING_V1.md). `model_observations` w analizie
Learning i `GET /v1/learning/models` korzystają z tych samych rekordów wykonania.
Jakość wymaga checks i niezależnego finalnego review; metryki techniczne nie są sprzedażą.
`preferred_model_profile` jest wykonywalnym kandydatem tylko w zatwierdzonej liście roli;
pilot routingu wymaga minimum trzech par. Review, aktywacja i rollback używają powyższych
zgód i wersji. Zmiana nie włącza OpenAI ani nie podnosi budżetu.

Zależności Performance/Learning/Reviewer; idempotencja; odmowa i awaria Reviewera;
source attribution i brak powielonych raportów; zgodność walut i okresów; niepewne koszty;
próby zmiany uprawnień; pilotaż bez zgody; równoległa aktywacja/stale baseline; rollback;
niezaliczenie Mock i brakujących pomiarów; zgodność starszych requestów i artefaktów.
