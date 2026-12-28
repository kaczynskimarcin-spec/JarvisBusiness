# JARVIS Business

Zespół dziewięciu agentów AI, który szuka nisz, wybiera pomysł, tworzy prywatny produkt cyfrowy,
sprawdza go i przygotowuje do sprzedaży. Cel: produkty, które zarabiają. Publikację, wydatki
i zmiany zasad zatwierdza właściciel.

Działa lokalnie: Python/FastAPI, PostgreSQL, panel React, Docker Compose.

## Jak to działa

nisze → źródła → porównanie → finanse → ocena Managera i Reviewera → zlecenie → produkt →
kontrola jakości (najwyżej 3 poprawki) → akceptacja → wnioski na następną kampanię.

1. W panelu wybierz **Kampanie → Utwórz kampanię**, podaj cel i limit kosztu.
2. Zatwierdź zakres i budżet w **Decyzjach**, potem uruchom kampanię.
3. Gotowy produkt pobierzesz w **Produktach**. Wnioski zatwierdzasz w **Konfiguracja → Wnioski i rozwój**.

## Przykład: śpiący buldog francuski

![Śpiący buldog francuski, widok z ukosa i z przodu](docs/images/buldog.jpg)

Prototyp zaprojektowany przez agentów AI: sami wybrali temat, wyrzeźbili figurkę i ją ocenili.
Obrazy to wizualizacje pliku, nie zdjęcia wydruku.

- Kampania 018: 4 wersje, 1,91 USD. Tu widać wersję 2, wybraną ręcznie; system wskazał czwartą.
- Plik STL: jedna szczelna bryła z płaską podstawą, 54 × 84 × 47 mm.
- To nie jest gotowy towar: agent kontroli jakości go nie przepuścił, a próbnego wydruku nie było.

## Uruchomienie

```powershell
.\start.cmd                      # tryb testowy, bez kosztów
.\scripts\set-openai-key.cmd     # zapisuje klucz OpenAI lokalnie w .env
docker compose -f compose.yaml -f compose.dashboard-live.yaml up -d --wait   # prawdziwe AI
```

Panel: <http://localhost:8100>. Tokeny dostępu i właściciela są w lokalnym `.env`.
Uruchomienie trybu z prawdziwym AI samo niczego nie wydaje: każda kampania wymaga zgody i limitu.

## Foldery

| Folder | Zawartość |
| --- | --- |
| `app/` | Backend: proces kampanii, kolejka, budżety, produkty, oferty, API |
| `frontend/` | Panel i testy przeglądarkowe |
| `prompts/`, `config/` | Instrukcje agentów, strategia, modele i ceny |
| `migrations/` | Schemat bazy |
| `tests/`, `scripts/`, `.github/` | Testy, obsługa i automatyczne sprawdzanie na GitHubie |
| `requirements/`, `docker/` | Zależności i start bazy |
| `docs/` | Dokumentacja |

`artifacts/` (kopie bazy), `.venv/` i `.env` są tylko lokalne, nie trafiają na GitHub.

## Dokumentacja

- [Stan, decyzje i plan](docs/MASTERMIND.md)
- [Przebieg kampanii](docs/agent-collaboration.md)
- [Produkty i kontrola plików](docs/PRODUCT_STUDIO.md)
- [Oferty i sprzedaż](docs/COMMERCE_ENGINE.md)
- [Struktura kodu](docs/PROJECT_STRUCTURE.md)
- [Obsługa, testy i kopie](docs/runbook.md)
