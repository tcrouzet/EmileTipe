// Vérifie dans Chrome les deux curseurs sur les scores du dashboard local.
const assert = require("node:assert/strict");
const { resolve } = require("node:path");
const { pathToFileURL } = require("node:url");
const test = require("node:test");
const puppeteer = require("puppeteer-core");
const data = require("../../web/results.json");

test("Chaque curseur démarre au F1 maximal et reste indépendant", async () => {
  const browser = await puppeteer.launch({ channel: "chrome", headless: true, pipe: true });
  try {
    const page = await browser.newPage();
    // Servir les données locales sans lancer le serveur du projet.
    await page.evaluateOnNewDocument(payload => {
      window.fetch = async () => Response.json(payload);
    }, data);
    await page.goto(pathToFileURL(resolve("web/dashboard.html")).href);
    const rows = data.metadata.bls_comparison.decisions;
    for (const method of ["project", "official"]) {
      const sorted = rows.slice().sort((a, b) => b[method + "_score"] - a[method + "_score"]);
      const confirmed = rows.filter(row => row.real_positive).length;
      let found = 0, best = 0;
      sorted.forEach((row, i) => {
        found += Number(row.real_positive);
        if (row[method + "_score"] !== sorted[i + 1]?.[method + "_score"])
          best = Math.max(best, 2 * found / (confirmed + i + 1));
      });
      assert.equal(await page.$eval("#" + method + "-f1", el => el.textContent),
        (100 * best).toFixed(1).replace(".", ",") + " %");
      const alerts = rows.filter(row => row[method + "_score"] >= data.metadata.bls_comparison[method + "_f1_threshold"]);
      const tp = alerts.filter(row => row.real_positive).length;
      const foundText = "Confirmées signalées (" + tp + ")";
      const falseAlerts = alerts.filter(row => !row.real_positive).length;
      const alertText = `témoins signalés à tort (${falseAlerts})`;
      const missedText = `confirmées manquées (${confirmed - tp})`;
      assert.equal(await page.$eval("#" + method + "-quality-alerts", el => el.textContent),
        foundText + " + " + alertText + " = " + alerts.length);
      for (const [metric, formula] of Object.entries({
        precision: tp + " / [" + foundText + " + " + alertText + "]",
        recall: tp + " / [" + foundText + " + " + missedText + "]",
        f1: "2 × " + tp + " / [2 × " + foundText + " + " + alertText + " + " + missedText + "]",
      })) {
        const cell = await page.$eval("#" + method + "-quality-" + metric, el => el.textContent);
        assert.equal(cell.split(" = ")[0], formula);
      }
    }
    const official = await page.$eval("#official-f1", el => el.textContent);
    await page.focus("#project-threshold");
    await page.keyboard.press("End");
    assert.equal(await page.$eval("#project-f1", el => el.textContent), "0,0 %");
    assert.equal(await page.$eval("#project-quality-precision", el => el.textContent),
      "0 / [Confirmées signalées (0) + témoins signalés à tort (0)] : aucune alerte");
    assert.equal(await page.$eval("#official-f1", el => el.textContent), official);
  } finally {
    await browser.close();
  }
});
