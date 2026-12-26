> Zapis historycznej procedury lub kontroli. Datowane statusy, limity i zgody
> nie oznaczają bieżącej gotowości. Opisane skrypty i profile Compose usunięto 26.12.2026. Aktualny stan: [MASTERMIND](MASTERMIND.md).

﻿# Pilot API E2E 001 — plan do akceptacji

Status: przygotowanie, bez płatnego wykonania i publikacji. Panel: **Kampanie →
Pilot API E2E 001**, http://localhost:8100. Nie zmienia zakończonego Pilota 001 ani
wcześniejszego planu research-only do 10 PLN.

## Zakres i koszt

5 hipotez użytkowych 3D → do 1 pogłębionej analizy → Financial Analyst → niezależne
pierwsze oceny Managera i Reviewera → osobna zgoda na produkcję → do 1 oryginalnego
produktu Blender/STL/GLB/PNG → techniczne QA → końcowy Independent Reviewer →
Marketing i prywatny szkic CommerceOffer. Brak dowodów, niepomyślne finanse,
negatywna decyzja, QA lub veto kończą przebieg. Nie wymuszamy produktu.

| Etap | Model | Maks. wejście / wyjście | Górny koszt USD |
|---|---|---:|---:|
| Screening 5 hipotez | gpt-6-luna | 32768 / 2048 | 0.005120 |
| Pogłębiona analiza | gpt-6.2-sol | 32768 / 4096 | 0.122880 |
| Finanse | gpt-6.2-sol | 32768 / 4096 | 0.122880 |
| Manager | gpt-6.3-astra | 32768 / 6144 | 0.573440 |
| Pierwszy Reviewer | gpt-6.3-astra | 32768 / 6144 | 0.573440 |
| Produkt | gpt-6.2-sol | 65536 / 8192 | 0.245760 |
| QA | gpt-6.1-terra | 65536 / 4096 | 0.102400 |
| Końcowy Reviewer | gpt-6.3-astra | 65536 / 6144 | 0.901120 |
| Oferta | gpt-6-luna | 32768 / 4096 | 0.006144 |

Suma graniczna: **2.653184 USD**. Obejmuje pełne limity wyjścia wraz z reasoning
oraz koszt wejścia ×1.25 na cache write. Kurs z katalogu: **4.1542 PLN/USD**
(NBP 2026-12-23), dodatkowo FX 10% i bufor rozliczeniowy 25%: **15.1550533376 PLN**.
Proponowana zgoda: **maksymalnie 20 PLN**, cap runtime **3.50138523 USD**.
To limit dolarowy przeliczony konserwatywnie; bufor nie ustala podatku ani nie
stanowi gwarancji kursu banku. Zmiana stawek/kursu wymaga ponownej wyceny.

Aktualne stawki Standard potwierdzono 2026-12-25 w
[oficjalnym cenniku OpenAI](https://developers.openai.com/api/docs/pricing).
Stosujemy istniejący routing v1, bez płatnych built-in tools, generowania obrazów,
płatnej wizji, publikacji, reklam, opłat platform czy automatycznych zakupów.
Lokalne narzędzia nie mają opłaty API; nie wyceniamy energii własnej infrastruktury.
Oferta ma cenę 9 USD wyłącznie jako jawną hipotezę. Prowizje, podatki, licencja,
prawa i popyt pozostają do weryfikacji; nie zgłaszamy sprzedaży ani rentowności.

## Źródła i ograniczenia

Hipotezy: sprawdziany tolerancji wydruków, przegrody szuflad, klipsy kablowe,
uchwyty warsztatowe i uchwyty etykiet. Przed przygotowaniem wykonano pięć
bezpłatnych zapytań publicznego Stack Exchange 3D Printing z zachowaniem backoff.
Zaimportowano 28 obserwacji z URL, autorstwem/licencją w provenance; nie są dowodem
sprzedaży. Dotychczasowy cache HN zawierał wyniki niepowiązane z niszami.
Do planu trafiają tylko aktualne obserwacje przechodzące konserwatywny filtr
kontekstu/tytułu, do czterech na hipotezę. Filtr nie zastępuje oceny merytorycznej.
Źródła i fragmenty można sprawdzić w szczegółach panelu kampanii.

## Zgody, uruchomienie i granice

- Przygotowanie tworzy **paused Workflow**, istniejący ResearchPortfolio oraz
  **pending campaign_execution** przypięte do hasha planu. Nie tworzy jobów,
  nie podnosi limitów i nie włącza OpenAI. Przygotowanie jest idempotentne.
- Zgoda budżetowa obejmuje wyłącznie zamrożony plan, maksymalnie dziewięć jobów,
  jedną próbę każdego, bez delegacji, rewizji i automatycznych retry. Kolejne
  job_execution są wyprowadzane z tej zgody tylko przez kontroler workflow,
  z kontrolą roli, fazy, tokenów, modelu i ceny. Bezpośrednie wywołania spoza
  kontrolera nie mogą zużyć tej zgody kampanii.
- Produkcja ma nadal osobną workflow_product; pierwsze oceny otrzymują identyczny
  pakiet i nie widzą wzajemnych decyzji. QA i końcowy Reviewer poprzedzają ofertę.
  QA sprawdza pliki; nie potwierdza fizycznego dopasowania ani estetyki/popytu.
- Wspólny budżet, rezerwacje, fencing, koszt niepewny i historia pozostają w
  istniejących mechanizmach. Brak drugiej kolejki, schedulera i nowego frameworka.
  Skończony profil pilota jest gałęzią istniejącego WorkflowStage; domyślna adaptacyjna
  orkiestracja pozostałych kampanii pozostaje bez zmian.
- Start z dashboardu wymaga właściciela, aktualnej zgody/wyceny, aktywnego klucza,
  cen i tras, zatwierdzonych limitów oraz gotowego workera LIVE. **Do akceptacji
  utrzymujemy MOCK, budżet 0 i paid_calls_enabled=false.** Po zgodzie trzeba jawnie
  przygotować runtime i sprawdzić dostęp konta do modeli; dopiero potem przycisk
  startu może się odblokować. Nie aktywowano klucza ani wydatków w tym etapie.
- Plan jest ważny maksymalnie 6 godzin, nie dłużej niż ceny. Zmiana źródeł,
  instrukcji, narzędzi/konfiguracji lub wygaśnięcie wymaga nowej zgody.
  Odświeżenie zastępuje wyłącznie nieuruchomiony szkic bez jobów; nigdy nie
  uruchamia ponownie wykorzystanej kampanii. Stare szkice pozostają w historii.
- Publikacja nie jest fazą ani uprawnieniem tego przebiegu. Learning/Performance
  nie uruchamiają dodatkowych wywołań w tym limicie; kanoniczna historia i wyniki
  pozostają dostępne do późniejszej analizy.

## Weryfikacja przygotowania

Ruff i build TypeScript/Vite/Docker zaliczone. Sześć celowanych testów na osobnej
PostgreSQL jarvis_test sprawdza wycenę, idempotencję i brak jobów po przygotowaniu,
zmianę dowodów, blokadę startu/wznowienia bez zgody, niewystarczające dowody,
niezależne pierwsze oceny, bramkę produkcji i kolejność QA → Reviewer/veto.
Przegląd Chromium potwierdził panel desktop/mobile i zablokowany start.
To bezpłatna walidacja przygotowania, nie rzeczywiste wykonanie biznesowe ani
pełny odbiór płatnych structured outputs/usage. Bez pełnej regresji.
Lokalne dowody: `.tools/api-e2e/` (ignorowane przez Git).

## Zamrożony szkic DEV do akceptacji

Plan przygotowany 2026-12-25: **14 aktualnych obserwacji** po filtrze (kolejno
4/1/4/4/1 dla pięciu hipotez). Materiał pochodzi z publicznych dyskusji, bez
potwierdzenia transakcji; część hipotez ma tylko pojedyncze źródło.
Workflow: `5e20bb1a-9688-4a72-b613-aae777cf4ea4`, status `paused`.
Hash planu: `1d1f5541cf37b79567abb8466909fdc4dd2b3a6ff8a336d1f85ac47fe16675a8`.
Wycena wygasa **2026-12-25 17:03:21 Europe/Warsaw** (16:03:21 UTC).
Zgoda `campaign_execution` pozostaje pending. Odczyt DEV potwierdził **0 jobów pilota**,
limit/rezerwacje/wydatki systemu 0, MOCK i paid=false; usługi healthy.
Starsze nieuruchomione szkice zostały zastąpione podczas dopracowywania źródeł,
z zachowaniem historii i bez wydatków.
