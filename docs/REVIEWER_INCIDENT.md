# LIVE Reviewer — 2026-12-25

## Potwierdzone ustalenia

Workflow `2444fc04-10e0-421f-9beb-32ffcc67c248` zakończył się `failed/stage_failed`.
Zadanie Reviewera `a417ae52-7c23-4c24-ae7a-d535b9b7e1a3` ma jedną próbę,
`invalid_structured_output`; run `5dd55a4d-3e11-46ec-a3ab-513d72ecad4c`.
Log workera potwierdza zakończenie zadania, bez błędu transportu/timeoutu.
Adapter doszedł do walidacji odpowiedzi po statusie `completed` i bez odmowy.
To lokalne odrzucenie wyjścia, nie błąd HTTP, routingowy ani limit budżetu.

Przypięta trasa `independent-reviewer.openai.3`: `gpt-6.3-astra`, reasoning
`medium`, wejście do 32768, wyjście do 6144, timeout 120 sekund, max_attempts=1.
Rzeczywiste usage: 3920 input, 1000 output, 0 reasoning, 2769 zapis cache 30m,
0 cached input. Czas adaptera 22.50 s. Nie ma śladu wyczerpania tokenów ani timeoutu.
Nie zwiększano limitów ani nie zmieniano modelu/instrukcji na podstawie domysłu.

## Koszty i zachowane wyniki

Koszt Reviewera: `(3920 - 2769) * 8 / 1e6 + 2769 * 10 / 1e6 +
1000 * 40 / 1e6 = 0.076898 USD`. Jeden wpis ledger, `known`, rezerwacja `settled`.
System spent: 0.11336193 USD; held: 0. Nie usunięto naliczonego kosztu błędnej
odpowiedzi. Nie przeliczano go na rzekomy ostateczny koszt bankowy w PLN.

Screening, research i finanse pozostają `succeeded`. Manager pozostaje `queued`,
attempts=0. Claim kolejki wymaga `workflow.status=running`, więc zadanie nie może
wykonać się w tym zakończonym workflow. Nie zmieniano stanu zadań, wyników, zgód,
hasha planu ani budżetów. Bez retry, nowego żądania generacyjnego i publikacji.

## Granica diagnozy i poprawka

Stary adapter łączył wszystkie `ValidationError`/`ValueError` w jeden kod i usuwał
informację o polu/regule. Surowa odpowiedź nie była zapisywana (`store=false`);
bezpłatny GET istniejącego response_id zwrócił 404. Dokładne pole i naruszona
reguła historycznej odpowiedzi pozostają **nieustalone**. Nie stwierdzamy, że
zmiana diagnostyki naprawia nieznane naruszenie kontraktu tej odpowiedzi.

Poprawka adaptera zachowuje bounded `provider_diagnostics`: status odpowiedzi,
limit wyjścia, znany powód incomplete i do ośmiu kodów walidacji ze ścieżkami
znanych pól kontraktu. Nieznane nazwy pól są redagowane; wartości, wiadomości
walidatorów, kontekst błędu i odpowiedź nie są zapisywane. Nie osłabiono walidacji.
Diagnostyka trafia do istniejącego `Run.usage` i audytu `provider.validation_failed`,
bez migracji i nowej pamięci. Ledger i usage do wyceny pozostają niezmienione.
SDK nadal ma max_retries=0, błąd walidacji retryable=false.

Ruff oraz 14 celowanych testów offline zaliczone. Testy obejmują błędny JSON,
enum, regułę biznesową współpracy, incomplete, brak wycieku wartości, brak retry,
zachowanie usage i dokładny koszt 0.076898 USD przy zapisie diagnostyki.
Nie wykonano pełnej regresji ani płatnego testu.
Poprawkę wdrożono w DEV; API i worker healthy. Odczyt po wdrożeniu potwierdził
niezmienione statusy, liczby prób, spent 0.11336193 USD i held=0.

Dokumentacja: [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
i [GET response](https://developers.openai.com/api/reference/resources/responses/methods/retrieve).
Ewentualne ponowne wykonanie Reviewera/Managera oraz wznowienie kampanii wymagają
osobnej zgody właściciela; poprawka sama ich nie uruchamia.
