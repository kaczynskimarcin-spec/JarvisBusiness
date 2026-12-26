type Request = (path: string, body?: unknown, method?: string) => Promise<any>;

export async function controlWorkflow(request: Request, id: string, action: "resume" | "pause") {
  if (action === "resume") {
    const workflow = await request(`workflows/${id}`);
    const brief = workflow.brief || {};
    const resume = brief.pilot_resume;
    if (brief.pilot_profile && (!brief.pilot_started_at || (resume && !resume.resumed_at))) {
      const pilot = await request("campaign-pilot");
      if (pilot.workflow_id !== id || !pilot.can_start) {
        throw new Error("Nie można jeszcze wznowić kampanii. Sprawdź zgodę w Decyzjach i gotowość planu w Kampaniach.");
      }
      return request("campaign-pilot/start", {});
    }
  }
  return request(`workflows/${id}/control`, { action });
}
