> Zapis historycznej procedury lub kontroli. Datowane statusy, limity i zgody
> nie oznaczają bieżącej gotowości. Aktualny stan: [MASTERMIND](MASTERMIND.md).

# Audyt środowiska — 2026-12-21

- Windows AMD64; Python 3.12.10 (dostępny także 3.13).
- Git 2.51.0.windows.2; tożsamość Git skonfigurowana przez właściciela.
- Docker Engine/CLI 29.10.1; Docker Compose 5.8.1; Linux containers przez Docker Desktop/WSL.
- GitHub CLI nie jest w PATH. Połączenie GitHub potwierdza konto `kaczynskimarcin-spec`.
- Porty 8100 i 5688 wolne. Istniejące usługi ResolveAI korzystają z 5432, 5678 oraz 8000/8001; pozostają nietknięte.
- Początkowa widoczność narzędzi była ograniczona przez sandbox. Rzeczywista instalacja została zweryfikowana przez odczyt poza sandboxem.
- Repozytorium docelowe `kaczynskimarcin-spec/JarvisBusiness` istnieje, size=0, początkowo publiczne. Wysłanie kodu wymaga potwierdzonej prywatności.

Metadane PyPI: FastAPI 0.168.3, Pydantic 2.14.4, pydantic-settings 2.16.4,
SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.10, Uvicorn 0.58.0,
Pytest 9.2.0, HTTPX 0.29.0, Ruff 0.17.8. Wszystkie deklarują obsługę Python 3.12.
n8n stable 3.6.8 potwierdzony przez oficjalne GitHub Releases i dokumentację.
Dokładne wersje przechodnie zostaną zapisane w plikach requirements*.txt.
