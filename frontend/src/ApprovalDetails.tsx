import { useEffect, useRef, useState } from "react";
import {
  describeApproval,
  money,
  type ApprovalContext,
} from "./approvalPresentation";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;

/** Enrich only visible cards through existing authenticated read endpoints. */
export function useApprovalContext(
  rows: Row[],
  context: ApprovalContext,
  request: Request,
) {
  const [resources, setResources] = useState<Record<string, Row[]>>({});
  const [unavailable, setUnavailable] = useState(false);
  const api = useRef(request);
  api.current = request;
  const key = rows.map((r) => `${r.id}:${r.status}`).join("|");
  useEffect(() => {
    let active = true;
    const paths = new Map<string, string>();
    const add = (path: string, group: string) => paths.set(path, group);
    const uuid = (id: unknown) =>
      typeof id === "string" && /^[0-9a-f-]{36}$/i.test(id);
    for (const row of rows) {
      const p = row.payload || {};
      const workflowId = p.workflow_id || p.resume?.workflow_id ||
        (context.workflows || []).find((w) => p.id && w.brief?.research_portfolio_id === p.id)?.id ||
        (context.jobs || []).find((j) => j.id === row.job_id)?.execution_snapshot?.workflow_id;
      if (uuid(workflowId)) {
        add(`workflows/${workflowId}`, "workflows");
        if (p.task_ids?.length || p.creation_tasks?.length) add(`workflows/${workflowId}/tasks`, "tasks");
      }
      for (const id of [
        p.manager_job,
        p.reviewer_job,
        p.reviewer_job_id,
        row.job_id,
      ]) {
        if (uuid(id) && !(context.jobs || []).some((j) => j.id === id))
          add(`jobs/${id}`, "jobs");
      }
      if (p.agent_id && /^[a-z][a-z0-9_.-]*$/.test(p.agent_id) && p.prompt_id)
        add(`agents/${p.agent_id}/prompts`, "prompts");
      if (uuid(p.change_id)) add("learning/changes", "changes");
      if (uuid(p.lesson_id)) {
        add("learning/lessons?simulation=false&limit=100", "lessons");
        add("learning/lessons?simulation=true&limit=100", "lessons");
      }
      if (uuid(p.offer_id)) add(`commerce/offers/${p.offer_id}`, "offers");
      if (uuid(p.artifact_id)) add(`products/${p.artifact_id}`, "products");
    }
    (async () => {
      const results = await Promise.allSettled(
        [...paths].map(async ([path, group]) => {
          const data = await api.current(path);
          return { path, group, data: group === "tasks" ? data.tasks || [] : Array.isArray(data) ? data : [data] };
        }),
      );
      const reviewIds = new Set<string>();
      const relatedPaths = new Map<string, string>();
      results.forEach((result) => {
        if (result.status !== "fulfilled") return;
        for (const row of result.value.data) {
          for (const id of [row.content?.reviewer_job_id, row.evaluation?.reviewer_job_id]) {
            if (uuid(id) && !(context.jobs || []).some((j) => j.id === id)) reviewIds.add(id);
          }
          const workflowId = row.execution_snapshot?.workflow_id;
          if (uuid(workflowId) && !paths.has(`workflows/${workflowId}`)) relatedPaths.set(`workflows/${workflowId}`, "workflows");
          const artifactId = row.artifact_id || row.result?.artifact_id || row.snapshot?.facts?.artifact_id;
          if (uuid(artifactId) && !paths.has(`products/${artifactId}`)) relatedPaths.set(`products/${artifactId}`, "products");
        }
      });
      const reviews = await Promise.allSettled(
        [...[...reviewIds].map((id) => [`jobs/${id}`, "jobs"]), ...relatedPaths].map(async ([path, group]) => {
          const data = await api.current(path);
          return { path, group, data: Array.isArray(data) ? data : [data] };
        }),
      );
      if (!active) return;
      const next: Record<string, Row[]> = {};
      let failed = false;
      [...results, ...reviews].forEach((result) => {
        if (result.status === "fulfilled") {
          const { group, data } = result.value;
          next[group] = [...(next[group] || []), ...data];
        } else failed = true;
      });
      setResources(next);
      setUnavailable(failed);
    })();
    return () => {
      active = false;
    };
  }, [key]);
  const merged: ApprovalContext = { ...context };
  for (const [group, data] of Object.entries(resources)) {
    merged[group] = [
      ...new Map(
        [...(context[group] || []), ...data].map((r) => [r.id, r]),
      ).values(),
    ];
  }
  return { context: merged, unavailable };
}

export default function ApprovalDetails({
  approval,
  context,
}: {
  approval: Row;
  context: ApprovalContext;
}) {
  const d = describeApproval(approval, context);
  const quote = d.cost.quote;
  return (
    <>
      <p className="approval-goal">{d.goal}</p>
      <dl className="approval-description"><div><dt>Dlaczego teraz</dt><dd>{d.reason}</dd></div></dl>
      <div className="approval-costs" aria-label="Limit kosztów decyzji">
        <div>
          <small>
            {d.cost.noCall ? "Koszt zatwierdzenia · PLN" : "Limit · PLN"}
          </small>
          <strong>{money(d.cost.pln, "PLN")}</strong>
        </div>
        <div>
          <small>
            {d.cost.noCall ? "Koszt zatwierdzenia · USD" : "Limit · USD"}
          </small>
          <strong>{money(d.cost.usd, "USD")}</strong>
        </div>
      </div>
      <p className="approval-cost-note">
        {d.cost.noCall
          ? "Samo zatwierdzenie nie wywołuje modelu. Koszty kolejnych zadań podlegają osobnym limitom."
          : "Limit zgody, nie kwota pobrana ani koszt poniesiony."}
        {d.cost.pln === null &&
          " Brak kwoty PLN lub kursu przypisanego do zgody — nie przeliczamy automatycznie."}
        {d.cost.usd === null && " Nie udostępniono limitu w USD."}
        {d.cost.converted &&
          ` Szacunek PLN przy kursie ze zgody: ${d.cost.fx} PLN/USD${quote ? ", z jej buforami" : ""}.`}
        {quote && (
          <span>
            {" "}
            Wycena przebiegu z buforami:{" "}
            {money(Number(quote.buffered_upper_pln), "PLN")}. Kurs:{" "}
            {quote.fx_rate} PLN/USD; FX {Number(quote.fx_buffer) * 100}%, bufor
            rozliczeniowy {Number(quote.billing_buffer) * 100}%. To nie
            ustalenie podatku.
          </span>
        )}
      </p>
      <dl className="approval-description">
        <div>
          <dt>Zakres działań</dt>
          <dd>{d.scope}</dd>
        </div>
        {d.facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="approval-checks">
        <section>
          <h4>Ograniczenia</h4>
          <ul>
            {d.limits.map((value) => (
              <li key={value}>{value}</li>
            ))}
          </ul>
        </section>
        <section>
          <h4>Ryzyka i uwagi</h4>
          <ul>
            {d.risks.map((value) => (
              <li key={value}>{value}</li>
            ))}
          </ul>
        </section>
      </div>
      <dl className="approval-description approval-consequences">
        <div><dt>Po zatwierdzeniu</dt><dd>{d.consequences[0]}</dd></div>
        <div><dt>Po odrzuceniu</dt><dd>{d.consequences[1]}</dd></div>
      </dl>
      {d.evaluations.length > 0 && (
        <section className="approval-recommendations">
          <h4>Rekomendacje agentów</h4>
          {d.evaluations.map((r, i) => (
            <article key={`${r.agent}-${i}`}>
              <div>
                <strong>{r.agent || "Agent"}</strong>
                <span>{r.verdict}</span>
                {r.test && <small>Ocena testowa</small>}
              </div>
              {!r.reasons.length && <p className="subtle">Pełne uzasadnienie źródłowe jest dostępne w szczegółach technicznych.</p>}
              {r.reasons.length > 0 && (
                <ul>
                  {r.reasons.map((reason: string, j: number) => (
                    <li key={j}>{reason}</li>
                  ))}
                </ul>
              )}
            </article>
          ))}
        </section>
      )}
      {!d.evaluations.length && (
        <p className="approval-missing">
          Nie udostępniono rekomendacji agenta dla tej decyzji.
        </p>
      )}
    </>
  );
}

/** Shared decision card: the same scope and actions in the overview and decision list. */
export function ApprovalCard({ approval, context, owner, busy, onDecision, compact = false }: {
  approval: Row; context: ApprovalContext; owner: boolean; busy: boolean;
  onDecision: (decision: "approve" | "reject") => void; compact?: boolean;
}) {
  const d = describeApproval(approval, context);
  const expired = new Date(approval.expires_at).getTime() <= Date.now();
  const pending = approval.status === "pending" && !expired;
  const status = approval.status === "pending" && expired ? "expired" : approval.status;
  const labels: Record<string, string> = { pending: "Oczekuje", approved: "Zatwierdzono", rejected: "Odrzucono", expired: "Wygasła" };
  return <article className={`approval-card${compact ? " approval-preview" : ""}`}>
    <div className="business-row-heading"><h3>{d.title}</h3><span className={`cc-pill state-${status}`}>{labels[status] || "Zapisana decyzja"}</span></div>
    <ApprovalDetails approval={approval} context={context} />
    <div className="approval-deadline"><span>Termin ważności</span><time dateTime={approval.expires_at}>{new Date(approval.expires_at).toLocaleString("pl-PL")}</time></div>
    {d.decisionReason && <p className="approval-reason">{d.decisionReason}</p>}
    <details className="raw-details"><summary>Szczegóły techniczne i uzasadnienia źródłowe</summary><pre>{JSON.stringify({ kind: approval.kind, payload: approval.payload, decision_reason: approval.reason, source_recommendations: d.sourceRecommendations }, null, 2)}</pre></details>
    {pending && <div className="actions"><button className="primary" disabled={!owner || busy} onClick={() => onDecision("approve")}>Zatwierdź zakres</button><button className="danger" disabled={!owner || busy} onClick={() => onDecision("reject")}>Odrzuć</button></div>}
    {pending && !owner && <small className="subtle">Zatwierdzanie wymaga sesji właściciela.</small>}
  </article>;
}
