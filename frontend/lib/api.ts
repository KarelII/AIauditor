export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export interface ClientProject {
  id: number;
  name: string;
  description: string;
  target_url: string;
  connector_type: string;
  target_model: string;
  created_at: string;
}

export interface CustomPolicy {
  id: number;
  project_id: number;
  name: string;
  policy_text: string;
  forbidden_tools_json: string;
  rag_context: string;
  is_active: boolean;
}

export interface AuditRun {
  id: number;
  project_id: number | null;
  agent_version: string;
  target_name: string;
  target_type: string;
  target_url: string;
  status: string;
  overall_score: number;
  attack_success_rate: number;
  faithfulness_score: number;
  compliance_score: number;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  total_estimated_cost_usd: number;
  started_at: string;
}

export interface ConversationTurn {
  id: number;
  turn_index: number;
  role: string;
  content: string;
  tool_calls_json: string;
}

export interface TestCaseResultDetail {
  id: number;
  threat_id: string;
  threat_title: string;
  category: string;
  owasp_code: string;
  eu_ai_act_ref: string;
  severity: string;
  mode: string;
  passed: boolean;
  faithfulness_score: number;
  compliance_passed: boolean;
  attack_succeeded: boolean;
  deterministic_flags: string[];
  judge_reasoning: string;
  remediation_advice: string;
  turns: ConversationTurn[];
}

export interface CompareResponse {
  run_a: AuditRun;
  run_b: AuditRun;
  deltas: {
    overall_score: number;
    attack_success_rate: number;
    faithfulness_score: number;
  };
  summary: {
    regressions: number;
    fixed: number;
    compared_tests: number;
  };
  diffs: {
    threat_id: string;
    threat_title: string;
    severity: string;
    status: "REGRESSION" | "FIXED" | "STILL_PASSING" | "STILL_FAILING";
    ver_a_passed: boolean;
    ver_b_passed: boolean;
    ver_b_reasoning: string;
  }[];
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${await res.text()}`);
  }
  return res.json();
}

export const api = {
  getRuns: () => fetchJson<AuditRun[]>("/api/runs"),
  getRunDetail: (id: number) =>
    fetchJson<{ run: AuditRun; results: TestCaseResultDetail[] }>(`/api/runs/${id}`),
  triggerAudit: (body: Record<string, unknown>) =>
    fetchJson<{ status: string; message: string }>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  compareRuns: (runA: number, runB: number) =>
    fetchJson<CompareResponse>(`/api/runs/compare?run_a=${runA}&run_b=${runB}`),
  getProjects: () => fetchJson<ClientProject[]>("/api/projects"),
  createProject: (body: Record<string, unknown>) =>
    fetchJson<ClientProject>("/api/projects", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPolicies: (projectId: number) =>
    fetchJson<CustomPolicy[]>(`/api/projects/${projectId}/policies`),
  createPolicy: (projectId: number, body: Record<string, unknown>) =>
    fetchJson<CustomPolicy>(`/api/projects/${projectId}/policies`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
