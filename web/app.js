"use strict";

const $ = (id) => document.getElementById(id);
const state = { data: null, threshold: 7 };
const percent = (value) => Number.isFinite(value) ? `${(100 * value).toFixed(1).replace(".", ",")} %` : "—";
const ratio = (a, b) => b ? a / b : NaN;
const number = (value, digits = 2) => Number(value).toLocaleString("fr-FR", { maximumFractionDigits: digits });

function classify(results, threshold, positiveLabel, scoreField) {
  const c = { tp: 0, fp: 0, tn: 0, fn: 0 };
  results.forEach((row) => {
    const real = row.label === positiveLabel;
    const detected = row[scoreField] >= threshold;
    if (real && detected) c.tp++; else if (!real && detected) c.fp++; else if (!real) c.tn++; else c.fn++;
  });
  return c;
}

function setScore(name, value) {
  $(name).textContent = percent(value);
  $(`${name}-bar`).style.width = `${Number.isFinite(value) ? value * 100 : 0}%`;
}

function comparisonSummary(decisions, prefix) {
  const summary = { tp: 0, fp: 0, tn: 0, fn: 0 };
  decisions.forEach((row) => {
    const detected = row[`${prefix}_detected`];
    if (row.real_positive && detected) summary.tp++; else if (!row.real_positive && detected) summary.fp++; else if (!row.real_positive) summary.tn++; else summary.fn++;
  });
  return summary;
}

function renderMethodSummary(prefix, decisions) {
  const summary = comparisonSummary(decisions, prefix);
  const systems = decisions.length;
  const correct = summary.tp + summary.tn;
  $(`${prefix}-systems`).textContent = systems;
  $(`${prefix}-real-planets`).textContent = `${summary.tp + summary.fn} positifs réels`;
  $(`${prefix}-true-positive`).textContent = summary.tp;
  $(`${prefix}-false-positive`).textContent = summary.fp;
  $(`${prefix}-false-negative`).textContent = summary.fn;
  $(`${prefix}-accuracy-count`).textContent = correct;
  $(`${prefix}-accuracy-rate`).textContent = `${percent(ratio(correct, systems))} du total`;
}

function withCalibratedThreshold(decisions, comparison, threshold) {
  return decisions.map((row) => {
    const projectScore = row.project_score / comparison.project_threshold;
    const officialScore = row.official_score / comparison.official_threshold;
    const projectDetected = projectScore >= threshold;
    const officialDetected = officialScore >= threshold;
    return {
      ...row,
      project_normalized_score: projectScore,
      official_normalized_score: officialScore,
      project_detected: projectDetected,
      official_detected: officialDetected,
      project_correct: projectDetected === row.real_positive,
      official_correct: officialDetected === row.real_positive,
    };
  });
}

function renderTable(results, positiveLabel, comparison) {
  const decisions = new Map((comparison?.decisions || []).map((row) => [String(row.kepid), row]));
  const top = [...results]
    .filter((row) => decisions.has(String(row.kepid)))
    .sort((a, b) => Number(a.kepid) - Number(b.kepid));
  const methodCells = (decision, prefix) => `
    <td class="mono comparison-group">${number(decision[`${prefix}_normalized_score`], 3)}</td>
    <td class="mono">${number(decision[`${prefix}_period`], 3)} j</td>
    <td class="mono">${number(decision[`${prefix}_duration`], 3)} j</td>
    <td><span class="badge ${decision[`${prefix}_correct`] ? "good" : "bad"}">${decision[`${prefix}_detected`] ? "Positif" : "Négatif"}</span></td>`;
  $("results-body").innerHTML = top.map((row) => {
    const decision = decisions.get(String(row.kepid));
    return `<tr>
      <td class="mono">KIC ${row.kepid ?? String(row.row + 1).padStart(4, "0")}</td>
      <td><span class="badge neutral">${row.label === positiveLabel ? "Positif" : "Négatif"}</span></td>
      ${methodCells(decision, "project")}
      ${methodCells(decision, "official")}
    </tr>`;
  }).join("");
}

function drawChart(results, threshold, positiveLabel, scoreField) {
  const canvas = $("snr-chart");
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = 300;
  canvas.width = width * dpr; canvas.height = height * dpr;
  const ctx = canvas.getContext("2d"); ctx.scale(dpr, dpr);
  const pad = { l: 45, r: 18, t: 15, b: 35 };
  const chartW = width - pad.l - pad.r, chartH = height - pad.t - pad.b;
  const maxScore = Math.max(threshold + 1, ...results.map((r) => r[scoreField]));
  const step = Math.max(5, Math.ceil(maxScore / 60) * 10);
  const yMax = Math.ceil(maxScore / step) * step;
  ctx.font = "10px ui-monospace, monospace"; ctx.textAlign = "right";
  for (let y = 0; y <= yMax; y += step) {
    const py = pad.t + chartH - (y / yMax) * chartH;
    ctx.fillStyle = "#5f6368"; ctx.fillText(String(y), pad.l - 9, py + 3);
  }
  const ty = pad.t + chartH - (threshold / yMax) * chartH;
  ctx.strokeStyle = "#f9ab00"; ctx.setLineDash([5, 5]); ctx.beginPath(); ctx.moveTo(pad.l, ty); ctx.lineTo(width-pad.r, ty); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = "#b06000"; ctx.textAlign = "left"; ctx.fillText(`seuil ${number(threshold, 1)}`, pad.l + 5, ty - 6);
  results.forEach((row, index) => {
    const x = pad.l + (index / Math.max(1, results.length - 1)) * chartW;
    const y = pad.t + chartH - (Math.min(row[scoreField], yMax) / yMax) * chartH;
    const planet = row.label === positiveLabel;
    ctx.beginPath(); ctx.arc(x, y, planet ? 4 : 1.8, 0, Math.PI * 2);
    ctx.fillStyle = planet ? "#a142f4" : "rgba(26,115,232,.48)"; ctx.fill();
  });
  ctx.fillStyle = "#5f6368"; ctx.textAlign = "center"; ctx.fillText("systèmes →", pad.l + chartW / 2, height - 6);
}

function render() {
  if (!state.data) return;
  const { metadata, results } = state.data;
  const threshold = state.threshold;
  const scoreField = metadata.score_field || "sde";
  const comparison = metadata.bls_comparison;
  const officialThreshold = threshold * comparison.official_threshold;
  const c = classify(results, officialThreshold, metadata.positive_label, scoreField);
  $("threshold-value").textContent = number(threshold, 2);
  const decisions = comparison.decisions || [];
  const thresholdDecisions = withCalibratedThreshold(decisions, comparison, threshold);
  renderMethodSummary("project", thresholdDecisions);
  renderMethodSummary("official", thresholdDecisions);
  [["tp", c.tp], ["fp", c.fp], ["tn", c.tn], ["fn", c.fn]].forEach(([key, value]) => $(`matrix-${key}`).textContent = value);
  setScore("precision", ratio(c.tp, c.tp + c.fp));
  setScore("recall", ratio(c.tp, c.tp + c.fn));
  setScore("specificity", ratio(c.tn, c.tn + c.fp));
  renderTable(results, metadata.positive_label, { decisions: thresholdDecisions });
  drawChart(results, officialThreshold, metadata.positive_label, scoreField);
}

async function load() {
  try {
    const response = await fetch("results.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
    const { metadata, results } = state.data;
    const scoreField = metadata.score_field || "sde";
    state.threshold = 1;
    $("threshold").value = state.threshold;
    $("dataset-name").textContent = metadata.dataset;
    $("status-dot").classList.add("ready");
    $("analysis-meta").textContent = `${metadata.bls_comparison?.systems || 0} systèmes communs`;
    $("generated-at").textContent = `Analyse du ${new Date(metadata.generated_at).toLocaleString("fr-FR")}`;
    render();
  } catch (error) {
    $("status-dot").classList.add("error");
    $("dataset-name").textContent = "results.json indisponible";
    document.querySelector("main").insertAdjacentHTML("beforeend", `<p class="error-message">Impossible de charger les résultats. Lancez d'abord <code>python3 -m script.evaluate</code>, puis servez le dossier avec <code>python3 web/server.py</code>.</p>`);
  }
}

$("threshold").addEventListener("input", (event) => { state.threshold = Number(event.target.value); render(); });
window.addEventListener("resize", () => state.data && drawChart(state.data.results, state.threshold * state.data.metadata.bls_comparison.official_threshold, state.data.metadata.positive_label, state.data.metadata.score_field || "sde"));
load();
