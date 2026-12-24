# Dynamiczne produkty — implementacja przed walidacją

Stan 2026-12-24: kod jest niewdrożony. Nie uruchomiono testów, buildów, native tools,
generowania plików ani płatnego API. Zachowano poprzednią ścieżkę legacy i istniejące UI.

## Kontrakt

`ProductSpec.design_brief` oraz `requirements` są niezmiennym kontraktem produktu.
Creator proponuje `ProductSpec.design`: implementację w ograniczonym języku danych,
nie kod Python/SCAD, ścieżkę do programu ani instrukcję instalacji zależności.
`selection=auto` dobiera najmniejszy dostępny zestaw adapterów, uwzględniając wymagane
formaty, edytowalność, rzeczywisty render Blender, preferencje i allowed_adapters.
Jawne formats pozostają wiążące. Brak technologii nie daje pozornego sukcesu.

Przykładowy obiekt generation do adaptacyjnego workflow lub handoffu produktu portfela:

```json
{
  "selection": "auto",
  "requirements": {
    "category": "utility_3d",
    "deliverables": ["stl"],
    "editable": true
  },
  "design_brief": {
    "goal": "Design a compact original cable guide with an unobstructed passage",
    "customer": "Home office users",
    "allowed_adapters": ["openscad", "cadquery", "blender"],
    "max_revision_rounds": 2,
    "checks": {
      "min_extents_mm": [30, 10, 5],
      "max_extents_mm": [150, 80, 40],
      "min_volume_mm3": 100,
      "watertight": true,
      "visual_targets": ["stl"],
      "visual_criteria": ["Inspect the silhouette and arrangement of openings in the attached views"]
    }
  }
}
```

Nie jest to wykonana produkcja ani dowód popytu. Creator ma wypełnić design; podane
granice i kryteria są wiążące także w poprawkach. Bez design_brief działają stare receptury.

## Zakres języka

| Komponent | Możliwości | Granice |
| --- | --- | --- |
| solid | Box/cylinder/sphere, union/difference/intersection, translacje i rotacje | 32 węzły, DAG, głębokość 10, koszt rozwinięcia 128, mm |
| sheet | Kontrolowane kolumny tekstowe/liczbowe i działania + − × ÷ | 12 kolumn, 200 wierszy, bez dowolnych formuł, makr i linków |
| drawing | Prostokąty, elipsy, linie i tekst, SVG oraz PNG | 64 elementy, płótno 640 × 480, bez skryptów i zasobów zewnętrznych |
| workflow_stages | Graf kolejnych literalnych rekordów n8n | Do 8 Set po Manual Trigger, nieaktywny, bez expressions/credentials/network |
| PDF/HTML | Oryginalna treść sekcji, instrukcje i wymagane teksty | Bez dowolnego HTML/JS; brak zintegrowanego renderera wizualnego PDF/HTML |

Cylinder: size_mm[0] oznacza średnicę, size_mm[2] wysokość; sphere używa średnicy
size_mm[0]. Box i cylinder mają podstawę na z=0 przed transformacją; sphere jest
centrowana. Boolean operuje na już przekształconych operandach, potem stosuje własną
rotację i translację. Referencje muszą wskazywać wcześniejsze węzły.

Adapter zawiera design_builder, design_outputs i design_component oraz własną wersję
i wykrywanie zależności. Rozszerzenie wymaga zaufanego kodu hosta i odpowiednich
kontraktów/niezależnej walidacji. Model nie rejestruje sam narzędzi ani nie uruchamia kodu.

## Pętla i wersje

W adaptacyjnym workflow Creator generuje projekt, host wykonuje adaptery, a istniejący
finalize zapisuje Artifact/ArtifactFile z projektem, planem, receipt i SHA256. Quality
ponownie czyta pliki i ocenia je według niezmiennego briefu. Negatywne QA tworzy nową
wersję przez istniejącą pętlę Creator ↔ Quality; nie nadpisuje starej ani jej akceptacji.

Błąd wykonania projektu może zlecić nowe zadanie naprawcze tylko przy znanym koszcie
i dozwolonym kodzie błędu. Niepewne płatne wywołanie nie jest ponawiane. Historyczne
zadanie pozostaje failed; host przypina naprawę i przekierowuje oczekujących konsumentów,
zachowując obowiązkowe niezależne QA. Nie rozszerza to uprawnień, gate właściciela,
limitu rewizji, max_steps, deadline ani budżetu workflow/kampanii.

Samodzielny `/products/build` pozostaje pojedynczym generatorem Mock; automatyczna
pętla należy do istniejącego workflow, nie do nowego równoległego kontrolera.

## Walidacja i obraz

Mesh sprawdzany jest według granic wymiarów i minimalnej objętości briefu, topologii
oraz limitu trójkątów. Arkusz ma sprawdzane rzeczywiste nagłówki, wiersze i dokładny
zestaw bezpiecznych formuł. Opcjonalne checks.sheet_reference_cases zawierają inputs
i expected jako listy `{key, value}`; niezależny interpreter Decimal sprawdza działania,
puste dane, dzielenie przez zero i zaokrąglenie do 4 miejsc. Nie uruchamia Excel/LibreOffice.
Bez przypadków zakres raportu pozostaje strukturalny. Treści i grafy są sprawdzane
według zapisanej specyfikacji, nie stałego układu tacki/Expenses.

Blender daje render sceny; pozostałe CAD mają jawnie opisane projekcje rzeczywistego
STL, a arkusz projekcję kolumn. SVG i PNG powstają z tych samych figur, ale fonty
przeglądarki mogą różnić się od PNG. Nie udajemy renderera PDF/HTML ani testu fizycznego.
`visual_targets` wskazuje formaty do oceny; bez niego przyjmowane są wybrane formaty
produktu. Niepokryte cele, brak obrazów lub więcej niż 2 widoki blokują płatne admission.

`visual_quality` czyta maksymalnie 2 zapisane PNG, sprawdza ich hashe i tworzy bounded
JPEG do 512 px. Snapshot i zgoda obejmują obrazy oraz kryteria. Wynik multimodalny
odwołuje się do konkretnych file_id; host wymaga pokrycia wszystkich kryteriów i celów.
Mock nigdy nie potwierdza wizualnego pass. Brak wykonalnej oceny wizualnej eskaluje
zamiast samoczynnie płacić lub bezcelowo regenerować produkt.

## Konfiguracja przed realnym użyciem

`config/vision_policy.json` jest **wyłączony**, models jest puste. Dla konkretnego,
zweryfikowanego modelu właściciel musi przypiąć detail, image_tokens_upper_bound,
verified_at, valid_until i source. Nie zakładamy stałej liczby tokenów dla low.
Kwota obejmuje normalne stawki wejścia trasy, obrazy mieszczą się w jej rezerwowanym
limicie, a rzeczywiste usage rozlicza obecny silnik. Stosujemy istniejące zgody na
kampanię/job, model/provider, ceny/FX, LIVE i flagę płatnych wywołań.

Duży schemat może wymagać jawnie zatwierdzonej trasy o większym wejściu (do 65536),
z odpowiednią rezerwacją. Nie zwiększono istniejących tras i budżetów automatycznie.
Hash kontraktu wyniku jest przypięty do nowych zadań; stare płatne snapshoty wymagają
nowego zgłoszenia i zgody. Nowe prompty Creator/Quality v5 są kandydatami, bez aktywacji.

Format obrazu i tokenizacja: [OpenAI Docs](https://developers.openai.com/api/docs/guides/images-vision).
Plan walidacji i stan DEV: [MASTERMIND](MASTERMIND.md).
