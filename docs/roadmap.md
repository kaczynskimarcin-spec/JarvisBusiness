# Roadmapa po wdrożeniu zespołu

Stan 2026-12-21: fundament, silnik etapu 2, dziewięć ról, kontrolowany DAG,
research publiczny, prototyp HTML, Learning i dashboard są zaimplementowane.
Bezpłatna regresja weryfikuje oprogramowanie z Mock Provider. Szczegóły i granice
odbioru opisują `acceptance-stage2-and-team.md`, `team-workflow.md` i `integrations.md`.

Następne kroki wymagające danych lub zgody właściciela:

- Zaakceptowany kierunek biznesowy jest już zapisany w specyfikacji 0.2 i
  `config/business_strategy.json`: globalny rynek anglojęzyczny, samodzielny dobór
  nisz i platform, użytkowe 3D/szablony/automatyzacje/fotografia oraz lejek 100 → 10 → 3.
  Dalsza implementacja obejmie kontroler kampanii, adaptery Blender/OpenSCAD/CadQuery
  i formatowe testy jakości, z zachowaniem działającej infrastruktury i limitów.

- Jednorazowy test rzeczywistego API do 10 PLN, lokalny klucz i dostęp do modelu.
- Prawdziwy eksperyment z własnymi założeniami, wiarygodnymi danymi popytu i oceną wyników.
- Autoryzowane marketplace/search API, obrazy, wizualny QA i kolejne renderery produktów.
- Zasilenie budżetu i osobne zatwierdzenie harmonogramów.
- Produkcyjne wdrożenie PC, TLS/VPN, monitoring i zewnętrzne sekrety.

## Pierwotna kolejność etapów (historyczna)

1. Zatwierdzenie fundamentu DEV i wyników testów, ustalenie backupów oraz retencji.
2. Provider routing, wersjonowane instrukcje, trwałe rezerwacje budżetu, jawne uprawnienia
   i proces zatwierdzania. Osobny mały test realnego API dopiero po przyznaniu limitu;
   implementację oraz dostępność modeli zweryfikować w aktualnej oficjalnej dokumentacji.
3. Research MVP na danych testowych: schemat dowodów, metadane źródeł, deterministyczne
   obliczenia oraz niezależna ocena. Bez automatycznej publikacji.
4. Responsywny dashboard React/TypeScript: zadania, historia, koszty i zatwierdzenia.
5. Kolejno Creator/Quality, kontrolowane eksperymenty, Performance/Learning i ewaluacje.
6. Osobny projekt PROD na PC: TLS, prywatny dostęp z telefonu, kopie i restore drills,
   monitoring, migracje wdrożeniowe, zewnętrzne sekrety i osobne polityki uprawnień.

Przed skutkami zewnętrznymi: outbox, klucze idempotencji po stronie odbiorców,
uzgadnianie po awarii sieci, rezerwacje kosztu przed wykonaniem, limity również dla retry.
Ograniczenie kosztów do zera z etapu 1 zastępuje migracja 0002 i kontrolowane rezerwacje.
