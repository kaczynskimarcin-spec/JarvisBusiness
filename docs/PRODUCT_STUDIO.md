# Pracownia produktów — Product Creator i Quality

Naprawa natywnej produkcji 2026-12-25: wyłączone audio Blendera, systemowy NumPy
dla jego interpretera, eksport i techniczna walidacja GLB obok STL/BLEND/PNG.

## Dynamiczny Product Engine

Dodano projektowanie przez `ProductSpec.design_brief` i deklaratywny `design`,
kompozycję brył, kolumn/formuł i grafiki oraz niezależną walidację zależną od wymagań.
Poprawki korzystają z istniejącego workflow i budżetów. Przygotowano multimodalne QA
z obrazami zapisanych artefaktów; `config/vision_policy.json` podaje górny limit tokenów obrazu.
Zdjęcia części oglądają też Twórca, Manager i Reviewer. Bez ważnej wyceny obrazy nie są wysyłane.
Bryła musi mieć zlecone funkcje, zmierzone w pliku (`checks.fits`, opis w
[przebiegu kampanii](agent-collaboration.md#kontrola-jakości)); to pomiar siatki, nie wydruku.
Twórca może też rzeźbić (`solid.sculpture`): podaje miękkie kończyny jako linie z promieniem,
pociągnięcia dłuta (miękkie albo o ostrej krawędzi), gotowe oczy, nos i uśmiech oraz fakturę.
Kończynę można spłaszczyć (uszy, płetwy, liście). Plik ma do 150 000 trójkątów. Blender (`app/native_sculpture.py`) stapia je w jedno ciało, a
dokładne części robi OpenSCAD. Rzeźbę z nimi łączy Manifold, więc plik jest szczelny; gdy się nie
uda, łączy je Blender. Istoty żywe i rośliny Twórca ma rzeźbić, a uchwyty i pudełka składać z brył.
Kontrole formatów nie potwierdzają jakości biznesowej lub fizycznej przydatności.
Poniższy opis receptury legacy nie ogranicza ścieżki deklaratywnej. [Aktualny plan](MASTERMIND.md).

## Zakres

Pracownia tworzy prawdziwe pliki bez OpenAI, opłat i publikacji. Decyzje i treści Mock
są oznaczone jako symulacja; zapisany STL, XLSX, PDF itd. jest rzeczywistym plikiem.
Nie stanowi to wykonania eksperymentu sprzedażowego ani potwierdzenia popytu.

Pierwsza kontrolowana receptura `utility-tray-and-business-kit-v1` obejmuje oryginalną,
otwartą tacę użytkową oraz zestaw dokumentów biznesowych. To ograniczony zestaw
parametrycznych generatorów, nie dowolne wykonywanie kodu wygenerowanego przez LLM.

| Format / narzędzie | Rzeczywiste pliki | Kontrola |
| --- | --- | --- |
| Blender, CPU | STL, GLB, `.blend`, PNG 640×480, źródło Python | Zamknięta siatka, orientacja, wymiary, objętość, jednostki GLB i niepusty render |
| Zdjęcia (`photos`), Blender | Cztery PNG 800×600 gotowego pliku STL: dwie strony, przód i zbliżenie szczegółów | Wymiary i niepusty obraz |
| OpenSCAD i Manifold | Edytowalny SCAD, STL | Siatka i wymiary jak wyżej |
| CadQuery | STL, STEP, źródło Python | Poprawny solid przed eksportem; porównanie wymiarów i objętości STL |
| openpyxl | XLSX: Expenses i Instructions | Formuły kwot brutto i sumy, walidacja wejścia, zamrożony nagłówek, brak makr/linków |
| ReportLab / pypdf | PDF z oryginalnymi sekcjami | Odczyt stron/tekstu, brak aktywnej zawartości |
| SVG | Schemat tacy z opisem parametrów | Parser XML, zamknięta lista elementów, brak skryptów, DTD, zdarzeń i linków |
| n8n | Nieaktywny JSON Manual Trigger → Edit Fields | Wersje i parametry węzłów, graf bez cykli, literały, brak poświadczeń i integracji |
| HTML | Dotychczasowy workbook | Zachowana kompatybilność etapu 1/2 i wcześniejszych produktów |

Wymiary STL podawane są w mm; STL sam nie zapisuje jednostek, więc jednostki pozostają
w parametrach, raporcie i instrukcjach. SVG to schemat, nie rysunek CAD w skali.
XLSX wymaga Excel/LibreOffice do przeliczenia — openpyxl nie oblicza formuł. Szablon
nie zawiera fikcyjnych danych sprzedażowych. Testy plików nie zastępują fizycznego
wydruku, sprawdzenia dopasowania, ergonomii ani wizualnej oceny człowieka/modelu.
Podgląd PDF w dashboardzie przedstawia tekst odczytany z rzeczywistego dokumentu.

## Dashboard i API

Otwórz `http://localhost:8100`, zaloguj się i wybierz **Produkty → Utwórz ręcznie**. Wybierz formaty,
nazwę i wymiary. Przycisk **Utwórz rzeczywiste pliki · 0 PLN** dodaje zadanie do istniejącej
kolejki, wymuszając Mock Provider i zerowy koszt. Dostępność narzędzi pochodzi z backendu;
brak programu powoduje jawny błąd, bez zastępowania obiecanego formatu dokumentem HTML.

Portfolio zawiera obracany i skalowany podgląd rzeczywistej siatki STL, render PNG,
SVG, tabelę arkusza, tekst PDF, strukturę n8n, źródła oraz pobieranie plików/ZIP.
Zakładka Raport jakości uruchamia Quality Agent na zapisanym produkcie. Dopiero
po poprawnej ocenie możliwy jest wniosek o akceptację prywatnego prototypu. Zatwierdzenie
i odrzucenie wymaga tokena właściciela. Wniosek wygasa po 24 h i jest związany z hashem
pliku/raportu/instrukcji oraz konkretnym zadaniem QA. Akceptacja nie publikuje produktu.

Wszystkie endpointy wymagają tokena dostępu:

| Metoda / ścieżka `/v1` | Działanie |
| --- | --- |
| GET `/products/tools` | Rzeczywista dostępność i wersje narzędzi |
| POST `/products/build` | `{title, generation}`; `Idempotency-Key`; wyłącznie Mock |
| GET `/products`, `/products/{id}` | Portfolio, pliki, raporty i status akceptacji |
| GET `/products?deleted=true` | Kosz produktów |
| DELETE `/products/{id}` | Właściciel: odwracalne usunięcie z portfolio; aktywna praca je blokuje |
| POST `/products/{id}/restore` | Właściciel: przywrócenie bez uruchamiania zadania |
| POST `/products/{id}/quality` | Idempotentne zadanie Quality; `Idempotency-Key` |
| GET `/products/{id}/files/{file_id}` | Autoryzowany download z weryfikacją SHA-256 |
| GET `/products/{id}/files/{file_id}/preview` | Sprawdzony podgląd danych |
| GET `/artifacts/{id}/download` | ZIP z plikami, manifestem i QA; także stare HTML |
| POST `/products/{id}/acceptance` | Wniosek o akceptację po przejściu Quality |
| POST `/approvals/{id}/decision` | Istniejąca decyzja właściciela |

Przykładowa receptura:

```json
{
  "title": "Original desk organizer",
  "generation": {
    "formats": ["blender", "openscad", "cadquery", "xlsx", "pdf", "svg", "n8n"],
    "dimensions": {"width_mm": 100, "depth_mm": 70, "height_mm": 25, "wall_mm": 3},
    "worksheet_rows": 20,
    "workflow_fields": [{"name": "product", "value": "Original product"}]
  }
}
```

`CreatorInput.generation`, `ProductOutput.generation` i `WorkflowCreate.generation`
używają tego samego schematu. Receptura wejściowa ma pierwszeństwo przed propozycją
modelu. Przepływ biznesowy nadal wymaga dotychczasowej zgody przed produkcją;
Manager i Reviewer oceniają niezależnie. Brak `generation` zachowuje dotychczasowy HTML.

## Zapis, awarie i bezpieczeństwo

Model Quality otrzymuje zwięzły pakiet z wynikiem każdego pliku, rodzajami kontroli
i błędami. Pełny raport pozostaje w bazie i jest ponownie sprawdzany przy finalizacji.
Nie zwiększamy limitów tokenów, aby zmieścić powtarzalne hashe i szczegóły wszystkich
14 plików. Podgląd raportu w dashboardzie nadal pokazuje pełne wyniki kontroli.

Migracja `0004` dodaje tylko `artifact_files`. Rzeczywiste bajty są trwale przechowywane
w PostgreSQL jako BYTEA, razem z SHA-256, typem i rozmiarem. Download tworzy zwykłe
pliki z tych bajtów. Źródła i pliki tymczasowe powstają w odrębnym katalogu `/tmp`;
wyniki trafiają do bazy wyłącznie przy skutecznym, aktualnym zakończeniu zadania.
Nie potrzeba nowego serwisu, wolumenu ani przebudowy bazy. Backup obejmuje pliki
automatycznie. Zachowany jest fencing kolejki i unikalny produkt na zadanie.

Natywne programy otrzymują wyłącznie kontrolowaną recepturę i minimalne środowisko,
bez kluczy API, URL bazy i tokenów właściciela. Nie wykonują kodu ani ścieżek z odpowiedzi
modelu. Parametry, formaty, wielkość plików (8 MB/pliki, 16 MB/pakiet), czas i wątki
renderowania są ograniczone. Worker na Linux kończy całą grupę procesów po anulowaniu
lub timeout. Polityka agenta jest ponownie sprawdzana przy finalizacji; błąd narzędzia
zachowuje ewentualne dane rozliczeniowe providera. Podglądy nie wykonują HTML ani źródeł;
download ma CSP sandbox, nosniff i sprawdzanie integralności.

Wspólny obraz aplikacji jest większy, ponieważ zawiera natywne programy oraz CadQuery.
To świadomy koszt lokalnego, bezpłatnego wykonania; API i worker pozostają zgodne i
korzystają z dotychczasowych portów oraz usług. Programy z Debiana są instalowane z
repozytorium Bookworm przez HTTPS; dokładne wersje CLI zapisuje manifest produktu.
Biblioteki Python mają przypięte wersje i hash-lockfile.

Instrukcje Product Creator v3 i Quality v3 są wersjonowane przez istniejący rejestr.
`scripts/sync_agent_prompts.py --agents product-creator quality` przygotowuje wersje;
aktywacja wymaga `--activate --activation-reason ...` i przechodzi istniejący mechanizm
akceptacji z tokenem właściciela. Pozostałe role i budżety nie są zmieniane.

## Testowanie

`docker compose --profile test build api tests`, następnie
`docker compose --profile test run --rm tests` uruchamiają testy na `jarvis_test`.
Testy wymagają rzeczywistych Blender/OpenSCAD/CadQuery w obrazie; nie pomijają po cichu
testów geometrii. Zestaw obejmuje generowanie, walidację, uszkodzone pliki, uprawnienia,
idempotencję, fencing, autoryzację, wygasanie/odrzucanie akceptacji i integralność downloadów.

Testy Playwright `products.spec.ts` sprawdzają proces w desktopie i telefonie na izolowanym
backendzie Mock, w tym rzeczywiste pobieranie PNG/ZIP, podglądy, QA i decyzję właściciela.

Dokumentacja źródłowa:
[Blender CLI](https://docs.blender.org/manual/en/latest/advanced/command_line/render.html),
[OpenSCAD CLI](https://files.openscad.org/documentation/manual/Using_OpenSCAD_in_a_command_line_environment.html),
[CadQuery eksport](https://cadquery.readthedocs.io/en/stable/importexport.html),
[openpyxl walidacja](https://openpyxl.readthedocs.io/en/stable/validation.html),
[ReportLab](https://docs.reportlab.com/reportlab/userguide/ch1_intro/),
[n8n eksport/import](https://docs.n8n.io/workflows/export-import/).
Są to narzędzia używane lokalnie; nie jest to dołączanie silnika n8n do sprzedawanego
produktu ani zgoda na dystrybucję zależności. Sprzedawane pliki i licencję wydania
zatwierdza właściciel w odrębnym kroku publikacji.
