# Kolejne etapy — wymagają akceptacji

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
Obecna tabela kosztów celowo wymusza zero i wymaga migracji przed realnym providerem.
