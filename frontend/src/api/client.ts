import type { DemoCase, Evidence, Health, InvestigationResult } from "./types";

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function startInvestigation(subject: string) {
  const response = await fetch("/api/investigate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject }),
  });
  return json<{ investigation_id: string; stream: string; mode: string }>(response);
}

export async function getResult(id: string) {
  const response = await fetch(`/api/investigations/${id}`);
  return json<{ investigation_id: string; status: string; result: InvestigationResult | null }>(response);
}

export async function getEvidence(id: string, evidenceId: string) {
  const response = await fetch(`/api/investigations/${id}/evidence/${evidenceId}`);
  return json<Evidence>(response);
}

export async function getHealth() {
  const response = await fetch("/api/health");
  return json<Health>(response);
}

export async function getDemoCases() {
  const response = await fetch("/api/replay/cases");
  return json<DemoCase[]>(response);
}
