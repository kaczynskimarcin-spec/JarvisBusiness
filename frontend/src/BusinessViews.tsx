import React, { useEffect, useRef, useState } from "react";
import { statusNames } from "./CommandCenter";
import { displayTitle, stageLabels } from "./presentation";
import ApprovalDetails, { useApprovalContext } from "./ApprovalDetails";
import { describeApproval, type ApprovalContext } from "./approvalPresentation";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;
type Perform = (fn: () => Promise<unknown>) => Promise<void>;
const date = (value: string) => new Date(value).toLocaleString("pl-PL");
const label = (value: string) => statusNames[value] || value?.replaceAll("_", " ") || "—";

export function RawDetails({ value, title = "Szczegóły techniczne" }: { value: unknown; title?: string }) {
  return <details className="business-raw"><summary>{title}</summary>{value !== null && typeof value === "object" && "simulation" in value && <Origin simulation={(value as Row).simulation} />}<pre>{JSON.stringify(value, null, 2)}</pre></details>;
}

function Origin({ simulation }: { simulation: unknown }) {
  return simulation === true ? <span className="origin-tag mock">Dane testowe · symulowana ocena</span> : simulation === false ? <span className="origin-tag">Wykonanie rzeczywiste</span> : <span className="origin-tag unknown">Tryb nieustalony</span>;
}

export function DecisionComparison({ manager, reviewer }: { manager?: Row | null; reviewer?: Row | null }) {
  return <div className="business-decisions">{[["Manager", manager], ["Independent Reviewer", reviewer]].map(([name, value]) => {
    const result = value as Row | null | undefined;
    return <article key={name as string}>
      <div className="business-row-heading"><h3>{name as string}</h3></div>
      {result ? <><strong className={`recommendation ${result.recommendation}`}>{label(result.recommendation)}</strong>
        {result.reasons?.length > 0 && <p>{result.reasons[0]}</p>}
        {result.blockers?.length > 0 && <details><summary>Blokady ({result.blockers.length})</summary><ul>{result.blockers.map((reason: string, i: number) => <li key={i}>{reason}</li>)}</ul></details>}
        <RawDetails value={result} title="Pełna ocena" /></> : <p className="subtle">Oczekuje na ocenę.</p>}
    </article>;
  })}</div>;
}

export function CampaignList({ workflows, request, perform, owner, busy }: { workflows: Row[]; request: Request; perform: Perform; owner: boolean; busy: boolean }) {
  const [selectedId, setSelectedId] = useState("");
  const [snapshot, setSnapshot] = useState<Row | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const api = useRef(request);
  api.current = request;
  const id = workflows.some((w) => w.id === selectedId) ? selectedId : workflows[0]?.id || "";
  useEffect(() => {
    setSnapshot(null);
    setError("");
    if (!id) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const [summary, detail] = await Promise.all([api.current("command-center?workflow_id=" + id), api.current("workflows/" + id)]);
        if (active) { setSnapshot({ id, summary, detail }); setError(""); }
      } catch (e) { if (active) setError("Nie można odświeżyć kampanii: " + String(e)); }
      finally { if (active) timer = setTimeout(update, 5000); }
    }
    update();
    return () => { active = false; clearTimeout(timer); };
  }, [id, reload]);
  const current = snapshot?.id === id ? snapshot : null;
  const progress = current?.summary.selected_workflow;
  const isHistory = (w: Row) => ["completed", "stopped", "failed", "expired", "rejected"].includes(w.status);
  const history = workflows.filter(isHistory);
  const renderRows = (rows: Row[]) => rows.map((w) => <div key={w.id} className={`campaign-list-row${id === w.id ? " selected" : ""}`}>
      <button className="campaign-select" aria-pressed={id === w.id} onClick={() => setSelectedId(w.id)}>
        <strong>{displayTitle(w.brief?.title || w.title, w.provider === "mock")}</strong><small>{date(w.created_at)}</small>
      </button>
      <span className={`cc-pill state-${w.status}`}>{label(w.status)}</span>
      {owner && !["completed", "stopped", "failed", "expired", "rejected"].includes(w.status) && <div className="campaign-controls">
        {["running", "paused"].includes(w.status) && !(w.brief?.pilot_profile && !w.brief?.pilot_started_at) && <button disabled={busy} onClick={() => perform(async () => { await request(`workflows/${w.id}/control`, { action: w.status === "paused" ? "resume" : "pause" }); setReload((n) => n + 1); })}>{w.status === "paused" ? "Wznów" : "Wstrzymaj"}</button>}
        <button className="danger" disabled={!owner || busy || ["completed", "stopped", "failed"].includes(w.status)} onClick={() => perform(async () => { await request(`workflows/${w.id}/control`, { action: "stop" }); setReload((n) => n + 1); })}>Zatrzymaj</button>
      </div>}
    </div>);
  return <section className="panel business-campaign-list">
    {!workflows.length && <p className="subtle">Brak kampanii.</p>}
    {renderRows(workflows.filter((w) => !isHistory(w)))}
    {history.length > 0 && <details className="campaign-history"><summary>Historia ({history.length})</summary>{renderRows(history)}</details>}
    {error && <p role="alert" className="error">{error}</p>}
    {id && !current && !error && <p role="status" className="subtle">Pobieranie postępu…</p>}
    {progress && <div className={`campaign-current${error ? " is-stale" : ""}`}>
      <div className="business-row-heading"><strong>{displayTitle(progress.title, current?.detail.provider === "mock")}</strong><span>{progress.completed_stages}/{progress.total_stages} etapów{error ? " · ostatni odczyt" : ""}</span></div>
      <progress max={progress.total_stages} value={progress.completed_stages} aria-label="Postęp wybranej kampanii" />
      <details><summary>Pochodzenie danych</summary><Origin simulation={current?.detail.provider === "mock"} /><p className="subtle">{current?.detail.brief?.title}</p></details>
      <DecisionComparison manager={current?.summary.decisions.manager?.result} reviewer={current?.summary.decisions.reviewer?.result} />
      <details><summary>Etapy kampanii</summary><div className="business-stage-list">{current?.detail.stages.map((s: Row) => <div key={s.stage}><span>{stageLabels[s.stage] || "Zadanie zespołu"}</span><span>{label(s.job.status)}</span><RawDetails value={s.job.result || s.job.error_code} title="Wynik" /></div>)}</div></details>
    </div>}
  </section>;
}

export function ResearchRanking({ request, campaign, sources }: { request: Request; campaign: Row; sources: Row[] }) {
  const api = useRef(request);
  api.current = request;
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("real");
  const [query, setQuery] = useState("");
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try { const next = await api.current("research/opportunities"); if (active) { setRows(next); setError(""); } }
      catch (e) { if (active) setError("Nie można odświeżyć rankingu: " + String(e)); }
      finally { if (active) { setLoading(false); timer = setTimeout(update, 5000); } }
    }
    update();
    return () => { active = false; clearTimeout(timer); };
  }, []);
  const visible = rows.filter((r) => (filter === "mock" ? r.simulation === true : r.simulation === false) && `${r.niche} ${r.opportunity} ${r.customer}`.toLocaleLowerCase("pl-PL").includes(query.toLocaleLowerCase("pl-PL")));
  return <>
    <section className="panel opportunity-ranking">
      <div className="business-toolbar"><div className="business-tabs" role="group" aria-label="Rodzaj wyników researchu">{[["real", "Rzeczywiste"], ["mock", "Testowe"]].map(([key, title]) => <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{title} ({rows.filter((r) => r.simulation === (key === "mock")).length})</button>)}</div><input aria-label="Szukaj możliwości biznesowej" placeholder="Szukaj niszy lub produktu…" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      <p className="business-caption">Ranking ocen agentów · skala 0–5 · ocena nie potwierdza sprzedaży.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {loading ? <p role="status">Pobieranie rankingu…</p> : !visible.length ? <p className="subtle">{filter === "real" ? "Brak rzeczywistych ocen dla wybranego zakresu." : "Brak wyników testowych dla wybranego zakresu."}</p> : visible.map((r, i) => <article className="opportunity-row" key={`${r.job_id}-${r.niche}-${i}`}>
        <span className="opportunity-position">{r.score == null ? "—" : i + 1}</span><div><div className="business-row-heading"><h3>{r.niche}</h3><span className="opportunity-score">{r.score == null ? "Bez oceny" : `${r.score}/5`}</span></div><p>{r.opportunity}</p><small>{r.customer} · {r.evidence_ids?.length || 0} źródeł</small>
          <details><summary>Dowody i założenia</summary><p>{r.need}</p><p>Pewność: {({ low: "niska", medium: "średnia", high: "wysoka" } as Record<string, string>)[r.confidence] || r.confidence}</p>{r.evidence_ids?.map((evidenceId: string) => { const s = sources.find((source) => source.id === evidenceId); return s && s.url.startsWith("https://") ? <a className="evidence-link" key={evidenceId} href={s.url} target="_blank" rel="noreferrer">{s.title} ↗</a> : <small className="evidence-link" key={evidenceId}>Źródło {evidenceId} · szczegóły w danych oceny</small>; })}{r.unknowns?.length > 0 && <ul>{r.unknowns.map((v: string, index: number) => <li key={index}>{v}</li>)}</ul>}<RawDetails value={r} title="Dane oceny" /></details>
        </div></article>)}
    </section>
    <section className="panel"><h2>Oceny kampanii · niezależne decyzje</h2><DecisionComparison manager={campaign.manager} reviewer={campaign.reviewer} />
      <details><summary>Szczegóły kampanii 100 → 10 → 3</summary><p>Zgodność wejść pierwszych ocen: {campaign.independent_first_inputs_equal === true ? "potwierdzona" : campaign.independent_first_inputs_equal === false ? "niezgodna" : "brak obu ocen"}.</p><RawDetails value={campaign.jobs || []} title="Zadania i wyniki" /></details>
    </section>
  </>;
}

export function ApprovalsView({ approvals, owner, busy, perform, request, context = {} }: { approvals: Row[]; owner: boolean; busy: boolean; perform: Perform; request: Request; context?: ApprovalContext }) {
  const [tab, setTab] = useState("pending");
  const [limit, setLimit] = useState(10);
  const pending = approvals.filter((a) => a.status === "pending" && new Date(a.expires_at).getTime() > Date.now());
  const history = approvals.filter((a) => !pending.includes(a));
  const rows = tab === "pending" ? pending : history;
  const visible = rows.slice(0, limit);
  const extra = useApprovalContext(visible, { ...context, approvals }, request);
  return <section className="panel business-approvals">
    <div className="business-tabs" role="group" aria-label="Widok akceptacji"><button aria-pressed={tab === "pending"} onClick={() => { setTab("pending"); setLimit(10); }}>Oczekujące ({pending.length})</button><button aria-pressed={tab === "history"} onClick={() => { setTab("history"); setLimit(10); }}>Historia ({history.length})</button></div>
    {!rows.length && <p className="subtle">{tab === "pending" ? "Brak oczekujących decyzji." : "Historia jest pusta."}</p>}
    {extra.unavailable && <p className="subtle" role="status">Część powiązanych danych jest niedostępna. Brakujące kwoty i rekomendacje nie zostały uzupełnione.</p>}
    {visible.map((a) => { const expired = a.status === "pending" && new Date(a.expires_at).getTime() <= Date.now(); const description = describeApproval(a, extra.context); return <article className="approval-card" key={a.id}>
      <div className="business-row-heading"><h3>{description.title}</h3><span className={`cc-pill state-${expired ? "expired" : a.status}`}>{label(expired ? "expired" : a.status)}</span></div>
      <ApprovalDetails approval={a} context={extra.context} />
      <div className="approval-deadline"><span>{tab === "pending" ? "Ważne do" : "Termin ważności"}</span><time dateTime={a.expires_at}>{date(a.expires_at)}</time></div>
      <RawDetails value={{ kind: a.kind, payload: a.payload }} title="Szczegóły techniczne" />
      {tab === "pending" && <div className="actions"><button className="primary" disabled={!owner || busy || expired} onClick={() => perform(() => request(`approvals/${a.id}/decision`, { decision: "approve", reason: "Owner approval from dashboard for the displayed scope" }))}>Zatwierdź zakres</button><button className="danger" disabled={!owner || busy || expired} onClick={() => perform(() => request(`approvals/${a.id}/decision`, { decision: "reject", reason: "Owner rejected from dashboard" }))}>Odrzuć</button></div>}
      {a.reason && <details className="approval-reason"><summary>Uzasadnienie decyzji</summary><p>{a.reason}</p></details>}
    </article>; })}
    {rows.length > limit && <button className="approval-more" onClick={() => setLimit((value) => value + 10)}>Pokaż kolejne {Math.min(10, rows.length - limit)}</button>}
    {!owner && tab === "pending" && pending.length > 0 && <small className="subtle">Zatwierdzanie wymaga sesji właściciela.</small>}
  </section>;
}
