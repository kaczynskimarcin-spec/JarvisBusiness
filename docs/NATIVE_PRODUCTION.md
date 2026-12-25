# Natywna produkcja 3D — naprawa 2026-12-25

## Przyczyny i poprawki

Awaria `product_tool_failed_blender` występowała przed uruchomieniem receptury.
Ślad systemowy wykazał `memfd_create("pulseaudio")`, następnie
`ftruncate(..., 67108864) = -1 EFBIG` i `SIGXFSZ`. Limit pliku 8 MB obejmuje także
ten bufor audio. Procesy Blendera dostają teraz `-noaudio`; nie zwiększamy limitów.

GLB wymaga eksportera glTF i NumPy w interpreterze Blendera. Debianowy Blender 3.4.1
używa systemowego Pythona 3.11, niezależnie od aplikacyjnego Pythona 3.12 i jego
pakietów pip. Dockerfile jawnie instaluje `python3-numpy`, pomijany wcześniej przez
`--no-install-recommends`. Nie dodano zależności pip ani generatora zewnętrznego.

Obie ścieżki — receptura tacy i deklaratywne CSG — eksportują teraz STL, GLB,
kompresowany BLEND i PNG 640×480 z renderera Cycles/CPU. GLB zawiera tylko wybrany
produkt, bez kamer, świateł i animacji. Geometria STL/BLEND pozostaje w mm;
eksport GLB jawnie przelicza mm na metry wymagane przez glTF. Przywracamy transformację
obiektu przed zapisaniem źródła i renderowaniem. Adapter Blender ma wersję 2.

## Product Engine, artefakty i Quality

`glb` jest dostępnym wymaganiem produktu, typem `model/gltf-binary` i deklarowanym
wynikiem Blendera. Automatyczny wybór technologii może wybrać go dla STL+GLB;
OpenSCAD i CadQuery nie deklarują niezaimplementowanego eksportu GLB.
Nie dodano narzędzi wykonujących dowolny kod modelu ani nowych uprawnień.

Walidator GLB sprawdza nagłówek, długość, strukturę JSON/BIN, granice buforów,
liczbę obiektów/prymitywów/akcesorów i trójkątów. Odrzuca zasoby URI, animacje i skinning.
Parser nie korzysta z resolvera sieciowego. Następnie przelicza Y-up/meters na
Z-up/mm i wykorzystuje istniejące kontrole STL: geometrię, wymiary, objętość,
orientację i wymagania zamknięcia siatki. Render przechodzi istniejącą kontrolę PNG.

Pliki nadal trafiają do Artifact/ArtifactFile przez fenced finalize, z hashami,
receipt i wersjonowaniem produktu. Quality ponownie odczytuje zapisane bajty,
nie przyjmuje samooceny Creatora ani `artifact_qa` podanego przez klienta.
Uszkodzenie pliku lub niezgodność receipt blokuje pozytywny wynik i akceptację.
Nowa generacja Blendera wymaga GLB w komplecie; stary niepełny pakiet nie uzyskuje
automatycznie nowego pozytywnego QA — wymaga ponownego wygenerowania wersji.
Zmiana fingerprintu silnika unieważnia stare plany oczekujących zadań produkcyjnych.

## Ograniczenia

Limit pozostaje 8 MB/pliku, 16 MB/pakiet, 2 wątki renderowania, 150 s CPU
i ograniczony timeout podprocesu/jobu. Środowisko narzędzi nie dziedziczy sekretów
JARVIS, shell jest wyłączony, źródła i receptury należą do hosta. Artefaktów użytkownika
nie wykonujemy podczas QA. OpenSCAD i CadQuery pozostają ograniczonymi kompilatorami
deklaratywnej geometrii, nie interpreterami kodu LLM.

Testy używają Mock Provider; pliki są rzeczywiste, decyzje LLM symulowane.
Techniczne QA nie dowodzi jakości estetycznej, tolerancji wydruku, bezpieczeństwa
fizycznego produktu ani popytu. Nie uruchomiono multimodalnego API, publikacji
ani kampanii biznesowej. Sekcja odbioru poniżej dokumentuje wyłącznie wykonane kontrole.

## Odbiór DEV

Wdrożono API/worker na porcie 8100, rewizja bazy 0007 bez nowych migracji.
Health/live, readiness i strona główna zwróciły HTTP 200; API i worker healthy.
Pozostałe usługi nie były przebudowywane. Zachowano MOCK, budżet 0 i wyłączone API płatne.

Ruff zaliczony. Osiem przypadków z `tests/test_native_production.py` zaliczono:
cztery w pierwszym przebiegu, cztery po poprawce fixture (wymagane `rationale`)
i użyciu bezpośredniego zapisu systemowego w teście granicy pliku. Ponowiono tylko
te cztery przypadki. Obejmuje to realne CSG trzech adapterów, komplet eksportów,
render, auto-selection GLB, worker/finalize/idempotencję, odczyt Quality z bazy,
odrzucenie uszkodzonego GLB, zakaz URI, timeout, brak sekretów i limit 8 MB.
PostgreSQL wyłącznie jarvis_test, bez testów na bazie DEV. Bez pełnej regresji;
push z `[skip ci]` nie uruchamia pełnego workflow CI i nie oznacza zielonego CI.

Po wdrożeniu ponownie wykonano lokalny pakiet trzech adapterów w runtime DEV:
**11 plików, 415196 bajtów, techniczne QA passed**. Zapisano próbki i
`verification.json` w ignorowanym `artifacts/native-production-20261225/`.
Wersje sprawdzone w obrazie: Blender **3.4.1**, OpenSCAD **2021.01**, CadQuery **2.8.0**.
Nie utworzono kampanii ani produktu biznesowego w DEV; to lokalny materiał odbiorowy.

Backup: `.tools/deployments/native-production/jarvis-before-native.dump`;
SHA256 `805F5100EF46D9EB647C2B670601FD2BB0AE02064036BDB7925B775C9C740A1D`.
To transakcyjny dump online; nie wykonano restore DEV. Poprzedni obraz znajduje się
w lokalnym `rollback-image.txt`. Bieżące poprawki nie zmieniają schematu ani danych DEV.

Obraz budowano w izolowanym kontekście: frontend z commitu bazowego, poprawiony backend
i Dockerfile. Zastane niezacommitowane UX/UI nie weszły do wdrożenia. Suma całego
`frontend/dist` przed i po jest identyczna:
`c89f8bfc0ff3d29295cb774467e498cec16ef3c18da0530227fe44308ba273f7`.
Kod naprawy, dokumentacja i celowane testy mają osobny commit; lokalne próbki,
backupy, sekrety i wcześniejsze zmiany interfejsu są wykluczone.
