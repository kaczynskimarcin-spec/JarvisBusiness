# Integracje — stan jawny

| Integracja | Stan i weryfikacja |
|---|---|
| OpenAI Responses / SDK 3.74.1 | Zaimplementowana, testowana z oficjalnym SDK i fake HTTP; brak płatnego wykonania i potwierdzenia dostępu konta |
| Structured outputs | Oddzielne schematy ról, odmowy, incomplete, usage, błędy API i wyłączone retry SDK |
| OpenAI images generate/edit | Rzeczywiste metody SDK i test kontraktu transportu; odłączone od automatycznej ścieżki, wymagają osobnej wyceny i zgody |
| Vision | Adapter przyjmuje ograniczone inline obrazy dopiero z osobną wyceną; produkcyjny wizualny QA nie został wykonany |
| HN/Algolia | Rzeczywisty publiczny search, 8 zapisanych obserwacji w smoke; to dyskusje, nie dane o sprzedaży |
| Dane właściciela | Import z pochodzeniem; jakość i prawa deklarowane przez właściciela, nie automatycznie potwierdzane |
| Płatny szeroki search / marketplace API | Nieaktywny; wymaga autoryzowanego dostawcy, klucza/warunków i wyceny; nie obchodzimy ograniczeń Etsy |
| Ollama | Opcjonalny adapter lokalnego structured output przetestowany na fake HTTP; daemon i produkcyjny routing nieskonfigurowane |
| Blender / OpenSCAD / CadQuery | Potencjalne narzędzia Creator Agenta w zaakceptowanej strategii; brak adapterów, instalacji, nowych uprawnień i testu produkcyjnego 3D |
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
cache ma osobną stawkę. Wycena jest ważna do 28 grudnia i nie obejmuje narzędzi,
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
