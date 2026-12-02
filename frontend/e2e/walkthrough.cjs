// End-to-end walkthrough against a running SALMA with demo data (python -m app.cli seed-demo).
// Usage: OUT=/path/to/shots BASE=http://127.0.0.1:8000 node e2e/walkthrough.cjs
const { chromium, devices } = require("playwright");

const OUT = process.env.OUT || "./shots";
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const OWNER_PIN = process.env.OWNER_PIN || "4321";
const errors = [];

async function ctxWith(browser, token, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, deviceScaleFactor: 1, ...opts });
  await ctx.addInitScript((t) => { localStorage.setItem("salma.device", t); }, token);
  const page = await ctx.newPage();
  page.on("console", (m) => { if (m.type() === "error") errors.push(`[${token.slice(5, 14)}] ${m.text()}`); });
  page.on("pageerror", (e) => errors.push(`[pageerror] ${e.message}`));
  return page;
}

async function pin(page, code, p) {
  await page.goto(BASE + "/");
  for (const d of code) await page.click(`.pinpad button:text-is("${d}")`);
  await page.click(".pinpad button:nth-child(12)");
  for (const d of p) await page.click(`.pinpad button:text-is("${d}")`);
  await page.click(".pinpad button:nth-child(12)");
  await page.waitForSelector(".sidebar", { timeout: 8000 });
}

async function step(name, fn) {
  try { await fn(); console.log("ok  ", name); }
  catch (e) { console.log("FAIL", name, "-", e.message.split("\n")[0]); throw e; }
}

(async () => {
  const browser = await chromium.launch();
  let owner, pos, kds;

  await step("owner signs in", async () => {
    owner = await ctxWith(browser, "demo-owner-phone-token-00000000001");
    await owner.goto(BASE + "/");
    await owner.fill("input[autocomplete=username]", "owner");
    await owner.fill("input[type=password]", "owner-pass-123");
    await owner.click('button:has-text("دخول")');
    await owner.waitForSelector(".hero-value");
    await owner.screenshot({ path: `${OUT}/01-owner-dashboard-empty.png`, fullPage: true });
  });

  await step("cashier drive-through order to kitchen", async () => {
    pos = await ctxWith(browser, "demo-pos-offcafe-token-000000000001");
    await pin(pos, "0101", "1234");
    await pos.goto(BASE + "/pos");
    await pos.waitForSelector(".item-btn");
    await pos.click('.chip:has-text("سيارات")');
    await pos.fill('input[placeholder="DXB A 12345"]', "DXB A 12345");
    await pos.fill('input[placeholder="لاندكروزر أبيض"]', "لاندكروزر أبيض");
    await pos.click('.item-btn:has-text("أفوقاتو")');
    await pos.waitForSelector(".ticket .line");
    await pos.click('.item-btn:has-text("قهوة ساخنة 9")');
    await pos.waitForTimeout(400);
    await pos.click('button:has-text("إرسال للمطبخ")');
    await pos.waitForTimeout(500);
    await pos.screenshot({ path: `${OUT}/02-pos-drive-through.png`, fullPage: true });
  });

  await step("cashier takes cash payment", async () => {
    await pos.click('.ticket button:has-text("دفع")');
    await pos.waitForSelector(".pay-methods");
    await pos.fill(".modal input[inputmode=decimal]", "50");
    await pos.screenshot({ path: `${OUT}/03-pos-pay.png` });
    await pos.click('button:has-text("تأكيد الدفع")');
    await pos.waitForSelector(".ticket .banner.good");
  });

  await step("cancel after kitchen becomes an approval request", async () => {
    await pos.click('.ticket button:has-text("طلب جديد")');
    await pos.click('.item-btn:has-text("باستا ألفريدو مكس")');
    await pos.waitForTimeout(300);
    await pos.click('button:has-text("إرسال للمطبخ")');
    await pos.waitForTimeout(300);
    await pos.click('.ticket button:has-text("إلغاء")');
    await pos.fill(".modal textarea", "العميل غادر بدون ما يدفع");
    await pos.click('.modal button:has-text("تأكيد")');
    await pos.waitForSelector(".ticket .banner.high");
    await pos.screenshot({ path: `${OUT}/04-pos-pending-approval.png`, fullPage: true });
  });

  await step("owner sees the warning live and denies with PIN", async () => {
    await owner.waitForSelector(".alert-card.critical", { timeout: 8000 });
    await owner.screenshot({ path: `${OUT}/05-owner-dashboard-live.png`, fullPage: true });
    await owner.click('.alert-card.high button:has-text("رفض")');
    await owner.fill(".modal input[type=password]", OWNER_PIN);
    await owner.click('.modal button:has-text("تأكيد")');
    await owner.waitForSelector(".modal", { state: "detached", timeout: 8000 });
  });

  await step("kitchen display shows tickets", async () => {
    kds = await ctxWith(browser, "demo-kds-offcafe-token-000000000001");
    await pin(kds, "0103", "1234");
    await kds.goto(BASE + "/kitchen");
    await kds.waitForSelector(".kds-card");
    await kds.screenshot({ path: `${OUT}/06-kitchen.png`, fullPage: true });
  });

  await step("cash page: supplier purchase and partner withdrawal", async () => {
    await pos.goto(BASE + "/cash");
    await pos.waitForSelector(".type-grid");
    await pos.fill(".card input[inputmode=decimal]", "150");
    await pos.fill("input[list=suppliers]", "علي برمان للخضار");
    await pos.click('button:has-text("حفظ")');
    await pos.waitForSelector("table.table");
    await pos.click('.type-btn:has-text("سحب مالك")');
    await pos.fill(".card input[inputmode=decimal]", "20");
    await pos.locator(".field", { hasText: "الشريك الذي أخذ المبلغ" }).locator("select").selectOption({ index: 1 });
    await pos.click('button:has-text("حفظ")');
    await pos.waitForTimeout(600);
    await pos.screenshot({ path: `${OUT}/07-cash.png`, fullPage: true });
  });

  await step("closing: blind count, review, blocked on shortage", async () => {
    await pos.goto(BASE + "/closing");
    await pos.waitForSelector(".steps");
    await pos.screenshot({ path: `${OUT}/08-closing-open-items.png`, fullPage: true });
    await pos.click('button:has-text("التالي")');
    await pos.waitForSelector(".denoms");
    const inputs = await pos.$$(".denom input");
    await inputs[4].fill("1");
    await pos.click('button:has-text("إرسال العدّ")');
    await pos.waitForSelector(".step.active:has-text('ماكينات')");
    await pos.click('.step:has-text("المراجعة")');
    await pos.waitForSelector(".paper");
    await pos.screenshot({ path: `${OUT}/09-closing-review.png`, fullPage: true });
    await pos.click('button:has-text("التالي: الإرسال")');
    await pos.click('button:has-text("إرسال التقفيل")');
    await pos.waitForSelector(".card .banner.critical");
    await pos.screenshot({ path: `${OUT}/10-closing-blocked.png`, fullPage: true });
  });

  await step("owner: alerts, order timeline, rights grid", async () => {
    await owner.goto(BASE + "/alerts");
    await owner.waitForSelector(".alert-card");
    await owner.screenshot({ path: `${OUT}/11-alerts.png`, fullPage: true });
    await owner.goto(BASE + "/orders");
    await owner.waitForSelector("table.table tbody tr");
    await owner.click("table.table tbody tr");
    await owner.waitForSelector(".timeline");
    await owner.waitForTimeout(500);
    await owner.screenshot({ path: `${OUT}/12-order-timeline.png` });
    await owner.goto(BASE + "/settings?tab=rights");
    await owner.waitForSelector(".perm-grid");
    await owner.screenshot({ path: `${OUT}/13-rights.png`, fullPage: true });
  });

  await step("owner on iPhone", async () => {
    const phoneCtx = await browser.newContext({ ...devices["iPhone 13"] });
    await phoneCtx.addInitScript(() => localStorage.setItem("salma.device", "demo-owner-phone-token-00000000001"));
    const phone = await phoneCtx.newPage();
    phone.on("pageerror", (e) => errors.push(`[phone] ${e.message}`));
    await phone.goto(BASE + "/");
    await phone.fill("input[autocomplete=username]", "owner");
    await phone.fill("input[type=password]", "owner-pass-123");
    await phone.click('button:has-text("دخول")');
    await phone.waitForSelector(".hero-value");
    await phone.waitForTimeout(500);
    await phone.screenshot({ path: `${OUT}/14-iphone-dashboard.png` });
  });

  await step("English, left-to-right", async () => {
    await owner.goto(BASE + "/dashboard");
    await owner.waitForSelector(".hero-value");
    await owner.click('.sidebar button:has-text("English")');
    await owner.waitForSelector('html[dir="ltr"]');
    await owner.screenshot({ path: `${OUT}/15-dashboard-english.png` });
    await owner.click('.sidebar button:has-text("العربية")');
  });

  console.log("console/page errors:", errors.length ? errors : "none");
  await browser.close();
})().catch((e) => { console.log("errors so far:", errors); process.exit(1); });
