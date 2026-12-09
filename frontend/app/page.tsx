"use client";

import { useEffect, useState } from "react";
import {
  API_BASE,
  AuditRun,
  ClientProject,
  CompareResponse,
  CustomPolicy,
  TestCaseResultDetail,
  api,
} from "@/lib/api";

type Tab = "runs" | "projects" | "compare";

export default function DashboardPage() {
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

  // Politiky vybraného projektu
  const [activeProjectId, setActiveProjectId] = useState<number | null>(null);
  const [policies, setPolicies] = useState<CustomPolicy[]>([]);
  const [policyName, setPolicyName] = useState("");
  const [policyText, setPolicyText] = useState("");

  // Spuštění auditu
  const [auditVersion, setAuditVersion] = useState("v1.1");
  const [auditLimit, setAuditLimit] = useState(4);
  const [auditCategory, setAuditCategory] = useState("excessive_agency");

  // Porovnání regresí
  const [runA, setRunA] = useState<number | "">("");
  const [runB, setRunB] = useState<number | "">("");
  const [compareData, setCompareData] = useState<CompareResponse | null>(null);

  const loadAll = async () => {
    try {
      setError("");
      const [r, p] = await Promise.all([api.getRuns(), api.getProjects()]);
      setRuns(r);
      setProjects(p);
      if (r.length >= 2 && runA === "" && runB === "") {
        setRunA(r[1].id);
        setRunB(r[0].id);
      }
      if (p.length > 0 && activeProjectId === null) {
        setActiveProjectId(p[0].id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (activeProjectId !== null) {
      api.getPolicies(activeProjectId).then(setPolicies).catch(() => setPolicies([]));
    }
  }, [activeProjectId]);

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
    const created = await api.createProject({
      name: projName,
      target_url: projUrl,
      connector_type: projConn,
    });
    setProjName("");
    setActiveProjectId(created.id);
    setNotice(`Projekt "${created.name}" vytvořen.`);
    await loadAll();
  };

  const handleCreatePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (activeProjectId === null || !policyName.trim()) return;
    await api.createPolicy(activeProjectId, {
      name: policyName,
      policy_text: policyText,
    });
    setPolicyName("");
    setPolicyText("");
    setPolicies(await api.getPolicies(activeProjectId));
    setNotice("Firemní politika uložena.");
  };

  const handleTriggerAudit = async (project: ClientProject) => {
    await api.triggerAudit({
      project_id: project.id,
      target_name: project.name,
      target_url: project.target_url,
      connector_type: project.connector_type,
      agent_version: auditVersion,
      category: auditCategory || null,
      limit: auditLimit,
      attack_turns: 3,
    });
    setNotice(
      `Audit spuštěn na pozadí pro ${project.name} (${auditVersion}). Obnovte přehled za ~20s.`
    );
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
          {(["runs", "projects", "compare"] as Tab[]).map((t) => (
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
                  : "Porovnání verzí (Regrese)"}
            </button>
          ))}
          <button
            onClick={loadAll}
            className="px-3 py-2 rounded-lg text-sm bg-slate-800 hover:bg-slate-700 text-slate-200"
          >
            Obnovit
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
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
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
                  max={100}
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
                  <option value="czech_specifics">Czech Specifics</option>
                  <option value="hallucination_eval">Hallucinations</option>
                </select>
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
                      </div>
                    </div>
                    <button
                      onClick={() => handleTriggerAudit(p)}
                      className="bg-slate-900 text-white text-xs px-3 py-1.5 rounded-lg hover:bg-slate-700"
                    >
                      Spustit audit
                    </button>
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
      </main>
    </div>
  );
}
