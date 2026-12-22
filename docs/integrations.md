# Integracje — stan jawny

| Integracja | Stan i weryfikacja |
|---|---|
| OpenAI Responses / SDK 3.74.1 | Zaimplementowana, testowana z oficjalnym SDK i fake HTTP; brak płatnego wykonania i potwierdzenia dostępu konta |
| Structured outputs | Oddzielne schematy ról, odmowy, incomplete, usage, błędy API i wyłączone retry SDK |
| OpenAI images generate/edit | Rzeczywiste metody SDK i test kontraktu transportu; odłączone od automatycznej ścieżki, wymagają osobnej wyceny i zgody |
| Vision | Adapter przyjmuje ograniczone inline obrazy dopiero z osobną wyceną; produkcyjny wizualny QA nie został wykonany |
| HN/Algolia i Stack Exchange | Rzeczywiste publiczne API; kampania zebrała 574 obserwacje, filtr tytułu/kontekstu dopuszcza 234; to dyskusje, nie dane sprzedaży. Cache, backoff, quota i pochodzenie w collectorze |
| Dane właściciela | Import z pochodzeniem; jakość i prawa deklarowane przez właściciela, nie automatycznie potwierdzane |
| Płatny szeroki search / marketplace API | Nieaktywny; wymaga autoryzowanego dostawcy, klucza/warunków i wyceny; nie obchodzimy ograniczeń Etsy |
| Ollama | Opcjonalny adapter lokalnego structured output przetestowany na fake HTTP; daemon i produkcyjny routing nieskonfigurowane |
| Blender / OpenSCAD / CadQuery | Zintegrowane kontrolowane receptury product.build: rzeczywiste STL, BLEND/PNG, SCAD i STEP; natywne testy geometrii. Bez dowolnego wykonywania kodu i bez potwierdzenia dopasowania fizycznego |
| openpyxl / PDF / SVG | Rzeczywiste pliki, zapis BYTEA, hashe i walidacja; podgląd w portfolio. openpyxl nie przelicza formuł; PDF ma podgląd tekstowy |
| Produkty n8n | Generowanie i walidacja nieaktywnych Manual Trigger → Edit Fields; osobny test importu/wykonania w kontenerze bez sieci, bez zmiany DEV |
| n8n | Trzy harmonogramy i health workflow zaimportowane nieaktywne; osobny credential caller, bez owner tokena |
| Publikacja / reklamy / zakupy | Brak automatycznej integracji i aktywacji |

Modele z oficjalnego katalogu (weryfikacja 2026-12-21; dostęp konta wymaga sprawdzenia):

| Rola | Model tekstowy w konfiguracji | USD / 1M input / output |
|---|---|---|
| Manager, Reviewer, Learning | gpt-6.3-astra | 8 / 40 |
| Research analiza, finanse, Creator | gpt-6.2-sol | 2 / 10 |
| Research ekstrakcja, Marketing, Performance | gpt-6-luna | 0.10 / 0.50 |
| Quality | gpt-6.1-terra | 1 / 5 |

Realne trasy są domyślnie disabled. Nie ma fallbacku do droższego modelu ani
automatycznej zamiany ID. Ceny dotyczą krótkiego kontekstu i standardowego tier;
cache reads i writes mają osobne stawki. Rezerwacja uwzględnia zapis 30m; rozliczenie
rozróżnia zapis 30m/12h i nie dubluje reasoning tokens. Cennik jest ważny do 28 grudnia;
konkretny plan kampanii wygasa po maksymalnie 6 godzinach. Cennik nie obejmuje narzędzi,
obrazów, specjalnych regionów ani opłat bankowych. Nowy model/cennik wprowadza właściciel
przez rejestr i konfigurację, po weryfikacji dokumentacji.

Źródła: [modele](https://developers.openai.com/api/docs/models),
[cennik](https://developers.openai.com/api/docs/pricing),
[structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[obrazy](https://developers.openai.com/api/docs/guides/image-generation),
[web search](https://developers.openai.com/api/docs/guides/tools-web-search),
[publiczny HN search](https://hn.algolia.com/api).

Dokumentacja nie gwarantuje uprawnień konkretnego konta do każdego modelu.
Nie wykonano generacji, aby to sprawdzić. Integracja obrazów i wizualne testy nie są
przedstawiane jako zaliczony eksperyment produktowy.

Szczegóły rzeczywistych, bezpłatnych generatorów, ograniczeń i API portfolio:
[Pracownia produktów](PRODUCT_STUDIO.md). MOCK symuluje ocenę AI, ale pliki tworzą
rzeczywiste narzędzia lokalne. Natywny render CPU nie jest płatną generacją OpenAI Image.

Aktualny [raport gotowości pierwszego cyklu](first-real-cycle.md) opisuje 27 sprawdzonych
tras, brakujący klucz i osobną akceptację 10 PLN. Publiczne źródła są dostępne do przeglądu.
Role poza research/finanse/Manager/Reviewer nie wykonują płatnej pracy w tym etapie kampanii.
