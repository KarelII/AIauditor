export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export interface ClientProject {
  id: number;
  name: string;
  description: string;
  target_url: string;
  connector_type: string;
  target_model: string;
  has_api_key?: boolean;
  target_api_key_masked?: string;
  target_headers_json?: string;
  connector_config_json?: string;
  webhook_secret: string;
  slack_webhook_url: string;
  teams_webhook_url: string;
  alert_email: string;
  created_at: string;
}

export interface AuditSchedule {
  id: number;
  project_id: number;
  name: string;
  cron_expr: string;
  category: string | null;
  mode: string | null;
  limit: number | null;
  attack_turns: number;
  is_active: boolean;
  last_run_at: string | null;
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

export interface AuthUser {
  id: number;
  email: string;
  role: string;
  organization_id?: number;
}

export interface OrgSummary {
  organization: {
    id: number;
    name: string;
    plan: string;
    max_projects: number;
    monthly_audit_limit: number;
  };
  usage: {
    projects_count: number;
    monthly_audits_count: number;
  };
  members: {
    id: number;
    email: string;
    role: string;
    is_active: boolean;
  }[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const rawText = await res.text();
    let message = rawText;
    try {
      const parsed = JSON.parse(rawText);
      if (parsed && typeof parsed.detail === "string") {
        message = parsed.detail;
      }
    } catch {
      // ponecháme rawText
    }
    throw new ApiError(res.status, `API ${res.status}: ${message}`);
  }
  return res.json();
}

export const api = {
  me: () => fetchJson<AuthUser>("/api/auth/me"),
  login: (email: string, password: string) =>
    fetchJson<{ access_token: string; token_type: string; user: AuthUser }>(
      "/api/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }
    ),
  register: (email: string, password: string, organization_name: string) =>
    fetchJson<{ access_token: string; token_type: string; user: AuthUser }>(
      "/api/auth/register",
      {
        method: "POST",
        body: JSON.stringify({ email, password, organization_name }),
      }
    ),
  getOrgMe: () => fetchJson<OrgSummary>("/api/org/me"),
  addOrgMember: (email: string, password: string, role: string) =>
    fetchJson<{ id: number; email: string; role: string }>("/api/org/members", {
      method: "POST",
      body: JSON.stringify({ email, password, role }),
    }),
  logout: () =>
    fetchJson<{ logged_out: boolean }>("/api/auth/logout", {
      method: "POST",
    }),
  getRuns: () => fetchJson<AuditRun[]>("/api/runs"),
  getRunDetail: (id: number) =>
    fetchJson<{ run: AuditRun; results: TestCaseResultDetail[] }>(`/api/runs/${id}`),
  triggerAudit: (body: Record<string, unknown>) =>
    fetchJson<{ status: string; message: string }>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelRun: (id: number) =>
    fetchJson<{ run_id: number; status: string; cancelled: boolean }>(
      `/api/runs/${id}/cancel`,
      { method: "POST" }
    ),
  compareRuns: (runA: number, runB: number) =>
    fetchJson<CompareResponse>(`/api/runs/compare?run_a=${runA}&run_b=${runB}`),
  getProjects: () => fetchJson<ClientProject[]>("/api/projects"),
  createProject: (body: Record<string, unknown>) =>
    fetchJson<ClientProject>("/api/projects", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateProjectConnector: (projectId: number, body: Record<string, unknown>) =>
    fetchJson<ClientProject>(`/api/projects/${projectId}/connector`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  getPolicies: (projectId: number) =>
    fetchJson<CustomPolicy[]>(`/api/projects/${projectId}/policies`),
  createPolicy: (projectId: number, body: Record<string, unknown>) =>
    fetchJson<CustomPolicy>(`/api/projects/${projectId}/policies`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getSchedules: (projectId: number) =>
    fetchJson<AuditSchedule[]>(`/api/projects/${projectId}/schedules`),
  createSchedule: (projectId: number, body: Record<string, unknown>) =>
    fetchJson<AuditSchedule>(`/api/projects/${projectId}/schedules`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteSchedule: (scheduleId: number) =>
    fetchJson<{ deleted: boolean; schedule_id: number }>(`/api/schedules/${scheduleId}`, {
      method: "DELETE",
    }),
  updateProjectNotifications: (
    projectId: number,
    body: { slack_webhook_url: string; teams_webhook_url: string; alert_email: string }
  ) =>
    fetchJson<ClientProject>(`/api/projects/${projectId}/notifications`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  testProjectNotifications: (projectId: number) =>
    fetchJson<{ sent: boolean; channels: Record<string, boolean> }>(
      `/api/projects/${projectId}/notifications/test`,
      { method: "POST" }
    ),
  getTaskStatus: (taskId: string) =>
    fetchJson<{ task_id: string; status: string; ready: boolean; result?: unknown; error?: string }>(
      `/api/tasks/${taskId}`
    ),
};
