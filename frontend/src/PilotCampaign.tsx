import { useEffect, useRef, useState } from "react";
import { stageLabels } from "./presentation";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;
const blockers: Record<string, string> = {
  owner_budget_approval_required: "Oczekuje na zgodę właściciela na budżet",
  paid_runtime_disabled: "Płatny runtime pozostaje wyłączony",
  openai_key_not_loaded: "Klucz OpenAI nie jest załadowany do runtime",
  model_routes_disabled: "Trasy modeli wymagają aktywacji po zgodzie",
  model_configuration_requires_review: "Modele, ceny lub limity kontekstu wymagają weryfikacji",
  agent_limits_not_authorized: "Limity agentów wymagają autoryzacji",
  shared_budget_not_authorized: "Wspólny budżet wymaga autoryzacji",
  runtime_budget_not_authorized: "Budżet runtime pozostaje zablokowany",
  runtime_fx_not_configured: "Kurs walut wymaga konfiguracji przed startem",
  runtime_fx_expired: "Wycena kursu walut wygasła",
  pilot_quote_expired: "Wycena wygasła — potrzebne ponowne przygotowanie",
  pilot_plan_changed: "Konfiguracja zmieniła się — potrzebna nowa wycena",
  pilot_evidence_expired: "Źródła wymagają odświeżenia",
  pilot_evidence_changed: "Źródła zmieniły się — potrzebna nowa wycena",
  pilot_no_evidence: "Brak aktualnych źródeł — start zablokowany",
  blender_not_available: "Blender niedostępny w środowisku wykonania",
  live_worker_not_ready: "Worker API czeka na aktywację po zgodzie",
};
export default function PilotCampaign({ request, perform, owner, busy, onSelect }: {
  request: Request; perform: (fn: () => Promise<unknown>) => Promise<void>;
  owner: boolean; busy: boolean;
  onSelect?: (id: string) => void;
}) {
  const [data, setData] = useState<Row | null>(null);
  const [error, setError] = useState("");
  const api = useRef(request);
  api.current = request;
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const update = async () => {
      try {
        const next = await api.current("campaign-pilot");
        if (active) { setData(next); setError(""); }
      } catch { if (active) setError("Nie można odświeżyć planu kampanii."); }
      finally { if (active) timer = setTimeout(update, 5000); }
    };
    update();
    return () => { active = false; clearTimeout(timer); };
  }, []);
  if (!data) return <section className="panel" role="status">{error || "Pobieranie planu kampanii…"}</section>;
  const q = data.quote;
  return <section className="panel pilot-campaign">
    <div className="business-row-heading"><h2>{data.title}</h2><span className="origin-tag">Plan · bez publikacji</span></div>
    {data.integration_test && <p className="subtle">TEST integracji: Luna, realne pliki, bez walidacji biznesowej.</p>}
    {data.resume ? <p className="subtle">Kontynuacja tej samej kampanii: zachowano {data.resume.preserved_stage_count} wyników i koszt {data.resume.spent_usd} USD. Pozostały budżet: {data.resume.remaining_budget_usd} USD. Limit 1 PLN nadal obejmuje wszystkie próby.</p> : q.previous_workflow_id && <p className="subtle">Nowy przebieg po błędzie. Limit 1 PLN obejmuje poprzedni koszt {q.previous_cost_usd} USD. Historia poprzedniej próby pozostaje zachowana.</p>}
    <p>{data.resume ? q.steps.map((step: Row) => stageLabels[step.phase] || "Zadanie zespołu").join(" → ") : "5 hipotez → 1 analiza → do 1 produktu → QA → Independent Reviewer → oferta"}</p>
    <div className="pilot-cost"><strong>Maksymalny budżet: {q.proposed_limit_pln} PLN</strong><span>Górna wycena: {Number(q.buffered_upper_pln).toFixed(2)} PLN z buforami</span></div>
    <p className="subtle">Do {q.maximum_model_requests} wywołań, bez ponowień i poprawek. Produkcja wymaga osobnej zgody. Brak dowodów, negatywne QA lub veto Reviewera zatrzymują przebieg.</p>
    {data.workflow_id && <p className="subtle">Przygotowano · {data.source_count} źródeł · {data.approval_status === "pending" ? "oczekuje na zgodę budżetową" : data.approval_status === "approved" ? "budżet zatwierdzony" : "zgoda nieaktywna"}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions">
      {owner && !data.workflow_id && <button disabled={busy} onClick={() => perform(async () => setData(await request("campaign-pilot/prepare", {})))}>Przygotuj kampanię</button>}
      {data.workflow_id && onSelect && <button onClick={() => onSelect(data.workflow_id)}>Otwórz kampanię i dostępne działania</button>}
    </div>
    {!owner && <p className="subtle">Przygotowanie i uruchomienie wymaga sesji właściciela.</p>}
    <details><summary>Zakres, modele i gotowość</summary>
      <ul>{data.blockers.map((code: string) => <li key={code}>{blockers[code] || "Wymagana kontrola konfiguracji"}</li>)}</ul>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Wycena kampanii"><table><thead><tr><th>Etap</th><th>Model</th><th>Wejście / wyjście</th><th>Maks. USD</th></tr></thead><tbody>{q.steps.map((s: Row) => <tr key={s.phase}><td>{({ research_extract: "5 hipotez", research: "Pogłębiona analiza", finance: "Finanse", manager: "Manager", reviewer: "Niezależna pierwsza ocena", product: "Produkt", quality: "QA plików", product_review: "Końcowy Reviewer", marketing: "Oferta" } as Record<string, string>)[s.phase]}</td><td>{s.model}</td><td>{s.max_input_tokens} / {s.max_output_tokens}</td><td>{Number(s.upper_per_job_usd).toFixed(6)}</td></tr>)}</tbody></table></div>
      <p className="subtle">QA techniczne; bez płatnej analizy obrazów. Oferta pozostaje prywatnym szkicem; cena 9 USD jest hipotezą, a prowizje i prawa wymagają weryfikacji. Nie potwierdza sprzedaży.</p>
      <p className="subtle">Wycena ważna do {new Date(q.quote_expires_at).toLocaleString("pl-PL")}. Kurs {q.fx_rate} PLN/USD; bufory FX 10% i rozliczeniowy 25%.</p>
      <ul>{data.candidates.map((c: Row) => <li key={c.id}>{c.niche}</li>)}</ul>
      {data.sources.length > 0 && <details><summary>Źródła do weryfikacji ({data.sources.length})</summary><ul>{data.sources.map((s: Row) => <li key={s.id}>{s.url.startsWith("https://") ? <a href={s.url} target="_blank" rel="noreferrer">{s.title} ↗</a> : s.title}<p className="subtle">{s.niche} · {s.excerpt}</p></li>)}</ul></details>}
      {data.plan_hash && <details><summary>Identyfikator zatwierdzanego planu</summary><code style={{ overflowWrap: "anywhere" }}>{data.plan_hash}</code></details>}
    </details>
  </section>;
}
