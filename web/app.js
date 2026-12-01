"use strict";

const $ = (id) => document.getElementById(id);
const state = { data: null, thresholds: {} };
const methods = ["project", "official"];
const percent = (value) => Number.isFinite(value) ? `${(100 * value).toFixed(1).replace(".", ",")} %` : "—";
const ratio = (a, b) => b ? a / b : NaN;
const number = (value, digits = 2) => Number(value).toLocaleString("fr-FR", { maximumFractionDigits: digits });
const scoreNumber = (value) => Number(value).toLocaleString("fr-FR", { maximumSignificantDigits: 5 });

function confusionCounts(results, realPositive, hasDetection) {
  const c = { tp: 0, fp: 0, tn: 0, fn: 0 };
  results.forEach((row) => {
    const real = realPositive(row);
    const detected = hasDetection(row);
    if (real && detected) c.tp++; else if (!real && detected) c.fp++; else if (!real) c.tn++; else c.fn++;
  });
  return c;
}

function detectionScores({ tp, fp, fn }) {
  // Les vrais négatifs n’augmentent pas la qualité d’un détecteur de planètes.
  return { precision: ratio(tp, tp + fp), recall: ratio(tp, tp + fn), f1: ratio(2 * tp, 2 * tp + fp + fn) };
}

function renderMethodSummary(prefix, counts) {
  const scores = detectionScores(counts);
  const { precision, recall, f1 } = scores;
  const quality = { precision: Number.isFinite(precision) ? percent(precision) : "aucune alerte", recall: percent(recall), f1: percent(f1) };
  $(`${prefix}-true-positive`).textContent = `${counts.tp} sur ${counts.tp + counts.fn}`;
  $(`${prefix}-false-positive`).textContent = counts.fp;
  $(`${prefix}-false-negative`).textContent = counts.fn;
  $(`${prefix}-f1`).textContent = quality.f1;
  $(`${prefix}-precision`).textContent = `Précision : ${quality.precision}`;
  $(`${prefix}-recall`).textContent = `Rappel : ${quality.recall}`;
  const found = `Confirmées signalées (${counts.tp})`;
  const falseAlerts = `témoins signalés à tort (${counts.fp})`;
  const missed = `confirmées manquées (${counts.fn})`;
  $(`${prefix}-quality-alerts`).textContent = `${found} + ${falseAlerts} = ${counts.tp + counts.fp}`;
  const calculations = {
    precision: `${counts.tp} / [${found} + ${falseAlerts}]`,
    recall: `${counts.tp} / [${found} + ${missed}]`,
    f1: `2 × ${counts.tp} / [2 × ${found} + ${falseAlerts} + ${missed}]`,
  };
  for (const [name, calculation] of Object.entries(calculations)) {
    const defined = Number.isFinite(scores[name]);
    $(`${prefix}-quality-${name}`).textContent = calculation + (defined ? " = " : " : ") + quality[name];
  }
}

function renderConfusionMatrix(method, { tp, fp, tn, fn }) {
  $(`${method}-matrix`).innerHTML = `
    <div></div><div class="axis">Détectée</div><div class="axis">Non détectée</div>
    <div class="axis row-axis">Planète confirmée</div>
    <div class="matrix-cell correct"><strong>${tp}</strong><span>vrais positifs</span></div>
    <div class="matrix-cell wrong"><strong>${fn}</strong><span>faux négatifs</span></div>
    <div class="axis row-axis">Étoile témoin</div>
    <div class="matrix-cell wrong"><strong>${fp}</strong><span>faux positifs</span></div>
    <div class="matrix-cell correct"><strong>${tn}</strong><span>vrais négatifs</span></div>`;
}

function withThresholds(decisions, thresholds) {
  return decisions.map((row) => {
    const projectDetected = row.project_score >= thresholds.project;
    const officialDetected = row.official_score >= thresholds.official;
    return {
      ...row,
      project_detected: projectDetected,
      official_detected: officialDetected,
      project_correct: projectDetected === row.real_positive,
      official_correct: officialDetected === row.real_positive,
    };
  });
}

function renderTable(results, positiveLabel, evaluated) {
  const decisions = new Map(evaluated
    .filter((row) => row.real_positive || row.project_detected || row.official_detected)
    .map((row) => [String(row.kepid), row]));
  const top = [...results]
    .filter((row) => decisions.has(String(row.kepid)))
    .sort((a, b) => {
      const aConfirmed = a.label === positiveLabel;
      const bConfirmed = b.label === positiveLabel;
      if (aConfirmed !== bConfirmed) return aConfirmed ? -1 : 1;
      return Number(a.kepid) - Number(b.kepid);
    });
  const methodCells = (decision, prefix) => `
    <td class="mono comparison-group">${scoreNumber(decision[`${prefix}_score`])}</td>
    <td class="mono">${number(decision[`${prefix}_period`], 3)} j</td>
    <td class="mono">${number(decision[`${prefix}_duration`], 3)} j</td>
    <td><span class="badge ${decision[`${prefix}_correct`] ? "good" : "bad"}">${decision[`${prefix}_detected`] ? "Positif" : "Négatif"}</span></td>`;
  $("analysis-meta").textContent = `${number(top.length, 0)} sur ${number(results.length, 0)} étoiles`;
  $("results-body").innerHTML = top.map((row) => {
    const decision = decisions.get(String(row.kepid));
    const known = (row.known_periods_days || "").split(";").map(Number).filter((period) => period > 0);
    return `<tr>
      <td class="mono">KIC ${row.kepid ?? String(row.row + 1).padStart(4, "0")}</td>
      <td><span class="badge neutral">${row.label === positiveLabel ? "Confirmée" : "Témoin"}</span>${known.length ? `<br><small>${known.map((period) => number(period, 3)).join(" · ")} j</small>` : ""}</td>
      ${methodCells(decision, "project")}
      ${methodCells(decision, "official")}
    </tr>`;
  }).join("");
}

function drawChart(decisions, thresholds) {
  const canvas = $("snr-chart");
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = 300;
  canvas.width = width * dpr; canvas.height = height * dpr;
  const ctx = canvas.getContext("2d"); ctx.scale(dpr, dpr);
  const pad = { l: 60, r: 18, t: 15, b: 35 };
  const chartW = width - pad.l - pad.r, chartH = height - pad.t - pad.b;
  // L’échelle reste fixe quand un seul des deux seuils bouge.
  const sliders = methods.map((method) => $(`${method}-threshold`));
  const positives = [...sliders.map((slider) => Number(slider.min)),
    ...decisions.flatMap((row) => [row.project_score, row.official_score])].filter((score) => score > 0);
  const logMin = Math.floor(Math.log10(Math.min(...positives)));
  const logMax = Math.log10(Math.max(...sliders.map((slider) => Number(slider.max))));
  const step = Math.max(1, Math.ceil((logMax - logMin) / 8));
  const zeroY = pad.t + chartH;
  const yAt = (score) => score > 0
    ? pad.t + ((logMax - Math.max(logMin, Math.log10(score))) / (logMax - logMin)) * (chartH - 16)
    : zeroY;
  ctx.font = "10px ui-monospace, monospace"; ctx.textAlign = "right";
  ctx.fillStyle = "#5f6368";
  ctx.fillText("0", pad.l - 9, zeroY + 3);
  for (let exponent = Math.floor(logMax / step) * step; exponent >= logMin; exponent -= step) {
    const tick = 10 ** exponent;
    const label = Math.abs(exponent) > 5 ? `1e${exponent}` : number(tick, 5);
    ctx.fillText(label, pad.l - 9, yAt(tick) + 3);
  }
  const css = getComputedStyle(canvas);
  for (const [index, method] of methods.entries()) {
    const color = css.getPropertyValue(index ? "--green" : "--blue").trim();
    ctx.fillStyle = color;
    decisions.forEach((row, rank) => {
      const x = pad.l + (rank / Math.max(1, decisions.length - 1)) * chartW;
      const y = yAt(row[`${method}_score`]);
      ctx.globalAlpha = row.real_positive ? 1 : .35;
      ctx.beginPath(); ctx.arc(x, y, row.real_positive ? 4 : 1.8, 0, Math.PI * 2); ctx.fill();
    });
    ctx.globalAlpha = 1;
    const ty = yAt(thresholds[method]);
    // Quand les seuils se superposent, les tirets alternent les deux couleurs.
    ctx.strokeStyle = color; ctx.setLineDash([6, 6]); ctx.lineDashOffset = 6 * index;
    ctx.beginPath(); ctx.moveTo(pad.l, ty); ctx.lineTo(width - pad.r, ty); ctx.stroke(); ctx.setLineDash([]);
    ctx.textAlign = index ? "right" : "left";
    ctx.fillText(`Seuil ${index ? "Astropy" : "MyBLS"} ${scoreNumber(thresholds[method])}`, index ? width - pad.r - 5 : pad.l + 5, Math.max(pad.t, ty - 6));
  }
  ctx.fillStyle = "#5f6368"; ctx.textAlign = "center"; ctx.fillText("systèmes →", pad.l + chartW / 2, height - 6);
}

function render(chartOnly = false) {
  if (!state.data) return;
  const { metadata, results } = state.data;
  const comparison = metadata.bls_comparison;
  const thresholds = state.thresholds;
  const thresholdDecisions = withThresholds(comparison.decisions, thresholds);
  drawChart(thresholdDecisions, thresholds);
  if (chartOnly) return;
  const confirmed = thresholdDecisions.filter((row) => row.real_positive).length;
  for (const method of methods) {
    const score = scoreNumber(thresholds[method]);
    $(`${method}-threshold-value`).textContent = score;
    $(`${method}-threshold`).setAttribute("aria-valuetext", score);
    const counts = confusionCounts(thresholdDecisions, (row) => row.real_positive, (row) => row[`${method}_detected`]);
    renderMethodSummary(method, counts);
    renderConfusionMatrix(method, counts);
  }
  $("dataset-name").textContent = `${number(results.length, 0)} étoiles : ${confirmed} avec planète confirmée, ${number(results.length - confirmed, 0)} témoins.`;
  renderTable(results, metadata.positive_label, thresholdDecisions);
}

async function load() {
  try {
    const response = await fetch("results.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    const { metadata } = data;
    if (metadata.evaluation_split !== "all") {
      $("dataset-name").textContent = "Le bilan complet n’est pas encore prêt.";
      return;
    }
    if (!metadata.score_method) {
      $("dataset-name").textContent = "Régénérez le bilan avec la note commune aux deux méthodes.";
      return;
    }
    state.data = data;
    const comparison = metadata.bls_comparison;
    for (const method of methods) {
      const slider = $(`${method}-threshold`);
      const optimum = comparison[`${method}_f1_threshold`];
      if (!Number.isFinite(optimum)) throw new Error("Seuil F1 indisponible");
      const scores = comparison.decisions.map((row) => row[`${method}_score`]);
      slider.max = Math.max(...scores) * 1.05;
      slider.min = optimum === 0 ? 0 : Math.min(...scores.filter((score) => score > 0)) / 2;
      // Le curseur peut arrondir la note limite et exclure l’étoile qui porte cette note.
      state.thresholds[method] = optimum;
      slider.value = optimum;
      slider.disabled = false;
    }
    $("status-dot").classList.add("ready");
    $("generated-at").textContent = `Scores du ${new Date(metadata.generated_at).toLocaleDateString("fr-FR")}`;
    render();
  } catch (error) {
    $("status-dot").classList.add("error");
    $("dataset-name").textContent = "Résultats indisponibles";
    document.querySelector("main").insertAdjacentHTML("beforeend", `<p class="error-message">Impossible de charger les résultats. Calculez les scores BLS puis générez le site avec <code>./webgen.sh</code>.</p>`);
  }
}

for (const method of methods) $(`${method}-threshold`).addEventListener("input", event => {
  state.thresholds[method] = event.target.valueAsNumber;
  render();
});
window.addEventListener("resize", () => render(true));
load();
