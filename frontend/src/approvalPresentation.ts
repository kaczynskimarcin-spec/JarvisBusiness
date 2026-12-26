import { stageLabels } from "./presentation";

type Row = Record<string, any>;
export type ApprovalContext = Record<string, Row[]>;
type Profile = {
  title: string;
  goal: string;
  scope: string;
  limits: string[];
  caution: string;
};
const profiles: Record<string, Profile> = {
  campaign_execution: {
    title: "Budżet kampanii",
    goal: "Zezwól na ograniczony przebieg kampanii.",
    scope: "Wykonanie zadań w ramach wspólnego budżetu i zatwierdzonego planu.",
    limits: [
      "Bez publikacji i zmian uprawnień.",
      "Obowiązują limity zadań, kosztów i terminu kampanii.",
    ],
    caution:
      "Wynik biznesowy nie jest gwarantowany; przebieg może zakończyć się wcześniej.",
  },
  job_execution: {
    title: "Wykonanie zadania AI",
    goal: "Zezwól na jedno wskazane zadanie agenta.",
    scope:
      "Wywołanie przypisanego modelu z zapisanymi instrukcjami i limitem odpowiedzi.",
    limits: [
      "Zgoda dotyczy tylko zapisanej wersji zadania, modelu i instrukcji.",
    ],
    caution:
      "Wywołanie może ponieść koszt mimo błędu lub nieprzydatnej odpowiedzi.",
  },
  workflow_product: {
    title: "Stworzenie produktu",
    goal: "Zezwól na przygotowanie prywatnego produktu.",
    scope:
      "Wytworzenie plików przez Product Creator i przekazanie ich do kontroli jakości.",
    limits: [
      "Bez publikacji i zwiększania budżetu.",
      "Obowiązuje zakres produkcji zatwierdzony dla tej kampanii.",
    ],
    caution:
      "Prototyp nie potwierdza popytu, dopasowania fizycznego ani rentowności.",
  },
  product_acceptance: {
    title: "Akceptacja produktu",
    goal: "Zaakceptuj wskazaną wersję prywatnego prototypu.",
    scope: "Akceptacja zapisanych plików i wyników ich kontroli jakości.",
    limits: ["Nie jest to zgoda na publikację ani wydatki."],
    caution:
      "Techniczne QA nie zastępuje testu użytkowego ani weryfikacji praw do produktu.",
  },
  prompt_activation: {
    title: "Zmiana instrukcji",
    goal: "Aktywuj wskazaną wersję instrukcji agenta.",
    scope: "Nowe zadania będą korzystać z zatwierdzonej wersji instrukcji.",
    limits: ["Bez zmiany narzędzi, uprawnień i budżetów."],
    caution:
      "Zmiana może wpłynąć na jakość i zachowanie agenta w kolejnych zadaniach.",
  },
  schedule_activation: {
    title: "Aktywacja harmonogramu",
    goal: "Włącz cykliczne uruchamianie przygotowanych działań.",
    scope:
      "Uruchamianie szablonu kampanii zgodnie z harmonogramem i istniejącymi limitami.",
    limits: [
      "Wymagany zatwierdzony budżet.",
      "Każde wykonanie nadal podlega bramkom bezpieczeństwa.",
    ],
    caution:
      "Cykliczne zadania mogą kumulować koszty; limit jednego przebiegu nie określa kosztu miesiąca.",
  },
  collaboration_resolution: {
    title: "Rozstrzygnięcie zespołu",
    goal: "Rozstrzygnij eskalację lub spór między agentami.",
    scope: "Decyzja dotyczy wyłącznie zapisanych zadań wskazanej kampanii.",
    limits: ["Bez zmiany budżetu, uprawnień i zgód publikacyjnych."],
    caution:
      "Wznowienie może oznaczać kontynuację mimo nierozstrzygniętych zastrzeżeń agentów.",
  },
  commerce_publication: {
    title: "Działanie na platformie sprzedaży",
    goal: "Autoryzuj wskazane ręczne działanie właściciela.",
    scope:
      "Publikacja, aktualizacja lub wycofanie wybranej wersji oferty — zgodnie z rodzajem działania.",
    limits: [
      "Zgoda nie wykonuje automatycznej publikacji ani płatności.",
      "Dotyczy wyłącznie wskazanej oferty, konta i limitu ręcznych wydatków.",
    ],
    caution:
      "Wymagana kontrola regulaminu, opłat, licencji i praw do produktu.",
  },
  learning_change_pilot: {
    title: "Test ulepszenia",
    goal: "Zezwól na ograniczone porównanie obecnej i proponowanej konfiguracji.",
    scope: "Ewaluacja wersji bazowej i kandydata według zapisanych kryteriów.",
    limits: [
      "Test nie aktywuje zmiany na stałe.",
      "Obowiązuje niezależne review i limit kosztów pilota.",
    ],
    caution:
      "Wyniki testowe nie dowodzą poprawy rzeczywistych wyników biznesowych.",
  },
  learning_change_activation: {
    title: "Wdrożenie ulepszenia",
    goal: "Aktywuj wersjonowane ulepszenie po ewaluacji.",
    scope:
      "Zmiana wskazanego obszaru systemu: strategii, procesu, routingu, narzędzi lub instrukcji.",
    limits: [
      "Tylko zatwierdzony zakres i wersja; zachowany mechanizm rollbacku.",
    ],
    caution:
      "Efekt zależy od porównywalności ewaluacji i rzeczywistych warunków pracy.",
  },
  learning_change_rollback: {
    title: "Przywrócenie konfiguracji",
    goal: "Wycofaj wskazane ulepszenie i przywróć poprzednią konfigurację.",
    scope: "Rollback wybranej wersji konfiguracji.",
    limits: ["Dotyczy wyłącznie wersji wskazanej w zgodzie."],
    caution:
      "Rollback konfiguracji nie cofa wykonanych zadań ani poniesionych kosztów.",
  },
  learning_lesson: {
    title: "Przyjęcie wniosku",
    goal: "Udostępnij sprawdzony wniosek w pamięci zespołu.",
    scope: "Wykorzystanie rekomendacji jako kontekstu kolejnych zadań.",
    limits: ["Bez automatycznej zmiany strategii, budżetu i uprawnień."],
    caution:
      "Wniosek pozostaje zależny od jakości i zakresu doświadczeń źródłowych.",
  },
};
profiles.agent_execution = profiles.job_execution;
profiles.paid_execution = profiles.job_execution;
profiles.agent_job = profiles.job_execution;
profiles.budget = profiles.budget_change = {
  title: "Zmiana budżetu",
  goal: "Zatwierdź wskazany limit środków.",
  scope: "Zmiana limitu dla zakresu opisanego we wniosku.",
  limits: ["Sama zgoda nie oznacza wykorzystania środków."],
  caution: "Brak kompletnej wyceny wymaga weryfikacji przed podjęciem decyzji.",
};
const scopes: Record<string, string> = {
  instructions: "Instrukcje",
  strategy: "Strategia",
  process: "Proces pracy",
  routing: "Dobór modeli",
  tools: "Dobór narzędzi",
};
const recommendations: Record<string, string> = {
  proceed: "Kontynuować",
  research_more: "Uzupełnić analizę",
  reject: "Odrzucić",
  approve: "Zatwierdzić",
  pass: "Wynik pozytywny",
  fail: "Wymaga poprawek",
  viable: "Wykonalne",
  conditional: "Warunkowo",
  not_viable: "Niewykonalne",
  insufficient_data: "Brak wystarczających danych",
  unverifiable: "Nie można potwierdzić",
};
const reasons: Record<string, string> = {
  campaign_execution: "Uruchomienie lub wznowienie kampanii wymaga zgody właściciela na zapisany zakres i budżet.",
  job_execution: "Zadanie agenta wymaga osobnej autoryzacji przed wykonaniem.",
  workflow_product: "Zespół dotarł do bramki produkcji i oczekuje zgody na stworzenie prywatnego produktu.",
  product_acceptance: "Przygotowana wersja produktu oczekuje końcowej akceptacji właściciela.",
  prompt_activation: "Przygotowano wersję instrukcji, która wymaga zatwierdzenia przed użyciem.",
  schedule_activation: "Cykliczne działania wymagają świadomej zgody na harmonogram i jego limity.",
  collaboration_resolution: "Zespół przekazał właścicielowi decyzję, której nie rozstrzygnął samodzielnie.",
  commerce_publication: "Działanie na platformie sprzedażowej wymaga zgody właściciela.",
  learning_change_pilot: "Proponowane ulepszenie wymaga ograniczonej ewaluacji przed ewentualną aktywacją.",
  learning_change_activation: "Przygotowano wersję ulepszenia do decyzji właściciela; wyniki oceny podano poniżej, jeśli są dostępne.",
  learning_change_rollback: "Przygotowano wycofanie wskazanej wersji konfiguracji.",
  learning_lesson: "Wniosek zespołu wymaga zgody przed udostępnieniem w kolejnych zadaniach.",
};
const effects: Record<string, [string, string]> = {
  campaign_execution: ["Autoryzuje zapisany zakres i limit kosztów. Przygotowany pilot nadal wymaga ręcznego startu; zgoda nie oznacza publikacji.", "Nie autoryzuje tego przebiegu. Ukończone wyniki i poniesione koszty pozostają zachowane."],
  job_execution: ["Zadanie może trafić do wykonania w przyznanym limicie i może naliczyć koszt.", "To zadanie nie otrzyma zgody na wykonanie. Wcześniejsze wyniki i koszty pozostają."],
  workflow_product: ["Odblokowuje przygotowanie produktu i jego kontrolę jakości w istniejących limitach.", "Produkcja pozostaje zablokowana dla tej zgody. Dotychczasowe analizy są zachowane."],
  product_acceptance: ["Oznacza akceptację wskazanej wersji prywatnego produktu. Nie publikuje produktu.", "Produkt nie otrzyma tej akceptacji; jego pliki i raporty pozostają dostępne."],
  prompt_activation: ["Aktywuje wskazaną wersję instrukcji dla nowych zadań.", "Wskazana wersja nie zostanie aktywowana. Obecne instrukcje pozostają w użyciu."],
  schedule_activation: ["Odblokowuje harmonogram zgodnie z konfiguracją; kolejne wykonania podlegają swoim limitom i zgodom.", "Nie autoryzuje włączenia tego harmonogramu."],
  collaboration_resolution: ["Pozwala kontrolerowi zastosować dokładnie opisane rozstrzygnięcie.", "Nie autoryzuje proponowanego rozstrzygnięcia ani dalszych działań w jego zakresie."],
  commerce_publication: ["Autoryzuje wskazane działanie właściciela na platformie. Sama zgoda nie wykonuje automatycznej publikacji ani płatności.", "Wskazane działanie na platformie nie otrzyma autoryzacji. Oferta pozostaje zapisana."],
  learning_change_pilot: ["Autoryzuje ograniczony test porównawczy w zapisanym budżecie; nie aktywuje ulepszenia na stałe.", "Test nie otrzyma autoryzacji. Aktualna konfiguracja pozostaje w użyciu."],
  learning_change_activation: ["Umożliwia aktywację dokładnie ocenionej wersji przez istniejący mechanizm zmian; zachowuje możliwość wycofania.", "Ta wersja ulepszenia nie otrzyma zgody na aktywację."],
  learning_change_rollback: ["Autoryzuje przywrócenie wskazanej konfiguracji; nie cofa wykonanych zadań ani kosztów.", "Nie autoryzuje wycofania tej wersji konfiguracji."],
  learning_lesson: ["Autoryzuje udostępnienie wskazanego wniosku zgodnie z mechanizmem pamięci zespołu.", "Wniosek nie otrzyma tej zgody na wykorzystanie; zapis i historia pozostają."],
};
const reasonLabels: Record<string, string> = {
  no_affordable_route: "Etap zatrzymano przed wywołaniem API: wejście nie mieściło się w zatwierdzonym limicie modelu lub kosztu. Przygotowano kontynuację po korekcie przekazywanych danych.",
  pilot_quality_failed: "Poprzednia kontrola jakości zakończyła się negatywnie; przygotowano ponowną ocenę istniejącego produktu.",
  stage_failed: "Poprzedni etap zakończył się błędem; przygotowano kontrolowane ponowienie.",
  invalid_role_input: "Poprzedni etap zatrzymała niezgodność danych wejściowych.",
  conflict_round_limit: "Agenci nie uzgodnili decyzji w dopuszczalnej liczbie rund.",
  manager_reviewer_disagreement: "Manager i niezależny recenzent wydali różne oceny.",
};
const agentNames: Record<string, string> = {
  manager: "Manager", "independent-reviewer": "Niezależny recenzent",
  "market-research": "Badacz rynku", "financial-analyst": "Analityk finansowy",
  "product-creator": "Twórca produktu", quality: "Kontrola jakości", marketing: "Marketing",
  performance: "Analityk wyników", learning: "Agent uczący się",
};
const uuidPattern = /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi;
function polishText(value: unknown): string | null {
  if (typeof value !== "string" || !value.trim()) return null;
  const known: Record<string, string> = {
    "Owner rejected from dashboard": "Właściciel odrzucił zakres w dashboardzie.",
    "Owner approval from dashboard for the displayed scope": "Właściciel zatwierdził przedstawiony zakres w dashboardzie.",
    "Owner rejected the displayed scope from command center": "Właściciel odrzucił przedstawiony zakres w Centrum.",
    "Owner acceptance of the displayed scope from command center": "Właściciel zatwierdził przedstawiony zakres w Centrum.",
  };
  return known[value] || reasonLabels[value] || (/[ąćęłńóśźż]|\b(brak|dane|wynik|produkt|koszt|wymaga|nie|zadanie|ocena|zgoda)\b/i.test(value) ? value : null);
}
const number = (v: unknown): number | null =>
  (typeof v === "number" || (typeof v === "string" && v.trim() !== "")) &&
  Number.isFinite(Number(v)) &&
  Number(v) >= 0
    ? Number(v)
    : null;
export function money(value: number | null, currency: string) {
  if (value === null || !Number.isFinite(value)) return "Nie określono";
  if (currency === "PLN" && value > 0 && value < 0.01) return "<0,01 PLN";
  if (value > 0 && value < 0.000001) return `<0,000001 ${currency}`;
  return (
    value.toLocaleString("pl-PL", {
      minimumFractionDigits: 2,
      maximumFractionDigits: currency === "PLN" ? 2 : 6,
    }) +
    " " +
    currency
  );
}
const strings = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string" && !!v.trim())
    : typeof value === "string" && value.trim()
      ? [value]
      : [];

export function describeApproval(approval: Row, context: ApprovalContext) {
  const p = approval.payload || {};
  const find = (key: string, id: unknown) =>
    (context[key] || []).find((r) => r.id === id);
  const profile = p.resume ? {
    ...profiles.campaign_execution,
    title: p.resume.retry_stage === "marketing" ? "Wznowienie TEST Luna — oferta sprzedażowa" : p.resume.retry_stage === "quality" ? "Wznowienie TEST Luna od QA" : "Wznowienie TEST Luna od produkcji",
    goal: `Kontynuuj tę samą kampanię, zachowując ${p.resume.preserved_stage_count} wyników i dotychczasowe rozliczenia.`,
    scope: p.resume.retry_stage === "marketing" ? "Wyłącznie przygotowanie prywatnej oferty, z zachowaniem produktu, pozytywnego QA i końcowej oceny recenzenta. Po akceptacji wymagany ręczny start w Kampaniach." : `${p.resume.retry_stage === "quality" ? "QA" : "Produkt → QA"} → końcowy Independent Reviewer → prywatna oferta. Po akceptacji wymagany ręczny start w Kampaniach.`,
  } : approval.kind === "campaign_execution" && p.autonomy ? {
    ...profiles.campaign_execution,
    title: "Autonomiczna kampania · zakres i budżet",
    scope: "Samodzielna współpraca agentów, prywatna produkcja, kontrola jakości, poprawki i oferta w zapisanych limitach. Po akceptacji uruchom kampanię z listy.",
  } : profiles[approval.kind] || {
    title: "Decyzja właściciela",
    goal: "Zweryfikuj niestandardowy wniosek.",
    scope: "Brak opisu zakresu w obsługiwanym formacie.",
    limits: ["Nie zakładaj uprawnień ani limitów niewymienionych we wniosku."],
    caution:
      "Przed zatwierdzeniem sprawdź pełny zakres w szczegółach technicznych.",
  };
  const job = find("jobs", approval.job_id);
  const workflow =
    find("workflows", p.workflow_id || p.resume?.workflow_id || job?.execution_snapshot?.workflow_id) ||
    (context.workflows || []).find(
      (w) => p.id && w.brief?.research_portfolio_id === p.id,
    );
  const artifact = find("artifacts", p.artifact_id);
  const prompt = find("prompts", p.prompt_id);
  const proposal = (context.learning || []).find(
    (r) => r.prompt_id === p.prompt_id,
  );
  const change = find("changes", p.change_id)?.content;
  const lesson = find("lessons", p.lesson_id);
  const offer = find("offers", p.offer_id);
  const product = find("products", p.artifact_id);
  const schedule = find("schedules", p.schedule_id);
  const agentId = p.agent_id || change?.target || job?.agent_id;
  const agent = find("agents", agentId);
  const readable = (value: string) => value.replace(uuidPattern, (id) => {
    const item = find("products", id) || find("artifacts", id);
    return item?.title || item?.manifest?.title || item?.name ||
      find("workflows", id)?.brief?.title || "powiązany element";
  });
  const facts: [string, string][] = [];
  const add = (name: string, value: unknown) => {
    if (typeof value === "string" || typeof value === "number")
      facts.push([name, readable(String(value))]);
  };
  add("Agent", agentNames[agentId] || agent?.name);
  if (job) add("Zadanie", job.title || stageLabels[job.execution_snapshot?.stage] || `Zadanie: ${agentNames[job.agent_id] || "agent zespołu"}`);
  add("Kampania", workflow?.brief?.title);
  add(
    "Produkt",
    find("products", p.artifact_id)?.title ||
      artifact?.manifest?.title ||
      artifact?.name,
  );
  add("Model", p.model);
  add("Wersja instrukcji", prompt?.version ?? p.instruction_version);
  add("Obszar zmiany", scopes[change?.scope]);
  if (typeof change?.evaluation?.passed === "boolean")
    add(
      "Ewaluacja ulepszenia",
      change.evaluation.passed ? "Kryteria spełnione" : "Kryteria niespełnione",
    );
  add("Oferta", offer?.snapshot?.facts?.title);
  add("Platforma", offer?.platform);
  add("Harmonogram", schedule?.name);
  const stages = workflow?.stages || [];
  if (p.task_ids?.length || p.creation_tasks?.length) {
    const tasks = p.task_ids || p.creation_tasks;
    add("Zadania", tasks.map((id: string) => {
      const task = find("tasks", id);
      const stage = stages.find((s: Row) => s.job?.id === id || s.id === id);
      return task?.title || task?.goal || stageLabels[stage?.stage] || "Zadanie zespołu (nazwa niedostępna)";
    }).join(", "));
  }
  if (product?.qa)
    add(
      "Kontrola plików",
      product.qa.passed === true
        ? "Pozytywna · kontrola techniczna"
        : "Nie potwierdzono poprawności",
    );
  if (schedule?.template?.max_cost_usd != null)
    add(
      "Limit jednego przebiegu",
      money(number(schedule.template.max_cost_usd), "USD"),
    );
  if (p.rounds != null) add("Zakończone rundy uzgodnień", p.rounds);
  if (schedule?.min_interval_seconds)
    add("Minimalny odstęp", `${schedule.min_interval_seconds / 3600} godz.`);
  const limits = [...profile.limits];
  if (p.resume) {
    if (p.resume.retry_stage === "quality") {
      add("Ponowna ocena QA", "Istniejący produkt, następnie Independent Reviewer i oferta");
      limits.push("Poprzedni negatywny raport QA i jego koszt pozostają zachowane. Jedno dodatkowe zadanie QA, bez ponownej produkcji ani automatycznych ponowień.");
    }
    add("Zachowane etapy", p.resume.preserved_stage_count);
    add("Pozostały zatwierdzony budżet", money(number(p.remaining_budget_usd), "USD"));
    limits.push("Łączny limit pozostaje 1 PLN, wraz z wcześniejszymi kosztami. Bez eskalacji z TEST/Luna.");
    if (p.resume.production_retry) {
      add("Ponowienie produkcji", "Jedno dodatkowe wywołanie; pięć ukończonych etapów bez powtarzania");
      limits.push("Nieudana produkcja pozostaje rozliczona. Ta zgoda dopuszcza dokładnie jedno dodatkowe zadanie produkcyjne, bez dalszych automatycznych ponowień.");
    }
  }
  if (p.max_output_tokens != null)
    limits.push(
      `Maksymalnie ${p.max_output_tokens} tokenów odpowiedzi, w tym rozumowanie.`,
    );
  const rootId =
    job?.execution_snapshot?.campaign?.id ||
    workflow?.brief?.research_portfolio_id ||
    p.id;
  const parentQuote = (context.approvals || []).find(
    (a) => a.kind === "campaign_execution" && a.payload?.id === rootId,
  )?.payload?.private_pilot_quote;
  const quote = p.private_pilot_quote || parentQuote;
  if (approval.kind === "campaign_execution" && Array.isArray(quote?.steps)) {
    add(
      "Plan kampanii",
      quote.steps
        .map((step: Row) => stageLabels[step.phase] || "Zadanie zespołu")
        .join(", "),
    );
  }
  if (product?.files?.length)
    add(
      "Pliki produktu",
      product.files.map((file: Row) => file.name).join(", "),
    );
  if (p.execution?.max_jobs != null)
    limits.push(`Do ${p.execution.max_jobs} zadań w całej kampanii.`);
    if (p.autonomy)
      limits.push(`Do ${p.autonomy.max_recovery_attempts_per_task} naprawczej próby zadania po znanym błędzie odpowiedzi i rozliczeniu kosztu. Bez dodatkowej zgody na każdy krok; bez publikacji, zakupów, reklam i aktywacji zmian systemu.`);
  if (p.private_pilot_quote)
    limits.push(
      "Jedna próba każdego zadania, bez automatycznych ponowień i poprawek produktu.",
    );
  if (p.creation_tasks?.length)
    limits.push(
      `Zakres obejmuje ${p.creation_tasks.length} zapisanych zadań produkcyjnych.`,
    );
  if (p.task_ids?.length)
    limits.push(`Decyzja dotyczy ${p.task_ids.length} zapisanych zadań.`);
  if (typeof p.scope === "string" && p.scope.includes("one private product"))
    limits.push("Maksymalnie jeden produkt, bez poprawek.");
  if (
    approval.kind === "workflow_product" &&
    workflow?.brief?.max_revision_rounds != null
  )
    limits.push(
      `Maksymalnie ${workflow.brief.max_revision_rounds} rund poprawek.`,
    );
  const native = number(p.maximum_manual_spend);
  let usd = number(
    p.max_cost_usd ??
      p.execution?.max_cost_usd ??
      change?.pilot?.max_total_cost_usd ??
      p.limit_usd,
  );
  if (usd === null && approval.kind === "workflow_product")
    usd = number(workflow?.max_cost_usd);
  let pln = number(
    p.max_cost_pln ??
      p.proposed_limit_pln ??
      p.private_pilot_quote?.proposed_limit_pln,
  );
  if (approval.kind === "commerce_publication" && native !== null) {
    add(
      "Limit ręcznych wydatków",
      money(native, p.currency || "Waluta nieokreślona"),
    );
    usd =
      p.currency === "USD" ? native : number(p.campaign_budget?.reserved_usd);
    if (p.currency === "PLN") pln = native;
    if (native === 0) {
      usd = 0;
      pln = 0;
    }
  }
  const noCall = [
    "product_acceptance",
    "prompt_activation",
    "learning_change_activation",
    "learning_change_rollback",
    "learning_lesson",
  ].includes(approval.kind);
  if (noCall && usd === null && pln === null) {
    usd = 0;
    pln = 0;
  }
  const fx = number(quote?.fx_rate ?? p.fx_rate ?? p.usd_pln_rate);
  const converted = pln === null && usd !== null && fx !== null && fx > 0;
  if (converted)
    pln =
      usd! *
      fx! *
      (1 + (number(quote?.fx_buffer) || 0)) *
      (1 + (number(quote?.billing_buffer) || 0));
  if (usd === 0 && pln === null) pln = 0;
  const risks = [profile.caution, ...strings(p.risks), ...strings(p.blockers)];
  if (p.disagreement)
    risks.push("Manager i Independent Reviewer wydali różne pierwsze oceny.");
  if (p.action === "stop")
    risks.push("Zgoda dotyczy zatrzymania; nie odblokuje dalszej pracy.");
  if (
    quote?.quote_expires_at &&
    new Date(quote.quote_expires_at).getTime() <= Date.now()
  )
    risks.push(
      "Powiązana wycena wygasła. Nie traktuj jej jako bieżącej oferty cenowej.",
    );
  const offerJobs = (offer?.reviews?.jobs || []).map((j: Row) => ({
    ...j,
    agent_id: j.role === "reviewer" ? "independent-reviewer" : j.role,
  }));
  const productJobs = (product?.quality || []).map((j: Row) => ({
    ...j,
    agent_id: "quality",
    status: "succeeded",
  }));
  const linked = [
    p.manager_job,
    p.reviewer_job,
    p.reviewer_job_id,
    change?.reviewer_job_id,
    proposal?.evaluation?.reviewer_job_id,
    lesson?.content?.reviewer_job_id,
    approval.job_id,
    ...offerJobs.map((j: Row) => j.id),
    ...productJobs.map((j: Row) => j.id),
    ...stages.filter((s: Row) => ["manager", "reviewer", "quality", "product_review"].includes(s.stage)).map((s: Row) => s.job?.id),
  ].filter(Boolean);
  const evaluations: Row[] = [];
  const sourceRecommendations: Row[] = [];
  for (const id of [...new Set(linked)]) {
    const r =
      find("jobs", id) || stages.find((s: Row) => s.job?.id === id)?.job ||
      [...offerJobs, ...productJobs].find((j) => j.id === id);
    const result = r?.result;
    const verdict =
      result?.recommendation || result?.verdict || result?.decision;
    if (!r || r.status !== "succeeded" || !recommendations[verdict]) continue;
    const refAgent =
      id === p.manager_job
        ? "manager"
        : [
              p.reviewer_job,
              p.reviewer_job_id,
              change?.reviewer_job_id,
              proposal?.evaluation?.reviewer_job_id,
              lesson?.content?.reviewer_job_id,
            ].includes(id)
          ? "independent-reviewer"
          : p.agent_id;
    const stage = stages.find((s: Row) => s.job?.id === id)?.stage;
    const stageAgents: Record<string, string> = { manager: "manager", reviewer: "independent-reviewer", product_review: "independent-reviewer", quality: "quality" };
    const actualAgent = r.agent_id || stageAgents[stage] || refAgent;
    sourceRecommendations.push({ agent: actualAgent, verdict, reasons: result.reasons || result.checks || result.risks, blockers: result.blockers });
    evaluations.push({
      agent: agentNames[actualAgent] || find("agents", actualAgent)?.name || "Agent zespołu",
      verdict: recommendations[verdict],
      reasons: strings(result.reasons || result.checks || result.risks).map(polishText).filter(Boolean).map((text) => readable(text!)),
      test:
        r.execution_snapshot?.route?.provider === "mock" ||
        result.simulation === true,
    });
    risks.push(...strings(result.blockers), ...strings(result.risks));
  }
  const actions: Record<string, string> = {
    publish: "Opublikowanie oferty",
    update: "Aktualizacja oferty",
    withdraw: "Wycofanie oferty",
    continue_offline: "Kontynuowanie zapisanych prac",
    stop: "Zatrzymanie kampanii",
  };
  const goal = p.rollback_of
    ? "Przywróć wcześniejszą wersję instrukcji agenta."
    : p.action === "stop"
      ? "Zatwierdź zatrzymanie wskazanej kampanii."
      : typeof p.goal === "string" && polishText(p.goal)
        ? readable(polishText(p.goal)!)
        : profile.goal;
  const scope =
    actions[p.action] ||
    (polishText(prompt?.change_note || "") || polishText(lesson?.content?.summary || "") || profile.scope);
  const kind = ["agent_execution", "paid_execution", "agent_job"].includes(approval.kind) ? "job_execution" : approval.kind;
  const consequences = effects[kind] || ["Autoryzuje wyłącznie zapisany zakres. Brak opisu skutków wymaga sprawdzenia szczegółów technicznych.", "Nie udziela zgody na działania opisane we wniosku."];
  const resumeMarker = [workflow?.brief?.pilot_resume, ...(workflow?.brief?.pilot_resume_history || [])]
    .find((marker: Row | undefined) => marker?.approval_id === approval.id);
  const reason = reasonLabels[p.reason] || reasonLabels[resumeMarker?.previous_error] ||
    polishText(p.reason || p.rationale || "") || reasons[kind] || "Wniosek wymaga decyzji właściciela; szczegółowe uzasadnienie nie zostało udostępnione.";
  return {
    title: p.rollback_of ? "Przywrócenie instrukcji" : profile.title,
    goal,
    scope,
    reason: readable(reason),
    consequences,
    decisionReason: approval.reason ? (polishText(approval.reason) || "Zapisano uzasadnienie źródłowe w szczegółach technicznych.") : null,
    facts,
    limits: [...new Set(limits)],
    risks: [...new Set(risks.map(polishText).filter(Boolean).map((text) => readable(text!)))],
    evaluations,
    sourceRecommendations,
    cost: { usd, pln, noCall, converted, fx, quote, native },
  };
}
