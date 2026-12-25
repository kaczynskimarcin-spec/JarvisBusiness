import React, { useEffect, useRef, useState } from "react";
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
          return { path, group, data: Array.isArray(data) ? data : [data] };
        }),
      );
      const reviewIds = new Set<string>();
      results.forEach((result) => {
        if (result.status !== "fulfilled") return;
        for (const row of result.value.data) {
          const id = row.content?.reviewer_job_id;
          if (uuid(id) && !(context.jobs || []).some((j) => j.id === id))
            reviewIds.add(id);
        }
      });
      const reviews = await Promise.allSettled(
        [...reviewIds].map(async (id) => ({
          path: `jobs/${id}`,
          group: "jobs",
          data: [await api.current(`jobs/${id}`)],
        })),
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
        [...data, ...(context[group] || [])].map((r) => [r.id, r]),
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
