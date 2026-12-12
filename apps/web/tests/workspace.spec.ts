import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const fixture = (name: string) => resolve(process.cwd(), "../../fixtures/samples", name);
const evidence = (name: string) => resolve(process.cwd(), "../../docs/evidence", name);
const screenshot = (page: Page, name: string) => process.env.RECEIPTOR_SAVE_EVIDENCE === "1"
  ? page.screenshot({ path: evidence(name), fullPage: true, animations: "disabled" }) : Promise.resolve();

test("desktop mixed batch, verification, proof, query and CSV from fresh local workspace", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const exceptions: string[] = [];
  page.on("pageerror", error => exceptions.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Every expense. Every source." })).toBeVisible();
  await screenshot(page, "desktop-landing.png");
  await page.getByRole("button", { name: "Start workspace" }).click();
  await page.getByRole("button", { name: "Upload receipts" }).click();
  await page.locator('input[type="file"]').setInputFiles([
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
  await page.getByLabel("Category", { exact: true }).selectOption("office");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Corrections saved.")).toBeVisible();
  await page.getByRole("button", { name: "Overview", exact:true }).click();
  await expect(page.getByRole("button", { name: "View verified spending proof" }).locator("strong")).not.toHaveText("INR0.00");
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
  await page.locator('input[type="file"]').setInputFiles(fixture("clean_gst.png"));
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
  await page.getByRole("button",{name:"Date",exact:true}).click();
  await expect(page.getByRole("button",{name:"Date",exact:true})).toHaveAttribute("aria-pressed","true");
  await page.getByRole("button",{name:/^2026-12-01/}).click();
  await expect(page.getByText("across verified sources")).toBeVisible();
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
