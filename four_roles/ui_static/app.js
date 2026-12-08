/* Four roles UI: a viewer over the run directories plus a few deliberate actions.
   Vanilla JS, no build. Every API call carries the session token. The page polls; the files are the truth.
   Layout: sidebar of runs (buttons), a run header with facts and a "what to do now" line, a clickable
   stage track, tabs (Timeline / Evidence and approval / Files). The URL mirrors view, run and tab. */
"use strict";

const ROLES = ["SCOUT", "BUILDER", "QA", "REVIEWER"];
const VIEWS = ["runs", "new", "tickets", "doctor"];
const TABS = [["timeline", "Timeline"], ["approve", "Evidence and approval"], ["files", "Files"]];
const state = { token: null, overview: null, runs: [], current: null, run: null, view: "runs", tab: "timeline",
                attempt: null, attemptData: null, diff: null, qa: null, timer: null, newForm: null, resetArmed: false,
                deepLink: {}, lastRefresh: null };

/* ---------- small helpers ---------- */
function $(sel, root = document) { return root.querySelector(sel); }
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    if (k === "class") node.className = v; else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v); else node.setAttribute(k, v);
  }
  for (const c of children) if (c != null && c !== false) node.append(c.nodeType ? c : document.createTextNode(String(c)));
  return node;
}
function pill(text, kind, title) { return el("span", { class: `pill ${kind || ""}`, text, title }); }
function statusKind(status) {
  return { PASSED: "ok", AWAITING_HUMAN_APPROVAL: "info", IDLE: "idle", RUNNING: "warn", BLOCKED: "bad", FAILED: "bad" }[status] || "idle";
}
function outcomeKind(outcome) {
  return { PASSED: "ok", FAILED: "warn", BLOCKED: "bad", SCOPE_VIOLATION: "bad", INVALID_REPORT: "warn",
           INFRASTRUCTURE: "bad", CHECKS_PENDING: "warn", RUNNING: "warn", IDLE: "idle" }[outcome] || "idle";
}
function money(value) { return typeof value === "number" ? `$${value.toFixed(4)}` : "-"; }
function isScripted(run) { return run && run.provider === "scripted"; }

/* ---------- notices: errors stay until dismissed, confirmations fade ---------- */
function notice(text, kind) {
  const box = $("#notice"); box.textContent = "";
  if (!text) { box.className = "notice hidden"; return; }
  box.className = `notice ${kind || ""}`;
  box.append(el("span", { class: "notice-text", text }),
             el("button", { class: "dismiss", type: "button", "aria-label": "dismiss", text: "×", onclick: () => notice("") }));
  if (kind !== "error") setTimeout(() => { if ($(".notice-text", box)?.textContent === text) notice(""); }, 9000);
}

async function api(path, options = {}) {
  const headers = Object.assign({ "X-Four-Roles-Token": state.token }, options.headers || {});
  if (options.body !== undefined) { headers["Content-Type"] = "application/json"; options.body = JSON.stringify(options.body); }
  const response = await fetch(path, Object.assign({}, options, { headers }));
  const payload = response.headers.get("content-type")?.includes("json") ? await response.json() : {};
  if (!response.ok) throw new Error(payload.error || `${response.status} ${response.statusText}`);
  return payload;
}

/* ---------- token and URL state ---------- */
function loadToken() {
  const params = new URLSearchParams(location.search);
  state.deepLink = { view: params.get("view"), run: params.get("run"), tab: params.get("tab"), attempt: params.get("attempt") };
  if (params.get("token")) sessionStorage.setItem("four_roles_token", params.get("token"));
  state.token = sessionStorage.getItem("four_roles_token");
  syncUrl();
  return !!state.token;
}
function syncUrl() {
  // Keep view, run and tab in the address bar so refresh, back and sharing work. The token never stays in it.
  const params = new URLSearchParams();
  if (state.view !== "runs") params.set("view", state.view);
  if (state.current) {
    params.set("run", state.current);
    if (state.tab !== "timeline") params.set("tab", state.tab);
    if (state.tab === "timeline" && state.attempt) params.set("attempt", state.attempt);
  }
  const query = params.toString();
  history.replaceState({}, "", location.pathname + (query ? "?" + query : ""));
}

/* ---------- sidebar ---------- */
function legend() {
  return el("div", { class: "legend", "aria-label": "status colours" },
    pill("passed", "ok"), pill("awaiting you", "info"), pill("running", "warn"), pill("blocked", "bad"), pill("idle", "idle"));
}
function renderRunList() {
  const list = $("#run-list"); list.textContent = "";
  $("#run-count").textContent = state.runs.length ? `${state.runs.length}` : "none yet";
  for (const run of state.runs) {
    const active = run.run_id === state.current;
    const button = el("button", { class: `run-choice ${active ? "active" : ""}`, type: "button", "aria-current": active ? "true" : null,
                                  onclick: () => openRun(run.run_id) },
      el("div", { class: "run-line" }, el("span", { class: "id", text: run.run_id }), pill(run.status, statusKind(run.status)),
        run.job?.running ? pill("job running", "warn") : null, run.provider === "scripted" ? pill("scripted", "idle", "offline stand-ins, no model") : null),
      el("div", { class: "muted small", text: `${run.task || run.task_dir}${run.scenario ? " · " + run.scenario : ""}` }),
      el("div", { class: "muted small", text: `next ${run.next_role || "-"} · ${run.invocations} calls · ${run.repair_cycles} repairs${run.cost_usd ? " · " + money(run.cost_usd) : ""}` }));
    list.append(el("li", {}, button));
  }
}

/* ---------- empty state ---------- */
function emptyState() {
  const o = state.overview;
  return el("div", { class: "card empty" },
    el("h2", { text: "Four roles, one controller" }),
    el("p", {}, "A run copies a task's starting code into its own working copy. Then four Claude Code sessions take turns: ",
      el("strong", { text: "Scout" }), " investigates, ", el("strong", { text: "Builder" }), " changes only the files it owns, ",
      el("strong", { text: "QA" }), " writes tests that must fail on the original, and ", el("strong", { text: "Reviewer" }),
      " reads the measured evidence. Every stage is followed by checks the orchestrator runs in a sandbox. You approve the exact snapshot at the end."),
    el("p", { class: "muted", text: "Nothing spends usage until you press a run button. Scripted runs use offline stand-ins and are free." }),
    el("div", { class: "actions" },
      el("button", { class: "act primary", text: "New run", onclick: () => switchView("new") }),
      el("button", { class: "act", text: `Tickets${o?.tickets?.length ? " (" + o.tickets.length + ")" : ""}`, onclick: () => switchView("tickets") }),
      el("button", { class: "act", text: "Doctor", onclick: () => switchView("doctor") })),
    state.runs.length ? el("p", { class: "muted", text: "Or pick a run on the left." }) : null);
}

/* ---------- run header: facts, next step, stage track, actions, job strip ---------- */
function nextStep(run) {
  const s = run.state; const live = !isScripted(run);
  if (run.stranded) return "The orchestrator stopped in the middle of a stage. Recover interrupted stage discards that attempt's changes and returns the run to IDLE.";
  if (s.status === "RUNNING") return `${s.active_role || "A role"} is working. The job strip below shows the orchestrator's output; the timeline updates when the stage finishes.`;
  if (s.status === "IDLE") return `Next role: ${s.next_role}. Run all stages, or run the next stage alone to read one handoff at a time.${live ? " Live runs spend your subscription usage." : ""}`;
  if (s.status === "AWAITING_HUMAN_APPROVAL") {
    if (run.integrity !== "unchanged") return "Do not approve: the contract or the working copy changed after the checks ran, so the evidence no longer describes this code. Create a fresh run.";
    return "Open Evidence and approval. Read the diff and the QA tests, check the measured results, then paste the verified hash to approve.";
  }
  if (s.status === "PASSED") return "Approved. Write patch produces a git-applicable patch for the target; the UI never applies it for you.";
  if (s.status === "BLOCKED" && s.pending_checks) return "The checks could not run. Retry reruns only the checks on the kept edits.";
  if (s.status === "BLOCKED" && s.retryable) return "An infrastructure problem stopped the run. Fix the cause (see the reason), then Retry runs the role again.";
  if (s.status === "BLOCKED") return "Blocked for a reason that needs a human: read the reason and the timeline, then reset this run or create a fresh one.";
  if (s.status === "FAILED") return "The run failed: a repair limit was reached or a role gave up. Read the timeline; a fresh run is needed.";
  return "";
}

function factsGrid(run) {
  const s = run.state;
  const integrityKind = run.integrity === "unchanged" ? "ok" : run.integrity.startsWith("PROBLEM") ? "bad" : "warn";
  const dl = el("dl", { class: "kv facts" });
  const row = (k, ...v) => dl.append(el("dt", { text: k }), el("dd", {}, ...v));
  row("task", run.task.title, " ", el("span", { class: "muted", text: run.task_dir }));
  row("provider", run.provider, isScripted(run) ? " " : "", isScripted(run) ? pill("scripted demo: no model involved", "idle") : null);
  if (run.scenario) row("scenario", run.scenario);
  row("created", s.created || "-");
  row("budget", `${s.invocations}/${run.limits.max_invocations} calls · ${s.repair_cycles}/${run.limits.max_repair_cycles} repair cycles`);
  row("cost", isScripted(run) ? "none (offline)" : `${money(s.cost_usd)} reported by the CLI`);
  row("integrity", pill(run.integrity === "unchanged" ? "unchanged" : run.integrity.startsWith("PROBLEM") ? "PROBLEM" : "not checked", integrityKind),
      run.integrity === "unchanged" ? null : el("span", { class: "muted", text: " " + run.integrity }));
  return dl;
}

function stageTrack(run) {
  const s = run.state; const track = el("div", { class: "track", role: "list", "aria-label": "roles in order" });
  for (const role of ROLES) {
    const roleState = s.roles[role]; const attempts = s.attempts[role];
    const current = s.active_role === role || (!s.active_role && s.next_role === role && s.status === "IDLE");
    const latest = [...run.history].reverse().find(h => h.role === role);
    const button = el("button", { class: `stage ${current ? "current" : ""}`, type: "button", role: "listitem",
      "aria-current": current ? "step" : null, title: latest ? `open ${latest.attempt_dir}` : "no attempt yet",
      onclick: () => { if (latest) { state.tab = "timeline"; openAttempt(latest.attempt_dir.split("/").pop()); } else notice(`${role} has not run yet`, ""); } },
      el("div", { class: "name" }, role, current ? el("span", { class: "muted small", text: s.active_role === role ? "  active" : "  next" }) : null),
      el("div", {}, pill(roleState, outcomeKind(roleState)), " ", el("span", { class: "muted small", text: `${attempts} attempt${attempts === 1 ? "" : "s"}` })),
      el("div", { class: "muted small", text: `may change: ${run.roles[role].allowed_paths.join(", ") || "nothing"}` }));
    track.append(button);
  }
  return track;
}

function actionBar(run) {
  const s = run.state; const busy = !!run.job?.running; const ro = state.overview?.read_only;
  const can = (ok) => ok && !ro && !busy;
  const bar = el("div", { class: "actions" });
  bar.append(el("button", { class: "act primary", text: busy ? "running…" : "Run all stages", disabled: can(s.status === "IDLE") ? null : "", onclick: () => act("auto") }));
  bar.append(el("button", { class: "act", text: `Run next stage (${s.next_role || "-"})`, disabled: can(s.status === "IDLE") ? null : "", onclick: () => act("stage") }));
  bar.append(el("button", { class: "act", text: "Cancel job", disabled: busy && !ro ? null : "", onclick: () => act("cancel") }));
  const retryLabel = run.stranded ? "Recover interrupted stage" : s.pending_checks ? "Retry (rerun checks only)" : "Retry";
  bar.append(el("button", { class: "act", text: retryLabel, disabled: can((s.status === "BLOCKED" && s.retryable) || run.stranded) ? null : "", onclick: () => act("retry") }));
  bar.append(el("button", { class: "act", text: "Write patch", disabled: can(["AWAITING_HUMAN_APPROVAL", "PASSED"].includes(s.status)) ? null : "", onclick: () => act("patch") }));
  if (!state.resetArmed) {
    bar.append(el("button", { class: "act danger", text: "Reset (delete run)", disabled: !ro && !busy ? null : "", onclick: () => { state.resetArmed = true; renderRun(); } }));
  } else {
    const input = el("input", { class: "hash short", type: "text", placeholder: `type ${run.run_id} to confirm`, autocomplete: "off", spellcheck: "false" });
    bar.append(el("span", { class: "confirm" }, input,
      el("button", { class: "act danger", text: "Delete this run", onclick: () => resetRun(input.value.trim()) }),
      el("button", { class: "act", text: "Keep it", onclick: () => { state.resetArmed = false; renderRun(); } })));
    setTimeout(() => input.focus(), 0);
  }
  if (ro) bar.append(el("span", { class: "muted", text: "read-only UI: use the CLI for actions" }));
  return bar;
}

function jobStrip(run) {
  const job = run.job; if (!job) return null;
  const lines = job.lines || []; const last = lines.length ? lines[lines.length - 1] : "(no output yet)";
  const strip = el("div", { class: `jobstrip ${job.running ? "running" : job.exit_code === 0 ? "done" : "failed"}`, role: "status" },
    pill(job.running ? "job running" : `job exit ${job.exit_code}`, job.running ? "warn" : job.exit_code === 0 ? "ok" : "bad"),
    el("span", { class: "mono", text: `${job.kind} · ${job.seconds} s` }),
    el("span", { class: "mono last", text: last }),
    el("button", { class: "act small", text: "full output", onclick: () => { state.tab = "timeline"; renderRun(); $("#job-output")?.setAttribute("open", ""); $("#job-output")?.scrollIntoView({ block: "nearest" }); } }),
    job.running && !state.overview?.read_only ? el("button", { class: "act small danger", text: "cancel", onclick: () => act("cancel") }) : null);
  return strip;
}

/* ---------- evidence rendering ---------- */
function verificationTable(v) {
  if (!v) return el("p", { class: "muted", text: "no verification recorded for the current working copy" });
  const table = el("table", {}, el("tr", {}, el("th", { text: "check" }), el("th", { text: "kind" }), el("th", { text: "result" }), el("th", { text: "evidence" })));
  for (const c of v.checks) {
    let evidence = "";
    if (c.kind === "unittest" && c.counts) evidence = `${c.ast_count} on disk, ${c.counts.tests_run} ran, ${c.counts.failures} failed, ${c.counts.errors} errors, ${c.counts.skipped} skipped${c.reason ? " · " + c.reason : ""}`;
    if (c.kind === "acceptance" && c.cases) evidence = c.cases.map(x => `${x.name}: ${x.passed ? "ok" : "FAIL"}`).join(", ");
    if (c.kind === "command") evidence = `exit ${c.exit_code}`;
    if (c.name === "mutation") evidence = `QA tests fail on the original: ${c.qa_tests_fail_on_template}` + (evidence ? " · " + evidence : "");
    if (c.evidence_error) evidence = `evidence error: ${c.evidence_error}`;
    table.append(el("tr", {}, el("td", { text: c.name }), el("td", { text: c.kind }), el("td", {}, pill(c.passed ? "ok" : "FAIL", c.passed ? "ok" : "bad")), el("td", { text: evidence })));
    if (!c.passed && c.stderr_tail) table.append(el("tr", {}, el("td", { colspan: "4" }, el("pre", { text: c.stderr_tail }))));
  }
  return el("div", {}, el("div", { class: "muted", text: `snapshot ${v.snapshot.slice(0, 16)}… · ${v.passed ? "all checks passed" : "some checks failed"}` }), table);
}

function splitDiff(text) {
  // Split a unified diff into files. Headers are `diff --git` lines or `--- a` / `+++ b` pairs.
  const files = []; let file = null;
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const pairStart = line.startsWith("--- ") && (lines[i + 1] || "").startsWith("+++ ");
    if (line.startsWith("diff --git ") || (pairStart && (!file || file.hunks > 0))) {
      file = { path: "", header: [], lines: [], added: 0, removed: 0, hunks: 0 }; files.push(file);
    }
    if (!file) { file = { path: "", header: [], lines: [], added: 0, removed: 0, hunks: 0 }; files.push(file); }
    if (line.startsWith("+++ ") || line.startsWith("--- ") || line.startsWith("diff ") || line.startsWith("index ") ||
        line.startsWith("new file") || line.startsWith("deleted file") || line.startsWith("old mode") || line.startsWith("new mode") ||
        line.startsWith("Binary files") || line.startsWith("similarity") || line.startsWith("rename ")) {
      file.header.push(line);
      if (line.startsWith("+++ ") && !line.includes("/dev/null")) file.path = line.slice(4).replace(/^(work|b)\//, "").trim();
      else if (line.startsWith("--- ") && !file.path && !line.includes("/dev/null")) file.path = line.slice(4).replace(/^(original|a)\//, "").trim();
      continue;
    }
    if (line.startsWith("@@")) file.hunks += 1;
    else if (line.startsWith("+")) file.added += 1;
    else if (line.startsWith("-")) file.removed += 1;
    file.lines.push(line);
  }
  return files.filter(f => f.header.length || f.lines.some(l => l.trim()));
}
function colorLines(lines) {
  const pre = el("pre", { class: "diff" });
  for (const line of lines) {
    const cls = line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
    pre.append(el("span", { class: cls, text: line + "\n" }));
  }
  return pre;
}
function renderDiff(text) {
  if (!text) return el("p", { class: "muted", text: "(no changes against the original)" });
  const files = splitDiff(text);
  const added = files.reduce((n, f) => n + f.added, 0), removed = files.reduce((n, f) => n + f.removed, 0);
  const box = el("div", { class: "diffset" },
    el("div", { class: "muted", text: `${files.length} file${files.length === 1 ? "" : "s"} changed · +${added} −${removed}` }));
  for (const f of files) {
    // The --- / +++ path lines only repeat the file name; show the rest of the header (new file, mode, binary) when present.
    const extra = f.header.filter(l => !l.startsWith("--- ") && !l.startsWith("+++ ") && !l.startsWith("diff --git") && !l.startsWith("index "));
    const header = el("summary", { title: f.header.join("\n") }, el("span", { class: "mono", text: f.path || "(unnamed)" }), " ",
      el("span", { class: "counts" }, el("span", { class: "plus", text: `+${f.added}` }), " ", el("span", { class: "minus", text: `−${f.removed}` })),
      extra.length ? el("span", { class: "muted small", text: extra.join(" · ") }) : null);
    box.append(el("details", { class: "difffile", open: "" }, header, colorLines(f.lines)));
  }
  return box;
}

function reportView(report) {
  if (!report) return el("p", { class: "muted", text: "no report" });
  const box = el("div", { class: "report" }, pill(report.outcome, outcomeKind(report.outcome)), " ", el("span", { text: report.summary || "" }));
  if (report.repair_target && report.repair_target !== "NONE") box.append(el("div", {}, pill(`repair → ${report.repair_target}`, "warn")));
  for (const [label, items] of [["findings", report.findings], ["evidence", report.evidence], ["blocking issues", report.blocking_issues]])
    if (items?.length) box.append(el("div", {}, el("strong", { text: label }), el("ul", { class: "plain" }, ...items.map(t => el("li", { text: t })))));
  if (report.changed_files?.length) box.append(el("div", { class: "muted small", text: `declared changes: ${report.changed_files.join(", ")}` }));
  box.append(el("details", {}, el("summary", { text: "raw report JSON" }), el("pre", { text: JSON.stringify(report, null, 2) })));
  return box;
}

/* ---------- tabs ---------- */
function timelineTab(run) {
  const list = el("ol", { class: "history plain" });
  if (!run.history.length) list.append(el("li", { class: "muted", text: "no attempts yet" }));
  for (const h of run.history) {
    const name = h.attempt_dir.split("/").pop(); const open = state.attempt === name;
    const checks = h.verification ? pill(`checks ${h.verification.passed ? "passed" : "failed"}`, h.verification.passed ? "ok" : "bad", "measured by the orchestrator after this attempt")
                                  : pill("checks not run", "idle", "no checks follow this stage, or the attempt ended before them");
    const item = el("li", { class: open ? "open" : "" },
      el("div", { class: "attempt-line" },
        el("span", { class: "meta", text: h.attempt_dir }), pill(h.outcome, outcomeKind(h.outcome), "orchestrator outcome"),
        h.report_outcome ? pill(`report ${h.report_outcome}`, outcomeKind(h.report_outcome), "what the role itself claimed") : pill("no report", "idle"),
        checks, h.repair_target && h.repair_target !== "NONE" ? pill(`repair → ${h.repair_target}`, "warn") : null,
        h.runtime.num_turns != null ? el("span", { class: "muted small", text: `${h.runtime.num_turns} turns · ${h.runtime.seconds ?? "?"} s · ${money(h.runtime.total_cost_usd)}` }) : null),
      el("div", { text: h.summary || "" }),
      h.changed_files.length ? el("div", { class: "muted small", text: `changed: ${h.changed_files.join(", ")}` }) : null,
      h.scope_violations.length ? el("div", { class: "muted small", text: `out of scope: ${h.scope_violations.join(", ")}` }) : null,
      h.hook_denials.length ? el("div", { class: "muted small", text: `hook denied ${h.hook_denials.length} write(s)` }) : null,
      h.notes.length ? el("div", { class: "muted small", text: `notes: ${h.notes.join(" | ")}` }) : null,
      el("button", { class: "act small", text: open ? "close attempt" : "open attempt", "aria-expanded": open ? "true" : "false",
                     onclick: () => open ? closeAttempt() : openAttempt(name) }),
      open && state.attemptData ? attemptView(state.attemptData) : open ? el("p", { class: "muted", text: "loading…" }) : null);
    list.append(item);
  }
  const card = el("div", { class: "card" }, el("h3", { text: "Attempts, in order" }),
    el("p", { class: "muted small", text: "Three things per attempt: what the orchestrator concluded, what the role claimed, and what the checks measured." }), list);
  if (run.job) card.append(el("details", { id: "job-output", open: run.job.running ? "" : null },
    el("summary", { text: `orchestrator job: ${run.job.kind} · ${run.job.running ? "running" : "exit " + run.job.exit_code} · ${run.job.seconds} s` }),
    el("pre", { text: run.job.lines.join("\n") || "(no output yet)" })));
  return card;
}

function attemptView(a) {
  const box = el("div", { class: "card inner" }, el("h3", { text: `Attempt ${a.name}` }));
  if (a.packet) box.append(el("details", {}, el("summary", { text: "what this role received (packet)" }), el("pre", { text: JSON.stringify(a.packet, null, 2) })));
  box.append(el("h4", { text: "What it returned" }), reportView(a.report));
  if (a.handoff) {
    const h = a.handoff;
    box.append(el("h4", { text: "What the orchestrator measured" }),
      el("dl", { class: "kv" }, el("dt", { text: "outcome" }), el("dd", {}, pill(h.outcome, outcomeKind(h.outcome))),
        el("dt", { text: "observed changes" }), el("dd", { text: h.changed_files.join(", ") || "-" }),
        el("dt", { text: "declared changes" }), el("dd", { text: (h.report?.changed_files || []).join(", ") || "-" }),
        el("dt", { text: "scope violations" }), el("dd", { text: h.scope_violations.join(", ") || "-" }),
        el("dt", { text: "reverted" }), el("dd", { text: h.reverted.join(", ") || "-" }),
        el("dt", { text: "report source" }), el("dd", { text: h.runtime?.structured_output_source || h.runtime?.real_model_request || "-" })));
    if (h.verification) box.append(verificationTable(h.verification));
    if (h.tripwire?.length) box.append(el("div", {}, el("strong", { text: "constructs worth a second look" }), el("ul", { class: "plain" }, ...h.tripwire.map(t => el("li", { text: t })))));
    const denials = (h.runtime?.hook_decisions || []).filter(d => d.decision === "deny");
    if (denials.length) box.append(el("div", {}, el("strong", { text: "writes denied by the ownership hook" }), el("ul", { class: "plain" }, ...denials.map(d => el("li", { text: `${d.tool} ${d.path}: ${d.reason}` })))));
  }
  const files = el("div", { class: "actions" });
  for (const f of a.files) files.append(el("button", { class: "act small", text: `${f.path} (${f.bytes} B)`, onclick: () => showFile(`attempts/${a.name}/${f.path}`, `#file-view-${a.name}`) }));
  box.append(el("h4", { text: "Files" }), files, el("div", { id: `file-view-${a.name}` }));
  return box;
}

function approveTab(run) {
  const s = run.state; const card = el("div", {});
  card.append(el("div", { class: "card" }, el("h3", { text: "Requirements" }), el("ul", { class: "plain" }, ...run.task.requirements.map(r => el("li", { text: r }))),
    el("div", { class: "muted small", text: `acceptance cases: ${run.task.acceptance_cases.join(", ")} · expected to fail at the start: ${run.task.expected_initial_failures.join(", ")}` })));
  card.append(el("div", { class: "card" }, el("h3", { text: "Diff of the working copy against the original" }), state.diff == null ? el("p", { class: "muted", text: "loading…" }) : renderDiff(state.diff)));
  const qa = el("div", { class: "card" }, el("h3", { text: `QA tests${state.qa?.folder ? " (" + state.qa.folder + "/)" : ""}` }));
  if (!state.qa) qa.append(el("p", { class: "muted", text: "loading…" }));
  else if (!state.qa.files.length) qa.append(el("p", { class: "muted", text: "none yet" }));
  else for (const f of state.qa.files) qa.append(el("details", { open: "" }, el("summary", { text: f.path }), el("pre", { text: f.text })));
  card.append(qa);
  card.append(el("div", { class: "card" }, el("h3", { text: "Observed verification of this exact working copy" }), verificationTable(run.verification)));
  const reviews = run.history.filter(h => h.role === "REVIEWER" && ["PASSED", "FAILED"].includes(h.outcome));
  const last = reviews[reviews.length - 1];
  card.append(el("div", { class: "card" }, el("h3", { text: "Latest review" }), el("p", { class: "muted small", text: "The reviewer's opinion, placed after the measured checks. It is not evidence." }),
    last ? el("div", {}, pill(last.report_outcome, outcomeKind(last.report_outcome)), " ", el("span", { text: last.summary }),
      el("div", {}, el("strong", { text: "findings" }), el("ul", { class: "plain" }, ...(last.findings.length ? last.findings : ["none"]).map(f => el("li", { text: f })))),
      el("div", {}, el("strong", { text: "evidence" }), el("ul", { class: "plain" }, ...last.evidence.map(f => el("li", { text: f }))))) : el("p", { class: "muted", text: "no review yet" })));
  const approve = el("div", { class: "card approval" }, el("h3", { text: "Approval" }));
  if (isScripted(run)) approve.append(el("p", {}, pill("scripted demo", "idle"), " No model wrote or reviewed this code; offline stand-ins applied the task's reference solution. The checks above are real, the authorship is not."));
  if (s.status === "AWAITING_HUMAN_APPROVAL" && run.integrity !== "unchanged") {
    approve.append(el("p", {}, pill("do not approve", "bad"), ` ${run.integrity}. The evidence above no longer describes the working copy; the engine would refuse too.`));
  } else if (s.status === "AWAITING_HUMAN_APPROVAL") {
    const input = el("input", { class: "hash", type: "text", placeholder: "paste the verified snapshot hash", autocomplete: "off", spellcheck: "false", "aria-label": "verified snapshot hash" });
    approve.append(el("p", {}, "Verified snapshot: ", el("code", { text: s.verified_snapshot }), " ",
      el("button", { class: "act small", text: "copy", onclick: () => navigator.clipboard?.writeText(s.verified_snapshot) })),
      el("p", { class: "muted small", text: "Approval is bound to this exact working copy. Paste the hash; it is never filled in for you." }),
      input, el("div", { class: "actions" }, el("button", { class: "act primary", text: "Approve this snapshot", disabled: state.overview?.read_only ? "" : null,
        onclick: () => act("approve", { snapshot: input.value.trim() }) })));
  } else if (s.status === "PASSED") {
    approve.append(el("p", {}, pill("approved", "ok"), ` at ${s.approval?.time} · snapshot ${s.approval?.snapshot?.slice(0, 16)}…${s.approval?.scripted_demo ? " · scripted demo, no model was involved" : ""}`));
  } else approve.append(el("p", { class: "muted", text: `Run is ${s.status}; nothing to approve.` }));
  if (run.patches.length) approve.append(el("p", {}, "patch files: ", ...run.patches.map(p => el("button", { class: "act small", text: p, onclick: () => showFile(p, "#patch-view") })), el("div", { id: "patch-view" })));
  card.append(approve);
  return card;
}

function filesTab(run) {
  const card = el("div", { class: "card" }, el("h3", { text: "Run files" }), el("p", { class: "muted small", text: "state.json, config.json, initial.json, attempt files, the working copy and the original are readable here; nothing is writable." }));
  const bar = el("div", { class: "actions" });
  for (const f of ["state.json", "config.json", "initial.json", ...run.patches]) bar.append(el("button", { class: "act small", text: f, onclick: () => showFile(f, "#file-view") }));
  card.append(bar, el("div", { id: "file-view" }));
  return card;
}

async function showFile(path, targetSel) {
  try {
    const data = await api(`/api/runs/${encodeURIComponent(state.current)}/file?path=${encodeURIComponent(path)}`);
    const target = $(targetSel) || $("#file-view");
    if (target) { target.textContent = ""; target.append(el("div", { class: "muted small", text: `${data.path} · ${data.bytes} bytes` }), path.endsWith(".patch") || path.endsWith(".diff") ? renderDiff(data.text) : el("pre", { text: data.text })); }
  } catch (error) { notice(error.message, "error"); }
}

/* ---------- run view ---------- */
function tabBar() {
  const bar = el("div", { class: "tabs", role: "tablist", "aria-label": "run details" });
  const buttons = TABS.map(([key, label]) => el("button", { role: "tab", id: `tab-${key}`, "aria-selected": state.tab === key ? "true" : "false",
    "aria-controls": "tabpanel", tabindex: state.tab === key ? "0" : "-1", class: state.tab === key ? "active" : "", text: label,
    onclick: () => selectTab(key) }));
  buttons.forEach((b, i) => b.addEventListener("keydown", (e) => {
    const next = { ArrowRight: (i + 1) % buttons.length, ArrowLeft: (i + buttons.length - 1) % buttons.length, Home: 0, End: buttons.length - 1 }[e.key];
    if (next !== undefined) { e.preventDefault(); selectTab(TABS[next][0]); $(`#tab-${TABS[next][0]}`)?.focus(); }
  }));
  bar.append(...buttons);
  return bar;
}
function selectTab(key) { state.tab = key; syncUrl(); renderRun(); if (key === "approve") loadEvidence(); }

function renderRun() {
  const run = state.run; const view = $("#view"); view.textContent = "";
  if (!run) { view.append(emptyState()); return; }
  const s = run.state;
  view.append(el("div", { class: "card runhead" },
    el("h2", {}, el("span", { class: "id", text: run.run_id }), " ", pill(s.status, statusKind(s.status)),
      s.retryable ? pill("retryable", "warn") : null, run.stranded ? pill("interrupted", "warn") : null, run.scenario ? pill(`scenario ${run.scenario}`, "info") : null),
    factsGrid(run),
    el("p", { class: "reason" }, el("span", { class: "muted", text: "reason: " }), s.reason),
    el("p", { class: "next" }, el("strong", { text: "What to do now: " }), nextStep(run)),
    stageTrack(run), actionBar(run), jobStrip(run)));
  view.append(tabBar());
  const panel = el("div", { id: "tabpanel", role: "tabpanel", "aria-labelledby": `tab-${state.tab}` });
  panel.append(state.tab === "timeline" ? timelineTab(run) : state.tab === "approve" ? approveTab(run) : filesTab(run));
  view.append(panel);
}

/* ---------- other views ---------- */
function renderNewForm() {
  const o = state.overview; const view = $("#view"); view.textContent = "";
  const f = state.newForm || (state.newForm = { profile: o.profiles.includes("greeting.json") ? "greeting.json" : o.profiles[0], task: "", scripted: true, scenario: "", run_id: "", confirm_live: "" });
  const taskOptions = [el("option", { value: "", text: "(the profile's own task)" }), ...o.tasks.map(t => el("option", { value: t.dir, text: `${t.dir} · ${t.title}` }))];
  const effectiveTask = f.task || o.profile_tasks?.[f.profile] || "";
  const selectedTask = o.tasks.find(t => t.dir === effectiveTask);
  const scenarioOptions = [el("option", { value: "", text: "(none: the reference path)" }), ...Object.entries(selectedTask?.scenarios || {}).map(([k, d]) => el("option", { value: k, text: `${k} · ${d}` }))];
  const form = el("form", { class: "grid", onsubmit: async (e) => { e.preventDefault(); try { const r = await api("/api/runs", { method: "POST", body: f }); notice(`created run ${r.run_id}`, "ok"); state.newForm = null; await refresh(); openRun(r.run_id); } catch (error) { notice(error.message, "error"); } } },
    el("h3", { class: "span", text: "What to run" }),
    el("label", { text: "profile", for: "f-profile" }), el("select", { id: "f-profile", onchange: (e) => { f.profile = e.target.value; f.scenario = ""; renderNewForm(); } }, ...o.profiles.map(p => el("option", { value: p, text: p, selected: p === f.profile ? "" : null }))),
    el("label", { text: "task (contract)", for: "f-task" }), el("select", { id: "f-task", onchange: (e) => { f.task = e.target.value; f.scenario = ""; renderNewForm(); } }, ...taskOptions.map(opt => { if (opt.value === f.task) opt.selected = true; if (!f.task && opt.value === "") opt.textContent = `(the profile's own task: ${effectiveTask || "?"})`; return opt; })),
    el("label", { text: "run id", for: "f-id" }), el("input", { id: "f-id", type: "text", value: f.run_id, placeholder: "optional; letters, digits, - and _", oninput: (e) => { f.run_id = e.target.value; } }),
    el("h3", { class: "span", text: "How to run it" }),
    el("label", { text: "provider" }), el("div", {}, el("label", { class: "inline" }, el("input", { type: "checkbox", checked: f.scripted ? "" : null, onchange: (e) => { f.scripted = e.target.checked; f.confirm_live = ""; renderNewForm(); } }), " scripted roles (offline, free)")),
    el("label", { text: "scenario", for: "f-scenario" }), el("select", { id: "f-scenario", disabled: f.scripted && selectedTask ? null : "", onchange: (e) => { f.scenario = e.target.value; } }, ...scenarioOptions.map(opt => { if (opt.value === f.scenario) opt.selected = true; return opt; })),
    el("label", {}), el("div", {}, f.scripted ? el("span", { class: "muted", text: "Scripted roles apply the task's reference solution; no model is called. Pick a scenario to watch a fault being caught." }) :
      el("div", {}, el("p", { text: o.live_cost_note }), el("label", { class: "inline" }, `Type ${o.live_confirmation} to confirm: `, el("input", { type: "text", autocomplete: "off", value: f.confirm_live || "", oninput: (e) => { f.confirm_live = e.target.value.trim(); } })))),
    el("label", {}), el("div", { class: "actions" }, el("button", { class: "act primary", type: "submit", text: "Create run", disabled: o.read_only ? "" : null })));
  view.append(el("div", { class: "card" }, el("h2", { text: "New run" }), el("p", { class: "muted", text: "A run copies the task's starting code into its own working copy. Nothing runs until you start it." }), form));
  if (selectedTask) view.append(el("div", { class: "card" }, el("h3", { text: selectedTask.title }), el("p", { text: selectedTask.notes || "" }), el("div", { class: "muted small", text: `source: ${selectedTask.source ? selectedTask.source.kind + " " + selectedTask.source.path : "template"}` })));
}

function renderTickets() {
  const o = state.overview; const view = $("#view"); view.textContent = "";
  if (!o.tickets.length) { view.append(el("div", { class: "card" }, el("p", { class: "muted", text: "no demo/tickets directory in this project" }))); return; }
  view.append(el("p", { class: "muted", text: "Each ticket is a Markdown file in the demo project. Tickets with a contract map to a task directory; runs created from that contract are listed under it." }));
  for (const t of o.tickets) {
    const runs = state.runs.filter(r => r.task_dir === t.contract);
    const card = el("div", { class: "card" }, el("h3", {}, t.title, " ", pill(t.has_contract ? "has contract" : "no contract", t.has_contract ? "ok" : "warn")),
      el("details", {}, el("summary", { text: t.file }), el("pre", { text: t.text })));
    if (t.has_contract) {
      card.append(el("div", { class: "actions" }, el("button", { class: "act primary", text: "New run from this ticket (offline)", onclick: () => { state.newForm = { profile: "demo.json", task: t.contract, scripted: true, scenario: "", run_id: "", confirm_live: "" }; switchView("new"); } })));
      const list = el("div", { class: "ticket-runs" });
      if (!runs.length) list.append(el("span", { class: "muted small", text: "no runs yet" }));
      for (const r of runs) list.append(el("button", { class: "act small", onclick: () => openRun(r.run_id) }, el("span", { class: "id", text: r.run_id }), " ", pill(r.status, statusKind(r.status))));
      card.append(el("div", {}, el("strong", { class: "small", text: `runs from this ticket (${runs.length}) ` }), list));
    } else card.append(el("p", { class: "muted", text: "No contract: there is nothing observable to check, so the workflow stops here on purpose." }));
    view.append(card);
  }
}

function doctorChecklist(result) {
  const rows = el("dl", { class: "kv checklist" });
  const row = (label, ok, text) => rows.append(el("dt", { text: label }), el("dd", {}, pill(ok === null ? "n/a" : ok ? "ok" : "problem", ok === null ? "idle" : ok ? "ok" : "bad"), " ", text));
  row("readiness", result.readiness !== "BLOCKED", result.readiness || "-");
  row("sandbox", !String(result.sandbox || "").startsWith("BLOCKED"), String(result.sandbox || "-"));
  row("provider", true, `${result.provider} · ${result.task}`);
  const c = result.claude;
  if (c) {
    row("claude installed", !!c.installed, c.installed ? `version ${c.version}` : "not found on PATH");
    if (c.error) row("claude", false, c.error);
    row("logged in", !!c.logged_in, c.logged_in ? `auth ${c.auth_method}` : "run `claude auth login` yourself");
    row("required flags", !(c.missing_flags || []).length, (c.missing_flags || []).length ? `missing: ${c.missing_flags.join(", ")}` : "all present");
  } else row("claude", null, "not checked for scripted runs");
  for (const issue of result.blocking_issues || []) row("blocking", false, issue);
  return el("div", {}, rows, el("p", { class: "muted small", text: result.note || "" }), el("details", {}, el("summary", { text: "raw JSON" }), el("pre", { text: JSON.stringify(result, null, 2) })));
}
function renderDoctor() {
  const view = $("#view"); view.textContent = "";
  const out = el("div", {}, el("p", { class: "muted", text: "(not run yet)" }));
  const run = async (scripted) => { out.textContent = "running…"; try { const result = await api("/api/doctor", { method: "POST", body: { profile: state.newForm?.profile || "greeting.json", scripted } }); out.textContent = ""; out.append(doctorChecklist(result)); } catch (e) { out.textContent = e.message; } };
  view.append(el("div", { class: "card" }, el("h2", { text: "Doctor" }), el("p", { class: "muted", text: "Local prerequisites only. The Claude check runs version, login and help commands; it makes no model request." }),
    el("div", { class: "actions" }, el("button", { class: "act", text: "Check for scripted runs", onclick: () => run(true), disabled: state.overview?.read_only ? "" : null }), el("button", { class: "act primary", text: "Check for live runs", onclick: () => run(false), disabled: state.overview?.read_only ? "" : null })), out));
}

/* ---------- actions ---------- */
async function act(action, body = {}) {
  if (!state.current) return;
  try {
    const result = await api(`/api/runs/${encodeURIComponent(state.current)}/${action}`, { method: "POST", body });
    if (action === "patch") notice(`wrote ${result.path}\n${result.commands.join("\n")}`, "ok");
    else if (action === "approve") notice(`run is now ${result.status}`, "ok");
    else notice(`${action}: ok`, "ok");
    await refresh();
  } catch (error) { notice(error.message, "error"); await refresh(); }
}
async function resetRun(typed) {
  const id = state.current;
  try { await api(`/api/runs/${encodeURIComponent(id)}/reset`, { method: "POST", body: { confirm: typed } }); notice(`deleted ${id}`, "ok"); state.resetArmed = false; state.current = null; state.run = null; await refresh(); switchView("runs"); }
  catch (error) { notice(error.message, "error"); }
}

/* ---------- loading ---------- */
async function loadEvidence() {
  if (!state.current) return;
  try { const [d, q] = await Promise.all([api(`/api/runs/${encodeURIComponent(state.current)}/diff`), api(`/api/runs/${encodeURIComponent(state.current)}/qa-tests`)]); state.diff = d.diff; state.qa = q; if (state.view === "runs" && state.tab === "approve") renderRun(); }
  catch (error) { notice(error.message, "error"); }
}
async function openAttempt(name) {
  try { state.attempt = name; state.attemptData = null; syncUrl(); renderRun(); state.attemptData = await api(`/api/runs/${encodeURIComponent(state.current)}/attempts/${encodeURIComponent(name)}`); renderRun(); $(".history li.open")?.scrollIntoView({ block: "nearest" }); }
  catch (error) { state.attempt = null; syncUrl(); notice(error.message, "error"); renderRun(); }
}
function closeAttempt() { state.attempt = null; state.attemptData = null; syncUrl(); renderRun(); }
async function openRun(id) {
  state.current = id; state.attempt = null; state.attemptData = null; state.diff = null; state.qa = null; state.tab = "timeline"; state.resetArmed = false;
  switchView("runs"); await refresh();
}
async function refresh() {
  try {
    state.runs = await api("/api/runs"); renderRunList();
    if (state.current && state.view === "runs") {
      const run = await api(`/api/runs/${encodeURIComponent(state.current)}`);
      const changed = JSON.stringify(run.state) !== JSON.stringify(state.run?.state) || run.job?.lines?.length !== state.run?.job?.lines?.length
                      || run.integrity !== state.run?.integrity || run.job?.running !== state.run?.job?.running;
      state.run = run;
      if (changed || !$("#view").children.length) renderRun();
      if (changed && state.tab === "approve") loadEvidence();
    } else if (state.view === "runs" && !$("#view").children.length) renderRun();
    if (state.view === "tickets") renderTickets();
  } catch (error) { notice(error.message, "error"); }
  state.lastRefresh = new Date();
  $("#clock").textContent = `updated ${state.lastRefresh.toLocaleTimeString()}`;
  const busy = state.runs.some(r => r.job?.running || r.status === "RUNNING");
  $("#poll").textContent = busy ? "live · every 1.5 s" : "polling every 5 s";
  clearTimeout(state.timer); state.timer = setTimeout(refresh, busy ? 1500 : 5000);
}
function switchView(view) {
  state.view = view; syncUrl();
  for (const b of document.querySelectorAll("nav .nav")) { b.classList.toggle("active", b.dataset.view === view); if (b.dataset.view === view) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); }
  if (view === "runs") renderRun();
  if (view === "new") renderNewForm(); if (view === "tickets") renderTickets(); if (view === "doctor") renderDoctor();
}

/* ---------- boot ---------- */
(async function boot() {
  if (!loadToken()) { $("#view").append($("#tpl-token-missing").content.cloneNode(true)); return; }
  for (const b of document.querySelectorAll("nav .nav")) b.addEventListener("click", () => switchView(b.dataset.view));
  try { state.overview = await api("/api/overview"); } catch (error) { notice(error.message, "error"); $("#view").append($("#tpl-token-missing").content.cloneNode(true)); return; }
  $("#mode").textContent = state.overview.read_only ? "read-only" : "actions enabled"; $("#mode").className = `pill ${state.overview.read_only ? "warn" : "ok"}`;
  $("#legend").append(legend());
  const link = state.deepLink;
  if (link.run) {
    await refresh();
    await openRun(link.run);
    if (["timeline", "approve", "files"].includes(link.tab)) { state.tab = link.tab; syncUrl(); renderRun(); if (state.tab === "approve") loadEvidence(); }
    if (link.attempt && state.tab === "timeline" && /^[A-Za-z0-9_-]+$/.test(link.attempt)) await openAttempt(link.attempt);
  } else {
    switchView(VIEWS.includes(link.view) ? link.view : "runs");
    await refresh();
  }
})();
