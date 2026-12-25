import React, { useEffect, useMemo, useRef, useState } from "react";
import { connectionPath, type MapRect } from "./mapGeometry";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;
const names: Record<string, string> = {
  "market-research": "Market Research",
  "financial-analyst": "Financial Analyst",
  manager: "Manager",
  "independent-reviewer": "Independent Reviewer",
  "product-creator": "Product Creator",
  quality: "Quality",
  marketing: "Marketing",
  performance: "Performance",
  learning: "Learning",
};
const positions: Record<string, [number, number]> = {
  manager: [280, 65],
  "independent-reviewer": [720, 65],
  "market-research": [170, 205],
  "financial-analyst": [170, 325],
  "product-creator": [170, 440],
  quality: [830, 205],
  marketing: [830, 325],
  performance: [830, 440],
  learning: [500, 440],
};
const mobilePositions: Record<string, [number, number]> = {
  manager: [250, 50],
  "independent-reviewer": [750, 50],
  "market-research": [250, 150],
  "financial-analyst": [750, 150],
  "product-creator": [250, 250],
  quality: [750, 250],
  marketing: [250, 350],
  performance: [750, 350],
  learning: [500, 450],
};
const links = [
  ["market-research", "market-research"],
  ["market-research", "financial-analyst"],
  ["financial-analyst", "manager"],
  ["financial-analyst", "independent-reviewer"],
  ["market-research", "manager"],
  ["market-research", "independent-reviewer"],
  ["manager", "product-creator"],
  ["independent-reviewer", "product-creator"],
  ["market-research", "product-creator"],
  ["product-creator", "quality"],
  ["quality", "marketing"],
  ["product-creator", "marketing"],
  ["marketing", "performance"],
  ["performance", "learning"],
  ["learning", "independent-reviewer"],
  ["performance", "independent-reviewer"],
];
export const statusNames: Record<string, string> = {
  running: "Pracuje",
  queued: "W kolejce",
  retrying: "Ponowienie",
  waiting_approval: "Czeka na zgodę",
  paused: "Wstrzymany",
  idle: "Gotowy",
  disabled: "Wyłączony",
  failed: "Błąd",
  succeeded: "Zakończony",
  completed: "Zakończony",
  stopped: "Zatrzymany",
  pending: "Oczekuje",
  approved: "Zatwierdzono",
  rejected: "Odrzucono",
  expired: "Wygasło",
  proceed: "Kontynuuj",
  research_more: "Dalszy research",
  reject: "Odrzuć",
  timed_out: "Przekroczony czas",
};
const fmt = (n: unknown) => Number(n || 0).toLocaleString("pl-PL");
const usd = (n: unknown) => "$" + Number(n || 0).toFixed(4);
const time = (v: string) => new Date(v).toLocaleTimeString("pl-PL");
const terminal = ["completed", "stopped", "failed", "succeeded"];
function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
function Pill({ status }: { status: string }) {
  return (
    <span className={`cc-pill state-${status}`}>
      <i />
      {statusNames[status] || status}
    </span>
  );
}
export function Icon({ id, size = 22 }: { id: string; size?: number }) {
  const paths: Record<string, React.ReactNode> = {
    overview: <><path d="m3 11 9-8 9 8M5 10v11h5v-6h4v6h5V10" /></>,
    workflows: <><rect x="3" y="3" width="6" height="6" rx="1" /><rect x="15" y="15" width="6" height="6" rx="1" /><path d="M9 6h9v9M6 9v9h9" /></>,
    settings: <><path d="m10 3-1 3-3 1-3 3v4l3 3 3 1 1 3h4l1-3 3-1 3-3v-4l-3-3-3-1-1-3z" /><circle cx="12" cy="12" r="3" /></>,
    prompts: <><path d="M5 3h10l4 4v14H5zM9 8h4M9 12h6M9 16h6" /></>,
    schedules: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    audit: <><path d="M4 5h16M4 10h16M4 15h10M4 20h10m3-4 4 3-4 3" /></>,
    "market-research": (
      <>
        <circle cx="10" cy="10" r="6" />
        <path d="m15 15 5 5M7 10h6M10 7v6" />
      </>
    ),
    "financial-analyst": (
      <>
        <path d="M4 20V4M4 20h17M8 16v-5M13 16V7M18 16V4" />
      </>
    ),
    manager: (
      <>
        <path d="m12 3 8 4v5c0 5-8 9-8 9s-8-4-8-9V7zM8 12l3 3 5-6" />
      </>
    ),
    "independent-reviewer": (
      <>
        <path d="M9 3H5v18h14V7l-4-4H9M9 11h6M9 15h3m2 3 2 2 5-5" />
      </>
    ),
    "product-creator": (
      <>
        <path d="m12 3 9 5-9 5-9-5zm-9 5v10l9 5 9-5V8M12 13v10M7.5 5.5l9 5" />
      </>
    ),
    quality: (
      <>
        <path d="M8 3H3v5m13-5h5v5M3 16v5h5m8 0h5v-5M7 12l3 3 7-7" />
      </>
    ),
    marketing: (
      <>
        <path d="m4 10 15-6v15L4 14zm0 0H2v4h2M7 15l2 6h4l-3-7M22 8v7" />
      </>
    ),
    performance: (
      <>
        <path d="M2 12h5l3-8 4 16 3-8h5" />
      </>
    ),
    learning: (
      <>
        <path d="m12 3 10 5-10 5L2 8zm-9 10 9 5 9-5M3 18l9 5 9-5" />
      </>
    ),
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[id] || paths[({ products: "product-creator", research: "market-research", approvals: "quality", budgets: "financial-analyst", routes: "learning", agents: "manager", system: "performance" } as Record<string, string>)[id]] || paths.manager}
    </svg>
  );
}
function eventText(e: Row) {
  const d = e.details || {};
  if (e.event === "agent.handoff")
    return `${names[d.source_agent] || d.source_agent} → ${names[d.target_agent] || d.target_agent}`;
  const labels: Record<string, string> = {
    "job.claimed": "Rozpoczęto wykonanie",
    "job.succeeded": "Zapisano wynik",
    "job.failed": "Błąd zadania",
    "workflow.stage_queued": "Nowy etap w kolejce",
    "workflow.created": "Utworzono proces",
    "workflow.completed": "Proces zakończony",
    "workflow.paused": "Wstrzymano proces",
    "workflow.running": "Wznowiono proces",
    "workflow.stopped": "Zatrzymano proces",
    "workflow.product_approval_requested": "Wymagana decyzja właściciela",
    "approval.approved": "Zatwierdzono decyzję",
    "approval.rejected": "Odrzucono decyzję",
    "agent_job.created": "Dodano zadanie agenta",
    "product.version_created": "Zapisano nową wersję produktu",
    "product.quality_queued": "Przekazano produkt do kontroli",
    "product.acceptance_requested": "Produkt oczekuje na akceptację",
    "product.acceptance_approved": "Zaakceptowano produkt",
    "campaign.authorized": "Zatwierdzono zakres kampanii",
    "campaign.completed": "Zakończono kampanię",
    "job.queued": "Dodano zadanie do kolejki",
    "job.retrying": "Zaplanowano ponowienie zadania",
    "job.cancelled": "Anulowano zadanie",
    "approval.expired": "Upłynął termin decyzji",
  };
  const families: Record<string, string> = { product: "Aktualizacja produktu", job: "Aktualizacja zadania", agent_job: "Aktualizacja zadania agenta", workflow: "Aktualizacja kampanii", approval: "Aktualizacja decyzji", learning: "Zapisano informacje o rozwoju", prompt: "Aktualizacja instrukcji", research: "Aktualizacja researchu", commerce: "Aktualizacja oferty", budget: "Aktualizacja budżetu", agent: "Aktualizacja agenta" };
  return labels[e.event] || families[e.event.split(".")[0]] || "Zapisano zdarzenie systemu";
}

function approvalTitle(kind: string) {
  const labels: Record<string, string> = {
    workflow_product: "Utworzenie produktu",
    agent_job: "Wykonanie zadania",
    prompt_activation: "Aktywacja instrukcji",
    campaign_activation: "Uruchomienie kampanii",
    commerce_publication: "Publikacja oferty",
  };
  return labels[kind] || kind.replaceAll("_", " ");
}

function AgentDrawer({
  agent,
  detail,
  loading,
  error,
  close,
  perform,
  owner,
  busy,
  navigate,
  request,
}: {
  agent: Row;
  detail: Row | null;
  loading: boolean;
  error: string;
  close: () => void;
  perform: (fn: () => Promise<unknown>) => Promise<void>;
  owner: boolean;
  busy: boolean;
  navigate: (page: string, agentId?: string) => void;
  request: Request;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState("overview"),
    [version, setVersion] = useState("");
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, []);
  useEffect(() => {
    setTab("overview");
    setVersion("");
  }, [agent.id]);
  const prompt = detail?.prompts?.find(
    (p: Row) => p.id === (version || detail.active_prompt_id),
  );
  const paid = agent.usage.openai || {},
    mock = agent.usage.mock || {};
  const [taskId, setTaskId] = useState("");
  const tasks: Row[] = agent.active_jobs || [];
  const task = tasks.find((j) => j.id === taskId) || agent.current_job;
  return (
    <dialog
      ref={dialog}
      className="agent-dialog"
      onCancel={close}
      aria-label={`Szczegóły agenta ${agent.name}`}
    >
      <div className="drawer-heading">
        <span className={`node-icon role-${agent.id}`}>
          <Icon id={agent.id} size={26} />
        </span>
        <div>
          <span className="eyebrow">
            AGENT / {agent.role.replaceAll("_", " ")}
          </span>
          <h2>{agent.name}</h2>
        </div>
        <button
          className="icon-button"
          onClick={close}
          aria-label="Zamknij szczegóły agenta"
        >
          ×
        </button>
      </div>
      <div className="drawer-status">
        <Pill status={agent.status} />
        <code>{agent.model || "Brak modelu"}</code>
        <span className="subtle">
          {agent.provider === "mock" ? "Mock · symulacja" : agent.provider}
        </span>
      </div>
      <div className="drawer-tabs" role="tablist" aria-label="Widoki agenta">
        {[
          ["overview", "Szczegóły"],
          ["instructions", "Instrukcje"],
          ["history", "Historia"],
          ["results", "Wyniki"],
          ["technical", "Konfiguracja"],
        ].map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {loading && <p role="status">Pobieranie danych agenta…</p>}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <div className="drawer-body" role="tabpanel">
        {tab === "overview" && (
          <>
            <div className="drawer-metrics">
              <div>
                <small>Tokeny OpenAI</small>
                <strong>
                  {fmt((paid.input_tokens || 0) + (paid.output_tokens || 0))}
                </strong>
              </div>
              <div>
                <small>Koszt OpenAI</small>
                <strong>{usd(paid.cost_usd)}</strong>
              </div>
              <div>
                <small>Tokeny Mock · symulowane</small>
                <strong>
                  {fmt((mock.input_tokens || 0) + (mock.output_tokens || 0))}
                </strong>
              </div>
            </div>
            <h3>Bieżące zadanie</h3>
            {tasks.length > 0 && (
              <label>
                Zadanie do kontroli
                <select
                  aria-label="Zadanie agenta"
                  value={task?.id || ""}
                  onChange={(e) => setTaskId(e.target.value)}
                >
                  {tasks.map((j) => (
                    <option value={j.id} key={j.id}>
                      {j.stage || "Zadanie"} · {j.id.slice(0, 8)} ·{" "}
                      {statusNames[j.status] || j.status}
                    </option>
                  ))}
                </select>
                <small>
                  {agent.active_job_count} aktywnych zadań · lista do 20 pozycji
                </small>
              </label>
            )}
            {task ? (
              <div className="task-detail">
                <code>{task.id}</code>
                <p>{task.stage || "Zadanie agenta"}</p>
                <Pill status={task.status} />
                <div className="actions">
                  <button
                    disabled={
                      !owner ||
                      busy ||
                      !["queued", "retrying", "paused"].includes(task.status)
                    }
                    onClick={() =>
                      perform(() =>
                        request(`jobs/${task.id}/control`, {
                          action: task.status === "paused" ? "resume" : "pause",
                        }),
                      )
                    }
                  >
                    {task.status === "paused"
                      ? "Wznów zadanie"
                      : "Wstrzymaj zadanie"}
                  </button>
                  <button
                    className="danger"
                    disabled={!owner || busy}
                    onClick={() =>
                      perform(() =>
                        request(`jobs/${task.id}/control`, {
                          action: "stop",
                        }),
                      )
                    }
                  >
                    Zatrzymaj zadanie
                  </button>
                </div>
                <small>
                  Wstrzymanie pojedynczego zadania jest dostępne przed
                  wykonaniem. Działające wywołanie można zatrzymać.
                </small>
              </div>
            ) : (
              <p className="empty-copy">
                Brak aktywnego zadania. Agent oczekuje na zlecenie.
              </p>
            )}
          </>
        )}
        {tab === "technical" && (
          <>
            <h3>Konfiguracja i narzędzia</h3>
            <dl>
              <div>
                <dt>Planowany model OpenAI</dt>
                <dd>{agent.planned_model || "Nie skonfigurowano"}</dd>
              </div>
              <div>
                <dt>Aktywne instrukcje</dt>
                <dd>v{agent.prompt_version ?? "—"}</dd>
              </div>
            </dl>
            <div className="tags">
              {detail?.tools?.map((t: string) => (
                <span key={t}>{t}</span>
              ))}
            </div>
            <p className="subtle">
              Uprawnienia: {detail?.permissions?.join(", ") || "—"}
            </p>
            <button
              onClick={() => {
                close();
                navigate("prompts", agent.id);
              }}
            >
              Zarządzaj instrukcjami ↗
            </button>
          </>
        )}
        {tab === "instructions" && (
          <>
            <label>
              Wersja instrukcji
              <select
                aria-label="Wersja instrukcji agenta"
                value={version || detail?.active_prompt_id || ""}
                onChange={(e) => setVersion(e.target.value)}
              >
                {detail?.prompts?.map((p: Row) => (
                  <option key={p.id} value={p.id}>
                    v{p.version}
                    {p.id === detail.active_prompt_id
                      ? " · aktywna"
                      : " · archiwalna"}
                  </option>
                ))}
              </select>
            </label>
            {prompt && (
              <>
                <p className="subtle">{prompt.change_note}</p>
                <pre className="instructions-text">{prompt.content}</pre>
              </>
            )}
          </>
        )}
        {tab === "history" && (
          <>
            {!detail?.runs?.length && (
              <p className="empty-copy">Brak zapisanych wykonań.</p>
            )}
            {detail?.runs?.map((r: Row) => (
              <article className="run-record" key={r.id}>
                <div>
                  <Pill status={r.status} />
                  <small>
                    {new Date(r.started_at).toLocaleString("pl-PL")}
                  </small>
                </div>
                <p>
                  <code>{r.model}</code> ·{" "}
                  {r.provider === "mock" ? "Mock / symulacja" : r.provider}
                </p>
                <small>
                  {fmt(r.usage.input_tokens)} in / {fmt(r.usage.output_tokens)}{" "}
                  out ·{" "}
                  {r.cost_usd === null ? "koszt nieustalony" : usd(r.cost_usd)}{" "}
                  · {r.billing_state}
                </small>
              </article>
            ))}
          </>
        )}
        {tab === "results" && (
          <>
            {!detail?.jobs?.some((j: Row) => j.result || j.error_code) && (
              <p className="empty-copy">Brak wyników do wyświetlenia.</p>
            )}
            {detail?.jobs
              ?.filter((j: Row) => j.result || j.error_code)
              .map((j: Row) => (
                <details className="result-record" key={j.id}>
                  <summary>
                    {j.stage || "Zadanie"} · {time(j.created_at)} ·{" "}
                    {j.provider === "mock" ? "Mock" : j.provider}
                  </summary>
                  <Json value={j.result || { error: j.error_code }} />
                </details>
              ))}
          </>
        )}
      </div>
    </dialog>
  );
}

export default function CommandCenter({
  request,
  owner,
  approvals,
  onChanged,
  navigate,
}: {
  request: Request;
  owner: boolean;
  approvals: Row[];
  onChanged: () => Promise<void>;
  navigate: (page: string, agentId?: string) => void;
}) {
  const [data, setData] = useState<Row | null>(null),
    [workflowId, setWorkflowId] = useState("");
  const [compact, setCompact] = useState(
    () => window.matchMedia("(max-width: 560px)").matches,
  );
  useEffect(() => {
    const media = window.matchMedia("(max-width: 560px)");
    const change = () => setCompact(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  const [selectedAgent, setSelectedAgent] = useState<string | null>(null),
    [detail, setDetail] = useState<Row | null>(null);
  const [detailError, setDetailError] = useState(""),
    [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState(""),
    [stale, setStale] = useState(false),
    [reload, setReload] = useState(0);
  const [pulses, setPulses] = useState<Row[]>([]),
    [feedPaused, setFeedPaused] = useState(false),
    [frozenEvents, setFrozenEvents] = useState<Row[]>([]);
  const [filter, setFilter] = useState("all"),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const [newProcess, setNewProcess] = useState(false),
    [title, setTitle] = useState("Kampania produktów cyfrowych — Mock");
  const [mapView, setMapView] = useState("map");
  const [agentQuery, setAgentQuery] = useState("");
  const [agentFilter, setAgentFilter] = useState("all");
  const [highlightedAgent, setHighlightedAgent] = useState<string | null>(null);
  const seen = useRef(new Set<string>()),
    warmed = useRef(false),
    disconnected = useRef(false);
  const createDialog = useRef<HTMLDialogElement>(null);
  const mapRef = useRef<HTMLDivElement>(null);
  const [geometry, setGeometry] = useState<{ cards: Record<string, MapRect>; core?: MapRect }>({ cards: {} });
  const hasData = Boolean(data);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || mapView !== "map") return;
    let active = true;
    const update = () => {
      if (!active) return;
      const bounds = map.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      const rect = (element: Element): MapRect => {
        const r = element.getBoundingClientRect();
        return { x: (r.left - bounds.left) * 1000 / bounds.width, y: (r.top - bounds.top) * 500 / bounds.height, width: r.width * 1000 / bounds.width, height: r.height * 500 / bounds.height };
      };
      const cards = Object.fromEntries([...map.querySelectorAll<HTMLElement>("[data-agent-id]")].map(node => [node.dataset.agentId!, rect(node)]));
      const core = map.querySelector<HTMLElement>(".map-center-label");
      const next = { cards, core: core?.offsetWidth ? rect(core) : undefined };
      setGeometry(old => JSON.stringify(old) === JSON.stringify(next) ? old : next);
    };
    const observer = new ResizeObserver(update);
    observer.observe(map);
    map.querySelectorAll(".agent-node").forEach(node => observer.observe(node));
    update();
    document.fonts.ready.then(update);
    return () => { active = false; observer.disconnect(); };
  }, [hasData, compact, mapView]);
  const guidePaths = useMemo(() => Object.fromEntries(links.map(([from, to]) => [`${from}:${to}`, connectionPath(from, to, geometry.cards, geometry.core)])), [geometry]);
  useEffect(() => {
    let disposed = false,
      timer: ReturnType<typeof setTimeout>;
    // A changed workflow or reconnect starts a snapshot, not a replay of old handoffs.
    warmed.current = false;
    seen.current = new Set();
    setPulses([]);
    async function poll() {
      try {
        const next = await request(
          "command-center" + (workflowId ? "?workflow_id=" + workflowId : ""),
        );
        if (disposed) return;
        const fresh =
          warmed.current && !disconnected.current
            ? next.events.filter(
                (e: Row) =>
                  !seen.current.has(e.id) && e.event === "agent.handoff",
              )
            : [];
        next.events.forEach((e: Row) => seen.current.add(e.id));
        if (seen.current.size > 2000)
          seen.current = new Set(next.events.map((e: Row) => e.id));
        warmed.current = true;
        disconnected.current = false;
        const now = Date.now();
        setPulses((old) => [
          ...old.filter((e) => e.until > now),
          ...fresh.map((e: Row) => ({ ...e, until: now + 5000 })),
        ]);
        setData(next);
        setStale(false);
        setError("");
      } catch (e) {
        if (!disposed) {
          setStale(true);
          disconnected.current = true;
          setPulses([]);
          setError(String(e));
        }
      }
      if (!disposed) timer = setTimeout(poll, 2000);
    }
    poll();
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [workflowId, reload]);
  const agent = data?.agents.find((a: Row) => a.id === selectedAgent);
  const detailSignature = agent
    ? `${agent.prompt_version}:${agent.current_job?.id}:${agent.current_job?.status}:${agent.latest_job?.id}:${agent.latest_job?.status}`
    : "";
  useEffect(() => {
    if (!selectedAgent) return;
    let disposed = false;
    setDetailLoading(true);
    setDetailError("");
    request("command-center/agents/" + selectedAgent)
      .then((value) => {
        if (!disposed) setDetail(value);
      })
      .catch((e) => {
        if (!disposed) setDetailError(String(e));
      })
      .finally(() => {
        if (!disposed) setDetailLoading(false);
      });
    return () => {
      disposed = true;
    };
  }, [selectedAgent, detailSignature]);
  useEffect(() => {
    if (newProcess) createDialog.current?.showModal();
  }, [newProcess]);
  async function perform(fn: () => Promise<unknown>) {
    setBusy(true);
    setNotice("");
    try {
      await fn();
      await onChanged();
      setReload((n) => n + 1);
      setNotice("Zapisano zmianę.");
    } catch (e) {
      setNotice("Nie udało się potwierdzić bieżącego stanu: " + String(e));
    } finally {
      setBusy(false);
    }
  }
  if (!data)
    return (
      <section className="panel cc-loading">
        <h2>Łączenie z centrum dowodzenia</h2>
        <p>{error || "Pobieranie rzeczywistego stanu agentów…"}</p>
        {error && (
          <button onClick={() => setReload((n) => n + 1)}>
            Ponów połączenie
          </button>
        )}
      </section>
    );
  const m = data.metrics,
    infra = data.infrastructure,
    w = data.selected_workflow,
    campaign = data.campaign;
  const displayedEvents = (feedPaused ? frozenEvents : data.events).filter(
    (e: Row) =>
      filter === "all" ||
      (filter === "handoff"
        ? e.event === "agent.handoff"
        : /failed|error|expired|rejected/.test(e.event)),
  );
  const pending = approvals.filter(
    (a) =>
      a.status === "pending" && new Date(a.expires_at).getTime() > Date.now(),
  );
  const mapPositions = compact ? mobilePositions : positions;
  // Keep the relationship guide static; animate only observed, newly received handoffs.
  // Include reverse and delegated paths rather than limiting telemetry to the guide.
  const mapLinks = Array.from(new Map(
    [...links, ...data.events.filter((e: Row) => e.event === "agent.handoff")
      .map((e: Row) => [e.details?.source_agent, e.details?.target_agent])]
      .filter(([from, to]) => mapPositions[from] && mapPositions[to])
      .map(([from, to]) => [`${from}:${to}`, [from, to]] as [string, string[]]),
  ).values());
  const matchesAgent = (a: Row) =>
    `${a.name} ${a.model || ""} ${statusNames[a.status] || a.status}`.toLocaleLowerCase("pl-PL").includes(agentQuery.trim().toLocaleLowerCase("pl-PL")) &&
    (agentFilter === "all" || (agentFilter === "active" ? ["running", "queued", "retrying"].includes(a.status) : ["waiting_approval", "failed", "paused"].includes(a.status)));
  const matchingAgents = data.agents.filter(matchesAgent);
  const activeAgents = data.agents.filter((a: Row) => a.status === "running").length;
  return (
    <div className={"command-center" + (stale ? " is-stale" : "")}>
      <div className="cc-toolbar">
        <div className={`sync-status ${stale ? "disconnected" : ""}`}>
          <i />
          {stale
            ? "Brak łączności · dane nieaktualne"
            : "Aktualne dane"}
          <small>Odczyt {time(data.observed_at)}</small>
        </div>
        <button className="primary" onClick={() => setNewProcess(true)}>
          ＋ Nowa kampania · Mock
        </button>
      </div>
      {stale && (
        <div role="alert" className="error">
          Nie można pobrać aktualnego stanu. Animacje zostały zatrzymane.{" "}
          {error}
          <button onClick={() => setReload((n) => n + 1)}>
            Połącz ponownie
          </button>
        </div>
      )}
      {notice && (
        <p role="status" className="notice">
          {notice}
          <button
            className="icon-button"
            aria-label="Zamknij komunikat"
            onClick={() => setNotice("")}
          >
            ×
          </button>
        </p>
      )}
      <div className="os-status-strip" aria-label="Stan operacyjny">
        <span><i className={stale ? "os-dot" : "os-dot live"} /> Zespół <b>{activeAgents}/{data.agents.length}</b> w pracy</span>
        <span>Zadania <b>{fmt(m.running)}</b><small>{fmt(m.queued)} w kolejce</small></span>
        <span>Decyzje <b>{fmt(m.pending_approvals)}</b></span>
        <span title={`${usd(m.held_usd)} zarezerwowane`}>Koszt API <b>{usd(m.spent_usd)}</b><small>USD</small></span>
        <button onClick={() => navigate("budgets")}>Finanse ↗</button>
      </div>
      <div className="os-dashboard">
        <div className="os-left-column">
<section className="panel collaboration-panel">
          <div className="section-title">
            <div>
              <h2>Mapa współpracy</h2>
            </div>
            <div className="map-legend">
              <span>
                <i className="legend-dot working" />
                Pracuje
              </span>
              <span>
                <i className="legend-dot waiting" />
                Oczekuje
              </span>
              <span>
                <i className="legend-dot resting" />
                Gotowy
              </span>
            </div>
          </div>
          <details className="os-map-options"><summary>Widok i filtry</summary><div className="map-controls">
            <label className="agent-search">
              <span aria-hidden="true">⌕</span>
              <input aria-label="Szukaj agenta lub modelu" placeholder="Szukaj agenta lub modelu…" value={agentQuery} onChange={(e) => setAgentQuery(e.target.value)} />
            </label>
            <select aria-label="Filtr statusu agentów" value={agentFilter} onChange={(e) => setAgentFilter(e.target.value)}>
              <option value="all">Wszystkie statusy</option>
              <option value="active">Aktywne zadania</option>
              <option value="attention">Wymagają uwagi</option>
            </select>
            <div className="map-view-toggle" role="group" aria-label="Widok zespołu">
              <button aria-pressed={mapView === "map"} onClick={() => setMapView("map")}>Mapa</button>
              <button aria-pressed={mapView === "list"} onClick={() => setMapView("list")}>Lista</button>
            </div>
          </div>
          </details>{(agentQuery || agentFilter !== "all") && <div className="map-caption"><span>Wyświetlono {matchingAgents.length} z {data.agents.length} agentów</span></div>}

          <div
            className={`map-viewport view-${mapView}`}
            tabIndex={0}
            aria-label="Interaktywna mapa współpracy dziewięciu agentów"
          >
            <div ref={mapRef} className={`agent-map${mapView === "list" ? " agent-list-view" : ""}`} data-testid="agent-map">
              {mapView === "map" && <svg
                className="connection-layer"
                viewBox="0 0 1000 500"
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="map-flow" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#69e3d4" />
                    <stop offset="100%" stopColor="#53ddd0" />
                  </linearGradient>
                  <marker
                    id="map-arrow"
                    markerWidth="6"
                    markerHeight="6"
                    refX="6"
                    refY="3"
                    orient="auto"
                  >
                    <path d="M0 0 6 3 0 6" fill="currentColor" />
                  </marker>
                </defs>
                {mapLinks.map(([from, to]) => {
                  const pulse =
                    !stale &&
                    pulses.find(
                      (e) =>
                        e.details.source_agent === from &&
                        e.details.target_agent === to &&
                        e.until > Date.now(),
                    );
                  const path = guidePaths[`${from}:${to}`] ?? connectionPath(from, to, geometry.cards, geometry.core);
                  if (!path) return null;
                  return (
                    <g
                      key={from + to}
                      data-testid="map-link"
                      data-active={pulse ? "true" : "false"}
                      data-source={from}
                      data-target={to}
                      data-muted={highlightedAgent && highlightedAgent !== from && highlightedAgent !== to ? "true" : "false"}
                      data-highlighted={highlightedAgent === from || highlightedAgent === to ? "true" : "false"}
                    >
                      <path
                        d={path}
                        className="connection-base"
                        vectorEffect="non-scaling-stroke"
                        markerEnd="url(#map-arrow)"
                      />
                      {pulse && (
                        <path
                          key={pulse.id}
                          d={path}
                          vectorEffect="non-scaling-stroke"
                          className={`connection-pulse ${pulse.details.kind === "control" ? "control-pulse" : ""}`}
                        />
                      )}
                    </g>
                  );
                })}
              </svg>}
              {data.agents.map((a: Row) => {
                const pos = mapPositions[a.id];
                if (!pos || (mapView === "list" && !matchesAgent(a))) return null;
                return (
                  <button
                    key={a.id}
                    className={`agent-node state-${a.status}${matchesAgent(a) ? "" : " is-filtered"}`}
                    style={mapView === "map" ? { left: `${pos[0] / 10}%`, top: `${pos[1] / 5}%` } : undefined}
                    onMouseEnter={() => setHighlightedAgent(a.id)}
                    onMouseLeave={() => setHighlightedAgent(null)}
                    onFocus={() => setHighlightedAgent(a.id)}
                    onBlur={() => setHighlightedAgent(null)}
                    onClick={() => {
                      setDetail(null);
                      setSelectedAgent(a.id);
                    }}
                    aria-label={`Otwórz agenta ${a.name}`}
                    data-testid={`agent-node-${a.id}`}
                    data-agent-id={a.id}
                  >
                    <span className={`node-icon role-${a.id}`}>
                      <Icon id={a.id} />
                    </span>
                    <span className="node-copy">
                      <strong title={a.name}>{a.name}</strong>
                      <code title={a.model || ""}>
                        {a.provider === "mock" ? "Mock" : a.model || "Brak modelu"}
                      </code>
                      <span className="node-provider">{a.provider === "mock" ? "Mock · symulacja" : a.provider || "Provider nieustalony"}</span>
                    </span>
                    <span className="node-status">
                      <i />
                      {statusNames[a.status] || a.status}
                    </span>
                  </button>
                );
              })}
              {mapView === "map" && <div className="map-center-label">
                <span className="core-symbol">
                  J/B
                </span>
                <span>JARVIS</span>

                <small>
                  {stale ? "Brak łączności" : pulses.filter((e) => e.until > Date.now()).length ? "Nowe przekazanie" : data.mode}
                </small>
              </div>}
            </div>
          </div>
          {!matchingAgents.length && <p className="map-empty" role="status">Brak agentów spełniających filtry. <button onClick={() => { setAgentQuery(""); setAgentFilter("all"); }}>Wyczyść filtry</button></p>}
          <div className="map-footnote">
            <span>
              Kliknij agenta, aby zobaczyć szczegóły.
            </span>
                <span title="Linie są przewodnikiem relacji; animacja oznacza nowe zdarzenie API.">Ruch = nowe przekazanie</span>
          </div>
        </section>
<section className="panel campaign-strip">
        <div>
          <h2>Research → produkty</h2>
          <p>
            {campaign.evidence_coverage} hipotez z obserwacjami
          </p>
        </div>
        <div className="campaign-stages">
          {[
            ["Research", campaign.screened, campaign.targets?.[0] ?? 100],
            ["Analiza", campaign.analyzed, campaign.targets?.[1] ?? 10],
            ["Produkty z QA", campaign.products, campaign.targets?.[2] ?? 3],
          ].map(([label, value, target]) => (
            <button key={label as string} onClick={() => navigate(label === "Produkty z QA" ? "products" : "research")}>
              <span>{label}</span>
              <strong>
                {value}
                <small> / {target}</small>
              </strong>
              <progress
                value={value as number}
                max={target as number}
                aria-label={label as string}
              />
            </button>
          ))}
        </div>
        <small>
          Wyniki rzeczywiste · dane Mock poza postępem.
        </small>
        <details className="os-campaign-reference"><summary>Identyfikator kampanii</summary><code>{campaign.id}</code></details>
      </section>
<details className="panel process-panel os-process-details"><summary>Proces i niezależne oceny</summary>
          <div className="section-title">
            <div>
              <h2>Wybrana kampania</h2>
            </div>
            {w && <Pill status={w.status} />}
          </div>
          <label>
            Wybierz proces
            <select
              aria-label="Wybierz proces"
              value={workflowId}
              onChange={(e) => setWorkflowId(e.target.value)}
            >
              <option value="">Najnowszy proces</option>
              {data.workflows.map((flow: Row) => (
                <option key={flow.id} value={flow.id}>
                  {flow.title} · {flow.provider}
                </option>
              ))}
            </select>
          </label>
          {w ? (
            <>
              <div className="process-summary">
                <h3>{w.title}</h3>
                <span>
                  {w.provider === "mock" ? "Mock · symulacja" : w.provider} ·{" "}
                  {w.completed_stages}/{w.total_stages} etapów
                </span>
              </div>
              <progress
                max={w.total_stages}
                value={w.completed_stages}
                aria-label="Postęp wybranego procesu"
              />
              <div className="actions">
                <button
                  disabled={
                    !owner || busy || !["running", "paused"].includes(w.status)
                  }
                  onClick={() =>
                    perform(() =>
                      request(`workflows/${w.id}/control`, {
                        action: w.status === "paused" ? "resume" : "pause",
                      }),
                    )
                  }
                >
                  {w.status === "paused"
                    ? "▶ Wznów proces"
                    : "Ⅱ Wstrzymaj proces"}
                </button>
                <button
                  className="danger"
                  disabled={!owner || busy || terminal.includes(w.status)}
                  onClick={() =>
                    perform(() =>
                      request(`workflows/${w.id}/control`, { action: "stop" }),
                    )
                  }
                >
                  ■ Zatrzymaj proces
                </button>
              </div>
              <details><summary>Jak działa wstrzymanie?</summary><p>Blokuje kolejne etapy. Bieżące ograniczone wywołanie może się zakończyć.</p></details>
            </>
          ) : (
            <p className="empty-copy">
              Brak procesów. Możesz uruchomić bezpłatny test zespołu z Mock
              Provider.
            </p>
          )}
          {!owner && <small>Sterowanie wymaga sesji właściciela.</small>}
          <div className="decision-pair">
            {["manager", "reviewer"].map((role) => {
              const decision = data.decisions[role];
              return (
                <article key={role}>
                  <h3>
                    {role === "manager" ? "Manager" : "Independent Reviewer"}
                  </h3>
                  {decision?.result ? (
                    <>
                      <Pill status={decision.result.recommendation} />
                      <p>{decision.result.reasons?.[0]}</p>
                      <small>
                        {decision.provider === "mock"
                          ? "Mock · symulacja"
                          : decision.provider}
                      </small>
                      <details>
                        <summary>Pełna decyzja</summary>
                        <Json value={decision.result} />
                      </details>
                    </>
                  ) : (
                    <p className="empty-copy">Oczekiwanie na wynik.</p>
                  )}
                </article>
              );
            })}
          </div>
          {data.independent_first_inputs_equal !== null && (
            <details><summary>Niezależność ocen</summary><small>
              Identyczne wejście pierwszych ocen:{" "}
              {data.independent_first_inputs_equal
                ? "potwierdzone"
                : "niezgodne"}
              .
            </small></details>
          )}
        </details>
        </div>
        <aside className="os-right-column" aria-label="Decyzje i aktywność">
<section className="panel compact-approvals">
            <div className="section-title">
              <div>
                <h2>Do Twojej decyzji</h2>
              </div>
              <span className="queue-count">{pending.length}</span>
            </div>
            {pending.slice(0, 1).map((a) => (
              <article className="approval-preview" key={a.id}>
                <div>
                  <strong>{approvalTitle(a.kind)}</strong>
                  <small>
                    Wygasa {new Date(a.expires_at).toLocaleString("pl-PL")}
                  </small>
                </div>
                <details>
                  <summary>Zakres decyzji</summary>
                  <Json value={a.payload} />
                </details>
                <div className="actions">
                  <button
                    disabled={!owner || busy}
                    onClick={() =>
                      perform(() =>
                        request(`approvals/${a.id}/decision`, {
                          decision: "approve",
                          reason:
                            "Owner acceptance of the displayed scope from command center",
                        }),
                      )
                    }
                  >
                    Zatwierdź
                  </button>
                  <button
                    disabled={!owner || busy}
                    onClick={() =>
                      perform(() =>
                        request(`approvals/${a.id}/decision`, {
                          decision: "reject",
                          reason:
                            "Owner rejected the displayed scope from command center",
                        }),
                      )
                    }
                  >
                    Odrzuć
                  </button>
                </div>
              </article>
            ))}
            {!pending.length && (
              <p className="empty-copy">Brak oczekujących decyzji.</p>
            )}
            <button onClick={() => navigate("approvals")}>
              Wszystkie decyzje ↗
            </button>
          </section>
<section className="panel cc-events">
          <div className="section-title">
            <div>
              <h2>Aktywność</h2>
            </div>
            <button
              className="icon-button"
              onClick={() => {
                setFrozenEvents(data.events);
                setFeedPaused((v) => !v);
              }}
              aria-label={feedPaused ? "Wznów dziennik" : "Wstrzymaj dziennik"}
            >
              {feedPaused ? "▶" : "Ⅱ"}
            </button>
          </div>
          <div className="event-filters" aria-label="Filtr dziennika">
            {[
              ["all", "Wszystkie"],
              ["handoff", "Przekazania"],
              ["errors", "Błędy"],
            ].map(([key, label]) => (
              <button
                key={key}
                aria-pressed={filter === key}
                onClick={() => setFilter(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {feedPaused && (
            <p className="subtle">
              Podgląd dziennika wstrzymany. Procesy nadal pracują.
            </p>
          )}
          <div className="event-list" aria-label="Zdarzenia backendu">
            {displayedEvents.slice(0, 4).map((e: Row) => (
              <article
                className={`event-row ${e.event === "agent.handoff" ? "is-handoff" : ""}${/failed|error|expired|rejected/.test(e.event) ? " is-error" : ""}`}
                key={e.id}
                data-event-id={e.id}
              >
                <span className="event-mark">
                  {e.event === "agent.handoff"
                    ? "↗"
                    : /failed|error/.test(e.event)
                      ? "!"
                      : "·"}
                </span>
                <div>
                  <strong>{eventText(e)}</strong>
                  <small>
                    {names[e.agent_id] || e.actor}
                    {e.details?.simulation || e.provider === "mock"
                      ? " · Mock"
                      : ""}
                    {e.details?.kind === "control" ? " · sterowanie" : ""}
                  </small>
                </div>
                <time>{time(e.at)}</time>
              </article>
            ))}
            {!displayedEvents.length && (
              <p className="empty-copy">Brak zdarzeń dla tego filtra.</p>
            )}
          </div>
          <div className="event-footer">
            {stale ? "Brak aktualizacji" : feedPaused ? "Podgląd wstrzymany" : "Na żywo"}
            <button onClick={() => navigate("audit")}>Pełny dziennik ↗</button>
          </div>
        </section>
<details className="panel infrastructure">
            <summary>Stan systemu</summary>
            {[
              ["Backend API", stale ? "offline" : infra.api],
              ["PostgreSQL", stale ? "unknown" : infra.database],
              ["Worker", stale ? "unknown" : infra.worker],
              ["n8n", infra.n8n],
            ].map(([label, state]) => (
              <div className="infra-row" key={label}>
                <span>{label}</span>
                <span className={`infra-state ${state}`}>
                  <i />
                  {state === "online"
                    ? "Działa"
                    : state === "offline"
                      ? "Brak łączności"
                      : state === "not_monitored"
                        ? "Bez telemetrii"
                        : "Nieustalony"}
                </span>
              </div>
            ))}
            <p className="subtle">
              {infra.worker_count} aktywnych workerów ·{" "}
              {infra.last_heartbeat
                ? "Heartbeat " + time(infra.last_heartbeat)
                : "Oczekiwanie na heartbeat"}
            </p>
            <div className="infra-row"><span>Zadania zakończone</span><strong>{fmt(m.succeeded)} / {fmt(m.jobs)}</strong></div>
            <div className="infra-row"><span>Przerwane / błędy</span><strong>{fmt(m.failed)}</strong></div>
            <div className="infra-row">
              <span>Średni czas wykonania</span>
              <strong>
                {m.average_duration_seconds === null
                  ? "Brak danych"
                  : Number(m.average_duration_seconds).toFixed(2) + " s"}
              </strong>
            </div>
          </details>
        </aside>
      </div>
      {agent && (
        <AgentDrawer
          key={agent.id}
          agent={agent}
          detail={detail}
          loading={detailLoading}
          error={detailError}
          close={() => setSelectedAgent(null)}
          perform={perform}
          owner={owner}
          busy={busy}
          navigate={navigate}
          request={request}
        />
      )}
      {newProcess && (
        <dialog
          ref={createDialog}
          className="create-dialog"
          aria-label="Nowa kampania Mock"
          onCancel={() => setNewProcess(false)}
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await perform(async () => {
                const flow = await request("workflows", {
                  title,
                  niches: ["utility 3d accessories", "creator templates"],
                  provider: "mock",
                  max_cost_usd: "0",
                  research_mode: "cached",
                });
                setWorkflowId(flow.id);
                setNewProcess(false);
              });
            }}
          >
            <h2>Nowa kampania Mock</h2>
            <p>
              Symulowane oceny AI, rzeczywiste pliki. Bez płatnych wywołań i publikacji.
            </p>
            <label>
              Nazwa kampanii
              <input
                aria-label="Nazwa kampanii Mock"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                minLength={3}
                maxLength={128}
              />
            </label>
            <div className="actions">
              <button type="button" onClick={() => setNewProcess(false)}>
                Anuluj
              </button>
              <button
                className="primary"
                disabled={busy || title.trim().length < 3}
              >
                Uruchom Mock
              </button>
            </div>
          </form>
        </dialog>
      )}
    </div>
  );
}
