// Headless screenshots of the running demo (make demo). Writes docs/*.png and web/public/dashboard.png.
import { chromium } from "playwright";
import { copyFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const base = process.env.WEB_URL || "http://localhost:3401";
const docs = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs");
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const desk = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });

async function shot(page, path, name, opts = {}) {
  await page.goto(base + path, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  if (opts.before) await opts.before(page);
  await page.screenshot({ path: join(docs, name), fullPage: !!opts.full });
  console.log("wrote docs/" + name);
}

await shot(desk, "/app", "3-dashboard-overview.png");
copyFileSync(join(docs, "3-dashboard-overview.png"), join(docs, "..", "web", "public", "dashboard.png"));
await shot(desk, "/app/traces", "4-traces-escalation.png", {
  before: async (p) => {
    await p.getByRole("button", { name: "Escalated" }).click();
    await p.waitForTimeout(600);
    await p.locator("tbody tr").first().click();
    await p.waitForTimeout(800);
  },
});
await shot(desk, "/app/traces", "5-traces-fallback.png", {
  before: async (p) => {
    await p.getByRole("button", { name: "Fallback" }).click();
    await p.waitForTimeout(600);
    await p.locator("tbody tr").first().click();
    await p.waitForTimeout(800);
  },
});
await shot(desk, "/app/evals", "6-evals.png", { full: true });
await shot(desk, "/", "1-landing-hero.png", { before: async (p) => p.evaluate(() => document.querySelectorAll(".fade-up").forEach((e) => e.classList.add("in"))) });
await shot(desk, "/", "2-landing-evals.png", {
  before: async (p) => {
    await p.evaluate(() => document.querySelectorAll(".fade-up").forEach((e) => e.classList.add("in")));
    await p.locator("#evals").scrollIntoViewIfNeeded();
    await p.evaluate(() => window.scrollTo(0, document.getElementById("evals").offsetTop - 20));
    await p.waitForTimeout(400);
  },
});
const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true });
await shot(mobile, "/", "7-mobile-landing.png");
await browser.close();
