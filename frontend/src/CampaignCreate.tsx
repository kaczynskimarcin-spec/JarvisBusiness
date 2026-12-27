import { useEffect, useState } from "react";
type Row = Record<string, any>;
export default function CampaignCreate({ request, owner, busy, perform, template, onCreated }: {
  request: (path: string, body?: unknown, method?: string) => Promise<any>;
  owner: boolean; busy: boolean; perform: (fn: () => Promise<unknown>) => Promise<void>;
  template: Row | null; onCreated: (id: string) => void;
}) {
  const [title, setTitle] = useState("");
  const [niches, setNiches] = useState("");
  const [objective, setObjective] = useState("");
  const [provider, setProvider] = useState("mock");
  const [budget, setBudget] = useState("0.43");
  const [purpose, setPurpose] = useState("experiment");
  const [hours, setHours] = useState(24);
  const [steps, setSteps] = useState(20);
  const [message, setMessage] = useState("");
  const [advanced, setAdvanced] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!template) return;
    setTitle(`${template.brief?.title || "Kampania"} — nowa`.slice(0, 128));
    setNiches((template.brief?.niches || []).join(", "));
    setObjective(template.brief?.objective || "");
    setPurpose(template.brief?.purpose || "experiment"); setOpen(true); setMessage("");
  }, [template?.id]);
  return <details className="panel business-create-campaign" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}><summary>＋ Utwórz kampanię</summary>
    <form onSubmit={(e) => {
      e.preventDefault(); setMessage("");
      const values = [...new Set(niches.split(",").map((s) => s.trim()).filter(Boolean))];
      if (values.length > 10 || objective.trim().length < 10) { setMessage("Opisz cel kampanii. Nisze są opcjonalne, maksymalnie 10."); return; }
      let options: Row = {};
      try {
        options = advanced ? JSON.parse(advanced) : {};
        if (!options || Array.isArray(options) || typeof options !== "object" || Object.keys(options).some((key) => !["economics", "generation", "performance", "feedback", "research_mode"].includes(key))) throw Error();
      } catch { setMessage("Dodatkowe parametry muszą być obiektem JSON: economics, generation, performance, feedback lub research_mode. Model, budżet i tryb nie mogą być nadpisane."); return; }
      perform(async () => {
        const flow = await request("workflows", { ...options, title: title.trim(), objective: objective.trim(), niches: values, purpose, orchestration: "adaptive", autonomous: true, provider, max_cost_usd: provider === "mock" ? "0" : budget, start_paused: true, max_steps: steps, deadline_hours: hours });
        setMessage(provider === "mock" ? "Kampania gotowa do uruchomienia." : "Zatwierdź cały zakres i budżet w Decyzjach, a następnie uruchom kampanię.");
        onCreated(flow.id); setOpen(false);
      });
    }}>
      <p className="subtle">Jeden autonomiczny przebieg: research, decyzje, prywatny produkt, kontrola jakości i poprawki w zatwierdzonym zakresie. Bez publikacji, zakupów i zmian systemu. Mock pozostaje bezpłatną symulacją.</p>
      {template && <p className="subtle">Kopiowane są nazwa, nisze i cel. Nowy przebieg ma własne wyniki; nie jest kontynuacją ani zgodą na wydatki.</p>}
      <div className="form-grid"><label>Nazwa<input required minLength={3} maxLength={128} value={title} onChange={(e) => setTitle(e.target.value)} /></label><label>Nisze · opcjonalne<input value={niches} onChange={(e) => setNiches(e.target.value)} /></label><label>Zakres<select value={purpose} onChange={(e) => setPurpose(e.target.value)}><option value="experiment">Pełny eksperyment</option><option value="research">Research</option><option value="strategy">Analiza strategii</option></select></label></div>
      <label>Cel dla zespołu<textarea required minLength={10} maxLength={1000} value={objective} onChange={(e) => setObjective(e.target.value)} placeholder="Jakie potrzeby klientów zbadać i jaki rezultat przygotować? Produkt i technologię może wybrać zespół." /></label>
      <div className="form-grid"><label>Wykonanie<select value={provider} onChange={(e) => setProvider(e.target.value)}><option value="mock">Mock · bezpłatna symulacja</option><option value="openai">OpenAI · zatwierdzony budżet</option></select></label>{provider === "openai" && <label>Maksymalny koszt API · USD<input type="number" required min="0.0001" step="0.0001" value={budget} onChange={(e) => setBudget(e.target.value)} /></label>}</div>
      <details><summary>Limity wykonania</summary><div className="form-grid"><label>Maksymalna liczba zadań<input type="number" min={12} max={20} value={steps} onChange={(e) => setSteps(Number(e.target.value))} required /></label><label>Ważność · godziny<input type="number" min={1} max={48} value={hours} onChange={(e) => setHours(Number(e.target.value))} required /></label></div><p className="subtle">Jedna naprawcza próba zadania po znanym błędzie odpowiedzi, w tym samym budżecie i limicie zadań. Niepewny koszt lub brak dowodów kończy przebieg z raportem ograniczeń.</p></details>
      <details><summary>Dodatkowe parametry techniczne</summary><label>Założenia finansowe, specyfikacja produktu, feedback lub wyniki<textarea rows={6} value={advanced} onChange={(e) => setAdvanced(e.target.value)} placeholder={'{"economics":{"price":"39","fee_fraction":"0.1"}}'} /></label><p className="subtle">Opcjonalne. Wpisane wyniki w tej kampanii pozostają danymi testowymi.</p></details>
      {message && <p role="status" className="subtle">{message}</p>}
      <button className="primary" disabled={!owner || busy || title.trim().length < 3}>Utwórz wersję roboczą</button>
      {!owner && <p className="subtle">Tworzenie i sterowanie z tego formularza wymaga sesji właściciela.</p>}
    </form>
  </details>;
}
