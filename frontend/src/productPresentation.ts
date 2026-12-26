/** Presentation of persisted product evidence; never infers business success. */
type Row = Record<string, any>;

export function productOrigin(product: Row, workflow?: Row): "test" | "business" | "unknown" {
  if (product.manifest?.integration_test === true || product.manifest?.simulation === true || workflow?.brief?.integration_test === true || workflow?.provider === "mock") return "test";
  return product.manifest?.simulation === false ? "business" : "unknown";
}

export const originLabels = { test: "Produkt testowy", business: "Produkt biznesowy", unknown: "Pochodzenie nieustalone" };

export function productQualityStage(product: Row, workflow?: Row) {
  const stages = workflow?.stages || [];
  const currentProduct = stages.find((s: Row) => s.stage === "product")?.job;
  const linked = currentProduct?.id === product.job_id;
  const qa = linked ? stages.find((s: Row) => s.stage === "quality")?.job : null;
  const retry = workflow?.brief?.pilot_quality_retry;
  const resume = workflow?.brief?.pilot_resume;
  if (linked && retry && qa?.id === retry.previous_job_id) {
    if (workflow.status === "paused" && resume?.retry_stage === "quality" && !resume.resumed_at) return "QA · ponowna ocena oczekuje na zgodę";
    if (workflow.status === "running") return "QA · oczekuje na ponowną ocenę";
  }
  const states: Record<string, string> = { running: "QA · w trakcie", queued: "QA · w kolejce", retrying: "QA · ponowienie w kolejce", waiting_approval: "QA · oczekuje na zgodę", failed: "QA · błąd wykonania", cancelled: "QA · anulowano" };
  if (qa && states[qa.status]) return states[qa.status];
  const verdict = qa?.result?.verdict || product.quality?.[0]?.result?.verdict;
  if (verdict === "pass") return "QA · ocena pozytywna";
  if (verdict === "fail") return "QA · ocena negatywna";
  return "QA · brak zakończonej oceny agenta";
}

export function productFinalReview(product: Row, workflow?: Row) {
  if (!workflow) return null;
  if (workflow?.stages?.find((s: Row) => s.stage === "product")?.job?.id !== product.job_id) return null;
  const review = workflow.stages.find((s: Row) => s.stage === "product_review")?.job;
  if (!review) return null;
  if (review.status === "succeeded") return review.result?.recommendation === "proceed" ? "Niezależna ocena końcowa · pozytywna" : "Niezależna ocena końcowa · wymaga decyzji lub poprawek";
  const states: Record<string, string> = { failed: "błąd wykonania", running: "w trakcie", queued: "w kolejce", waiting_approval: "oczekuje na zgodę", retrying: "ponowienie w kolejce" };
  return `Niezależna ocena końcowa · ${states[review.status] || "nieukończona"}`;
}
