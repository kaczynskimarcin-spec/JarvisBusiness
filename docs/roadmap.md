# Roadmapa JARVIS Business

Aktualizacja: 26.12.2026. [Stan, decyzje i ograniczenia](MASTERMIND.md).
[Poprzednie plany](history/roadmap_2026-12-26.md) pozostają historią.

## 1. Fundament wykonania i obsługa przez właściciela

Istnieją: jeden graf adaptacyjny, trwała kolejka, budżety, wersje, akceptacje,
kosz i kontrolowane odzyskiwanie z dashboardu. Cleanup usuwa martwe ścieżki,
porządkuje zależności i wspólne kontrole; nie zmienia modeli ani polityk.

Odbiór: tworzenie, start, pause, stop, przygotowanie retry, kosz i przywrócenie
działają z dashboardu; aktywne zadania i niepewne koszty pozostają chronione.
Ukończone wyniki nie są liczone ani produkowane ponownie.
Nowy przebieg autonomiczny korzysta z jednej zgody na całą kampanię, bez zgód
pośrednich na zadania i prywatną produkcję. Odbiór obejmuje brak tych bramek,
zachowane weto, ograniczone poprawki i najwyżej jedną naprawczą próbę kontraktu
po rozliczeniu. Niepewne koszty i wyczerpane limity muszą zatrzymać wykonanie.

Najbliższa diagnoza: cztery niepowodzenia istniejących testów odtworzone przed
i po cleanupie — trasa późnego etapu pilota, rozmiar kontekstu QA oraz dwa
niedomykające się przypadki legacy. [Wyniki i nazwy testów](MASTERMIND.md).

## 2. Pełny przebieg adaptacyjny

Po ważnej akceptacji właściciela dokończyć eksperyment obejmujący analizę
doświadczeń, autonomiczny research, niezależne decyzje, warunkową produkcję,
QA, poprawki i ofertę. Bez narzuconej niszy i wymuszonego wyboru produktu.

Odbiór: każde zadanie ma typ, dane wejściowe, odpowiedzialnego agenta i wynik;
obie pierwsze oceny mają ten sam pakiet dowodów; każda poprawka wskazuje wadę
i mierzalny rezultat. Wszystkie próby mają rozliczenie albo jawny stan niepewny.
Brak dowodów kończy się uzasadnionym wstrzymaniem, nie fikcyjnym sukcesem.

## 3. Technologie, dowody i jakość produktu

Rozszerzać legalne źródła i autoryzowane dane sprzedaży według rzeczywistych
luk. Walidować istniejące adaptery i wymagania klientów przed dodaniem następnych.
Wizualne QA wymaga osobnego uruchomienia zweryfikowanej integracji i wyceny.

Odbiór: źródła mają pochodzenie i aktualność; brakujące ceny/koszty pozostają
nieznane. Produkt ma odtwarzalne pliki, zapis parametrów i wyniki kontroli
każdego wymaganego kryterium albo jawny brak możliwości jego potwierdzenia.

## 4. Mierzalne uczenie i skuteczność biznesowa

Learning wykorzystuje zakończone i nieudane kampanie, feedback i realne wyniki
rynku do proponowania zmian. Porównywać zgodne kohorty i identyczne przypadki,
z niezależnym review, zgodą na aktywację i możliwością rollbacku.

Odbiór: wskazana wersja bazowa, przypadki, pomiary jakości/kosztu/czasu,
regresje i decyzja o aktywacji; Mock nie jest dowodem poprawy sprzedaży.

## 5. Optymalizacja końcowa

Dopiero po potwierdzeniu zdolności: osobowości agentów, strojenie instrukcji,
optymalizacja UX/UI oraz pełna regresja. JARVIS Personal pozostaje odrębnym
przyszłym zakresem; cleanup nie implementuje personalizacji ani nowego ekosystemu.
