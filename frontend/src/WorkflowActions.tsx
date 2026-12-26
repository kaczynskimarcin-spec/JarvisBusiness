import { useEffect, useRef, useState } from "react";
import { stageLabels } from "./presentation";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;
const explanations: Record<string, string> = {
  campaign_delete_requires_stop: "Najpierw zatrzymaj kampanię, aby przenieść ją do kosza.",
  campaign_delete_unsettled: "Zaczekaj na zakończenie zatrzymywania zadań i sprawdź niepewne koszty w Finansach.",
  campaign_deleted_restore_first: "Najpierw przywróć kampanię z kosza. Przywrócenie niczego nie uruchamia.",
  campaign_reflection_evidence_not_in_context: "Learning wskazał zadanie spoza analizowanego raportu. Przygotuj ponowienie po poprawce kontraktu; stare koszty pozostają zapisane.",
  workflow_deadline: "Upłynął termin kampanii. Utwórz nową kampanię z aktualnymi założeniami.",
  pilot_retired: "To zakończony pilot, dostępny tylko do odczytu. Utwórz nową kampanię.",
  retry_stage_changed: "Etap został już zastąpiony lub zmienił stan. Odświeżono widok; nie utworzono kolejnej próby.",
  workflow_has_active_jobs: "Kampania ma jeszcze aktywne zadania. Zaczekaj na ich zakończenie przed ponowieniem.",
  workflow_step_limit: "Wyczerpano limit zadań tej kampanii. Możesz utworzyć nową kampanię bez usuwania historii.",
  retry_not_supported: "Nie można bezpiecznie ponowić tego etapu w obecnym zakresie. Sprawdź stan i wymagane zgody.",
  no_affordable_route: "Wejście, dostępny model lub koszt przekracza limit. Sprawdź modele i wycenę; budżet nie został zwiększony.",
  product_approval_required: "Brakuje ważnej zgody na produkcję. Sprawdź Decyzje.",
};

export default function WorkflowActions({ id, request, owner, busy, perform, onDecisions }: {
  id: string; request: Request; owner: boolean; busy: boolean;
  perform: (fn: () => Promise<unknown>) => Promise<unknown>; onDecisions: () => void;
}) {
  const [state, setState] = useState<Row | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [confirmStop, setConfirmStop] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [pending, setPending] = useState(false);
  const api = useRef(request); api.current = request;
  useEffect(() => {
    let active = true;
    setState(null); setError(""); setMessage(""); setConfirmStop(false); setConfirmDelete(false);
    const update = () => api.current(`workflows/${id}/actions`).then((next) => { if (active) setState(next); }).catch(() => { if (active) { setState(null); setError("Nie można pobrać aktualnych akcji. Poczekaj na odświeżenie; sterowanie jest zablokowane."); } });
    update(); const timer = setInterval(update, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [id]);
  async function execute(action: Row) {
    setError(""); setMessage(""); setPending(true);
    try {
      await perform(async () => {
        try {
          if (action.action === "authorize_campaign") {
            await api.current(`workflows/${id}/autonomy`, {});
            setMessage("Przygotowano jeden zakres autonomiczny bez zwiększenia budżetu. Zatwierdź go w Decyzjach, a następnie uruchom kampanię.");
          } else if (action.action === "delete") {
            await api.current(`workflows/${id}`, {}, "DELETE");
            setMessage("Kampania przeniesiona do kosza. Wyniki i rozliczenia zachowano.");
          } else if (action.action === "restore") {
            await api.current(`workflows/${id}/restore`, {});
            setMessage("Kampania przywrócona. Nie została uruchomiona.");
          } else if (action.action === "retry") {
            await api.current(`workflows/${id}/retry`, { failed_job_id: action.job_id });
            setMessage("Ponowienie przygotowane bez powtarzania poprawnych wyników. Dla API zatwierdź nową próbę w Decyzjach; następnie wybierz Wznów.");
          } else if (action.action === "prepare_controller") {
            await api.current(`workflows/${id}/continue`, {});
            setMessage("Zachowano ukończone etapy. Po sprawdzeniu przyczyny wybierz Wznów; konfiguracja i limity nadal obowiązują.");
          } else if (action.action === "stop") {
            await api.current(`workflows/${id}/control`, { action: "stop" });
            setMessage("Kampania zatrzymana. Wyniki i koszty zachowano.");
          } else {
            await api.current(`workflows/${id}/control`, { action: action.action });
            setMessage(action.action === "pause" ? "Wstrzymano kolejne etapy. Rozpoczęte wywołanie może jeszcze się zakończyć." : "Kampania uruchomiona w istniejących limitach.");
          }
        } catch (e) {
          const code = String(e).replace(/^Error:\s*/, "");
          setError(explanations[code] || "Nie wykonano działania. Sprawdź aktualne blokady poniżej oraz szczegóły kampanii.");
          setState(await api.current(`workflows/${id}/actions`).catch(() => null));
          throw new Error(explanations[code] || "Nie wykonano działania. Sprawdź aktualne blokady i szczegóły kampanii.");
        }
        setConfirmStop(false); setConfirmDelete(false);
        setState(await api.current(`workflows/${id}/actions`));
      });
    } finally { setPending(false); }
  }
  return <div className="workflow-actions">
    {state?.blockers.map((p: Row) => <div className="campaign-blocker" key={p.code}><strong>{p.title}</strong><p>{p.solution}</p><details><summary>Kod techniczny</summary><code>{p.code}</code></details></div>)}
    {error && <p role="alert" className="error">{error}</p>}
    {message && <p role="status" className="subtle">{message}</p>}
    <div className="actions">{state?.actions.filter((a: Row) => owner || a.action === "decisions").map((a: Row) => <button key={a.action + (a.job_id || "")} className={["stop", "delete"].includes(a.action) ? "danger" : ""} disabled={busy || pending} onClick={() => a.action === "decisions" ? onDecisions() : a.action === "stop" ? setConfirmStop(true) : a.action === "delete" ? setConfirmDelete(true) : execute(a)}>{a.label}{a.stage ? ` · ${stageLabels[a.stage] || "zadanie zespołu"}` : ""}</button>)}</div>
    {confirmDelete && <div className="campaign-blocker" role="alert"><p>Usunąć kampanię z listy? Trafi do kosza, skąd możesz ją przywrócić. Wyniki, produkty i koszty pozostaną zapisane.</p><div className="actions"><button className="danger" disabled={pending || busy} onClick={() => execute({ action: "delete" })}>Usuń kampanię</button><button disabled={pending} onClick={() => setConfirmDelete(false)}>Anuluj</button></div></div>}
    {confirmStop && <div className="campaign-blocker"><p>Zatrzymać tę kampanię? Wyniki i koszty pozostaną. Rozpoczętego wywołania nie zawsze można zatrzymać przed naliczeniem kosztu.</p><div className="actions"><button disabled={pending || busy} className="danger" onClick={() => execute({ action: "stop" })}>Tak, zatrzymaj</button><button disabled={pending} onClick={() => setConfirmStop(false)}>Anuluj</button></div></div>}
    {!!state?.history?.length && <details><summary>Historia prób etapów ({state.history.length})</summary><div className="workflow-attempts">{state.history.map((job: Row) => <div key={job.id}><strong>{stageLabels[job.stage] || "Zadanie zespołu"}</strong><span>{({ succeeded: "Ukończone", failed: "Błąd", running: "W trakcie", queued: "W kolejce", retrying: "Ponowienie w kolejce", waiting_approval: "Oczekuje na zgodę" } as Record<string, string>)[job.status] || "Zapisane"}</span><small>{new Date(job.created_at).toLocaleString("pl-PL")} · prób: {job.attempts}</small>{job.error_code && <details><summary>Szczegóły błędu</summary><p>{explanations[job.error_code] || "Szczegóły techniczne poprzedniej próby:"}</p><code>{job.error_code}</code></details>}</div>)}</div></details>}
    {!owner && state?.actions.some((a: Row) => a.action !== "decisions") && <p className="subtle">Sterowanie kampanią wymaga sesji właściciela.</p>}
  </div>;
}
