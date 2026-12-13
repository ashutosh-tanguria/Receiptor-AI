import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const fixture = (name: string) => resolve(process.cwd(), "../../fixtures/samples", name);
const evidence = (name: string) => resolve(process.env.RECEIPTOR_SCREENSHOTS ?? resolve(process.cwd(), "../../docs/evidence"), name);
const screenshot = (page: Page, name: string) => process.env.RECEIPTOR_SAVE_EVIDENCE === "1"
  ? page.screenshot({ path: evidence(name), fullPage: true, animations: "disabled" }) : Promise.resolve();

test.beforeEach(async ({request}) => {
  const ready = await request.get(`${process.env.RECEIPTOR_TEST_API_URL ?? "http://localhost:8000"}/ready`);
  expect(ready.ok()).toBeTruthy();
  expect(await ready.json()).toMatchObject({ai_configured: false, storage: "local_database"});
});

test("desktop mixed batch, verification, proof, query and CSV from fresh local workspace", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const exceptions: string[] = [];
  page.on("pageerror", error => exceptions.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Spending with the receipts." })).toBeVisible();
  await screenshot(page, "desktop-landing.png");
  await page.getByRole("button", {name: "Convert", exact: true}).click();
  await expect(page.getByText("INR 3,563.10")).toBeVisible();
  await page.getByRole("button", {name: "Reconcile", exact: true}).click();
  await expect(page.getByText("USD 42.80 reconciled")).toBeVisible();
  await page.getByRole("button", { name: "Start workspace" }).click();
  await page.getByRole("button", { name: "Upload receipts" }).click();
  await page.locator("#receipt-input").setInputFiles([
    ...["clean_gst.png", "hotel_fr.pdf", "duplicate_exact.png", "cropped_total.png"].map(name => ({
      name, mimeType: name.endsWith(".pdf") ? "application/pdf" : "image/png", buffer: readFileSync(fixture(name)),
    })),
    { name: "spoof.png", mimeType: "image/png", buffer: Buffer.from("invalid image") },
  ]);
  await expect(page.getByText("Upload a readable JPG, PNG, or PDF")).toBeVisible();
  const inboxRow = page.getByRole("row").filter({hasText: "clean_gst.png"});
  await expect(inboxRow.getByText("Verified", {exact: true})).toBeVisible({timeout:75_000});
  await expect(page.getByRole("row").filter({hasText:"hotel_fr.pdf"}).getByText("Verified", {exact:true})).toBeVisible();
  await screenshot(page,"desktop-inbox.png");
  await inboxRow.getByRole("button", {name:/clean_gst.png/}).first().click();
  await expect(page.getByLabel("Printed total", { exact: true })).toHaveValue("850.00");
  await expect(page.locator(".source-box")).toBeVisible();
  const originalDownloaded = page.waitForEvent("download");
  await page.getByRole("button", {name: "Download original"}).click();
  const original = await originalDownloaded;
  expect(original.suggestedFilename()).toBe("clean_gst.png");
  expect(readFileSync((await original.path())!)).toEqual(readFileSync(fixture("clean_gst.png")));
  await page.getByRole("button", { name:"Show Printed tax evidence" }).click();
  await expect(page.locator(".preview-caption")).toContainText("GST inclusive");
  await screenshot(page, "desktop-studio.png");
  await page.getByRole("button", {name: "Rotate page clockwise"}).click();
  await expect(page.locator(".preview-image")).toHaveCSS("transform", /matrix\(0, 1, -1, 0,/);
  await page.getByRole("button", {name: "Zoom in"}).click();
  await expect(page.getByText("125%", {exact:true})).toBeVisible();
  await expect(page.locator(".source-box")).toBeVisible();
  await page.getByRole("button", {name:/Needs Review/}).click();
  await expect(page.locator("#select-receipt option", {hasText:"hotel_fr.pdf"})).toHaveCount(0);
  await page.getByRole("button", {name:/Verified \d/}).click();
  await expect(page.locator("#select-receipt option", {hasText:"hotel_fr.pdf"})).toHaveCount(1);
  await page.locator("#select-receipt").selectOption({label:"hotel_fr.pdf"});
  await expect(page.locator(".file-heading")).toContainText("hotel_fr.pdf");
  await page.getByRole("button", {name:/Excluded \d/}).click();
  await page.locator("#select-receipt").selectOption({label:"duplicate_exact.png"});
  await expect(page.locator(".file-heading")).toContainText("duplicate_exact.png");
  await page.getByRole("button", {name:/^All \d/}).click();
  await page.locator("#select-receipt").selectOption({label:"clean_gst.png"});
  await expect(page.getByLabel("Printed total", {exact:true})).toHaveValue("850.00");
  await page.getByRole("button", {name:"Review Again", exact:true}).click();
  await page.getByLabel("Category", { exact: true }).selectOption("office");
  await page.getByRole("button", { name: "Save & Complete Verification" }).click();
  await expect(page.getByText("Verification complete. Corrections saved.")).toBeVisible();
  await page.getByRole("button", { name: "Overview", exact:true }).click();
  await expect(page.getByRole("button", { name: "View verified spending proof" }).locator("strong")).not.toHaveText("INR 0.00");
  await screenshot(page, "desktop-overview.png");
  await page.getByRole("button", { name:"View verified spending proof" }).click();
  const proof = page.getByRole("dialog");
  await expect(proof.getByText("Contributing receipts")).toBeVisible();
  await expect(proof.getByRole("button", {name:"Demo Garden Cafe"})).toBeVisible();
  await screenshot(page, "desktop-proof.png");
  await page.keyboard.press("Escape");
  await expect(proof).toHaveCount(0);
  await page.getByRole("button", { name:"Assistant", exact:true }).click();
  await page.getByRole("textbox", { name:"Spending question" }).fill("How much did I spend on office?");
  await page.getByRole("button", { name:"Ask", exact:true }).click();
  await expect(page.getByText("Verified office spending is INR 850.00", { exact:false })).toBeVisible();
  await page.getByRole("button", { name:/Demo Garden Cafe/ }).click();
  await expect(page.getByRole("heading", { name:"Verification Studio" })).toBeVisible();
  await page.getByRole("button", { name:"Reports", exact:true }).click();
  await screenshot(page,"release-reports.png");
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", {name:"Download CSV", exact:true}).click(),
  ]);
  const path = await file.path();
  expect(path).toBeTruthy();
  const csv = readFileSync(path!, "utf8");
  expect(csv).toContain("verified_contribution");
  expect(csv).toContain("850.00");
  expect(csv).toContain("duplicate_exact.png");
  expect(csv).toContain("excluded");
  const fingerprint = await page.locator(".fingerprint code").innerText();
  expect(csv).toContain(fingerprint);
  const [report] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", {name: "Download PDF", exact:true}).click(),
  ]);
  expect(report.suggestedFilename()).toBe("receiptor-ledger.pdf");
  expect(readFileSync((await report.path())!).subarray(0, 4).toString()).toBe("%PDF");
  if (process.env.RECEIPTOR_SAVE_EVIDENCE === "1") await report.saveAs(evidence("release-expense-report.pdf"));
  await page.reload();
  await expect(page.getByRole("heading", {name:"Spending overview"})).toBeVisible();
  await expect(page.getByRole("button", {name:"View verified spending proof"})).toBeVisible();
  expect(exceptions).toEqual([]);
});

test("mobile upload, stacked source review, navigation and keyboard interaction", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await screenshot(page,"mobile-landing.png");
  await page.getByRole("button",{name:"Start workspace"}).click();
  await page.getByRole("button",{name:"Upload receipts"}).click();
  await page.locator("#receipt-input").setInputFiles(fixture("clean_gst.png"));
  const row = page.getByRole("row").filter({hasText:"clean_gst.png"});
  await expect(row.getByText("Verified",{exact:true})).toBeVisible();
  await row.getByRole("button",{name:/clean_gst.png/}).first().click();
  await expect(page.locator(".source-box")).toBeVisible();
  await screenshot(page,"mobile-studio.png");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.getByRole("button",{name:"Open menu"}).click();
  await page.getByRole("button",{name:"Overview",exact:true}).click();
  await screenshot(page,"mobile-overview.png");
  await page.getByRole("button",{name:"View verified spending proof"}).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("tablet demo, interactive chart and persistent dark appearance", async ({page}) => {
  await page.setViewportSize({width:820,height:1180});
  await page.goto("/");
  await page.getByRole("button",{name:"Try the Chaos Pack"}).click();
  await expect(page.getByRole("heading",{name:"Spending overview"})).toBeVisible();
  await expect(page.getByRole("button",{name:"View inbox"})).toBeEnabled();
  await expect(page.getByRole("heading", {name:"Explore the Chaos Pack"})).toBeVisible();
  await page.getByRole("button", {name:/A total missing from the crop/}).click();
  await expect(page.getByRole("heading",{name:"Verification Studio"})).toBeVisible();
  await expect(page.getByText("Missing total", {exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Open menu"}).click();
  await page.getByRole("button",{name:"Overview",exact:true}).click();
  await expect(page.getByRole("button",{name:"View verified spending proof"})).toBeVisible();
  await page.getByRole("button",{name:"Monthly",exact:true}).click();
  await expect(page.getByRole("button",{name:"Monthly",exact:true})).toHaveAttribute("aria-pressed","true");
  await page.getByRole("combobox", {name: "Monthly expenditure", exact: true}).selectOption("2026-12");
  await expect(page.getByRole("dialog").getByRole("button", {name: /Demo Garden Cafe/})).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button",{name:"INR",exact:true}).click();
  await page.getByLabel("Appearance").selectOption("dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await page.keyboard.press("Escape");
  await screenshot(page,"tablet-dark-overview.png");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await expect(page.getByRole("heading",{name:"Spending overview"})).toBeVisible();
});

test("tax evidence and corrections reconcile with insights and a filtered CSV", async ({page, context}) => {
  await page.setViewportSize({width: 1440, height: 900});
  const receipt = await context.newPage();
  await receipt.setContent(`<section style="font:30px/1.65 monospace;color:black;background:white;width:825px;padding:40px">
    Amber Office Supplies<br>Date: 2026-12-05<br>Subtotal: INR 1000.00<br>CGST 9%: INR 90.00<br>
    SGST 9%: INR 90.00<br>Grand total: INR 1180.00<br>All taxes excluded from subtotal
  </section>`);
  const buffer = await receipt.locator("section").screenshot();
  await receipt.close();
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace"}).click();
  await page.getByRole("button", {name:"Upload receipts"}).click();
  await page.locator("#receipt-input").setInputFiles([
    {name:"amber-tax.png", mimeType:"image/png", buffer},
    {name:"amber-duplicate.png", mimeType:"image/png", buffer},
    {name:"clean_gst.png", mimeType:"image/png", buffer:readFileSync(fixture("clean_gst.png"))},
  ]);
  const row = page.getByRole("row").filter({hasText:"amber-tax.png"});
  await expect(row.getByText("Verified", {exact:true})).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"amber-duplicate.png"})
    .getByText("Excluded duplicate", {exact:true})).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"clean_gst.png"}).getByText("Verified", {exact:true})).toBeVisible();
  await row.getByRole("button", {name:/amber-tax/}).first().click();
  await expect(page.getByLabel("CGST amount")).toHaveValue("90.00");
  await expect(page.getByLabel("SGST rate (%)")).toHaveValue("9");
  await page.getByRole("button", {name:/SGST · p/}).click();
  await expect(page.locator(".preview-caption")).toContainText("SGST 9%");
  await expect(page.locator(".source-box")).toBeVisible();
  await expect(page.locator(".tax-summary-line")).toContainText("INR 180.00");
  await expect(page.locator(".studio-indicators")).toContainText("PASS");
  if (process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS) {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({path: resolve(process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS, "tax-studio-desktop.png"), fullPage:true});
  }
  await page.getByRole("button", {name:"Review Again", exact:true}).click();
  await page.getByLabel("CGST amount").fill("95.00");
  await page.getByLabel("Printed total", {exact:true}).fill("1185.00");
  await page.getByRole("button", {name:"Save & Complete Verification"}).click();
  await expect(page.getByText("Verification complete. Corrections saved.")).toBeVisible();
  await expect(page.locator(".tax-summary-line")).toContainText("INR 185.00");
  await expect(page.locator(".studio-indicators")).toContainText("User confirmed");
  await expect(page.locator(".receipt-history")).toContainText("90.00 at 9% → 95.00 at 9%");
  await page.getByRole("button", {name:"Overview", exact:true}).click();
  await expect(page.getByRole("button", {name:"View verified spending proof"})).toContainText("INR 2,035.00");
  if (process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS) {
    const folder = process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS;
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({path: resolve(folder, "dashboard-desktop.png")});
    await page.setViewportSize({width:820, height:1180});
    await page.screenshot({path: resolve(folder, "dashboard-tablet.png")});
    await page.setViewportSize({width:390, height:844});
    await page.screenshot({path: resolve(folder, "dashboard-mobile.png"), fullPage:true});
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    await page.setViewportSize({width:1440, height:900});
  }
  await page.getByLabel("Reporting period start").fill("2026-12-05");
  await page.getByRole("button", {name:"Apply", exact:true}).click();
  await expect(page.getByRole("button", {name:"View verified spending proof"})).toContainText("INR 1,185.00");
  await page.getByRole("button", {name:"Insights", exact:true}).click();
  await expect(page.getByRole("heading", {name:"Tax breakdown", exact:true})).toBeVisible();
  const taxChart = page.getByRole("region", {name:"Tax breakdown", exact:true});
  await expect(taxChart).toContainText("1 of 1 verified receipts covered");
  await taxChart.getByRole("combobox").selectOption({label: "2026-12 · CGST"});
  await expect(page.getByRole("dialog").getByRole("button", {name:/Amber Office Supplies/})).toContainText("INR 95.00");
  await page.keyboard.press("Escape");
  if (process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS) {
    await page.screenshot({path: resolve(process.env.RECEIPTOR_ANALYTICS_SCREENSHOTS, "insights-desktop.png"), fullPage:true});
  }
  await page.getByRole("region", {name:"Spending calendar", exact:true})
    .getByRole("button", {name:/2026-12-05/}).click();
  await expect(page.getByRole("dialog")).toContainText("INR 1,185.00");
  await page.keyboard.press("Escape");
  await page.getByRole("button", {name:"Reports", exact:true}).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", {name:"Download CSV", exact:true}).click();
  const csv = readFileSync((await (await download).path())!, "utf8");
  expect(csv).toContain("verified_tax_contribution");
  expect(csv).toContain("1185.00");
  expect(csv).toContain("185.00");
  expect(csv).toContain("outside_period");
  expect(csv).toContain(await page.locator(".fingerprint code").innerText());
  await page.getByLabel("Reporting currency", {exact:true}).selectOption("USD");
  await page.getByRole("button", {name:"Apply", exact:true}).click();
  await expect(page.getByRole("button", {name:"USD", exact:true})).toBeVisible();
  await expect(page.locator(".report-content dd").filter({hasText:/^USD$/})).toBeVisible();
});

test("payment evidence links once and the group ledger records a partial settlement", async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900});
  const exceptions: string[] = [];
  page.on("pageerror", error => exceptions.push(error.message));
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace", exact:true}).click();
  await page.getByRole("button", {name:"Upload receipts"}).click();
  await page.locator("#receipt-input").setInputFiles(["clean_gst.png", "payment_success.png", "payment_history.png"].map(fixture));
  await expect(page.getByText("3 receipts queued.")).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"payment_history.png"}).getByText("Payment evidence · outside spending")).toBeVisible({timeout:75_000});
  await page.getByRole("button", {name:"Reconciliation", exact:true}).click();
  await page.getByText("Import transaction CSV", {exact:true}).click();
  await page.getByLabel("Transaction CSV").setInputFiles(fixture("transactions.csv"));
  await page.getByRole("button", {name:"Import 4 rows", exact:true}).click();
  await expect(page.getByText("Imported 4 transaction rows.")).toBeVisible();
  await page.getByRole("button", {name:"Confirm link", exact:true}).click();
  await expect(page.getByText("Payment linked. Verified spending is unchanged.")).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"Demo Garden Cafe"}).getByText("reconciled", {exact:true})).toBeVisible();
  await screenshot(page,"release-reconciliation.png");
  await page.getByRole("button", {name:/payment_success\.png · Page/}).click();
  await expect(page.locator(".source-box")).toBeVisible();
  await page.getByRole("button", {name:"Shared expenses", exact:true}).click();
  await page.getByRole("button", {name:"New group"}).click();
  await page.getByLabel("Group name").fill("Friday trip");
  await page.getByLabel("Participant names, separated by commas").fill("Riya, Hana, Rowan");
  await page.getByRole("button", {name:"Create group"}).click();
  await page.getByRole("button", {name:"Split a receipt"}).click();
  await page.getByLabel("Verified receipt").selectOption({label: "Demo Garden Cafe · INR 850.00 · 2026-12-01"});
  await page.getByLabel("Paid by Riya").fill("550");
  await page.getByLabel("Paid by Hana").fill("300");
  await page.getByRole("button", {name:"Preview split"}).click();
  await expect(page.getByRole("heading", {name:"Allocation preview"})).toBeVisible();
  await expect(page.getByText("Owes INR 283.34", {exact:true})).toBeVisible();
  await screenshot(page,"release-split-editor.png");
  await page.getByRole("button", {name:"Save allocation"}).click();
  await expect(page.getByText("INR 266.66", {exact:true})).toBeVisible();
  await page.getByRole("button", {name:/Rowan.*Riya.*INR 266.66/}).click();
  await page.getByLabel("Amount (INR)", {exact:true}).fill("100.00");
  await page.getByRole("button", {name:"Record transfer"}).click();
  await expect(page.getByText("INR 166.66", {exact:true})).toBeVisible();
  await screenshot(page,"release-group-balances.png");
  const [statement] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", {name:"Group PDF"}).click()]);
  expect(readFileSync((await statement.path())!).subarray(0, 4).toString()).toBe("%PDF");
  if (process.env.RECEIPTOR_SAVE_EVIDENCE === "1") await statement.saveAs(evidence("release-group-report.pdf"));
  await page.getByRole("button", {name:"Assistant", exact:true}).click();
  await page.getByRole("textbox", {name:"Spending question"}).fill("Who owes money in Friday trip?");
  await page.getByRole("button",{name:"Ask", exact:true}).click();
  await expect(page.getByText(/Rowan owes INR 183\.33/)).toBeVisible();
  await screenshot(page,"release-assistant.png");
  expect(exceptions).toEqual([]);
});

test("mobile app shell accepts a compatible share and keeps receipt work online", async ({page, context}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  const manifest = await page.request.get("/manifest.webmanifest");
  expect(manifest.ok()).toBeTruthy();
  expect(await manifest.json()).toMatchObject({display:"standalone", share_target:{method:"POST",action:"/share/receipt"}});
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
  await page.getByRole("button", {name:"Start workspace", exact:true}).click();
  await expect(page.getByRole("heading",{name:"Spending overview"})).toBeVisible();
  await page.evaluate(() => {
    const form = document.createElement("form");
    form.id = "share-fixture";
    form.method = "POST";
    form.action = "/share/receipt";
    form.enctype = "multipart/form-data";
    const input = document.createElement("input");
    input.type = "file";
    input.name = "receipt";
    form.append(input);
    document.body.append(form);
  });
  await page.locator("#share-fixture input").setInputFiles(fixture("clean_gst.png"));
  await page.locator("#share-fixture").evaluate((form: HTMLFormElement) => form.submit());
  await expect(page.getByText("Shared receipt ready")).toBeVisible();
  await page.getByRole("button",{name:"Upload shared receipt"}).click();
  await expect(page.getByRole("row").filter({hasText:"clean_gst.png"}).getByText("Verified",{exact:true})).toBeVisible({timeout:75_000});
  await page.getByRole("button", {name:"Open menu"}).click();
  await page.getByRole("button", {name:"Shared expenses", exact:true}).click();
  await page.getByRole("button", {name:"New group"}).click();
  await page.getByLabel("Group name").fill("Mobile lunch");
  await page.getByLabel("Participant names, separated by commas").fill("Taylor, Morgan");
  await page.getByRole("button", {name:"Create group"}).click();
  await page.getByRole("button", {name:"Split a receipt"}).click();
  await page.getByLabel("Verified receipt").selectOption({label: "Demo Garden Cafe · INR 850.00 · 2026-12-01"});
  await page.getByLabel("Paid by Taylor").fill("850");
  await page.getByRole("button", {name:"Preview split"}).click();
  await expect(page.getByRole("heading", {name:"Allocation preview"})).toBeVisible();
  const fit = await page.evaluate(() => document.documentElement.scrollWidth === window.innerWidth);
  expect(fit).toBeTruthy();
  await screenshot(page, "release-mobile-split.png");
  await page.getByRole("button", {name:"Open menu"}).click();
  await page.getByRole("button", {name:"Capture", exact:true}).click();
  await expect(page.getByRole("heading", {name:"Telegram", exact:true})).toBeVisible();
  if (process.env.RECEIPTOR_TEST_TELEGRAM) {
    await expect(page.getByRole("heading", {name:"Telegram notifications"})).toBeVisible();
  } else {
    await expect(page.getByText(/Telegram is disabled/)).toBeVisible();
  }
  await screenshot(page, "release-mobile-capture.png");
  await context.setOffline(true);
  await expect(page.getByText("You’re offline. Reconnect to upload, review or export.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", {name:"You’re offline"})).toBeVisible();
});

test("manual expense reaches the same ledger and an item split preserves the invoice adjustment", async ({page}) => {
  await page.setViewportSize({width:1250,height:880});
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace", exact:true}).click();
  await page.getByRole("button", {name:"Upload receipts"}).click();
  await page.getByText("Add a manual expense", {exact:true}).click();
  await page.getByLabel("Merchant", {exact:true}).fill("Test Orchard Cafe");
  await page.getByLabel("Expense date").fill("2026-12-09");
  await page.getByLabel("Total", {exact:true}).fill("120.00");
  await page.getByRole("button", {name:"Record expense"}).click();
  const manual = page.getByRole("row").filter({hasText:"Manual expense.json"});
  await expect(manual.getByText("Verified", {exact:true})).toBeVisible();
  await manual.getByRole("button", {name:"Manual expense.json User entry"}).click();
  await expect(page.getByRole("heading", {name:"Manual expense", exact:true})).toBeVisible();
  await page.getByRole("button", {name:"Shared expenses", exact:true}).click();
  await page.getByRole("button", {name:"New group"}).click();
  await page.getByLabel("Group name").fill("Shared errands");
  await page.getByLabel("Participant names, separated by commas").fill("Alex, Morgan");
  await page.getByRole("button", {name:"Create group"}).click();
  await page.getByRole("button", {name:"Split a receipt"}).click();
  const editor = page.getByRole("region", {name:"Bill splitting editor"});
  await editor.getByLabel("Verified receipt").selectOption({label:"Test Orchard Cafe · INR 120.00 · 2026-12-09"});
  await editor.getByLabel("Split method").selectOption("items");
  await editor.getByRole("button", {name:"Add receipt item"}).click();
  await editor.getByLabel("Item 1 description").fill("Lunch for two");
  await editor.getByLabel("Item 1 amount").fill("100");
  await editor.getByRole("checkbox", {name:"Alex", exact:true}).check();
  await editor.getByRole("checkbox", {name:"Morgan", exact:true}).check();
  await editor.getByLabel("Paid by Alex").fill("120");
  await editor.getByRole("button",{name:"Preview split"}).click();
  await expect(editor.getByText("Proportional invoice adjustment INR 20.00")).toBeVisible();
  await expect(editor.getByText("Owes INR 60.00", {exact:true})).toHaveCount(2);
  await editor.getByRole("button",{name:"Save allocation"}).click();
  await expect(page.getByText("INR 120.00",{exact:true}).first()).toBeVisible();
  await page.getByRole("button",{name:"Overview",exact:true}).click();
  await expect(page.getByRole("button",{name:"View verified spending proof"}).locator("strong")).toHaveText("INR 120.00");
});

test("payment purpose confirmation adds a source-backed payment once", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace", exact:true}).click();
  await page.getByRole("button", {name:"Upload receipts"}).click();
  await page.locator("#receipt-input").setInputFiles(resolve(process.cwd(), "../../fixtures/payment_screenshot_synthetic.jpg"));
  const payment = page.getByRole("row").filter({hasText:"payment_screenshot_synthetic.jpg"});
  await expect(payment.getByText("Payment needs review", {exact:true})).toBeVisible({timeout:75_000});
  await payment.getByRole("button", {name:/payment_screenshot_synthetic.jpg/}).first().click();
  await expect(page.getByLabel("Payee", {exact:true})).toHaveValue("Alder Books");
  await expect(page.getByLabel("Transaction amount", {exact:true})).toHaveValue("240");
  await expect(page.getByText("Confirm the payment purpose", {exact:true})).toBeVisible();
  await expect(page.getByText("Not applicable", {exact:true})).toBeVisible();
  await expect(page.getByLabel("Subtotal", {exact:true})).toHaveCount(0);
  await page.getByLabel("Payment direction", {exact:true}).selectOption("incoming");
  await expect(page.getByText(/The original shows payment direction as outgoing/)).toBeVisible();
  await expect(page.getByRole("button", {name:"Save & Complete Verification", exact:true})).toBeDisabled();
  await page.getByLabel("Payment direction", {exact:true}).selectOption("outgoing");
  await page.getByLabel("Payment purpose", {exact:true}).selectOption("merchant_expense");
  await page.getByRole("button", {name:"Save & Complete Verification", exact:true}).click();
  await expect(page.getByText("Payment confirmed and included in verified spending.")).toBeVisible();
  await expect(page.getByText("Confirm the payment purpose", {exact:true})).toHaveCount(0);
  await expect(page.getByRole("button", {name:"Save & Complete Verification", exact:true})).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth)).toBeTruthy();

  // Inject an unconfirmed AI reading into the detail response to exercise candidate selection
  // without paying for a model call or treating the simulated reading as source evidence.
  const apiBase = process.env.RECEIPTOR_TEST_API_URL ?? "http://localhost:8000";
  const detailPattern = `${apiBase}/api/receipts/*`;
  await page.route(detailPattern, async route => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({response, json:{...data, fields:{...data.fields, merchant:{
      ...data.fields.merchant, value:null, status:"unsupported", source_kind:"model",
      alternatives:["Alder Books"], ai_candidates:["Alder Books"],
    }}}});
  });
  await page.getByRole("button", {name:"Open menu"}).click();
  await page.getByRole("button", {name:"Inbox", exact:true}).click();
  await payment.getByRole("button", {name:/payment_screenshot_synthetic.jpg/}).first().click();
  await expect(page.getByLabel("Payee", {exact:true})).toHaveValue("");
  await page.getByRole("button", {name:"Review Again", exact:true}).click();
  await page.getByRole("button", {name:"Use Alder Books · AI suggestion", exact:true}).click();
  await expect(page.getByLabel("Payee", {exact:true})).toHaveValue("Alder Books");
  await page.unroute(detailPattern);
  await page.getByRole("button", {name:"Save & Complete Verification", exact:true}).click();
  await expect(page.locator(".field-merchant")).toContainText("User confirmed");
  await page.getByRole("button", {name:"Reprocess Document", exact:true}).click();
  await expect(page.locator(".receipt-history")).toContainText("reprocessed", {timeout:60_000});
  await expect(page.locator(".field-merchant")).toContainText("User confirmed");
  await expect(page.getByLabel("Payee", {exact:true})).toHaveValue("Alder Books");
});

test("Telegram preferences persist and receipt links open the authorized studio", async ({page}) => {
  test.skip(!process.env.RECEIPTOR_TEST_TELEGRAM, "Uses the local API with Telegram settings configured");
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace"}).click();
  await page.goto("/?section=Capture");
  await expect(page.getByRole("heading", {name:"Telegram notifications"})).toBeVisible();
  await expect(page.getByLabel("Processing started")).toHaveCount(0);
  await expect(page.getByLabel("Upload acknowledgements")).toHaveCount(0);
  for (const width of [390, 1280]) {
    await page.setViewportSize({width, height: 844});
    const aligned = await page.locator(".notification-options > .check-label").evaluateAll(labels =>
      labels.every(label => {
        const box = label.querySelector("input")!.getBoundingClientRect();
        const copy = label.querySelector("span")!.getBoundingClientRect();
        return box.right <= copy.left && copy.right <= label.getBoundingClientRect().right + 1;
      }));
    expect(aligned).toBeTruthy();
    expect(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth)).toBeTruthy();
  }
  await page.getByLabel("Processing failures").uncheck();
  await page.getByLabel("Spending summary").selectOption("weekly");
  await page.getByLabel("Time zone").fill("Asia/Kolkata");
  await page.getByLabel("Quiet hours start").fill("22:00");
  await page.getByLabel("Quiet hours end").fill("07:00");
  await page.getByRole("button", {name:"Save preferences"}).click();
  await expect(page.getByRole("status")).toHaveText("Notification preferences saved.");
  await page.goto("/?section=Capture");
  await expect(page.getByLabel("Processing failures")).not.toBeChecked();
  await expect(page.getByLabel("Spending summary")).toHaveValue("weekly");
  await expect(page.getByLabel("Quiet hours start")).toHaveValue("22:00");
  await page.getByLabel("Enable notifications").uncheck();
  await page.getByRole("button", {name:"Save preferences"}).click();
  await expect(page.getByRole("status")).toHaveText("Notification preferences saved.");

  const rows = await page.evaluate(async endpoint => {
    const workspace = JSON.parse(sessionStorage.getItem("receiptor-workspace-v1")!);
    const headers = {"Authorization": `Bearer ${workspace.token}`};
    // Exercise an authorized deep link with a real saved receipt from the existing manual path.
    const response = await fetch(`${endpoint}/api/workspaces/${workspace.id}/expenses/manual`, {
      method: "POST", headers: {...headers, "Content-Type": "application/json"}, body: JSON.stringify({
        request_key: crypto.randomUUID(), merchant:"Synthetic receipt link", date:"2026-12-08", currency:"INR", total:"50.00",
      }),
    });
    return response.json();
  }, process.env.RECEIPTOR_TEST_API_URL ?? "http://localhost:8000");
  expect(rows.receipt_id).toBeTruthy();
  await page.goto(`/?receipt=${rows.receipt_id}`);
  await expect(page.getByRole("heading", {name:"Manual expense"})).toBeVisible();
  await expect(page.getByLabel("Merchant", {exact:true})).toHaveValue("Synthetic receipt link");
});

test("mobile wallet review enters verified spending once and previews the accounting export", async ({page}) => {
  await page.setViewportSize({width:375,height:820});
  await page.goto("/");
  await page.getByRole("button", {name:"Start workspace"}).click();
  await page.getByRole("button", {name:"Upload receipts"}).click();
  await page.locator("#receipt-input").setInputFiles(fixture("payment_success.png"));
  const payment = page.getByRole("row").filter({hasText:"payment_success.png"});
  await payment.getByRole("button", {name:"Open payment_success.png", exact:true}).click();
  await expect(page.getByLabel("Document type")).toHaveValue("payment");
  await page.getByLabel("Amount means").selectOption("paid");
  await page.getByLabel("Payment direction").selectOption("outgoing");
  await page.getByLabel("Payment status").selectOption("successful");
  await page.getByLabel("Payment purpose").selectOption("merchant_expense");
  await page.getByRole("button", {name:"Save & Complete Verification"}).click();
  await expect(page.getByText("Payment confirmed and included in verified spending.")).toBeVisible();
  await expect(page.getByRole("button", {name:"Save & Complete Verification"})).toBeDisabled();
  await expect(page.locator(".studio-indicators")).toContainText("Verified");
  await page.getByRole("button", {name:"Open menu"}).click();
  await page.getByRole("button", {name:"Reports", exact:true}).click();
  await page.getByRole("button", {name:"Preview export"}).click();
  await expect(page.getByText("1 record · INR 850.00")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", {name:"Download accounting file"}).click(),
  ]);
  expect(file.suggestedFilename()).toBe("receiptor-generic.csv");
  expect(readFileSync((await file.path())!, "utf8")).toContain("850.00");
});
