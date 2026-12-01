const labels = {bm25: "BM25", dense: "Dense", hybrid: "Hybrid", rerank: "Hybrid + rerank", compare: "Compare all"};
const $ = (id) => document.getElementById(id);

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function link(text, url) {
  const anchor = node("a", text);
  anchor.href = url;
  return anchor;
}

function sourceLink(text, url) {
  const anchor = link(text, url);
  anchor.target = "_blank";
  anchor.rel = "noopener";
  return anchor;
}

async function getJSON(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || `HTTP ${response.status}`);
  }
  return response.json();
}

const ms = (value) => value < 1 ? value.toFixed(2) : value.toFixed(1);
const percent = (value) => value === null ? "—" : `${(value * 100).toFixed(1)}%`;

async function desk() {
  const config = await getJSON("/api/config");
  $("runtime").textContent = config.reader;
  if (!config.has_selector) $("answer-title").textContent = "Runbook match";
  const form = $("query-form");
  const mode = $("mode");
  const question = $("question");
  const asOf = $("as-of");
  const submit = $("run");
  const status = $("answer-status");
  const answer = $("answer");
  const ranking = $("ranking");
  const tabs = $("run-tabs");
  let running = false;
  let runs = {};
  let resultDate = null;
  const options = config.modes.length > 1 ? [...config.modes, "compare"] : config.modes;
  mode.replaceChildren(...options.map((value) => new Option(labels[value], value)));
  mode.value = config.default_mode;

  function render(selected) {
    const run = runs[selected];
    const modes = Object.keys(runs);
    tabs.replaceChildren(...(modes.length > 1 ? modes.map((value) => {
      const button = node("button", labels[value]);
      button.type = "button";
      button.setAttribute("aria-pressed", String(value === selected));
      button.addEventListener("click", () => {
        render(value);
        tabs.querySelector('[aria-pressed="true"]')?.focus();
      });
      return button;
    }) : []));
    const matchLabel = config.has_selector ? "Evidence found" : "Matching passage";
    status.textContent = run.evidence ? matchLabel : "Insufficient evidence";
    status.classList.toggle("notice", !run.evidence);
    const card = node("div", undefined, "evidence");
    if (run.evidence) {
      const evidence = run.evidence;
      const line = evidence.first_line === evidence.last_line
        ? `line ${evidence.first_line}` : `lines ${evidence.first_line}–${evidence.last_line}`;
      card.append(
        node("blockquote", evidence.quote),
        sourceLink(`${evidence.title} · ${evidence.section} ↗`, evidence.source_url),
        node("p", `Effective ${evidence.version} · ${line}`, "meta"),
      );
    } else {
      card.append(node("p", run.reason));
    }
    card.append(node("p", `${resultDate || "Latest versions"} · ${ms(run.retrieval_ms)} ms search · ${ms(run.total_ms)} ms total`, "meta"));
    answer.replaceChildren(card);

    $("ranking-count").textContent = run.results.length;
    ranking.replaceChildren(...run.results.map((passage, index) => {
      const row = node("div", undefined, `rank${passage.id === run.evidence?.id ? " chosen" : ""}`);
      const source = node("div");
      source.append(sourceLink(passage.section, passage.source_url), node("small", `${passage.title} · ${passage.version}`));
      row.append(node("span", String(index + 1).padStart(2, "0"), "index"), source, node("span", passage.score.toFixed(3), "score"));
      return row;
    }));
    if (!run.results.length) ranking.append(node("p", "No passages for this query and date.", "empty"));
  }

  async function search(event) {
    event.preventDefault();
    if (running) return;
    running = submit.disabled = true;
    status.classList.remove("notice");
    status.textContent = "Searching…";
    tabs.replaceChildren();
    answer.replaceChildren(node("p", "Checking the applicable runbook versions…", "empty"));
    ranking.replaceChildren();
    $("ranking-count").textContent = "—";
    try {
      const payload = {question: question.value, as_of: asOf.value || null, mode: mode.value};
      const response = await getJSON("/api/ask", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
      });
      runs = response.runs;
      resultDate = response.as_of;
      render(Object.keys(runs).at(-1));
    } catch (error) {
      status.textContent = "Request failed";
      status.classList.add("notice");
      answer.replaceChildren(node("p", error.message, "empty"));
    } finally {
      running = submit.disabled = false;
    }
  }

  form.addEventListener("submit", search);
  const backlog = "When checkout queue age stays high, what threshold and replica count apply?";
  const examples = {
    current: [backlog, ""], historic: [backlog, "2026-03-03"],
    missing: [
      config.has_selector
        ? "What is the escalation phone number for provider HTTP 429?"
        : "Where do I request a new company laptop?",
      "",
    ],
  };
  for (const button of document.querySelectorAll("[data-example]")) {
    button.addEventListener("click", () => {
      if (running) return;
      [question.value, asOf.value] = examples[button.dataset.example];
      form.requestSubmit();
    });
  }
}

function renderCases(report) {
  const panel = node("details", undefined, "panel cases");
  panel.append(node("summary", "Inspect cases where retrieval modes differ"));
  const modes = Object.keys(report.outcomes);
  let differences = 0;
  for (let i = 0; i < report.case_count; i++) {
    const rows = modes.map((name) => report.outcomes[name][i]);
    const {case: test} = rows[0];
    const first = rows.map((row) => row.rankings[0] ?? null);
    const selection = rows.map((row) => row.chosen);
    if (new Set(first).size === 1 && new Set(selection).size === 1) continue;
    differences++;
    const card = node("div", undefined, "case");
    card.append(node("strong", test.question), node("p",
      `${test.id} · ${test.group} · Expected ${test.relevant.join(", ") || "abstention"}`, "meta"));
    for (const [index, mode] of modes.entries()) {
      card.append(node("p", `${labels[mode]} · Rank 1: ${first[index] ?? "none"} · Answer: ${selection[index] ?? "abstained"}`, "meta"));
    }
    panel.append(card);
  }
  if (!differences) panel.append(node("p", "No differences in the recorded case set."));
  return panel;
}

async function benchmark() {
  const report = await getJSON("/api/benchmark");
  const container = $("report");
  const intro = node("div", undefined, "report-intro");
  for (const caption of [
    `${report.case_count} holdout questions`, `${report.documents} runbooks`,
    `${report.indexed_passages} indexed passages`, report.reader,
  ]) intro.append(node("span", caption, "pill"));

  const table = node("table");
  table.setAttribute("aria-label", "Holdout metrics for each retrieval mode");
  const modes = Object.keys(report.metrics);
  const head = node("thead");
  const headings = node("tr");
  for (const value of ["Metric", ...modes.map((mode) => labels[mode])]) {
    const cell = node("th", value);
    cell.scope = "col";
    headings.append(cell);
  }
  head.append(headings);
  const body = node("tbody");
  const metrics = [
    ["Recall@5", "recall_at_5", percent],
    ["MRR@5", "mrr_at_5", (v) => v === null ? "—" : v.toFixed(3)],
    ["Hit@1", "hit_at_1", percent],
    ["Correct answer¹", "answer_accuracy", percent],
    ["Citation relevance²", "citation_precision", percent],
    ["Exact citation integrity", "citation_integrity", percent],
    ["Abstention on unsupported questions", "unsupported_abstention", percent],
    ["Wrong-version citations", "wrong_version_count", String],
    ["Search p50 / p95", "retrieval", (_, row) => `${ms(row.retrieval_p50_ms)} / ${ms(row.retrieval_p95_ms)} ms`],
    ["End-to-end p50 / p95", "total", (_, row) => `${ms(row.total_p50_ms)} / ${ms(row.total_p95_ms)} ms`],
    ["Provider fees", "provider_fees_usd", (v) => `$${v.toFixed(2)}`],
  ];
  for (const [name, key, format] of metrics) {
    const row = node("tr");
    const title = node("th", name);
    title.scope = "row";
    row.append(title);
    for (const mode of modes) {
      const metric = report.metrics[mode];
      row.append(node("td", format(metric[key], metric)));
    }
    body.append(row);
  }
  table.append(head, body);
  const card = node("section", undefined, "panel table-wrap");
  card.append(table);
  const notes = node("p",
    "¹ Correct cited passage over answerable questions. ² Relevant passage over emitted citations. Warm sequential timings exclude model loading, indexing, and browser overhead. Local hardware and electricity are outside provider fees.",
    "benchmark-notes",
  );
  container.replaceChildren(intro, card, notes, renderCases(report));
}

const isDesk = document.body.dataset.view === "desk";
(isDesk ? desk() : benchmark()).catch((error) => {
  const target = isDesk ? $("answer") : $("report");
  target.replaceChildren(node("p", isDesk ? error.message : "No benchmark report is available. Run the holdout evaluation to create one.", "empty"));
  if (isDesk) $("runtime").textContent = "Connection unavailable";
});
