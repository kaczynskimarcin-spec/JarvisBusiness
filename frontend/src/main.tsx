import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import "./layout.css";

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
  ["workflows", "Przepływy pracy", "⇢"],
  ["research", "Research i źródła", "⌕"],
  ["approvals", "Decyzje właściciela", "✓"],
  ["budgets", "Budżet i koszty", "◷"],
  ["routes", "Modele i routing", "⌘"],
  ["prompts", "Instrukcje i wersje", "≡"],
  ["learning", "Wnioski i rozwój", "↗"],
  ["schedules", "Harmonogramy", "▦"],
  ["audit", "Dziennik zdarzeń", "☷"],
];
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
  return <span className={"badge " + value}>{value.replaceAll("_", " ")}</span>;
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
  async function inspectWorkflow(id: string) {
    await action(async () => setSelected(await request("workflows/" + id)));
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
  if (!connected)
    return (
      <main className="login">
        <div className="login-art">
          <span className="wordmark">J / B</span>
          <p className="eyebrow">JARVIS BUSINESS</p>
          <h1>
            Od hipotezy
            <br />
            do dowodów.
          </h1>
          <p>
            Twój zespół AI. Jeden przejrzysty proces.
            <br />
            Decyzje i budżet pod Twoją kontrolą.
          </p>
          <div className="orb" />
          <small>Lokalne centrum operacyjne · Prywatne dane</small>
        </div>
        <form onSubmit={login}>
          <p className="eyebrow">CENTRUM OPERACYJNE</p>
          <h2>Połącz z JARVIS</h2>
          <p>
            Tokeny pozostają w pamięci tej karty. Nie zapisujemy ich w
            przeglądarce.
          </p>
          <label>
            Token dostępu
            <input
              type="password"
              autoComplete="off"
              required
              value={authToken}
              onChange={(e) => setAuthToken(e.target.value)}
            />
          </label>
          <label>
            Token właściciela <small>opcjonalnie, do zatwierdzania zmian</small>
            <input
              type="password"
              autoComplete="off"
              value={authOwner}
              onChange={(e) => setAuthOwner(e.target.value)}
            />
          </label>
          {error && (
            <div role="alert" className="error">
              {error}
            </div>
          )}
          <button className="primary">Otwórz centrum →</button>
          <small>Domyślny tryb MOCK · Płatne wykonania wyłączone</small>
        </form>
      </main>
    );
  return (
    <div className="shell">
      <aside>
        <a className="brand" href="#" onClick={() => setPage("overview")}>
          <b>
            J<span>╱</span>B
          </b>
          <div>
            JARVIS<small>BUSINESS</small>
          </div>
        </a>
        <p className="nav-caption">PRZESTRZEŃ ROBOCZA</p>
        <nav>
          {pages.map(([key, name, icon]) => (
            <button
              key={key}
              className={page === key ? "current" : ""}
              onClick={() => {
                setPage(key);
                setSelected(null);
                setJsonInput("");
              }}
            >
              <span>{icon}</span>
              {name}
              {key === "approvals" && pending.length > 0 && (
                <em>{pending.length}</em>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="status-dot" /> System lokalny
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
          <div>
            <span className="eyebrow">JARVIS / PRZESTRZEŃ ROBOCZA</span>
            <h1>{current[1]}</h1>
          </div>
          <div className="header-actions">
            <Badge value={data.system.mode || "MOCK"} />
            <button onClick={() => action(refresh)} disabled={busy}>
              ↻ Odśwież
            </button>
            <span className="avatar">M</span>
          </div>
        </header>
        <div className="mode-banner">
          <span>◈</span>
          <div>
            <strong>
              {data.system.mode === "LIVE"
                ? "Kontrolowane wykonania LIVE"
                : data.system.mode === "APPROVAL_REQUIRED"
                  ? "Przygotowanie rzeczywistego eksperymentu — czeka na zgodę"
                  : "Tryb MOCK — wyniki agentów są symulacją"}
            </strong>
            <p>
              {data.system.mode === "LIVE"
                ? "Każde płatne zadanie wymaga własnej akceptacji i rezerwacji budżetu."
                : data.system.mode === "APPROVAL_REQUIRED"
                  ? "Źródła publiczne są rzeczywiste. Zapytania do modeli wymagają klucza, akceptacji i budżetu. Status wykonania jest zapisany przy każdym wyniku."
                  : "Obliczenia i pliki są rzeczywiste. Symulacja nie stanowi dowodu sprzedaży ani jakości modelu."}
            </p>
          </div>
          <span className="banner-cost">
            API: {data.system.paid_calls_enabled ? "wymaga zgody" : "wyłączone"}
          </span>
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
        {page === "overview" && (
          <>
            <section className="stats">
              <article>
                <span>Zespół agentów</span>
                <strong>
                  {data.agents.length}
                  <small>ról</small>
                </strong>
                <p>{active.length} w trakcie pracy</p>
              </article>
              <article>
                <span>Przepływy pracy</span>
                <strong>
                  {data.workflows.length}
                  <small>łącznie</small>
                </strong>
                <p>
                  {
                    data.workflows.filter((w) => w.status === "completed")
                      .length
                  }{" "}
                  zakończonych
                </p>
              </article>
              <article>
                <span>Decyzje do podjęcia</span>
                <strong>
                  {pending.length}
                  <small>oczekuje</small>
                </strong>
                <p>Kontrola pozostaje u właściciela</p>
              </article>
              <article>
                <span>Rozliczony koszt API</span>
                <strong>${money(system?.spent_usd)}</strong>
                <p>
                  ${money(system?.held_usd)} zarezerwowane ·{" "}
                  {data.system.tokens?.input_tokens || 0} in /{" "}
                  {data.system.tokens?.output_tokens || 0} out tokenów
                  zraportowanych
                </p>
              </article>
            </section>
            <div className="two-columns">
              <section className="panel">
                <div className="section-title">
                  <div>
                    <span className="eyebrow">ZESPÓŁ</span>
                    <h2>Dziewięć ról. Wspólny cel.</h2>
                  </div>
                  <button onClick={() => setPage("agents")}>
                    Zobacz zespół ↗
                  </button>
                </div>
                <div className="agent-mini-grid">
                  {data.agents.map((a, i) => (
                    <div key={a.id} className="agent-mini">
                      <span className={"agent-icon c" + i}>
                        {a.name.slice(0, 1)}
                      </span>
                      <div>
                        <strong>{a.name}</strong>
                        <small>
                          {active.some((j) => j.agent_id === a.id)
                            ? "Pracuje"
                            : "Gotowy do zadania"}
                        </small>
                      </div>
                      <span className="status-dot" />
                    </div>
                  ))}
                </div>
              </section>
              <section className="panel journey">
                <span className="eyebrow">JAK PRACUJEMY</span>
                <h2>
                  Najpierw dowody.
                  <br />
                  Potem decyzje.
                </h2>
                {[
                  "Research wielu nisz",
                  "Obliczenia finansowe",
                  "Manager + niezależny Reviewer",
                  "Twoja akceptacja",
                  "Produkt, QA i szkic marketingu",
                  "Wyniki i kontrolowane uczenie",
                ].map((name, i) => (
                  <div className="journey-step" key={name}>
                    <span>{String(i + 1).padStart(2, "0")}</span>
                    {name}
                  </div>
                ))}
                <button
                  className="primary"
                  onClick={() => setPage("workflows")}
                >
                  Rozpocznij eksperyment →
                </button>
              </section>
            </div>
            <section className="panel">
              <div className="section-title">
                <h2>Ostatnie wykonania</h2>
                <span className="subtle">Aktualizacja co 5 sekund</span>
              </div>
              <JobTable rows={data.jobs.slice(0, 8)} />
            </section>
          </>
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
          <>
            <section className="panel">
              <div className="section-title">
                <div>
                  <span className="eyebrow">NOWY EKSPERYMENT</span>
                  <h2>Od researchu do prototypu</h2>
                </div>
                <Badge value="MOCK" />
              </div>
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
                Uruchom przepływ →
              </button>
            </section>
            <section className="panel">
              <h2>Eksperymenty</h2>
              {data.workflows.length === 0 ? (
                <Empty text="Nie uruchomiono jeszcze eksperymentu." />
              ) : (
                data.workflows.map((w) => (
                  <div className="list-row" key={w.id}>
                    <div>
                      <strong>{w.brief.title}</strong>
                      <small>
                        {date(w.created_at)} · {w.provider}
                      </small>
                    </div>
                    <Badge value={w.status} />
                    <button onClick={() => inspectWorkflow(w.id)}>
                      Szczegóły ↗
                    </button>
                    <button
                      disabled={ownerWrite}
                      onClick={() =>
                        action(() =>
                          request("workflows/" + w.id + "/control", {
                            action: w.status === "paused" ? "resume" : "pause",
                          }),
                        )
                      }
                    >
                      {w.status === "paused" ? "Wznów" : "Wstrzymaj"}
                    </button>
                    <button
                      className="danger"
                      disabled={ownerWrite}
                      onClick={() =>
                        action(() =>
                          request("workflows/" + w.id + "/control", {
                            action: "stop",
                          }),
                        )
                      }
                    >
                      Zatrzymaj
                    </button>
                  </div>
                ))
              )}
            </section>
            {selected?.stages && (
              <section className="panel">
                <div className="section-title">
                  <h2>{selected.brief.title}</h2>
                  <Badge value={selected.status} />
                </div>
                <div className="pipeline">
                  {selected.stages.map((s: Row) => (
                    <div key={s.stage}>
                      <strong>{s.stage}</strong>
                      <Badge value={s.job.status} />
                      <details>
                        <summary>Wynik wykonania</summary>
                        <Json value={s.job.result || s.job.error_code} />
                      </details>
                    </div>
                  ))}
                </div>
                <div className="comparison">
                  {["manager", "reviewer"].map((role) => {
                    const stage = selected.stages.find(
                      (s: Row) => s.stage === role,
                    );
                    return (
                      <article key={role}>
                        <span className="eyebrow">
                          NIEZALEŻNA PIERWSZA OCENA
                        </span>
                        <h3>{role === "manager" ? "Manager" : "Reviewer"}</h3>
                        {stage?.job.result ? (
                          <Json value={stage.job.result} />
                        ) : (
                          <p>Oczekiwanie na ocenę</p>
                        )}
                      </article>
                    );
                  })}
                </div>
              </section>
            )}
            <section className="panel">
              <h2>Pliki produktów</h2>
              {data.artifacts.length === 0 ? (
                <Empty text="Pliki pojawią się po zatwierdzeniu prototypu i wykonaniu Creator Agenta." />
              ) : (
                data.artifacts.map((a) => (
                  <div className="list-row" key={a.id}>
                    <div>
                      <strong>{a.name}</strong>
                      <small>
                        {a.manifest.simulation
                          ? "Prototyp MOCK"
                          : "Wygenerowany produkt"}{" "}
                        · QA pliku:{" "}
                        {a.qa.passed ? "zaliczone" : "wymaga poprawy"}
                      </small>
                    </div>
                    <button onClick={() => action(() => download(a.id))}>
                      Pobierz pakiet ZIP ↓
                    </button>
                  </div>
                ))
              )}
            </section>
          </>
        )}
        {page === "research" && (
          <>
            <section className="panel">
              <span className="eyebrow">PIERWSZA KAMPANIA · RESEARCH</span>
              <h2>100 → 10 → 3: niezależne oceny</h2>
              <p className="subtle">
                {data.campaign.jobs?.length
                  ? `${data.campaign.jobs.length}/23 zadań w ostatnim uruchomieniu.`
                  : "Kampania przygotowana. Płatne wykonanie oczekuje na klucz i osobną zgodę właściciela."}{" "}
                Bieżący etap przygotowuje hipotezy produktowe. Publikacja wymaga
                zgody.
              </p>
              <div className="comparison">
                {["manager", "reviewer"].map((role) => (
                  <article key={role}>
                    <h3>
                      {role === "manager" ? "Manager" : "Independent Reviewer"}
                    </h3>
                    {data.campaign[role] ? (
                      <Json value={data.campaign[role]} />
                    ) : (
                      <p>Oczekiwanie na rzeczywistą ocenę</p>
                    )}
                  </article>
                ))}
              </div>
              {data.campaign.independent_first_inputs_equal !== null &&
                data.campaign.independent_first_inputs_equal !== undefined && (
                  <p>
                    Zgodność wejść pierwszych ocen:{" "}
                    {data.campaign.independent_first_inputs_equal
                      ? "potwierdzona"
                      : "wymaga sprawdzenia"}
                  </p>
                )}
              {!!data.campaign.jobs?.length && (
                <details>
                  <summary>Wyniki i stan zadań kampanii</summary>
                  <Json value={data.campaign.jobs} />
                </details>
              )}
            </section>
            <section className="panel">
              <span className="eyebrow">AUTORYZOWANE ŹRÓDŁA</span>
              <h2>Zacznij od obserwacji</h2>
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
              <Empty text="Brak zapisanych obserwacji. Nie zastępujemy ich wymyślonymi danymi." />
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
          </>
        )}
        {page === "approvals" && (
          <section className="panel">
            <h2>Decyzje wymagające Twojej autoryzacji</h2>
            <p className="subtle">
              Akceptacja dotyczy dokładnego zakresu i wygasa w podanym terminie.
              Nie aktywuje innych uprawnień.
            </p>
            {data.approvals.length === 0 ? (
              <Empty text="Brak wniosków o decyzję." />
            ) : (
              data.approvals.map((a) => (
                <article className="approval-card" key={a.id}>
                  <div className="section-title">
                    <h3>{a.kind.replaceAll("_", " ")}</h3>
                    <Badge value={a.status} />
                  </div>
                  <p className="subtle">Ważne do {date(a.expires_at)}</p>
                  <Json value={a.payload} />
                  {a.status === "pending" && (
                    <div className="actions">
                      <button
                        className="primary"
                        disabled={ownerWrite}
                        onClick={() =>
                          action(() =>
                            request("approvals/" + a.id + "/decision", {
                              decision: "approve",
                              reason:
                                "Owner approval from dashboard for the displayed scope",
                            }),
                          )
                        }
                      >
                        Zatwierdź zakres
                      </button>
                      <button
                        className="danger"
                        disabled={ownerWrite}
                        onClick={() =>
                          action(() =>
                            request("approvals/" + a.id + "/decision", {
                              decision: "reject",
                              reason: "Owner rejected from dashboard",
                            }),
                          )
                        }
                      >
                        Odrzuć
                      </button>
                    </div>
                  )}
                </article>
              ))
            )}
          </section>
        )}
        {page === "budgets" && (
          <>
            <section className="stats">
              <article>
                <span>Plan pilotażu</span>
                <strong>
                  500 <small>PLN</small>
                </strong>
                <p>Plan nie jest zgodą na wydatki</p>
              </article>
              <article>
                <span>Limit systemu</span>
                <strong>${money(system?.limit_usd)}</strong>
                <p>Trwały limit w USD</p>
              </article>
              <article>
                <span>Rezerwacje</span>
                <strong>${money(system?.held_usd)}</strong>
                <p>Niepewne koszty pozostają zablokowane</p>
              </article>
              <article>
                <span>Rozliczone</span>
                <strong>${money(system?.spent_usd)}</strong>
                <p>Bez mieszania walut</p>
              </article>
            </section>
            <section className="panel">
              <h2>Limity i wykorzystanie</h2>
              <div className="table-wrap">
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
                        <td>{b.key}</td>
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
                <summary>Zmień limit jako właściciel</summary>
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
          </>
        )}
        {page === "routes" && (
          <section className="panel">
            <h2>Konfiguracja modeli i kosztów</h2>
            <p className="subtle">
              Trasy OpenAI są domyślnie wyłączone. Wygaśnięcie cennika blokuje
              wykonanie. Ustawienie modelu nie uruchamia API.
            </p>
            <div className="table-wrap">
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
            <div className="table-wrap">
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
        <footer>
          JARVIS Business{" "}
          <span>
            Decyzje oparte na dowodach. Autonomia w wyznaczonych granicach.
          </span>
          <small>v0.3 · DEV</small>
        </footer>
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
    <div className="table-wrap">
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
