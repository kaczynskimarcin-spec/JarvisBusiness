> Zapis historycznej procedury lub kontroli. Datowane statusy, limity i zgody
> nie oznaczają bieżącej gotowości. Opisane skrypty i profile Compose usunięto 26.12.2026. Aktualny stan: [MASTERMIND](MASTERMIND.md).

# Routing v1 — raport gotowości DEV, 2026-12-25

**Gotowy do osobnej akceptacji ograniczonego pilota researchowego.** Nie uruchomiono
płatnego API. Nie potwierdzono jeszcze rzeczywistych odpowiedzi structured outputs,
końcowego usage ani jakości merytorycznej modeli. Nie jest to odbiór całego cyklu biznesowego.

## Wdrożenie i zabezpieczenia

DEV: http://localhost:8100, API/worker/PostgreSQL/n8n healthy. Alembic `upgrade head`
zakończony, rewizja **0007**, bez nowego DDL. API i worker pozostają **MOCK**,
`paid_calls_enabled=false`, budżet API i limity zadań agentów 0, trasy OpenAI wyłączone.
Klucz pozostaje w ignorowanym `.env`; dostęp wszystkich czterech modeli potwierdzono
wyłącznie przez bezpłatne metadane SDK, bez generowania odpowiedzi.

Backup przed zmianami, przy zatrzymanych API/workerze i pustej kolejce aktywnych zadań:
`.tools/deployments/routing-v1/jarvis-before-routing-v1.dump`.
SHA256: `055ACE3C858EEBED8497873EEACD80B2FB65DCE239ECB5CF0D704146FF587FAD`.
Sprawdzono katalog pg_restore; w tej iteracji nie odtwarzano DEV ani nie powtarzano
wcześniejszej próby restore na test-db. Poprzedni obraz zapisano lokalnie w
`rollback-image.txt`. Rollback instrukcji korzysta z istniejących wersji i zgód.

## Instrukcje i tokeny

Wszystkie aktywne hashe instrukcji odpowiadają pakietom w repozytorium. Synchronizacja
użyła istniejących endpointów wersjonowania, zgód i aktywacji z tokenem właściciela.
Nie poszerzono uprawnień, narzędzi ani budżetów. Domyślne żądanie nadal ma mały limit;
poniższe pojemności są górnymi granicami, nie automatycznym zużyciem.

| Agent | Aktywna wersja promptu DEV | Maksimum wyjścia | Routing v1 |
|---|---:|---:|---|
| Manager | 4 | 8192 | Sol rutynowo, Astra decyzje krytyczne i pierwsza ocena |
| Independent Reviewer | 4 | 8192 | Astra, bez tańszej degradacji |
| Market Research | 4 | 4096 | Luna ekstrakcja, Sol analiza |
| Financial Analyst | 4 | 4096 | Sol + lokalne obliczenia |
| Product Creator | 5 | 8192 | Sol + dostępne adaptery produkcji |
| Quality | 5 | 4096 | Terra, Astra trudność 3 |
| Marketing | 4 | 4096 | Luna proste, Sol trudniejsze |
| Performance | 4 | 4096 | Luna proste, Sol trudniejsze |
| Learning | 4 | 16384 | Sol |

Profile i fallbacki: [Routing v1](ROUTING_V1.md). Wejście trasy do 65536; job może
zawęzić limit. Estymacja UTF-8 z narzutem jest konserwatywną granicą, nie tokenizerem.
Rezerwacja obejmuje rzeczywiste przygotowane wejście, pełne dopuszczone wyjście
i najdroższy zapis cache 1,25. Nie obciąża każdego zadania całym kontekstem trasy.
Rozliczenie korzysta z usage SDK; reasoning zawiera się w limicie wyjścia. Niepewny
koszt pozostaje zarezerwowany, bez automatycznego retry płatnego wywołania.

## Plan jednorazowy do 10 PLN

Nowa kampania `config/campaigns/api-pilot-v1.json`: **5 → do 1 → 0**, research-only.
Nie zmienia strategii docelowej 100 → 10 → 3 i nie wznawia zakończonego Pilota 001.
Produkty, renderowanie, publikacja, płatne narzędzia i aktywacja zmian Learning są poza zakresem.

| Zadanie | Model | Limit wejścia/wyjścia | Górny koszt USD |
|---|---|---:|---:|
| Screening 5 hipotez | Luna | 32768 / 1536 | 0,004864 |
| Pogłębienie maks. 1 hipotezy | Sol | 32768 / 2048 | 0,1024 |
| Finanse i jawne braki danych | Sol | 32768 / 2048 | 0,1024 |
| Pierwsza ocena Managera | Astra | 32768 / 6144 | 0,57344 |
| Niezależna pierwsza ocena Reviewera | Astra | 32768 / 6144 | 0,57344 |
| Wnioski Learning, bez aktywacji | Sol | 65536 / 4096 | 0,2048 |

Maksymalnie **6 wywołań**, jedna próba każdego, 90 sekund/zadanie, 900 sekund runnera.
Suma graniczna **1,561344 USD**, po kursie **4,1542 PLN/USD**, buforze FX 10%
i rozliczeniowym 25%: **8,9184359616 PLN**. Bufor nie jest ustaleniem podatku.
Proponowana twarda granica 10 PLN odpowiada cap **1,75069261 USD** z tymi buforami;
nie stanowi zgody na wydatki. Źródło FX: [NBP, tabela A USD](https://api.nbp.pl/api/exchangerates/rates/a/usd/?format=json),
249/A/NBP/2026, data efektywna 2026-12-23.

Plan przygotowano 2026-12-25 01:28:54 czasu Warszawy. Hash zatwierdzanego planu:
`e77e2bcdcbc2b55de62a28b1401cec1752b935aa7f4feb17011537dd95f27daa`.
Wycena wygasa po sześciu godzinach; dokładny czas jest w lokalnym `plan.json`.
Zmiana planu, źródeł, routingu, instrukcji, polityk, cen lub wygaśnięcie wyceny wymaga
ponownego przygotowania i zatwierdzenia aktualnego hasha.

Akceptowany plan jest przypięty do istniejącego ResearchPortfolio, wspólnego budżetu
i limitu sześciu jobów; brak nowego koordynatora domenowego. Owner CLI uruchamia
wyłącznie izolowany profil `live-campaign`; zwykły worker pozostaje MOCK. Pierwsze
oceny otrzymują identyczne dane i nie widzą wzajemnych wyników. Po próbie portfel
jest zamykany, konfiguracja tymczasowa przywracana, niepewne koszty zachowane.

**Nie uruchamiać poniższego polecenia przed osobną zgodą właściciela:**

```powershell
.\.venv\Scripts\python.exe -m scripts.run_campaign --plan-dir artifacts/api-pilot-v1 --approved-limit-pln 10 --approved-plan-sha256 <zatwierdzony-hash> --approval-ref <referencja-zgody>
```

## Źródła i narzędzia

Wykonano 10 rzeczywistych bezpłatnych wyszukiwań StackExchange/3dprinting i HN.
Rejestr zawiera 47 obserwacji/unikalnych URL, w tym jawne importy źródeł platform.
Konserwatywny filtr tytułów/kontekstu dopuścił 9 obserwacji, dotyczących jednej z pięciu
hipotez; pozostałych 38 nie wysyłamy modelom. Filtr nie jest potwierdzeniem popytu.
Nie ma zweryfikowanej sprzedaży ani kompletnej ekonomiki. Brak dowodów może poprawnie
zakończyć kampanię bez rekomendowanego produktu.

Lokalne artefakty: `artifacts/api-pilot-v1/{plan,readiness,sources}.json`,
`sources.html`, cache wyszukiwania. Są ignorowane w Git, dostępne do przeglądu lokalnie.
Do modeli trafiają ograniczone fragmenty wraz z URL, tytułem i datą pobrania,
bez dopowiadania brakujących cen czy sprzedaży.

Lokalne generowanie i techniczne QA przeszły dla HTML, XLSX, PDF, SVG, n8n JSON,
OpenSCAD i CadQuery. To kontrole plików, nie odbiór produktu ani uruchomienie workflow n8n.
**Blender nie przeszedł wykonania w sandboxie** (`product_tool_failed_blender`);
diagnostyka wskazała limit rozmiaru pliku. Próba kompresji nie rozwiązała problemu
i została wycofana. Nie zwiększono limitów bezpieczeństwa. Blender wymaga osobnej
naprawy przed kampanią produkcyjną, ale nie jest potrzebny w obecnym research-only.
Zdalne platformy sprzedaży pozostają niepodłączone; niczego nie publikowano.

## Wykonane sprawdzenia i dalszy odbiór

- Ruff oraz sześć celowanych testów routingu/admission/wyceny: zaliczone.
  Baza testów wyłącznie jarvis_test; wszystkie dziewięć ról przyjęto bez dispatchu,
  z oczekiwaniem na zgodę i zerową liczbą prób. Początkowa nieaktualna migracja obrazu
  testowego została skorygowana montowaniem bieżącego katalogu migracji.
- Health/readiness HTTP 200; authenticated `/v1/learning/models` dla Mock i realnych
  kohort oraz `/v1/learning/analysis` HTTP 200. Aktywne prompty zgodne, realne trasy wyłączone.
- Koszty/tokeny, czas adaptera i całej próby, sukces techniczny i niezależne oceny jakości
  są czytane z kanonicznej historii. Brak jakości/historycznych pomiarów pozostaje null.
  Learning proponuje zmiany przez istniejące review, mierzalny pilot, zgodę i rollback.
- Bez pełnej regresji, zmian UX/UI, płatnej generacji i publikacji. Commit z `[skip ci]`
  pomija pełną regresję automatycznego workflow push; nie deklarujemy zielonego CI.

Pozostała bramka dla tego zakresu: **jednorazowa zgoda właściciela na limit 10 PLN
i aktualny hash planu**. Po wykonaniu trzeba uzgodnić usage z kosztami/rezerwacjami,
ocenić kompletność structured outputs i niezależne rekomendacje oraz zapisać ograniczenia.
Nie ma jeszcze dowodu jakości pracy tych modeli w rzeczywistej kampanii tego systemu.

Dokumentacja ceny i kontraktów:
[OpenAI pricing](https://developers.openai.com/api/docs/pricing?context-length=short&latest-pricing=standard),
[Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching).
