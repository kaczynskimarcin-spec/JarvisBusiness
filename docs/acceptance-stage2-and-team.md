# Raport weryfikacji etapu 2 i zespołu agentów

Data: 2026-12-21. Środowisko: DEV, Windows/Docker, projekt `jarvisbusiness`.
Repozytorium prywatne: `kaczynskimarcin-spec/JarvisBusiness`.

## Wynik i granice odbioru

Wdrożono i sprawdzono działający silnik, dziewięć ról, współpracę przez trwałą kolejkę,
pamięć, kontrolę kosztów, akceptacje i dashboard. System jest przygotowany do pierwszego
kontrolowanego testu OpenAI po zgodzie właściciela i konfiguracji klucza. Testy MOCK
potwierdzają działanie oprogramowania, nie jakość realnych modeli ani opłacalność biznesu.

Domyślny stos pozostaje **MOCK**, API budget 0, płatne wywołania wyłączone,
27 tras OpenAI nieaktywnych, harmonogramy n8n nieaktywne. Plan 500 PLN nie zasila
konta i nie stanowi zgody na wydatki. **Nie wykonano płatnych zapytań API.**

Pełna ścieżka obrazów, produkcyjny wizualny QA, kolejne formaty produktów i źródła
marketplace wymagają dalszych integracji, danych lub autoryzacji. Nie są objęte pozytywnym
wynikiem testów biznesowych. Aktualny rzeczywisty artefakt to samodzielny workbook HTML
z manifestem, raportem QA i pobieralnym ZIP. Nie odbyła się publikacja ani sprzedaż.

## Zakres wdrożony

| Obszar | Implementacja i dowód |
|---|---|
| Agent Registry | 9 ról, odrębne obowiązki, instrukcje, kontrakty wejścia/wyjścia, polityki, narzędzia i pamięć |
| Model Router | Konfigurowalne role/complexity/provider/cena/limity, ważność cennika, snapshot; bez ukrytego droższego fallbacku |
| OpenAI Provider | Oficjalny SDK 3.74.1, Responses, strict JSON schema, usage, refusal/incomplete, błędy, retry SDK wyłączone |
| Prompt Registry | Niezmienne wersje z hashem, historia, zatwierdzana aktywacja i rollback, wykrywanie nieaktualnych decyzji |
| Budget Manager | Atomowe rezerwacje na system/agenta/zadanie, Decimal, rozliczenie, idempotencja, held/uncertain po awarii |
| Approval Engine | Osobny owner token, approve/reject/expire, dokładny zakres decyzji, audyt |
| Execution Engine | Dotychczasowa kolejka i worker, fencing prób, ograniczone retry, proces z twardym timeoutem, pause/stop |
| Audit Log | Job/run, agent, instrukcja/hash, model, wynik/błąd, czasy, tokeny i koszt; bez sekretów w logach |
| Workflow | 11 kroków, niezależne pierwsze oceny, zgoda na prototyp, blokada po QA fail, limit kroków/deadline |
| Research | Rzeczywisty HN/Algolia i import właściciela, cache/deduplikacja, pochodzenie, wiarygodność; brak danych nie jest popytem |
| Financial / Performance | Deterministyczne obliczenia Python/Decimal, brakujące wartości pozostają nieznane |
| Learning | Kandydaci promptów, niezależny review, 20–30 par baseline/candidate, koszt/czas/oceny, brak aktywacji na podstawie mock |
| Dashboard | React/TypeScript, 9 agentów, źródła, decyzje, budżety/tokeny, zadania, prompt/model registry, Learning, harmonogramy, audyt |
| n8n | Codzienny, cotygodniowy i miesięczny szablon + health; zainstalowany caller credential, wszystkie nieaktywne |

Manager i Reviewer otrzymują identyczny bajtowo pakiet przed pierwszą decyzją; Reviewer
nie widzi oceny Managera. Pamięć historyczna pozostałych ról jest ograniczona do dwóch
własnych wpisów po 500 znaków. Modele nie mają narzędzi do zmiany uprawnień, budżetu
ani aktywowania instrukcji. Learning nie modyfikuje aktywnego promptu samodzielnie.

## Wykonane testy

| Kontrola | Wynik |
|---|---|
| Ruff check + format | PASS, 51 plików Python |
| Backend pytest w Docker/PostgreSQL | **70 passed**, 49.03 s |
| TypeScript strict + Vite build | PASS, frontend w obrazie runtime |
| Playwright, rzeczywisty Chromium | **2 passed**, desktop 1440×1000 i mobile 390×844, 8.7 s |
| Pełny przepływ API/worker MOCK | PASS, 9 ról / 11 kroków, owner gate, niezależność wejść, ZIP i testy HTML |
| Regresja etapu 1 | PASS, wszystkie 11 kontroli, w tym 16 zadań na dwóch workerach, retry, timeout, SIGKILL i restart stosu |
| Rzeczywisty publiczny research | PASS, 8 obserwacji HN; 0 wywołań modelu i 0 twierdzeń o sprzedaży |
| n8n sync | PASS, caller credential zainstalowany, wszystkie 4 workflow nieaktywne, pliki tymczasowe usunięte |
| Backup/restore | PASS, rzeczywisty pg_dump/pg_restore na dwóch izolowanych bazach test-db |
| Skan indeksu Git | PASS, bez lokalnych sekretów, `.env`, artefaktów i zależności instalacyjnych |
| GitHub Actions | **SUCCESS** — [run 50868910010](https://github.com/kaczynskimarcin-spec/JarvisBusiness/actions/runs/50868910010): 70 testów, 2 przeglądarki, build i restore |

Testy backendu obejmują równoległe rezerwacje 12 konkurujących zadań i dokładne
dopuszczenie 5 przy limicie 5 USD, przekroczenie limitów, wielokrotne settle, niepewny
koszt po awarii, 400/401/403/404/429/500 i brak retry SDK, odmowę/niepoprawną odpowiedź,
odwołanie praw narzędzi, separację caller/owner, wygasanie decyzji, aktywację/rollback
instrukcji, izolację pamięci, błędne wejścia i blokadę Learning po mock ewaluacji.
Transport OpenAI/Ollama/Images w testach jest kontrolowanym fake HTTP, nie realnym API.

Kod wdrożenia zapisano i wypchnięto w commicie
[`9b43109530e7a7ea30a2a5752bd6e7436e1da95e`](https://github.com/kaczynskimarcin-spec/JarvisBusiness/commit/9b43109530e7a7ea30a2a5752bd6e7436e1da95e).
Na GitHub Actions backend przeszedł w 11.43 s, Playwright w 3.8 s, a osobny rzeczywisty
drill przywrócenia zakończył się identycznymi hashami i licznością danych. Raport i instrukcje
obsługi zapisano w osobnym commicie dokumentacji; nie zmienia on działającego kodu.

Lokalne raporty w ignorowanym `artifacts/`: `tests-memory.log`, `e2e-acceptance.log`,
`smoke.json`, `team-smoke.json`, `research-smoke.json`, `backup-restore.json`,
`n8n-sync-final.log`, `dashboard-desktop.png`, `dashboard-mobile.png`.
Nie publikujemy trace przeglądarki ani konfiguracji zawierającej lokalne tokeny.

## Backup, migracje i kompatybilność

Migracja `0002` zachowała 20 wcześniejszych zadań DEV. Test sprawdza aktualny schemat,
upgrade, pusty downgrade i ponowny upgrade. Downgrade z danymi etapu 2 jest zablokowany,
aby nie usuwać danych; cofnięcie instrukcji nie wymaga downgrade schematu.

Drill utworzył wyłącznie `jarvis_backup_drill_8e10a49f` i
`jarvis_restore_drill_8e10a49f` na serwisie `test-db`, następnie usunął obie bazy.
Porównano wszystkie 18 tabel, w tym 9 agentów, 9 wersji instrukcji, 54 trasy,
zadanie, run, receipt i koszt. Hash danych przed/po jest identyczny:

`2b8d416232a580fc857bbb7903e463353e53b6a80e96f9a78c2a2e50f774b5fc`

Nie odtwarzano dumpu na DEV ani n8n. Testy nie usuwają wolumenów. API, worker,
PostgreSQL i n8n są healthy; dashboard/API działa na 8100, n8n na 5688, baza nie
publikuje portu. Infrastruktura ResolveAI nie była modyfikowana.

## Do decyzji właściciela

Przygotowany test to **jedno** zadanie structured output przez ekonomiczną trasę,
jedna próba, do 256 output tokens, timeout 30 sekund, maksymalnie **10 PLN łącznie**.
Z kursu NBP 4,1420 i 10% buforu FX wynika limit 2,19481146 USD; parametry muszą
pozostać aktualne przy uruchomieniu. Koszt niepewny zatrzymuje zadanie i pozostaje held.
Ponowne użycie identyfikatora tej samej zgody nie tworzy drugiego płatnego zadania.

Uruchomienie wymaga odrębnej, jednorazowej zgody właściciela oraz klucza w lokalnym,
ignorowanym `.env`. Nie należy podawać klucza w czacie. Szczegóły: [plan testu](live-test-plan.md).
Zgoda nie aktywuje całego pilotażu, harmonogramów, obrazów, reklam ani publikacji.

Przed właściwym eksperymentem potrzebne będą również rzeczywiste założenia kosztowe,
autoryzowane dane o popycie, ocena jakości wyniku i osobne decyzje o dalszych wydatkach.
Aktualne możliwości i ograniczenia: [status integracji](integrations.md).
