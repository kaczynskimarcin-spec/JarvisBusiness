# Stan, decyzje i plan

Aktualizacja: **2026-12-27**.

## Cel

1. Kampania prowadzi do produktu, który ktoś kupi. 2. Potem powstaje Jarvis: asystent systemu
i właściciela.

Strategia: rynek globalny, język angielski, produkty cyfrowe: użytkowe 3D, szablony,
automatyzacje, zasoby fotograficzne. Konfiguracja: `config/business_strategy.json`.

## Stan

- Kampania na prawdziwym modelu (gpt-6-luna) przechodzi cały stały proces. Jedna kosztuje
  ok. 0,03 USD.
- Działającego produktu jeszcze nie ma. W kampanii 006 pomiar funkcji wykrył wadliwy klips
  (szczelina 21 mm zamiast 25 mm), ale trzy poprawki go nie naprawiły. Twórca źle liczył
  współrzędne; teraz robi to host. Płatna kampania jeszcze tego nie potwierdziła.
- Sprzedaży nie było. Moduł ofert przygotowuje paczki, ale nie ma podłączonego konta sprzedażowego.
- Jarvis (rozmowa i podgląd) czeka na gałęzi `jarvis`, niewdrożony.

## Decyzje

- Jeden stały proces kampanii i jedna kolejka PostgreSQL. Najwyżej 3 poprawki; potem kampanię
  kończy najładniejsza sprawna wersja z listą uwag.
- Brak dowodu, że ktoś zapłaci, to ryzyko, a nie blokada. Zatrzymują tylko: brak potrzeby, prawa,
  bezpieczeństwo i niewykonalność.
- Nie poprawiamy pojedynczych produktów ręcznie. Funkcje każdego produktu ustalają agenci,
  a program je mierzy.
- Obrazy dla Quality dopiero po sprawdzeniu ceny.
- Manager i Reviewer oceniają te same dane niezależnie.
- Learning po każdej kampanii zapisuje wnioski. Trafiają do agentów po pozytywnej recenzji
  i zatwierdzeniu przez właściciela; można je wycofać. Zatwierdzony wniosek pozostaje hipotezą.
- Zgoda na kampanię dotyczy jej zakresu i limitu. Niepewny koszt blokuje i nie jest ponawiany.
- Wspólnym modelem jest Luna (profil `test` w `config/routing_policy.json`). Test mocniejszych
  modeli: Twórca na Astrze, Manager, Badacz i Quality na Terra (`role_models`). Działają tylko przy włączonych
  trasach `<agent>.strong`; po ich wyłączeniu, albo gdy brakuje na nie pieniędzy, pracuje Luna.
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
