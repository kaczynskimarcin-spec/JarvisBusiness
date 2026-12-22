# Odbiór pracowni produktów — 2026-12-22

Status: wdrożono w DEV; pełna weryfikacja lokalna PASS. Bieżący wynik CI jest dostępny
w [GitHub Actions dla main](https://github.com/kaczynskimarcin-spec/JarvisBusiness/actions/workflows/ci.yml).

## Rezultat

Product Creator tworzy rzeczywiste pliki przez istniejącą kolejkę i worker.
Quality ponownie sprawdza zapisane bajty, integralność oraz wymagania formatu.
Wersjonowane instrukcje obu agentów mają w DEV aktywną wersję 4; pozostałe role,
uprawnienia, budżety, harmonogramy, dane i porty pozostają zachowane.

Pierwsza receptura `utility-tray-and-business-kit-v1` obsługuje parametryczną otwartą
tacę oraz dokumenty biznesowe. Pełny zestaw siedmiu formatów tworzy 14 plików:
STL z trzech narzędzi, BLEND, STEP, SCAD, render PNG, źródła i parametry, XLSX,
PDF, SVG i nieaktywny workflow n8n. HTML pozostaje dostępny dla starszych zadań.
To konkretna rodzina produktów, nie dowolne wykonywanie kodu lub modelowanie CAD.

Dashboard **Produkty** zawiera portfolio, obracany i skalowany podgląd STL, PNG/SVG,
arkusz, tekst PDF, workflow, źródła, instrukcje odtworzenia, pobieranie plików/ZIP,
pełne raporty QA i status akceptacji. Decyzja właściciela dotyczy prywatnego prototypu
i konkretnego zestawu plików/QA; nie uruchamia publikacji.

## Dowody weryfikacji

| Obszar | Wynik |
| --- | --- |
| Pełna regresja gotowego obrazu | 125 PASS; PostgreSQL `jarvis_test`; 141,16 s |
| Natywne 3D | Blender, OpenSCAD i CadQuery rzeczywiście uruchomione; porównane wymiary, objętości i zamknięcie siatek; render CPU |
| Maksymalna paczka | 14 rzeczywistych plików, kontrola Quality, podglądy/download, autoryzacja, akceptacja i idempotencja w teście integracyjnym |
| Limity wejścia Quality | Około 2,3 KB pakietu dla modelu; pełny raport pozostaje w bazie; bez zwiększenia limitów modeli/budżetu |
| Błędy i uprawnienia | Niedostępne narzędzie, błędna receptura, uszkodzone pliki, nieaktualna polityka i hash, wygasanie/odrzucanie decyzji, anulowanie i sprzątanie procesów/plików |
| Rozliczenie | Błąd generatora zachowuje dane rozliczeniowe providera; testy z Mock/fake HTTP; brak płatnego wywołania |
| Backup/restore | Rzeczywiste pg_dump/pg_restore na dwóch losowych bazach test-db; zgodne hashe/liczby wszystkich tabel, w tym 4 pliki binarne; DEV nie eksportowany ani odtwarzany |
| n8n 3.6.8 | Import i wykonanie Manual Trigger → Edit Fields w jednorazowym kontenerze bez sieci; wynik potwierdzony; workflow nieaktywny |
| React / TypeScript / Vite | Build PASS |
| Ruff i zależności | Check/format PASS; hash-lockfile; pip check PASS |
| Desktop / telefon | 12 PASS, 6 minut; rzeczywiste pliki, podglądy, pobieranie, QA, akceptacja i regresja centrum zarządzania |
| GitHub Actions | Pełny pipeline po push; [aktualny wynik](https://github.com/kaczynskimarcin-spec/JarvisBusiness/actions/workflows/ci.yml) |

Scenariusze zmieniające stan w przeglądarce wykonują się kolejno, ponieważ korzystają
z jednej rzeczywistej kolejki. Nie wywołują OpenAI i nie udają faktycznych wyników sprzedaży.
Pełna regresja jest uruchamiana z gotowego obrazu, bez narzutu montowania źródeł z Windows.

## Stan lokalny i granice odbioru

API i worker mają zdrowy status, schemat `0004`, a backend potwierdza dostępność wszystkich
generatorów. W DEV: Blender 3.4.1, OpenSCAD 2021.01, CadQuery 2.8.0, openpyxl 3.1.5
i ReportLab 5.1.3. Usługi PostgreSQL i n8n zachowują wcześniejsze dane oraz konfigurację.
Istniejące pięć artefaktów pozostało w portfolio; nowe scenariusze testowano na izolowanej bazie.

Tryb DEV: `APPROVAL_REQUIRED`, płatne wywołania wyłączone. Liczniki OpenAI nadal wynoszą
zero. Nie wykonano płatnego API, publikacji, aktywacji harmonogramów, zakupu ani reklamy.

Pliki są rzeczywiste, decyzje/treści AI w testach pochodzą z jawnego Mock Provider.
Nie potwierdzono popytu, sprzedaży, dopasowania fizycznego ani ergonomii wydruku.
openpyxl nie przelicza formuł — XLSX zawiera sprawdzone formuły i walidację, do obliczeń
potrzebuje Excel/LibreOffice. Podgląd PDF jest tekstowy. Walidacja plików i niepusty render
nie stanowią niezależnej wizualnej oceny modelu AI ani akceptacji biznesowej właściciela.

Obsługa, API i odtwarzanie: [PRODUCT_STUDIO.md](PRODUCT_STUDIO.md).
