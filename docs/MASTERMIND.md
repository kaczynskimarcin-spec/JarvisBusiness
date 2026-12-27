# Stan, decyzje i plan

Aktualizacja: **2026-12-27**.

## Cel

1. Kampania prowadzi do produktu, który ktoś kupi. 2. Potem powstaje Jarvis: asystent systemu
i właściciela.

Strategia: rynek globalny, język angielski, produkty cyfrowe: użytkowe 3D, szablony,
automatyzacje, zasoby fotograficzne. Konfiguracja: `config/business_strategy.json`.

## Stan

- Kampania na prawdziwym modelu (gpt-6-luna) przechodzi cały stały proces. „Luna - kampania 005”
  kosztowała ok. 0,03 USD; poprawki połączyły bryłę w jeden kawałek.
- Jej klips nadal nie działał: szczelina 6,4 mm zamiast 18 mm i otwór na kabel, który mijał część.
  Teraz Manager zamawia mierzalne funkcje, a host mierzy je w pliku i sam odsyła do poprawki.
  Płatna kampania jeszcze tego nie potwierdziła.
- Sprzedaży nie było. Moduł ofert przygotowuje paczki, ale nie ma podłączonego konta sprzedażowego.
- Jarvis (rozmowa i podgląd) czeka na gałęzi `jarvis`, niewdrożony.

## Decyzje

- Jeden stały proces kampanii i jedna kolejka PostgreSQL. Najwyżej 3 poprawki; potem ostatnia
  wersja kończy kampanię z listą uwag.
- Brak dowodu, że ktoś zapłaci, to ryzyko, a nie blokada. Zatrzymują tylko: brak potrzeby, prawa,
  bezpieczeństwo i niewykonalność.
- Nie poprawiamy pojedynczych produktów ręcznie. Funkcje każdego produktu ustalają agenci,
  a program je mierzy.
- Obrazy dla Quality dopiero po sprawdzeniu ceny.
- Manager i Reviewer oceniają te same dane niezależnie.
- Learning po każdej kampanii zapisuje wnioski. Trafiają do agentów po pozytywnej recenzji
  i zatwierdzeniu przez właściciela; można je wycofać. Zatwierdzony wniosek pozostaje hipotezą.
- Zgoda na kampanię dotyczy jej zakresu i limitu. Niepewny koszt blokuje i nie jest ponawiany.
- Wszystkie role używają jednego modelu (profil `test` w `config/routing_policy.json`).
- Tryb testowy (Mock) istnieje tylko do bezpłatnych testów programu. Na działającym systemie panel
  tworzy wyłącznie prawdziwe kampanie.

## Usunięte 27.12.2026

n8n, harmonogramy, portfele badań „100 → 10 → 3”, okno kampanii Mock, porównania A/B ulepszeń
Learningu oraz dokumenty historyczne. Żadna z tych części nie brała udziału w działającej kampanii.
Stary kod i dokumenty są w historii Gita (przed `7a75666`). Tabele bazy i dane pozostały.

## Plan

1. Kampania, której produkt nadaje się do użycia bez poprawiania ręcznego.
2. Oferta: opis, zdjęcia i cena gotowe do wklejenia na wybraną platformę.
3. Pierwsza ręczna publikacja właściciela i zapis wyników sprzedaży.
4. Learning korzysta z prawdziwych wyników sprzedaży przy wyborze następnych produktów.
5. Dopiero potem Jarvis i wygląd panelu.
