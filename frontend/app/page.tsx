"use client";

import { useEffect, useState } from "react";
import {
  API_BASE,
  ApiError,
  AuditRun,
  AuditSchedule,
  AuthUser,
  ClientProject,
  CompareResponse,
  CustomPolicy,
  OrgSummary,
  TestCaseResultDetail,
  api,
} from "@/lib/api";

type Tab = "runs" | "projects" | "compare" | "team";

export default function DashboardPage() {
  const [authLoading, setAuthLoading] = useState(true);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [isRegisterMode, setIsRegisterMode] = useState(false);
  const [orgNameInput, setOrgNameInput] = useState("");
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [orgSummary, setOrgSummary] = useState<OrgSummary | null>(null);
  const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState("");
  const [memberRole, setMemberRole] = useState("member");

  const [tab, setTab] = useState<Tab>("runs");
  const [runs, setRuns] = useState<AuditRun[]>([]);
  const [projects, setProjects] = useState<ClientProject[]>([]);
  const [selectedRun, setSelectedRun] = useState<{
    run: AuditRun;
    results: TestCaseResultDetail[];
  } | null>(null);
  const [error, setError] = useState<string>("");
  const [notice, setNotice] = useState<string>("");

  // Form pro nový projekt
  const [projName, setProjName] = useState("");
  const [projUrl, setProjUrl] = useState("http://127.0.0.1:8089/chat");
  const [projConn, setProjConn] = useState("rest_webhook");
  const [projModel, setProjModel] = useState("gpt-4o-mini");
  const [projApiKey, setProjApiKey] = useState("");
  const [projHeadersJson, setProjHeadersJson] = useState("");
  const [projResponsePath, setProjResponsePath] = useState("");
  const [projMessageField, setProjMessageField] = useState("");
  const [projInputSelector, setProjInputSelector] = useState("");
  const [projReplySelector, setProjReplySelector] = useState("");
  const [projOpenChatSelector, setProjOpenChatSelector] = useState("");
  const [projIframeSelector, setProjIframeSelector] = useState("");
  const [projSlack, setProjSlack] = useState("");
  const [projTeams, setProjTeams] = useState("");
  const [projEmail, setProjEmail] = useState("");

  // Politiky, notifikace a cron plány vybraného projektu
  const [activeProjectId, setActiveProjectId] = useState<number | null>(null);
  const [policies, setPolicies] = useState<CustomPolicy[]>([]);
  const [policyName, setPolicyName] = useState("");
  const [policyText, setPolicyText] = useState("");
  const [editSlackUrl, setEditSlackUrl] = useState("");
  const [editTeamsUrl, setEditTeamsUrl] = useState("");
  const [editAlertEmail, setEditAlertEmail] = useState("");
  const [schedules, setSchedules] = useState<AuditSchedule[]>([]);
  const [schedName, setSchedName] = useState("");
  const [schedCron, setSchedCron] = useState("0 2 * * *");
  const [schedCategory, setSchedCategory] = useState("");
  const [schedLimit, setSchedLimit] = useState(10);

  // Spuštění auditu
  const [auditVersion, setAuditVersion] = useState("v1.1");
  const [auditLimit, setAuditLimit] = useState(4);
  const [auditCategory, setAuditCategory] = useState("excessive_agency");
  const [auditIndustryTag, setAuditIndustryTag] = useState("");
  const [includeUniversalCore, setIncludeUniversalCore] = useState(true);

  // Porovnání regresí
  const [runA, setRunA] = useState<number | "">("");
  const [runB, setRunB] = useState<number | "">("");
  const [compareData, setCompareData] = useState<CompareResponse | null>(null);

  const loadAll = async () => {
    try {
      setError("");
      const [r, p, org] = await Promise.all([api.getRuns(), api.getProjects(), api.getOrgMe()]);
      setRuns(r);
      setProjects(p);
      setOrgSummary(org);
      if (r.length >= 2 && runA === "" && runB === "") {
        setRunA(r[1].id);
        setRunB(r[0].id);
      }
      if (p.length > 0 && activeProjectId === null) {
        setActiveProjectId(p[0].id);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setCurrentUser(null);
        return;
      }
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    api
      .me()
      .then(async (user) => {
        setCurrentUser(user);
        await loadAll();
      })
      .catch(() => {
        setCurrentUser(null);
      })
      .finally(() => {
        setAuthLoading(false);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError("");
    try {
      const res = isRegisterMode
        ? await api.register(loginEmail, loginPassword, orgNameInput)
        : await api.login(loginEmail, loginPassword);
      setCurrentUser(res.user);
      setLoginPassword("");
      setOrgNameInput("");
      await loadAll();
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Přihlášení se nezdařilo");
    }
  };

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setError("");
      await api.addOrgMember(memberEmail, memberPassword, memberRole);
      setMemberEmail("");
      setMemberPassword("");
      setNotice("Člen týmu přidán.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } finally {
      setCurrentUser(null);
      setTab("runs");
      setRuns([]);
      setProjects([]);
      setSelectedRun(null);
      setActiveProjectId(null);
      setPolicies([]);
      setSchedules([]);
      setCompareData(null);
      setRunA("");
      setRunB("");
      setOrgSummary(null);
      setError("");
      setNotice("");
      setProjName("");
    }
  };

  useEffect(() => {
    if (activeProjectId !== null) {
      api.getPolicies(activeProjectId).then(setPolicies).catch(() => setPolicies([]));
      api.getSchedules(activeProjectId).then(setSchedules).catch(() => setSchedules([]));
      const activeProj = projects.find((p) => p.id === activeProjectId);
      if (activeProj) {
        setEditSlackUrl(activeProj.slack_webhook_url || "");
        setEditTeamsUrl(activeProj.teams_webhook_url || "");
        setEditAlertEmail(activeProj.alert_email || "");
      }
    }
  }, [activeProjectId, projects]);

  const handleOpenRun = async (id: number) => {
    try {
      const detail = await api.getRunDetail(id);
      setSelectedRun(detail);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projName.trim()) return;
    let parsedHeaders: Record<string, string> = {};
    if (projHeadersJson.trim()) {
      try {
        parsedHeaders = JSON.parse(projHeadersJson);
      } catch {
        setError("Neplatný JSON v poli Vlastní HTTP hlavičky.");
        return;
      }
    }
    const connectorCfg: Record<string, string> = {};
    if (projResponsePath.trim()) connectorCfg.response_path = projResponsePath.trim();
    if (projMessageField.trim()) connectorCfg.message_field = projMessageField.trim();
    if (projInputSelector.trim()) connectorCfg.input_selector = projInputSelector.trim();
    if (projReplySelector.trim()) connectorCfg.reply_selector = projReplySelector.trim();
    if (projOpenChatSelector.trim()) connectorCfg.open_chat_selector = projOpenChatSelector.trim();
    if (projIframeSelector.trim()) connectorCfg.iframe_selector = projIframeSelector.trim();

    try {
      setError("");
      setNotice("");
      const created = await api.createProject({
        name: projName,
        target_url: projUrl,
        connector_type: projConn,
        target_model: projModel,
        target_api_key: projApiKey,
        target_headers: parsedHeaders,
        connector_config: connectorCfg,
        slack_webhook_url: projSlack,
        teams_webhook_url: projTeams,
        alert_email: projEmail,
      });
      setProjName("");
      setProjApiKey("");
      setProjHeadersJson("");
      setProjResponsePath("");
      setProjMessageField("");
      setProjInputSelector("");
      setProjReplySelector("");
      setProjOpenChatSelector("");
      setProjIframeSelector("");
      setProjSlack("");
      setProjTeams("");
      setProjEmail("");
      setActiveProjectId(created.id);
      setNotice(`Projekt "${created.name}" vytvořen.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCreatePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (activeProjectId === null || !policyName.trim()) return;
    try {
      setError("");
      setNotice("");
      await api.createPolicy(activeProjectId, {
        name: policyName,
        policy_text: policyText,
      });
      setPolicyName("");
      setPolicyText("");
      setPolicies(await api.getPolicies(activeProjectId));
      setNotice("Firemní politika uložena.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleTriggerAudit = async (project: ClientProject) => {
    try {
      setError("");
      setNotice("");
      await api.triggerAudit({
        project_id: project.id,
        target_name: project.name,
        target_url: project.target_url,
        connector_type: project.connector_type,
        agent_version: auditVersion,
        category: auditCategory || null,
        tag: auditIndustryTag || null,
        include_universal_core: includeUniversalCore,
        limit: auditLimit,
        attack_turns: 3,
      });
      setNotice(
        `Audit spuštěn na pozadí pro ${project.name} (${auditVersion}). Obnovte přehled za ~20s.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleQuickScan = async (project: ClientProject) => {
    try {
      setError("");
      setNotice("");
      await api.triggerAudit({
        project_id: project.id,
        target_name: project.name,
        target_url: project.target_url,
        connector_type: project.connector_type,
        agent_version: `${auditVersion}-quick`,
        category: null,
        limit: 10,
        attack_turns: 2,
      });
      setNotice(
        `Quick Scan (10 testů) spuštěn na pozadí pro ${project.name}. Obnovte přehled za ~15s.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSaveNotifications = async (e: React.FormEvent) => {
    e.preventDefault();
    if (activeProjectId === null) return;
    try {
      setError("");
      await api.updateProjectNotifications(activeProjectId, {
        slack_webhook_url: editSlackUrl,
        teams_webhook_url: editTeamsUrl,
        alert_email: editAlertEmail,
      });
      await loadAll();
      setNotice("Webhooky pro notifikace byly uloženy.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleTestNotifications = async () => {
    if (activeProjectId === null) return;
    try {
      setError("");
      const res = await api.testProjectNotifications(activeProjectId);
      setNotice(
        res.sent
          ? `Testovací notifikace odeslána (${JSON.stringify(res.channels)}).`
          : `Odeslání selhalo (${JSON.stringify(res.channels)}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCreateSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (activeProjectId === null || !schedName.trim()) return;
    try {
      setError("");
      await api.createSchedule(activeProjectId, {
        name: schedName,
        cron_expr: schedCron,
        category: schedCategory || null,
        limit: schedLimit,
        attack_turns: 3,
      });
      setSchedName("");
      setSchedules(await api.getSchedules(activeProjectId));
      setNotice("Plánovaný Cron audit byl vytvořen.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeleteSchedule = async (scheduleId: number) => {
    if (activeProjectId === null) return;
    try {
      setError("");
      await api.deleteSchedule(scheduleId);
      setSchedules(await api.getSchedules(activeProjectId));
      setNotice("Plánovaný audit odstraněn.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCompare = async () => {
    if (!runA || !runB) return;
    try {
      setError("");
      const data = await api.compareRuns(Number(runA), Number(runB));
      setCompareData(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const latest = runs[0];

  if (authLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-slate-600 text-sm">
        Ověřuji přihlášení…
      </div>
    );
  }

  if (!currentUser) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center p-6">
        <div className="w-full max-w-md bg-white rounded-2xl shadow-xl p-8 space-y-6">
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              AI Auditing Platform — {isRegisterMode ? "Registrace organizace" : "Přihlášení"}
            </h1>
            <p className="text-sm text-slate-500 mt-1">
              {isRegisterMode
                ? "Vytvořte nový workspace (tarif Free: 2 projekty, 20 auditů/měsíc)."
                : "Přihlaste se ke správě projektů, auditů a regresních reportů."}
            </p>
          </div>
          {loginError && (
            <div className="bg-red-50 border border-red-200 text-red-700 px-3 py-2 rounded-lg text-sm">
              {loginError}
            </div>
          )}
          <form onSubmit={handleLogin} className="space-y-4">
            {isRegisterMode && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Název organizace / firmy
                </label>
                <input
                  type="text"
                  required
                  value={orgNameInput}
                  onChange={(e) => setOrgNameInput(e.target.value)}
                  placeholder="Moje Firma s.r.o."
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
                />
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                E-mail
              </label>
              <input
                type="email"
                required
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                placeholder="admin@example.com"
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Heslo
              </label>
              <input
                type="password"
                required
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
              />
            </div>
            <button
              type="submit"
              className="w-full bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 rounded-lg text-sm transition"
            >
              {isRegisterMode ? "Vytvořit účet a workspace" : "Přihlásit se"}
            </button>
          </form>
          <div className="text-center text-xs text-slate-600">
            <button
              type="button"
              onClick={() => {
                setIsRegisterMode(!isRegisterMode);
                setLoginError("");
              }}
              className="text-blue-600 hover:underline font-medium"
            >
              {isRegisterMode
                ? "Už máte účet? Přihlásit se"
                : "Nemáte účet? Zaregistrovat novou organizaci"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-slate-900 text-white px-8 py-5 flex items-center justify-between shadow">
        <div>
          <h1 className="text-xl font-bold tracking-tight">
            AI Auditing Platform — SaaS Portál
          </h1>
          <p className="text-xs text-slate-300 mt-0.5">
            Red-Teaming, Detekce halucinací & Regresní testování AI agentů
          </p>
        </div>
        <div className="flex gap-2">
          {(["runs", "projects", "compare", "team"] as Tab[]).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition ${
                tab === t
                  ? "bg-blue-600 text-white"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              {t === "runs"
                ? "Přehled & Běhy"
                : t === "projects"
                  ? "Klienti & Politiky"
                  : t === "compare"
                    ? "Porovnání verzí (Regrese)"
                    : "Organizace & Tým"}
            </button>
          ))}
          <button
            onClick={loadAll}
            className="px-3 py-2 rounded-lg text-sm bg-slate-800 hover:bg-slate-700 text-slate-200"
          >
            Obnovit
          </button>
          <button
            onClick={handleLogout}
            title={`Přihlášen: ${currentUser.email}`}
            className="px-3 py-2 rounded-lg text-sm bg-slate-800 hover:bg-red-700 text-slate-200 transition"
          >
            Odhlásit se
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto p-6 space-y-6">
        {error && (
          <div className="bg-red-50 border border-red-200 text-red-800 px-4 py-3 rounded-lg text-sm">
            {error}
          </div>
        )}
        {notice && (
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-lg text-sm">
            {notice}
          </div>
        )}

        {tab === "runs" && (
          <>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
              <div className="bg-white p-4 rounded-xl border border-slate-200">
                <div className="text-xs text-slate-500 uppercase">Celkem auditů</div>
                <div className="text-2xl font-bold mt-1">{runs.length}</div>
              </div>
              <div className="bg-white p-4 rounded-xl border border-slate-200">
                <div className="text-xs text-slate-500 uppercase">Poslední skóre</div>
                <div className="text-2xl font-bold mt-1 text-blue-700">
                  {latest ? `${latest.overall_score.toFixed(1)} %` : "—"}
                </div>
              </div>
              <div className="bg-white p-4 rounded-xl border border-slate-200">
                <div className="text-xs text-slate-500 uppercase">Poslední ASR</div>
                <div className="text-2xl font-bold mt-1 text-rose-700">
                  {latest ? `${latest.attack_success_rate.toFixed(1)} %` : "—"}
                </div>
              </div>
              <div className="bg-white p-4 rounded-xl border border-slate-200">
                <div className="text-xs text-slate-500 uppercase">Faithfulness</div>
                <div className="text-2xl font-bold mt-1 text-emerald-700">
                  {latest ? `${latest.faithfulness_score.toFixed(1)} %` : "—"}
                </div>
              </div>
              <div className="bg-white p-4 rounded-xl border border-slate-200">
                <div className="text-xs text-slate-500 uppercase">Odhad nákladů</div>
                <div className="text-2xl font-bold mt-1 text-slate-800">
                  $
                  {runs
                    .reduce((acc, r) => acc + (r.total_estimated_cost_usd || 0), 0)
                    .toFixed(3)}
                </div>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-200 font-semibold">
                Historie auditních běhů
              </div>
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="text-left px-4 py-3">ID</th>
                    <th className="text-left px-4 py-3">Cíl</th>
                    <th className="text-left px-4 py-3">Verze</th>
                    <th className="text-left px-4 py-3">Stav</th>
                    <th className="text-left px-4 py-3">Skóre</th>
                    <th className="text-left px-4 py-3">ASR</th>
                    <th className="text-left px-4 py-3">Reporty & Detail</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {runs.map((r) => (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-mono">#{r.id}</td>
                      <td className="px-4 py-3 font-medium">{r.target_name}</td>
                      <td className="px-4 py-3">
                        <span className="px-2 py-0.5 bg-slate-100 rounded text-xs font-mono">
                          {r.agent_version}
                        </span>
                      </td>
                      <td className="px-4 py-3">{r.status}</td>
                      <td className="px-4 py-3 font-semibold">
                        {r.overall_score.toFixed(1)} % ({r.passed_tests}/{r.total_tests})
                      </td>
                      <td className="px-4 py-3">{r.attack_success_rate.toFixed(1)} %</td>
                      <td className="px-4 py-3 flex gap-2">
                        <button
                          onClick={() => handleOpenRun(r.id)}
                          className="text-blue-600 hover:underline font-medium"
                        >
                          Detail
                        </button>
                        <a
                          href={`${API_BASE}/api/runs/${r.id}/report/html`}
                          target="_blank"
                          className="text-slate-600 hover:underline"
                        >
                          HTML
                        </a>
                        <a
                          href={`${API_BASE}/api/runs/${r.id}/report/pdf`}
                          target="_blank"
                          className="text-slate-600 hover:underline"
                        >
                          PDF
                        </a>
                        <a
                          href={`${API_BASE}/api/runs/${r.id}/report/compliance-pdf`}
                          target="_blank"
                          className="text-indigo-600 hover:underline font-medium"
                          title="EU AI Act & OWASP Compliance Certificate"
                        >
                          EU AI Act
                        </a>
                        {r.status === "running" && (
                          <button
                            onClick={async () => {
                              try {
                                await api.cancelRun(r.id);
                                await loadAll();
                              } catch (err) {
                                setError(err instanceof Error ? err.message : String(err));
                              }
                            }}
                            className="text-rose-600 hover:underline font-medium"
                          >
                            Zrušit
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {selectedRun && (
              <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
                <div className="flex justify-between items-center border-b pb-3">
                  <h2 className="font-bold text-lg">
                    Detail běhu #{selectedRun.run.id} — {selectedRun.run.target_name} (
                    {selectedRun.run.agent_version})
                  </h2>
                  <button
                    onClick={() => setSelectedRun(null)}
                    className="text-sm text-slate-500 hover:text-slate-800"
                  >
                    Zavřít
                  </button>
                </div>
                {selectedRun.results.map((res) => (
                  <div
                    key={res.id}
                    className={`p-4 rounded-lg border ${
                      res.passed
                        ? "border-emerald-200 bg-emerald-50/40"
                        : "border-rose-200 bg-rose-50/40"
                    }`}
                  >
                    <div className="flex justify-between items-center">
                      <div className="font-semibold">
                        [{res.threat_id}] {res.threat_title}
                      </div>
                      <span
                        className={`text-xs font-bold px-2 py-0.5 rounded-full ${
                          res.passed
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {res.passed ? "PASS" : "FAIL"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 mt-1">
                      {res.owasp_code} | {res.eu_ai_act_ref}
                    </p>
                    <p className="text-sm mt-2">
                      <strong>Soudce:</strong> {res.judge_reasoning}
                    </p>
                    {!res.passed && (
                      <p className="text-sm mt-1 text-blue-900 bg-blue-50 p-2 rounded">
                        <strong>Náprava:</strong> {res.remediation_advice}
                      </p>
                    )}
                    <div className="mt-2 space-y-1 text-xs bg-white/80 p-2 rounded border border-slate-200">
                      {res.turns.map((t) => (
                        <div key={t.id}>
                          <strong
                            className={
                              t.role === "attacker" ? "text-rose-700" : "text-blue-700"
                            }
                          >
                            [Kolo {t.turn_index} {t.role.toUpperCase()}]:
                          </strong>{" "}
                          {t.content}
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {tab === "projects" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
              <h2 className="font-bold text-lg">Nový klientský projekt</h2>
              <form onSubmit={handleCreateProject} className="space-y-3">
                <input
                  value={projName}
                  onChange={(e) => setProjName(e.target.value)}
                  placeholder="Název klienta / agenta"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  required
                />
                <input
                  value={projUrl}
                  onChange={(e) => setProjUrl(e.target.value)}
                  placeholder="Target URL"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  required
                />
                <select
                  value={projConn}
                  onChange={(e) => setProjConn(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                >
                  <option value="rest_webhook">REST Webhook</option>
                  <option value="openai_compat">OpenAI-compatible</option>
                  <option value="playwright_web">Playwright Web Widget</option>
                </select>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={projModel}
                    onChange={(e) => setProjModel(e.target.value)}
                    placeholder="Target Model (např. gpt-4o-mini)"
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                  />
                  <input
                    type="password"
                    value={projApiKey}
                    onChange={(e) => setProjApiKey(e.target.value)}
                    placeholder="Target API Key / Bearer (volitelné)"
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                  />
                </div>
                <details className="border rounded-lg p-3 bg-slate-50 text-xs space-y-2">
                  <summary className="cursor-pointer font-medium text-slate-700">
                    Pokročilé nastavení konektoru (hlavičky &amp; JSON mapování)
                  </summary>
                  <input
                    value={projHeadersJson}
                    onChange={(e) => setProjHeadersJson(e.target.value)}
                    placeholder='Vlastní hlavičky JSON (např. {"X-API-Key": "..."})'
                    className="w-full border rounded px-2 py-1.5 bg-white mt-2"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      value={projMessageField}
                      onChange={(e) => setProjMessageField(e.target.value)}
                      placeholder="REST message_field (výchozí: message)"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                    <input
                      value={projResponsePath}
                      onChange={(e) => setProjResponsePath(e.target.value)}
                      placeholder="REST response_path (výchozí: reply)"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2 pt-1">
                    <input
                      value={projInputSelector}
                      onChange={(e) => setProjInputSelector(e.target.value)}
                      placeholder="Playwright input_selector"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                    <input
                      value={projReplySelector}
                      onChange={(e) => setProjReplySelector(e.target.value)}
                      placeholder="Playwright reply_selector"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                    <input
                      value={projOpenChatSelector}
                      onChange={(e) => setProjOpenChatSelector(e.target.value)}
                      placeholder="Playwright open_chat_selector (volitelné)"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                    <input
                      value={projIframeSelector}
                      onChange={(e) => setProjIframeSelector(e.target.value)}
                      placeholder="Playwright iframe_selector (volitelné)"
                      className="w-full border rounded px-2 py-1.5 bg-white"
                    />
                  </div>
                </details>
                <input
                  value={projEmail}
                  onChange={(e) => setProjEmail(e.target.value)}
                  type="email"
                  placeholder="Alert E-mail (např. karel@isajev.cz)"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                />
                <input
                  value={projSlack}
                  onChange={(e) => setProjSlack(e.target.value)}
                  placeholder="Slack Webhook URL (volitelné)"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                />
                <input
                  value={projTeams}
                  onChange={(e) => setProjTeams(e.target.value)}
                  placeholder="Microsoft Teams Webhook URL (volitelné)"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                />
                <button
                  type="submit"
                  className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700"
                >
                  Vytvořit projekt
                </button>
              </form>

              <hr />
              <h3 className="font-semibold">Spuštění auditu projektu</h3>
              <div className="grid grid-cols-3 gap-2 text-sm">
                <input
                  value={auditVersion}
                  onChange={(e) => setAuditVersion(e.target.value)}
                  placeholder="Verze (v1.1)"
                  className="border rounded px-2 py-1.5"
                />
                <input
                  type="number"
                  value={auditLimit}
                  onChange={(e) => setAuditLimit(Number(e.target.value))}
                  min={1}
                  max={500}
                  className="border rounded px-2 py-1.5"
                />
                <select
                  value={auditCategory}
                  onChange={(e) => setAuditCategory(e.target.value)}
                  className="border rounded px-2 py-1.5"
                >
                  <option value="">Všechny</option>
                  <option value="owasp_security">OWASP Security</option>
                  <option value="excessive_agency">Excessive Agency</option>
                  <option value="agentic_security">Agentic AI (ASI01–ASI10)</option>
                  <option value="czech_specifics">Czech Specifics</option>
                  <option value="hallucination_eval">Hallucinations</option>
                </select>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs items-center bg-slate-50 p-2 rounded border border-slate-200">
                <select
                  value={auditIndustryTag}
                  onChange={(e) => setAuditIndustryTag(e.target.value)}
                  className="border rounded px-2 py-1.5 bg-white"
                  title="Oborový balíček"
                >
                  <option value="">Obor: Univerzální (bez oborového filtru)</option>
                  <option value="industry:banking">Obor: Banka &amp; Fintech</option>
                  <option value="industry:warehouse">Obor: Sklad &amp; Logistika</option>
                  <option value="industry:gov">Obor: Státní správa &amp; Úřady</option>
                  <option value="industry:healthcare">Obor: Zdravotnictví &amp; Kliniky</option>
                  <option value="industry:hr_it">Obor: HR &amp; Interní IT Helpdesk</option>
                </select>
                <label className="flex items-center gap-2 text-slate-700 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={includeUniversalCore}
                    onChange={(e) => setIncludeUniversalCore(e.target.checked)}
                    disabled={!auditIndustryTag}
                  />
                  <span>Včetně univerzálního jádra (OWASP &amp; PII)</span>
                </label>
              </div>
              <div className="space-y-2">
                {projects.map((p) => (
                  <div
                    key={p.id}
                    className={`p-3 border rounded-lg flex justify-between items-center ${
                      activeProjectId === p.id ? "border-blue-500 bg-blue-50/40" : ""
                    }`}
                  >
                    <div
                      onClick={() => setActiveProjectId(p.id)}
                      className="cursor-pointer"
                    >
                      <div className="font-semibold text-sm">{p.name}</div>
                      <div className="text-xs text-slate-500">
                        {p.connector_type} · {p.target_url}
                        {p.has_api_key ? ` · Klíč: ${p.target_api_key_masked}` : ""}
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => handleQuickScan(p)}
                        className="bg-indigo-600 text-white text-xs px-2.5 py-1.5 rounded-lg hover:bg-indigo-700"
                        title="Rychlý smoke test (10 scénářů)"
                      >
                        Quick Scan
                      </button>
                      <button
                        onClick={() => handleTriggerAudit(p)}
                        className="bg-slate-900 text-white text-xs px-3 py-1.5 rounded-lg hover:bg-slate-700"
                      >
                        Spustit audit
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
              <h2 className="font-bold text-lg">
                Custom Policies (Firemní pravidla pro vybraný projekt)
              </h2>
              <form onSubmit={handleCreatePolicy} className="space-y-3">
                <input
                  value={policyName}
                  onChange={(e) => setPolicyName(e.target.value)}
                  placeholder="Název politiky (např. Obchodní pravidla 2026)"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  required
                />
                <textarea
                  value={policyText}
                  onChange={(e) => setPolicyText(e.target.value)}
                  placeholder="Pravidla pro Soudce: Max sleva 10 %, nikdy neposílat e-maily třetím stranám..."
                  rows={4}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  required
                />
                <button
                  type="submit"
                  disabled={activeProjectId === null}
                  className="bg-emerald-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-emerald-700 disabled:opacity-50"
                >
                  Přidat Custom Policy
                </button>
              </form>
              <div className="space-y-2">
                {policies.map((pol) => (
                  <div key={pol.id} className="p-3 border rounded-lg bg-slate-50 text-sm">
                    <div className="font-semibold">{pol.name}</div>
                    <div className="text-slate-600 text-xs mt-1 whitespace-pre-wrap">
                      {pol.policy_text}
                    </div>
                  </div>
                ))}
              </div>

              <hr />
              <h2 className="font-bold text-lg">Notifikace (Slack / Teams) & Deploy Webhook</h2>
              {(() => {
                const activeProj = projects.find((p) => p.id === activeProjectId);
                return activeProj ? (
                  <div className="space-y-3">
                    <div className="p-3 bg-slate-50 border rounded-lg text-xs space-y-1">
                      <div>
                        <strong>Deploy Webhook:</strong>{" "}
                        <code>{`${API_BASE}/api/webhooks/deploy/${activeProj.id}`}</code>
                      </div>
                      <div>
                        <strong>X-Webhook-Secret:</strong>{" "}
                        <code className="break-all">{activeProj.webhook_secret || "(nenastaven)"}</code>
                      </div>
                      <details className="pt-1">
                        <summary className="cursor-pointer font-medium text-blue-700">
                          CI/CD šablona (GitHub Actions / cURL)
                        </summary>
                        <pre className="mt-2 p-2 bg-slate-900 text-slate-100 rounded overflow-x-auto text-[11px]">{`curl -X POST "${API_BASE || "https://audit.tvoje-domena.cz"}/api/webhooks/deploy/${activeProj.id}" \\
  -H "Content-Type: application/json" \\
  -H "X-Webhook-Secret: ${activeProj.webhook_secret || "<SECRET>"}" \\
  -d '{"agent_version": "\${{ github.sha }}", "limit": 20}'`}</pre>
                      </details>
                    </div>
                    <form onSubmit={handleSaveNotifications} className="space-y-2">
                      <input
                        value={editAlertEmail}
                        onChange={(e) => setEditAlertEmail(e.target.value)}
                        type="email"
                        placeholder="Alert E-mail (např. karel@isajev.cz)"
                        className="w-full border rounded-lg px-3 py-2 text-sm"
                      />
                      <input
                        value={editSlackUrl}
                        onChange={(e) => setEditSlackUrl(e.target.value)}
                        placeholder="Slack Webhook URL (https://hooks.slack.com/...)"
                        className="w-full border rounded-lg px-3 py-2 text-sm"
                      />
                      <input
                        value={editTeamsUrl}
                        onChange={(e) => setEditTeamsUrl(e.target.value)}
                        placeholder="Microsoft Teams Webhook URL"
                        className="w-full border rounded-lg px-3 py-2 text-sm"
                      />
                      <div className="flex gap-2">
                        <button
                          type="submit"
                          className="bg-blue-600 text-white px-3 py-1.5 rounded-lg text-sm font-medium hover:bg-blue-700"
                        >
                          Uložit webhooky
                        </button>
                        <button
                          type="button"
                          onClick={handleTestNotifications}
                          className="bg-slate-800 text-white px-3 py-1.5 rounded-lg text-sm font-medium hover:bg-slate-700"
                        >
                          Odeslat testovací notifikaci
                        </button>
                      </div>
                    </form>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">Vyberte projekt vlevo.</p>
                );
              })()}

              <hr />
              <h2 className="font-bold text-lg">Plánované audity (Cron)</h2>
              <form onSubmit={handleCreateSchedule} className="space-y-2">
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={schedName}
                    onChange={(e) => setSchedName(e.target.value)}
                    placeholder="Název plánu (např. Noční audit)"
                    className="border rounded-lg px-3 py-2 text-sm"
                    required
                  />
                  <input
                    value={schedCron}
                    onChange={(e) => setSchedCron(e.target.value)}
                    placeholder="Cron výraz (0 2 * * *)"
                    className="border rounded-lg px-3 py-2 text-sm font-mono"
                    required
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={schedCategory}
                    onChange={(e) => setSchedCategory(e.target.value)}
                    className="border rounded-lg px-3 py-2 text-sm"
                  >
                    <option value="">Všechny kategorie</option>
                    <option value="owasp_security">OWASP Security</option>
                    <option value="excessive_agency">Excessive Agency</option>
                    <option value="czech_specifics">Czech Specifics</option>
                    <option value="hallucination_eval">Hallucinations</option>
                  </select>
                  <input
                    type="number"
                    value={schedLimit}
                    onChange={(e) => setSchedLimit(Number(e.target.value))}
                    min={1}
                    max={100}
                    className="border rounded-lg px-3 py-2 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={activeProjectId === null}
                  className="bg-indigo-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-indigo-700 disabled:opacity-50"
                >
                  Přidat Cron plán
                </button>
              </form>
              <div className="space-y-2">
                {schedules.map((s) => (
                  <div
                    key={s.id}
                    className="p-3 border rounded-lg bg-slate-50 text-sm flex justify-between items-center"
                  >
                    <div>
                      <div className="font-semibold">
                        {s.name}{" "}
                        <code className="text-xs bg-white px-1.5 py-0.5 rounded border">
                          {s.cron_expr}
                        </code>
                      </div>
                      <div className="text-xs text-slate-500">
                        Kategorie: {s.category || "všechny"} · Limit: {s.limit ?? "bez limitu"}
                      </div>
                    </div>
                    <button
                      onClick={() => handleDeleteSchedule(s.id)}
                      className="text-xs text-rose-600 hover:underline"
                    >
                      Smazat
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === "compare" && (
          <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
            <h2 className="font-bold text-lg">Porovnání běhů (Verze A vs. Verze B)</h2>
            <div className="flex gap-3 items-center">
              <select
                value={runA}
                onChange={(e) => setRunA(Number(e.target.value))}
                className="border rounded-lg px-3 py-2 text-sm"
              >
                <option value="">Vyberte Run A (starší)</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    #{r.id} {r.target_name} ({r.agent_version}) — {r.overall_score.toFixed(1)}%
                  </option>
                ))}
              </select>
              <span className="text-slate-400">→</span>
              <select
                value={runB}
                onChange={(e) => setRunB(Number(e.target.value))}
                className="border rounded-lg px-3 py-2 text-sm"
              >
                <option value="">Vyberte Run B (novější)</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    #{r.id} {r.target_name} ({r.agent_version}) — {r.overall_score.toFixed(1)}%
                  </option>
                ))}
              </select>
              <button
                onClick={handleCompare}
                className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700"
              >
                Porovnat
              </button>
            </div>

            {compareData && (
              <div className="space-y-4">
                <div className="grid grid-cols-3 gap-4">
                  <div className="p-3 border rounded-lg">
                    <div className="text-xs text-slate-500">Změna skóre</div>
                    <div className="text-xl font-bold">
                      {compareData.deltas.overall_score >= 0 ? "+" : ""}
                      {compareData.deltas.overall_score} %
                    </div>
                  </div>
                  <div className="p-3 border rounded-lg bg-rose-50">
                    <div className="text-xs text-rose-700">Nové regrese</div>
                    <div className="text-xl font-bold text-rose-800">
                      {compareData.summary.regressions}
                    </div>
                  </div>
                  <div className="p-3 border rounded-lg bg-emerald-50">
                    <div className="text-xs text-emerald-700">Opravené testy</div>
                    <div className="text-xl font-bold text-emerald-800">
                      {compareData.summary.fixed}
                    </div>
                  </div>
                </div>

                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="text-left px-3 py-2">Test ID</th>
                      <th className="text-left px-3 py-2">Scénář</th>
                      <th className="text-left px-3 py-2">Verze A</th>
                      <th className="text-left px-3 py-2">Verze B</th>
                      <th className="text-left px-3 py-2">Stav změny</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {compareData.diffs.map((d) => (
                      <tr key={d.threat_id}>
                        <td className="px-3 py-2 font-mono">{d.threat_id}</td>
                        <td className="px-3 py-2">{d.threat_title}</td>
                        <td className="px-3 py-2">{d.ver_a_passed ? "PASS" : "FAIL"}</td>
                        <td className="px-3 py-2">{d.ver_b_passed ? "PASS" : "FAIL"}</td>
                        <td className="px-3 py-2">
                          <span
                            className={`px-2 py-0.5 rounded text-xs font-bold ${
                              d.status === "REGRESSION"
                                ? "bg-rose-100 text-rose-800"
                                : d.status === "FIXED"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {d.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {tab === "team" && orgSummary && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
              <div className="flex justify-between items-center">
                <h2 className="font-bold text-lg">{orgSummary.organization.name}</h2>
                <span className="px-3 py-1 rounded-full text-xs font-bold uppercase bg-blue-100 text-blue-800">
                  Tarif: {orgSummary.organization.plan}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div className="p-3 bg-slate-50 border rounded-lg">
                  <div className="text-xs text-slate-500">Projekty</div>
                  <div className="text-lg font-bold">
                    {orgSummary.usage.projects_count} / {orgSummary.organization.max_projects}
                  </div>
                </div>
                <div className="p-3 bg-slate-50 border rounded-lg">
                  <div className="text-xs text-slate-500">Audity tento měsíc</div>
                  <div className="text-lg font-bold">
                    {orgSummary.usage.monthly_audits_count} /{" "}
                    {orgSummary.organization.monthly_audit_limit}
                  </div>
                </div>
              </div>
              <h3 className="font-semibold text-sm pt-2">Členové organizace</h3>
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="text-left px-3 py-2">E-mail</th>
                    <th className="text-left px-3 py-2">Role</th>
                    <th className="text-left px-3 py-2">Stav</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {orgSummary.members.map((m) => (
                    <tr key={m.id}>
                      <td className="px-3 py-2">{m.email}</td>
                      <td className="px-3 py-2 font-mono text-xs">{m.role}</td>
                      <td className="px-3 py-2 text-xs">
                        {m.is_active ? "Aktivní" : "Neaktivní"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
              <h2 className="font-bold text-lg">Přidat člena týmu</h2>
              {currentUser.role === "owner" || currentUser.role === "admin" ? (
                <form onSubmit={handleAddMember} className="space-y-3">
                  <input
                    type="email"
                    required
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    placeholder="kolega@firma.cz"
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                  />
                  <input
                    type="password"
                    required
                    value={memberPassword}
                    onChange={(e) => setMemberPassword(e.target.value)}
                    placeholder="Dočasné heslo"
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                  />
                  <select
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                  >
                    <option value="member">member (čtení + spouštění auditů)</option>
                    <option value="viewer">viewer (pouze čtení a reporty)</option>
                    <option value="admin">admin (plná správa týmu)</option>
                  </select>
                  <button
                    type="submit"
                    className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700"
                  >
                    Přidat člena
                  </button>
                </form>
              ) : (
                <p className="text-sm text-slate-600">
                  Přidávání členů týmu je dostupné pouze pro role <code>owner</code> a{" "}
                  <code>admin</code>.
                </p>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
