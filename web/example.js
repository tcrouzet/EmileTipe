"use strict";

const TRANSIT_CENTER_BKJD = 393.916642273;
const TRANSIT_DURATION_HOURS = 1.4575;

async function loadRows() {
  const response = await fetch("kepler-1089-b.csv", { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const lines = (await response.text()).trim().split("\n");
  return lines.slice(1).map((line) => {
    const [time, sourceFlux, flux] = line.split(",");
    return { time: Number(time), sourceFlux: Number(sourceFlux), flux: Number(flux), hours: (Number(time) - TRANSIT_CENTER_BKJD) * 24 };
  });
}

function addBoxModel(rows) {
  const halfDuration = TRANSIT_DURATION_HOURS / 2;
  const inside = rows.filter((row) => Math.abs(row.hours) <= halfDuration);
  const outside = rows.filter((row) => Math.abs(row.hours) > halfDuration);
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
  const insideLevel = mean(inside.map((row) => row.flux));
  const outsideLevel = mean(outside.map((row) => row.flux));
  return rows.map((row) => ({ ...row, boxFlux: Math.abs(row.hours) <= halfDuration ? insideLevel : outsideLevel }));
}

function drawChart(rows) {
  const canvas = document.getElementById("light-curve-chart");
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = 320;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  const pad = { l: 62, r: 20, t: 20, b: 42 };
  const chartWidth = width - pad.l - pad.r;
  const chartHeight = height - pad.t - pad.b;
  const xMin = Math.min(...rows.map((row) => row.hours));
  const xMax = Math.max(...rows.map((row) => row.hours));
  const values = rows.flatMap((row) => [row.flux, row.boxFlux]);
  const range = Math.max(...values) - Math.min(...values);
  const yMin = Math.min(...values) - range * 0.15;
  const yMax = Math.max(...values) + range * 0.15;
  const x = (value) => pad.l + (value - xMin) / (xMax - xMin) * chartWidth;
  const y = (value) => pad.t + (yMax - value) / (yMax - yMin) * chartHeight;

  ctx.font = "11px Arial";
  ctx.fillStyle = "#5f6368";
  ctx.textAlign = "right";
  for (let step = 0; step <= 4; step++) {
    const value = yMin + (yMax - yMin) * step / 4;
    const py = y(value);
    ctx.fillText(value.toFixed(4).replace(".", ","), pad.l - 8, py + 4);
  }
  ctx.textAlign = "center";
  ctx.fillText("heures autour du centre du transit", pad.l + chartWidth / 2, height - 5);

  ctx.strokeStyle = "#f9ab00";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(x(rows[0].hours), y(rows[0].boxFlux));
  for (let index = 1; index < rows.length; index++) {
    const previous = rows[index - 1];
    const row = rows[index];
    if (row.boxFlux !== previous.boxFlux) {
      const boundary = (previous.hours + row.hours) / 2;
      ctx.lineTo(x(boundary), y(previous.boxFlux));
      ctx.lineTo(x(boundary), y(row.boxFlux));
    }
    ctx.lineTo(x(row.hours), y(row.boxFlux));
  }
  ctx.stroke();

  ctx.strokeStyle = "#1a73e8";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  rows.forEach((row, index) => index ? ctx.lineTo(x(row.hours), y(row.flux)) : ctx.moveTo(x(row.hours), y(row.flux)));
  ctx.stroke();
  rows.forEach((row) => {
    ctx.beginPath(); ctx.arc(x(row.hours), y(row.flux), 4, 0, Math.PI * 2);
    ctx.fillStyle = "#1a73e8";
    ctx.fill();
  });
}

function renderTable(rows) {
  document.getElementById("raw-data-body").innerHTML = rows.map((row) => `<tr><td class="mono">${row.time}</td><td class="mono">${row.sourceFlux}</td><td class="mono">${row.flux}</td></tr>`).join("");
}

let rows = [];
loadRows().then((loadedRows) => {
  rows = addBoxModel(loadedRows);
  drawChart(rows);
  renderTable(rows);
}).catch(() => {
  document.querySelector("main").insertAdjacentHTML("beforeend", '<p class="error-message">Impossible de charger le CSV.</p>');
});
window.addEventListener("resize", () => rows.length && drawChart(rows));
