// Screenshots for the quotation guide (docs/quotation-guide) that guide-quotations.mjs does not take:
// the Price and Terms part of the form, Revise, Cancel, and the history with every status.
// Builds on the INATEX 2027 demo (PT Sinar Garmen Indonesia with two Issued quotations). Run once:
//   EMS_URL=... EMS_EMAIL=... EMS_PASSWORD=... node e2e/guide-quotation-steps.mjs
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";

const DESK = process.env.EMS_URL ?? "http://localhost:5173";
const OUT = process.env.OUT ?? "../../../docs/quotation-guide/img";
mkdirSync(OUT, { recursive: true });

const SIDEBAR = 232;
const TOPBAR = 41;
const WIDTH = 1440;

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? "/snap/bin/chromium", headless: true });
const page = await (await browser.newContext({ viewport: { width: WIDTH, height: 900 }, deviceScaleFactor: 1.5, reducedMotion: "reduce" })).newPage();
const settle = () => page.waitForTimeout(600);
const visible = (locator) => locator.locator("visible=true").first();
const content = async () => page.evaluate(() => document.documentElement.scrollHeight);

// The page without the sidebar and top bar, from `top` to `bottom` in page pixels.
const shot = async (name, top = TOPBAR, bottom) => {
  await settle();
  const end = bottom ?? (await content());
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true, clip: { x: SIDEBAR, y: top, width: WIDTH - SIDEBAR, height: end - top } });
};
const pageY = (locator) => locator.evaluate((el) => el.getBoundingClientRect().top + window.scrollY);

try {
  await page.goto(`${DESK}/login`);
  await page.getByLabel("Email").fill(process.env.EMS_EMAIL);
  await page.getByLabel("Password").fill(process.env.EMS_PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await page.waitForURL(/\/app/);
  const eds = await (await page.request.get(`${DESK}/api/v1/editions?page_size=100`)).json();
  const ed = eds.items.find((e) => e.code === "INATEX2027");
  await page.evaluate((id) => localStorage.setItem("ems.edition", id), ed.id);
  const leads = await (await page.request.get(`${DESK}/api/v1/exhibitor-leads?edition_id=${ed.id}&page_size=100`)).json();
  const lead = leads.items.find((l) => l.company_name === "PT Sinar Garmen Indonesia");
  const tab = `${DESK}/app/exhibitor-leads/${lead.id}?tab=quotations`;

  // The empty form's lower half: Price, Terms of Payment, and the Create button.
  await page.goto(`${DESK}/app/exhibitor-leads/${lead.id}/quotations/new`);
  await page.getByLabel(/^Width/).fill("6");
  await page.getByLabel(/^Length/).fill("3");
  await page.getByLabel(/^% of raw space cost/).first().fill("10");
  await visible(page.getByText(/^Summary · \d+\//)).waitFor();
  await settle();
  const price = await pageY(page.getByRole("button", { name: "Price", exact: true }).first());
  await shot("g02-price-terms", price - 24);

  // Revise the newest Issued quotation.
  await page.goto(tab);
  await page.getByRole("link", { name: /^115\// }).click();
  await page.getByRole("heading", { name: /^Quotation 115\// }).waitFor();
  await page.getByRole("link", { name: "Revise" }).click();
  await page.getByLabel(/^% of raw space cost/).first().waitFor();
  await page.getByLabel(/^% of raw space cost/).first().fill("12");
  await visible(page.getByText(/^Summary · \d+\//)).waitFor();
  await shot("g03-revise", TOPBAR, 620);
  await page.getByRole("button", { name: "Create Quotation" }).click();
  await page.getByRole("heading", { name: /^Quotation 118\// }).waitFor();

  // The old one now points to the revision.
  await page.goto(tab);
  await page.getByRole("link", { name: /^115\// }).click();
  await page.getByRole("heading", { name: /^Quotation 115\// }).waitFor();
  await shot("g04-superseded", TOPBAR, 420);

  // Cancel the oldest one.
  await page.goto(tab);
  await page.getByRole("link", { name: /^113\// }).click();
  await page.getByRole("heading", { name: /^Quotation 113\// }).waitFor();
  await page.getByRole("link", { name: "Cancel Quotation" }).click();
  await page.getByLabel(/^Reason/).fill("The company chose a smaller booth.");
  await shot("g05-cancel", TOPBAR, 430);
  await page.getByRole("button", { name: "Cancel Quotation" }).click();
  await page.getByRole("heading", { name: /^Quotation 113\// }).waitFor();
  await visible(page.getByText("Cancelled")).waitFor();
  await shot("g06-cancelled", TOPBAR, 420);

  // History with every status but Accepted (that one is in the admin guide's shots).
  await page.goto(tab);
  await visible(page.getByRole("link", { name: /^118\// })).waitFor();
  await shot("g01-history", TOPBAR, 620);
  console.log("done");
} catch (e) {
  console.log(`FAIL ${String(e).split("\n")[0]}`);
  await page.screenshot({ path: `${OUT}/failed.png`, fullPage: true }).catch(() => {});
  process.exitCode = 1;
} finally {
  await browser.close();
}
