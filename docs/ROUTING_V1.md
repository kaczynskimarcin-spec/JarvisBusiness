# Routing modeli — zatwierdzona baza v1

Właściciel zatwierdził bazę **2026-12-25** na podstawie raportu konfiguracji dziewięciu
agentów. Źródło: `config/routing_policy.json`, `baseline.version=v1`.
Identyfikatory modeli i ceny pozostają w `config/models.json`, bez nazw modeli w kodzie.
Zgoda dotyczy doboru modeli, nie uruchomienia płatnej kampanii, zwiększenia budżetu
ani aktywacji promptów. Osobne polecenie wdrożenia i synchronizacji wykonano
2026-12-25 w DEV/8100. Wszystkie dziewięć aktywnych instrukcji odpowiada pakietom
w repozytorium. Trasy OpenAI pozostają wyłączone, budżety zerowe, tryb MOCK.

## Dobór bazowy

| Rola | Podstawowy profil | Eskalacja / rozdzielenie |
|---|---|---|
| Manager | Sol do planowania, nadzoru i komunikacji | Astra do pierwszej oceny, rozstrzygania konfliktów, trudności 3 i samodzielnych decyzji |
| Independent Reviewer | Astra | Nie można zastąpić tańszym profilem przez Learning |
| Market Research | Luna do trudności 1; Sol do analizy | Astra jako dostępny fallback po sprawdzeniu kompetencji i limitów |
| Financial Analyst | Sol | Obliczenia wykonuje lokalny kalkulator; Astra tylko jako fallback |
| Product Creator | Sol | Astra jako fallback; narzędzia i zdolności produkcji bez zmian |
| Quality | Terra | Astra dla trudności 3 / fallback; obraz wymaga osobnej wyceny i zgody |
| Marketing | Luna dla trudności 1 | Sol dla trudniejszych zadań, dalej Astra jako fallback |
| Performance | Luna dla trudności 1 | Sol dla trudniejszych analiz, dalej Astra jako fallback |
| Learning | Sol | Astra jako fallback; niezależna ocena zmian należy do Reviewera |

Profile: economy = `gpt-6-luna`, analysis = `gpt-6.2-sol`, visual = `gpt-6.1-terra`,
decision = `gpt-6.3-astra`. Bazowy reasoning: economy `none`, pozostałe `medium`.
Obsługę reasoning potwierdzają oficjalne karty [Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)
i [Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra).

Faza pochodzi z hostowego TeamTask, nigdy z tekstu źródła/modelu. Pierwsze oceny
pozostają niezależne. Krytyczna decyzja Managera nie degraduje się do Sol w razie
braku trasy Astra; brak dostępnej trasy zatrzymuje zadanie. Pozostałe profile
są uporządkowanymi preferencjami: router najpierw sprawdza kompetencje, capabilities,
trudność, minimum jakości, aktualność ceny, rozmiar i koszt, potem wybiera pierwszy
wykonalny profil. W ramach profilu stosuje istniejące wagi jakości/niezawodności/kosztu.
Fallback jest jawnie zapisany w snapshot decyzji routingu.

Bootstrap rejestruje brakujące alternatywy jako **wyłączone**. Nie przepisuje istniejących
ModelRoute ani zgód. Dodanie kompetencji marketing/performance do profilu analysis
umożliwia rejestrację Sol dla tych ról; nie nadaje agentom nowych narzędzi.
Trasy OpenAI, płatne wywołania, ceny, limity i FX nadal mają własne bramki.
Wdrożenie usuwa wcześniejsze blokery pojemności: trasy wejściowe mają limit 65536,
a job może go obniżyć. Wyjście: Manager/Reviewer/Creator 8192, Learning 16384,
pozostałe role 4096. Płatna kampania stosuje własne niższe limity. Rezerwacja obejmuje
konserwatywny rozmiar rzeczywistych instrukcji, schematu i wejścia (UTF-8 + narzut),
pełny limit odpowiedzi oraz bufor zapisu cache 1,25; nie cały limit kontekstu trasy.
Rozliczenie po wykonaniu nadal korzysta z usage providera. Limit wyjścia obejmuje reasoning;
rzeczywista odpowiedź i zgodność ze schematem pozostają do sprawdzenia po zgodzie na API.

## Pomiary modeli

`GET /v1/learning/models?simulation=false&days=30` zwraca raport. Wariant `simulation=true`
jest osobną kohortą Mock. Te same dane trafiają do `/v1/learning/analysis` i kontekstu
Learning jako `learning_analysis.model_observations`, bez drugiego magazynu metryk.

Źródła kanoniczne: Job, Run, CostEntry, LearningProposal i SharedExperience.
Grupy rozdzielają agenta, providera, rzeczywisty model Run, prompt, hash efektywnych
instrukcji i schematu, hash routingu, trudność, fazę, walutę oraz wariant/ID pilota zmiany.
Osobno oznaczone są ewaluacje promptów. Raport obejmuje ostatnie maksymalnie 2000
zakończonych prób w oknie 1–90 dni, z jawnym `truncated`; nie deklaruje pełnych sum historii.
Kontekst Learning zawiera maksymalnie 12 grup i licznik pominiętych grup.

- **Koszt i tokeny:** znane rozliczenia, liczba niepewnych/brakujących kosztów,
  wejście, wyjście, cache, reasoning i pokrycie pomiarami. Niepewnego kosztu nie
  traktujemy jako zera; koszt na sukces jest wtedy nieznany. Sumy obejmują awarie/retry.
- **Czas:** średnia i p95 całej próby oraz osobno czas adaptera odpowiedzi mierzony
  zegarem monotonicznym. Adapter obejmuje wywołanie SDK, walidację i zamknięcie klienta,
  bez lokalnego wytwarzania produktu. To nie TTFT. Historyczne braki i utracone pomiary
  po przerwaniu procesu pozostają nieznane, nie są odtwarzane jako zero.
- **Skuteczność techniczna:** odsetek poprawnych odpowiedzi providera przed produkcją,
  odsetek udanych prób całego wykonania, błędy i hostowe kontrole plików. To nie ocena
  jakości merytorycznej, dopasowania produktu ani skuteczności sprzedaży.
- **Jakość:** wynik 0–5 z istniejących checks właściciela, powiązanych z zakończonymi
  ewaluacjami i niezależnym finalnym review. Bez ocen wynik pozostaje null. Nie używamy
  samooceny LLM. Odczyt jest ograniczony do 100 ewaluacji promptów i 100 konfiguracji;
  uwzględniamy bias doboru ewaluacji zaakceptowanych przez Reviewera. Wycofane wersje
  nie dostarczają aktywnych ocen. Każdy job ma najwyżej jedną aktualną ocenę.

Router korzysta z tych samych ocen, znormalizowanych do 0–1, tylko przy zgodnej roli,
providerze, prompcie, hashach instrukcji/schematu, fazie i dokładnej trudności. Przy
próbie mniejszej niż `minimum_history` (3) pozostaje jawny `configured_prior`.
Pomiar nie uruchamia porównań API. Referencje jobów z hostowego raportu są dozwolonymi
dowodami w walidatorze wniosków Learning; dowolne niepodane referencje pozostają zabronione.
Wyniki biznesowe pozostają w kanonicznym trace Commerce/Performance; raport modeli
nie przypisuje przyczynowości ani fikcyjnej sprzedaży. Brak danych nie dowodzi poprawy.

## Learning, niezależne review i rollback

Learning otrzymuje metryki oraz referencje jobów i ewaluacji. Może proponować trzy
wagi routingu oraz `preferred_model_profile` z zatwierdzonej listy danej roli.
Nie może dodawać modeli, providerów, uprawnień, cen, limitów ani omijać krytycznych faz.
Obowiązują wszystkie dotychczasowe warunki kompetencji, trudności i budżetu.
Nowa wersja zachowuje wcześniejszy zatwierdzony patch tej roli i ma własny hash.

Przebieg wykorzystuje istniejące `/learning/changes`: propozycja → niezależne review →
zgoda właściciela na ograniczony pilot → co najmniej trzy pary baseline/candidate
z zamrożonymi checks → pomiar jakości/kosztu/czasu → niezależne finalne review →
osobna zgoda właściciela na aktywację. Ewaluacja zachowuje porównywalność wejść,
zakaz regresji jakości, limit kosztu/czasu i odrębne wymagania dla wyników biznesowych.
Mock nie potwierdza rzeczywistej poprawy ani nie odblokowuje aktywacji.

Rollback przez istniejącą zgodę przywraca previous_id albo bazę v1. Kontrola hasha,
aktualnego baseline, blokada transakcyjna, audyt oraz fencing pozostają bez zmian.
Wykonano build i wdrożenie, synchronizację instrukcji przez istniejące zgody właściciela,
Ruff oraz sześć testów celowanych na osobnej bazie jarvis_test. Bez pełnej regresji
i płatnej ewaluacji. [Raport gotowości i ograniczenia narzędzi](API_PILOT_READINESS.md).
