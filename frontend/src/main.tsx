import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import "./layout.css";
import CommandCenter, { Icon, statusNames } from "./CommandCenter";
import Products from "./Products";
import PilotCampaign from "./PilotCampaign";
import { CampaignList, ResearchRanking, ApprovalsView } from "./BusinessViews";
import "./command.css";
import "./login.css";
import "./workspace.css";
import "./command-os.css";

type Row = Record<string, any>;
type Data = {
  system: Row;
  agents: Row[];
  jobs: Row[];
  workflows: Row[];
  budgets: Row[];
  approvals: Row[];
  routes: Row[];
  research: Row[];
  campaign: Row;
  learning: Row[];
  schedules: Row[];
  audit: Row[];
  artifacts: Row[];
};
const pages = [
  ["overview", "Centrum operacyjne", "◈"],
  ["agents", "Zespół agentów", "◉"],
  ["workflows", "Kampanie", "⇢"],
  ["products", "Produkty", "◇"],
  ["research", "Research", "⌕"],
  ["approvals", "Decyzje", "✓"],
  ["budgets", "Finanse", "◷"],
  ["routes", "Modele i routing", "⌘"],
  ["prompts", "Instrukcje i wersje", "≡"],
  ["learning", "Wnioski i rozwój", "↗"],
  ["schedules", "Harmonogramy", "▦"],
  ["audit", "Dziennik zdarzeń", "☷"],
  ["settings", "Konfiguracja", "⚙"],
  ["system", "Infrastruktura", "◷"],
];
const primaryNavigation = ["overview", "workflows", "products", "approvals", "settings"];
const configurationNavigation = ["research", "agents", "routes", "prompts", "budgets", "learning", "schedules", "audit", "system"];
const empty: Data = {
  system: {},
  agents: [],
  jobs: [],
  workflows: [],
  budgets: [],
  approvals: [],
  routes: [],
  research: [],
  campaign: {},
  learning: [],
  schedules: [],
  audit: [],
  artifacts: [],
};
const money = (value: unknown) => Number(value || 0).toFixed(4);
const date = (value: string) => new Date(value).toLocaleString("pl-PL");
function Badge({ value }: { value: string }) {
  const labels: Record<string, string> = { MOCK: "Mock", LIVE: "Live", APPROVAL_REQUIRED: "Wymagana zgoda", enabled: "Włączony", disabled: "Wyłączony", active: "Aktywny", draft: "Wersja robocza", configured: "Skonfigurowano", blocked: "Zablokowany", ok: "Dostępny" };
  return <span className={"badge " + value} title={value}>{statusNames[value] || labels[value] || value.replaceAll("_", " ")}</span>;
}
function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
function mergeSources(rows: Row[]): Row[] {
  return Array.from(
    new Map(rows.map((row) => [row.id, row] as const)).values(),
  );
}

function App() {
  const [token, setToken] = useState(""),
    [owner, setOwner] = useState(""),
    [connected, setConnected] = useState(false);
  const [page, setPage] = useState("overview"),
    [data, setData] = useState<Data>(empty),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [navigationOpen, setNavigationOpen] = useState(false);
  useEffect(() => {
    setNavigationOpen(false);
  }, [page]);
  useEffect(() => {
    if (!navigationOpen) return;
    const toggle = document.querySelector<HTMLButtonElement>(".mobile-navigation-toggle");
    document.getElementById("workspace-navigation")?.querySelector<HTMLButtonElement>("nav button")?.focus();
    return () => toggle?.focus();
  }, [navigationOpen]);
  const [selected, setSelected] = useState<Row | null>(null),
    [agentId, setAgentId] = useState("manager"),
    [prompts, setPrompts] = useState<Row[]>([]);
  const [title, setTitle] = useState("Pierwszy eksperyment produktu cyfrowego"),
    [niches, setNiches] = useState(
      "szablony dla fotografów, arkusze dla freelancerów",
    );
  const [instruction, setInstruction] = useState(""),
    [note, setNote] = useState(""),
    [jsonInput, setJsonInput] = useState("");
  const [notice, setNotice] = useState(""),
    [authToken, setAuthToken] = useState(""),
    [authOwner, setAuthOwner] = useState("");
  async function request(path: string, body?: unknown, method?: string) {
    const headers: Record<string, string> = {
      Authorization: "Bearer " + token,
    };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      headers["Idempotency-Key"] = crypto.randomUUID();
      if (owner) headers["X-Owner-Token"] = owner;
    }
    const res = await fetch("/v1/" + path, {
      method: method || (body === undefined ? "GET" : "POST"),
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      const response = await res
        .json()
        .catch(() => ({ detail: "Błąd połączenia" }));
      throw Error(
        typeof response.detail === "string"
          ? response.detail
          : JSON.stringify(response.detail),
      );
    }
    return res.json();
  }
  async function refresh() {
    const keys = [
      "system",
      "agents",
      "jobs",
      "workflows",
      "budgets",
      "approvals",
      "routes",
      "research",
      "campaign",
      "learning",
      "schedules",
      "audit",
      "artifacts",
    ];
    const values = await Promise.all(
      keys.map((key) =>
        request(key === "campaign" ? "research/campaign" : key),
      ),
    );
    const refreshed = Object.fromEntries(
      keys.map((key, i) => [key, values[i]]),
    ) as Data;
    setData((current) => ({
      ...refreshed,
      research: mergeSources([...refreshed.research, ...current.research]),
    }));
  }
  async function action(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
      await refresh();
      setNotice("Zapisano. Stan został odświeżony.");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!connected) return;
    refresh().catch((e) => setError(String(e)));
    const id = setInterval(
      () => refresh().catch((e) => setError(String(e))),
      5000,
    );
    return () => clearInterval(id);
  }, [connected, token]);
  useEffect(() => {
    if (connected && page === "prompts")
      request("agents/" + agentId + "/prompts")
        .then(setPrompts)
        .catch((e) => setError(String(e)));
  }, [page, agentId, connected, data.agents]);
  async function login(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const res = await fetch("/v1/system", {
        headers: { Authorization: "Bearer " + authToken },
      });
      if (!res.ok) throw Error("Nieprawidłowy token dostępu");
      setToken(authToken);
      setOwner(authOwner);
      setAuthToken("");
      setAuthOwner("");
      setConnected(true);
    } catch (e) {
      setError(String(e));
    }
  }
  async function download(id: string) {
    const res = await fetch("/v1/artifacts/" + id + "/download", {
      headers: { Authorization: "Bearer " + token },
    });
    if (!res.ok) throw Error("Nie udało się pobrać pliku");
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "jarvis-product.zip";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const pending = data.approvals.filter((a) => a.status === "pending");
  const active = data.jobs.filter((j) => j.status === "running");
  const system = data.budgets.find((b) => b.key === "system");
  const current = pages.find((p) => p[0] === page)!;
  const selectedAgent = data.agents.find((a) => a.id === agentId);
  const ownerWrite = !owner || busy;
  const navigationItems = (keys: string[]) => keys.map((key) => {
    const item = pages.find(([id]) => id === key)!;
    return (
      <button
        key={key}
        className={page === key || (key === "settings" && configurationNavigation.includes(page)) ? "current" : ""}
        aria-current={page === key ? "page" : undefined}
        aria-label={item[1]}
        title={item[1]}
        onClick={() => {
          setPage(key);
          setNavigationOpen(false);
          setSelected(null);
          setJsonInput("");
        }}
      >
        <span aria-hidden="true"><Icon id={key} size={19} /></span>
        <span className="nav-label">{key === "overview" ? "Centrum" : item[1]}</span>
        {key === "approvals" && pending.length > 0 && <em>{pending.length}</em>}
      </button>
    );
  });
  if (!connected)
    return (
      <main className="login login-access">
        <div className="login-visual">
          <img
            src="/assets/jarvis-login-visor.png"
            alt="JARVIS Business — futurystyczny hełm z opalizującym wizjerem"
            width="1539"
            height="1024"
            fetchPriority="high"
          />
        </div>
        <div className="login-access-panel">
          <form className="login-access-form" onSubmit={login}>
            <p className="eyebrow">TWOJE CENTRUM OPERACYJNE</p>
            <h2>Połącz z JARVIS</h2>
            <p className="login-intro">
              Zespół agentów. Jedna przestrzeń do działania.
            </p>
            <label>
              Token dostępu
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                placeholder="Wprowadź token dostępu"
                required
                value={authToken}
                onChange={(e) => setAuthToken(e.target.value)}
              />
            </label>
            <label>
              <span>
                Token właściciela <small>Opcjonalnie</small>
              </span>
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                placeholder="Wprowadź token właściciela"
                value={authOwner}
                onChange={(e) => setAuthOwner(e.target.value)}
              />
              <small className="login-field-hint">
                Wymagany do zatwierdzania zmian.
              </small>
            </label>
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
            <button className="primary" type="submit">
              Otwórz centrum <span aria-hidden="true">↗</span>
            </button>
            <p className="login-privacy">
              <svg
                width="16"
                height="18"
                viewBox="0 0 16 18"
                fill="none"
                aria-hidden="true"
              >
                <path
                  d="M8 1.5 14 4v4.5c0 3.5-2.5 6-6 8-3.5-2-6-4.5-6-8V4l6-2.5Z"
                  stroke="currentColor"
                  strokeWidth="1.2"
                />
                <path
                  d="m5 8.5 2 2 4-4"
                  stroke="currentColor"
                  strokeWidth="1.2"
                />
              </svg>
              <span>
                Tokeny pozostają wyłącznie w pamięci tej karty. Nie zapisujemy
                ich w przeglądarce.
              </span>
            </p>
          </form>
        </div>
      </main>
    );
  return (
    <div className={`shell command-shell${navigationOpen ? " navigation-open" : ""}`} onKeyDown={(e) => {
      if (e.key === "Escape") setNavigationOpen(false);
    }}>
      {navigationOpen && <button className="navigation-backdrop" aria-label="Zamknij nawigację" onClick={() => setNavigationOpen(false)} />}
      <aside id="workspace-navigation" aria-label="Nawigacja przestrzeni roboczej">
        <a className="brand" href="#" onClick={(e) => { e.preventDefault(); setPage("overview"); setNavigationOpen(false); }}>
          <b>
            J<span>╱</span>B
          </b>
          <div>
            JARVIS<small>BUSINESS</small>
          </div>
        </a>
        <nav aria-label="Główna nawigacja">
          {navigationItems(primaryNavigation)}
        </nav>
        <div className="sidebar-bottom">
          <span className="session-avatar" aria-hidden="true">{owner ? "W" : "O"}</span>
          <small>
            {owner ? "Sesja właściciela" : "Dostęp do odczytu i zleceń"}
          </small>
          <button
            onClick={() => {
              setConnected(false);
              setToken("");
              setOwner("");
              setData(empty);
            }}
          >
            Rozłącz sesję ↗
          </button>
        </div>
      </aside>
      <main>
        <header>
          <button className="mobile-navigation-toggle" aria-label={navigationOpen ? "Zamknij menu" : "Otwórz menu"} aria-expanded={navigationOpen} aria-controls="workspace-navigation" onClick={() => setNavigationOpen((open) => !open)}>☰</button>
          <div>
            {configurationNavigation.includes(page) && <button className="os-back" onClick={() => setPage("settings")}>Konfiguracja /</button>}
            <h1>{current[1]}</h1>
          </div>
          <div className="header-actions">
            <Badge value={data.system.mode || "Nieustalony"} />
            <button className="os-refresh" aria-label="Odśwież dane" title="Odśwież dane" onClick={() => action(refresh)} disabled={busy}>
              <span aria-hidden="true">↻</span><span className="os-refresh-text">Odśwież</span>
            </button>
            <span className="workspace-session">{owner ? "Właściciel" : "Operator"}</span>
            <button className="os-session-exit" aria-label="Rozłącz sesję" title="Rozłącz sesję" onClick={() => { setConnected(false); setToken(""); setOwner(""); setData(empty); }}>↪</button>
          </div>
        </header>
        <div className="business-mode-status" role="status">
          <span className="mode-indicator" aria-hidden="true" />
          <strong>{data.system.mode === "LIVE" ? "LIVE" : data.system.mode === "APPROVAL_REQUIRED" ? "Wymagana akceptacja" : data.system.mode === "MOCK" ? "Mock · symulacja AI" : "Tryb nieustalony"}</strong>
          <span>API: {data.system.paid_calls_enabled ? "wymaga zgody" : "płatne wywołania wyłączone"}</span>
        </div>
        {error && (
          <div role="alert" className="error">
            <button aria-label="Zamknij błąd" onClick={() => setError("")}>
              ×
            </button>
            {error}
          </div>
        )}
        {notice && (
          <div role="status" className="notice">
            {notice}
          </div>
        )}
        {page === "settings" && <div className="os-settings-grid">
          {configurationNavigation.map((key) => {
            const item = pages.find(([id]) => id === key)!;
            const descriptions: Record<string, string> = {
              research: "Źródła, ranking szans i oceny agentów",
              agents: "Role, kompetencje i bieżące zadania",
              routes: "Modele, dostawcy i reguły wyboru",
              prompts: "Wersje instrukcji, aktywacja i rollback",
              budgets: "Koszty, rezerwacje i limity",
              learning: "Wnioski i propozycje ulepszeń",
              schedules: "Cykliczny research i strategia",
              audit: "Historia operacji i decyzji",
              system: "Tryb pracy i konfiguracja usług",
            };
            return <button key={key} className="os-settings-card" onClick={() => { setPage(key); setSelected(null); setJsonInput(""); }}>
              <span className="os-settings-icon" aria-hidden="true"><Icon id={key} size={23} /></span>
              <span><strong>{item[1]}</strong><small>{descriptions[key]}</small></span><span aria-hidden="true">↗</span>
            </button>;
          })}
        </div>}
        {page === "system" && <section className="panel os-system-page">
          <h2>Środowisko</h2>
          <dl><div><dt>Tryb</dt><dd>{data.system.mode || "Nieustalony"}</dd></div>
            <div><dt>Płatne wywołania</dt><dd>{data.system.paid_calls_enabled ? "Włączone · obowiązują zgody i limity" : "Wyłączone"}</dd></div>
            <div><dt>Budżet systemu USD</dt><dd>{system ? money(system.limit_usd) : "Brak danych"}</dd></div>
          </dl>
          <details><summary>Konfiguracja udostępniona przez API</summary><Json value={data.system} /></details>
        </section>}
        {page === "overview" && (
          <CommandCenter
            request={request}
            owner={!!owner}
            approvals={data.approvals}
            onChanged={refresh}
            navigate={(target, id) => {
              if (id) setAgentId(id);
              setPage(target);
              setSelected(null);
              setJsonInput("");
            }}
          />
        )}
        {page === "products" && (
          <Products
            request={request}
            token={token}
            owner={!!owner}
            download={download}
          />
        )}
        {page === "agents" && (
          <div className="agent-grid">
            {data.agents.map((agent, i) => (
              <article className="panel agent-card" key={agent.id}>
                <div className="card-top">
                  <span className={"agent-icon large c" + i}>
                    {agent.name[0]}
                  </span>
                  <Badge value={agent.enabled ? "enabled" : "disabled"} />
                </div>
                <h2>{agent.name}</h2>
                <p className="subtle">
                  {agent.role.replaceAll("_", " ")} · polityka v
                  {agent.policy_revision}
                </p>
                <div className="tags">
                  {agent.allowed_tools.map((tool: string) => (
                    <span key={tool}>{tool}</span>
                  ))}
                </div>
                <dl>
                  <div>
                    <dt>Limit zadania</dt>
                    <dd>${money(agent.task_limit_usd)}</dd>
                  </div>
                  <div>
                    <dt>Limit odpowiedzi</dt>
                    <dd>{agent.max_output_tokens} tokenów</dd>
                  </div>
                </dl>
                <button
                  onClick={() => {
                    setAgentId(agent.id);
                    setPage("prompts");
                  }}
                >
                  Instrukcje i historia ↗
                </button>
                <button
                  disabled={ownerWrite}
                  onClick={() => {
                    setSelected(agent);
                    setJsonInput(
                      JSON.stringify(
                        {
                          expected_revision: agent.policy_revision,
                          permissions: agent.permissions,
                          allowed_tools: agent.allowed_tools,
                          allowed_providers: agent.allowed_providers,
                          task_limit_usd: agent.task_limit_usd,
                          max_output_tokens: agent.max_output_tokens,
                          enabled: agent.enabled,
                        },
                        null,
                        2,
                      ),
                    );
                  }}
                >
                  Edytuj uprawnienia
                </button>
                {selected?.id === agent.id && (
                  <>
                    <textarea
                      aria-label="Polityka agenta"
                      rows={12}
                      value={jsonInput}
                      onChange={(e) => setJsonInput(e.target.value)}
                    />
                    <button
                      className="primary"
                      disabled={ownerWrite}
                      onClick={() =>
                        action(() =>
                          request(
                            "agents/" + agent.id + "/policy",
                            JSON.parse(jsonInput),
                            "PUT",
                          ),
                        )
                      }
                    >
                      Zapisz politykę
                    </button>
                  </>
                )}
              </article>
            ))}
          </div>
        )}
        {page === "workflows" && (
          <div className="business-workflows">
            <PilotCampaign request={request} perform={action} owner={!!owner} busy={busy} />
            <CampaignList workflows={data.workflows} request={request} perform={action} owner={!!owner} busy={busy} />
            <details className="panel business-create-campaign">
              <summary>＋ Nowa kampania · Mock</summary>
            <section className="panel">
              <div className="form-grid">
                <label>
                  Nazwa eksperymentu
                  <input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                  />
                </label>
                <label>
                  Nisze do zbadania <small>oddziel przecinkiem</small>
                  <input
                    value={niches}
                    onChange={(e) => setNiches(e.target.value)}
                  />
                </label>
              </div>
              <details>
                <summary>Założenia finansowe i parametry eksperymentu</summary>
                <p className="subtle">
                  Brakujące koszty pozostaną nieznane. Domyślne wykonanie jest
                  bezpłatną symulacją.
                </p>
                <textarea
                  aria-label="Parametry eksperymentu JSON"
                  rows={8}
                  placeholder={
                    '{"economics":{"price":"39","fee_fraction":"0.1"},"feedback":[],"performance":[]}'
                  }
                  value={jsonInput}
                  onChange={(e) => setJsonInput(e.target.value)}
                />
              </details>
              <button
                className="primary"
                disabled={busy}
                onClick={() =>
                  action(() =>
                    request("workflows", {
                      title,
                      niches: niches
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                      ...(jsonInput ? JSON.parse(jsonInput) : {}),
                    }),
                  )
                }
              >
                Uruchom kampanię Mock
              </button>
            </section>
            </details>
          </div>
        )}
        {page === "research" && (
          <div className="business-research">
            <ResearchRanking request={request} campaign={data.campaign} sources={data.research} />
            <details className="panel business-source-tools">
              <summary>Źródła i narzędzia researchu ({data.research.length})</summary>
            <section className="panel">
              <p className="subtle">
                Publiczny search HN dostarcza dyskusje o problemach. Nie
                potwierdza sprzedaży ani wielkości rynku.
              </p>
              <div className="inline-form">
                <input
                  aria-label="Nisze researchu"
                  value={niches}
                  onChange={(e) => setNiches(e.target.value)}
                />
                <button
                  className="primary"
                  disabled={ownerWrite}
                  onClick={() =>
                    action(() =>
                      request("research/collect", {
                        niches: niches
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      }),
                    )
                  }
                >
                  Zbierz źródła publiczne
                </button>
              </div>
              <details>
                <summary>Import własnych danych lub raportu</summary>
                <textarea
                  aria-label="Import źródła JSON"
                  rows={8}
                  value={jsonInput}
                  placeholder={
                    '{"niche":"szablony","url":"owner://wywiady","title":"Wywiady klientów","excerpt":"Rzeczywista obserwacja","evidence_type":"owner_feedback","provenance_note":"Własne wywiady, data i zakres"}'
                  }
                  onChange={(e) => setJsonInput(e.target.value)}
                />
                <button
                  disabled={ownerWrite}
                  onClick={() =>
                    action(() =>
                      request("research/import", JSON.parse(jsonInput)),
                    )
                  }
                >
                  Importuj z pochodzeniem
                </button>
              </details>
            </section>
            <div className="source-grid">
              {data.research.map((s) => (
                <article className="panel" key={s.id}>
                  <div className="card-top">
                    <Badge value={s.evidence_type} />
                    <small>{s.reliability}</small>
                  </div>
                  <h3>{s.title}</h3>
                  <p>{s.excerpt}</p>
                  <div className="tags">
                    <span>{s.niche}</span>
                    <span>{date(s.retrieved_at)}</span>
                  </div>
                  {s.url.startsWith("https://") && (
                    <a href={s.url} target="_blank" rel="noreferrer">
                      Otwórz źródło ↗
                    </a>
                  )}
                  <details>
                    <summary>Pochodzenie i ograniczenia</summary>
                    <Json value={s.provenance} />
                  </details>
                </article>
              ))}
            </div>
            {!data.research.length && (
              <Empty text="Brak zapisanych obserwacji." />
            )}
            {!!data.research.length && (
              <button
                onClick={async () => {
                  try {
                    const more = await request(
                      "research?offset=" + data.research.length + "&limit=100",
                    );
                    setData((current) => ({
                      ...current,
                      research: mergeSources([...current.research, ...more]),
                    }));
                    if (!more.length) setNotice("Wczytano wszystkie źródła.");
                  } catch (error) {
                    setError(String(error));
                  }
                }}
              >
                Pokaż więcej źródeł ({data.research.length} wczytanych)
              </button>
            )}
            </details>
          </div>
        )}
        {page === "approvals" && (
          <ApprovalsView approvals={data.approvals} owner={!!owner} busy={busy} perform={action} request={request} />
        )}
        {page === "budgets" && (
          <div className="business-finances">
            <section className="stats finance-summary">
              <article>
                <span>Limit systemu</span>
                <strong>{system ? `$${money(system.limit_usd)}` : "—"}</strong>
              </article>
              <article>
                <span>Rezerwacje</span>
                <strong>{system ? `$${money(system.held_usd)}` : "—"}</strong>
              </article>
              <article>
                <span>Wydane na API</span>
                <strong>{system ? `$${money(system.spent_usd)}` : "—"}</strong>
              </article>
            </section>
            <div className="finance-context"><span>Plan pilotażu: <strong>500 PLN</strong> · wymaga osobnej zgody na wydatki.</span><span>Sprzedaż i przychody: brak podłączonych danych.</span></div>
            <section className="panel">
              <h2>Budżety · USD</h2>
              <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabela danych">
                <table>
                  <thead>
                    <tr>
                      <th>Zakres</th>
                      <th>Limit USD</th>
                      <th>Rezerwacje USD</th>
                      <th>Rozliczone USD</th>
                      <th>Stan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.budgets.map((b) => (
                      <tr key={b.key}>
                        <td>{b.key === "system" ? "Cały system" : data.agents.find((a) => `agent:${a.id}` === b.key)?.name || b.key}</td>
                        <td>{money(b.limit_usd)}</td>
                        <td>{money(b.held_usd)}</td>
                        <td>{money(b.spent_usd)}</td>
                        <td>
                          <Badge value={b.blocked ? "blocked" : "ok"} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <details>
                <summary>Zarządzaj limitami · właściciel</summary>
                <p>
                  Zmiana limitu nie włącza płatnych zapytań. Nie można obniżyć
                  go poniżej kosztów i rezerwacji.
                </p>
                <input
                  aria-label="Zakres budżetu"
                  placeholder="system lub agent:manager"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <input
                  aria-label="Limit USD"
                  type="number"
                  min="0"
                  step="0.00000001"
                  value={jsonInput}
                  onChange={(e) => setJsonInput(e.target.value)}
                />
                <button
                  disabled={ownerWrite}
                  onClick={() =>
                    action(() =>
                      request(
                        "budgets/" + note,
                        { limit_usd: jsonInput },
                        "PUT",
                      ),
                    )
                  }
                >
                  Zapisz limit
                </button>
              </details>
            </section>
          </div>
        )}
        {page === "routes" && (
          <section className="panel">
            <h2>Konfiguracja modeli i kosztów</h2>
            <p className="subtle">
              Trasy OpenAI są domyślnie wyłączone. Wygaśnięcie cennika blokuje
              wykonanie. Ustawienie modelu nie uruchamia API.
            </p>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabela danych">
              <table>
                <thead>
                  <tr>
                    <th>Rola / poziom</th>
                    <th>Model</th>
                    <th>Provider</th>
                    <th>Input / output za 1M</th>
                    <th>Stan</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {data.routes.map((r) => (
                    <tr key={r.id}>
                      <td>
                        {r.role}
                        <small>Poziom {r.complexity}</small>
                      </td>
                      <td>{r.model}</td>
                      <td>{r.provider}</td>
                      <td>
                        ${r.input_per_million} / ${r.output_per_million}
                      </td>
                      <td>
                        <Badge value={r.enabled ? "enabled" : "disabled"} />
                      </td>
                      <td>
                        <button
                          disabled={ownerWrite}
                          onClick={() => {
                            setSelected(r);
                            setJsonInput(JSON.stringify(r, null, 2));
                          }}
                        >
                          Edytuj
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {selected?.model && (
              <>
                <h3>{selected.id}</h3>
                <textarea
                  aria-label="Konfiguracja modelu"
                  rows={16}
                  value={jsonInput}
                  onChange={(e) => setJsonInput(e.target.value)}
                />
                <button
                  className="primary"
                  disabled={ownerWrite}
                  onClick={() =>
                    action(() =>
                      request(
                        "routes/" + selected.id,
                        JSON.parse(jsonInput),
                        "PUT",
                      ),
                    )
                  }
                >
                  Zapisz konfigurację
                </button>
              </>
            )}
          </section>
        )}
        {page === "prompts" && (
          <section className="panel">
            <div className="section-title">
              <h2>Instrukcje, historia i rollback</h2>
              <select
                aria-label="Agent instrukcji"
                value={agentId}
                onChange={(e) => setAgentId(e.target.value)}
              >
                {data.agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </div>
            <p className="subtle">
              Wersje są niezmienne. Aktywacja starszej wersji jest kontrolowanym
              rollbackiem i wymaga decyzji właściciela.
            </p>
            {prompts.map((p) => (
              <article className="prompt-card" key={p.id}>
                <div className="section-title">
                  <h3>
                    Wersja {p.version} · {p.change_note}
                  </h3>
                  <Badge
                    value={
                      selectedAgent?.active_prompt_id === p.id
                        ? "active"
                        : "candidate"
                    }
                  />
                </div>
                <small>{date(p.created_at)}</small>
                <details>
                  <summary>Pełna instrukcja</summary>
                  <pre>{p.content}</pre>
                </details>
                <button
                  disabled={busy || selectedAgent?.active_prompt_id === p.id}
                  onClick={() =>
                    action(() =>
                      request(
                        "agents/" +
                          agentId +
                          "/prompts/" +
                          p.id +
                          "/activation",
                        { expires_in_seconds: 3600 },
                      ),
                    )
                  }
                >
                  Wniosek o aktywację tej wersji
                </button>
              </article>
            ))}
            <details>
              <summary>Utwórz nową wersję instrukcji</summary>
              <label>
                Uzasadnienie zmiany
                <input value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <label>
                Pełna instrukcja
                <textarea
                  rows={14}
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                />
              </label>
              <button
                className="primary"
                disabled={ownerWrite}
                onClick={() =>
                  action(() =>
                    request("agents/" + agentId + "/prompts", {
                      content: instruction,
                      change_note: note,
                    }),
                  )
                }
              >
                Zapisz wersję kandydacką
              </button>
            </details>
          </section>
        )}
        {page === "learning" && (
          <section className="panel">
            <h2>Doskonalenie oparte na dowodach</h2>
            <p className="subtle">
              Learning tworzy kandydatów. Reviewer ocenia niezależnie. Dopiero
              pomiary porównawcze i właściciel mogą dopuścić aktywację.
            </p>
            {data.learning.length === 0 ? (
              <Empty text="Brak uzasadnionych propozycji. Brak danych nie jest dowodem poprawy." />
            ) : (
              data.learning.map((p) => (
                <article key={p.id} className="approval-card">
                  <h3>{p.agent_id}</h3>
                  <p>{p.hypothesis}</p>
                  <Badge value={p.review_verdict} />
                  <Json value={p.evaluation} />
                </article>
              ))
            )}
          </section>
        )}
        {page === "schedules" && (
          <section className="panel">
            <h2>Badania w stałym rytmie</h2>
            <p className="subtle">
              Harmonogramy n8n są przygotowane jako nieaktywne. Aktywacja wymaga
              zatwierdzonego budżetu i ważnej autoryzacji.
            </p>
            {data.schedules.map((s) => (
              <article key={s.id} className="approval-card">
                <div className="section-title">
                  <h3>{s.name}</h3>
                  <Badge value={s.enabled ? "authorized" : "disabled"} />
                </div>
                <p>
                  <code>{s.cron}</code> · Europe/Warsaw
                </p>
                <small>
                  Stan publikacji w n8n wymaga synchronizacji. Odbiorca API
                  odrzuca nieautoryzowane wywołania.
                </small>
                <details>
                  <summary>Parametry i zakres</summary>
                  <Json value={s.template} />
                </details>
                <button
                  disabled={busy || s.enabled}
                  onClick={() =>
                    action(() =>
                      request("schedules/" + s.id + "/activation", {
                        expires_in_seconds: 86400,
                      }),
                    )
                  }
                >
                  Wniosek o aktywację
                </button>
              </article>
            ))}
          </section>
        )}
        {page === "audit" && (
          <section className="panel">
            <h2>Trwała historia decyzji i wykonań</h2>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabela danych">
              <table>
                <thead>
                  <tr>
                    <th>Czas</th>
                    <th>Zdarzenie</th>
                    <th>Podmiot</th>
                    <th>Identyfikator</th>
                    <th>Szczegóły</th>
                  </tr>
                </thead>
                <tbody>
                  {data.audit.map((a) => (
                    <tr key={a.id}>
                      <td>{date(a.created_at)}</td>
                      <td>{a.event}</td>
                      <td>{a.actor}</td>
                      <td className="mono">
                        {String(a.resource_id || a.job_id || "—").slice(0, 18)}
                      </td>
                      <td>
                        <details>
                          <summary>Otwórz</summary>
                          <Json value={a.details} />
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

      </main>
    </div>
  );
}
function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <span>◇</span>
      <p>{text}</p>
    </div>
  );
}
function JobTable({ rows }: { rows: Row[] }) {
  return rows.length ? (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabela danych">
      <table>
        <thead>
          <tr>
            <th>Zadanie</th>
            <th>Agent</th>
            <th>Stan</th>
            <th>Próby</th>
            <th>Utworzono</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((j) => (
            <tr key={j.id}>
              <td className="mono">{j.id.slice(0, 12)}</td>
              <td>{j.agent_id || j.kind}</td>
              <td>
                <Badge value={j.status} />
              </td>
              <td>
                {j.attempts}/{j.max_attempts}
              </td>
              <td>{date(j.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <Empty text="Historia pojawi się po pierwszym zadaniu." />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
