import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const cwd = process.cwd();
process.chdir("../df/frontend");
const { mockLangGraphAPI } = await import(
  pathToFileURL(resolve("tests/e2e/utils/mock-api.ts"))
);
process.chdir(cwd);
import chrome from "@sparticuz/chromium";
const { chromium } = createRequire(resolve("../df/frontend/package.json"))(
  "@playwright/test",
);
const browser = await chromium.launch({
  executablePath: await chrome.executablePath(),
  args: chrome.args,
});
const page = await browser.newPage({
  baseURL: "http://127.0.0.1:3180",
  locale: "zh-CN",
});
console.log(browser.version());
const child = spawn("../df/backend/.venv/bin/python", ["bridge.py", "../df"], {
  stdio: ["pipe", "pipe", "inherit"],
});
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
async function read(prefix) {
  for (;;) {
    const { done, value } = await lines.next();
    if (done) throw Error("bridge closed");
    if (value.startsWith(prefix)) return value.slice(prefix.length);
  }
}
try {
  const id = await read("READY ");
  await page
    .context()
    .addCookies([
      { name: "locale", value: "zh-CN", url: "http://127.0.0.1:3180" },
    ]);
  const results = [];
  mockLangGraphAPI(page, {
    threads: [
      {
        thread_id: id,
        title: "Approval check",
        messages: [{ id: "user", type: "human", content: "write" }],
      },
    ],
  });
  let chain = Promise.resolve();
  await page.route("**/api/features", (r) =>
    r.fulfill({
      json: {
        run_inputs: true,
        tool_approval: {
          enabled: true,
          default_mode: "ask",
          allowed_modes: ["ask", "auto", "full"],
        },
      },
    }),
  );
  await page.route("**/api/**", async (route) => {
    const req = route.request(),
      url = new URL(req.url());
    const suffix = url.pathname.replace(
      /^\/api\/(langgraph\/)?threads\/[^/]+/,
      "",
    );
    if (
      !url.pathname.includes("/threads/" + id) ||
      ![
        "",
        "/history",
        "/runs",
        "/runs/stream",
        "/state",
        "/inputs",
        "/tool-approvals",
        "/coordination-tasks",
      ].includes(suffix) ||
      !["GET", "POST"].includes(req.method())
    )
      return route.fallback();
    chain = chain.then(async () => {
      const body = req.postDataJSON();
      child.stdin.write(JSON.stringify([req.method(), suffix, body]) + "\n");
      const [status, contentType, data] = JSON.parse(await read("RESULT "));
      if (suffix === "/runs/stream") {
        const result = [
          body.command.resume.responses[0].option_id,
          status,
          status >= 400 ? JSON.parse(data).detail.code : null,
        ];
        console.log(JSON.stringify(result));
        results.push(result);
      } else if (status >= 400) console.error(suffix, status);
      await route.fulfill({ status, contentType, body: data });
    });
    return chain;
  });
  page.on("pageerror", (e) => console.error("page", e.message.slice(0, 240)));
  await page.goto("/workspace/chats/" + id, {
    waitUntil: "domcontentloaded",
    timeout: 90000,
  });
  const card = page.getByTestId("tool-approval-card");
  const click = async (name) => {
    const btn = card.getByRole("button", { name, exact: true });
    await btn.click({ timeout: 25000 });
  };
  for (let i = 0; i < 2; i++) {
    if (i) await page.reload({ waitUntil: "domcontentloaded" });
    await click("全部批准");
    await card.getByRole("alert").waitFor({ timeout: 10000 });
    await page
      .locator("[data-sonner-toast]")
      .first()
      .waitFor({ timeout: 6000 });
    console.log(
      "card",
      await card.getByRole("alert").innerText(),
      "toast",
      await page.locator("[data-sonner-toast]").allTextContents(),
    );
  }
  await click("全部拒绝并结束");
  await card.waitFor({ state: "hidden", timeout: 15000 });
  console.log("cleared");
  await page.reload({ waitUntil: "domcontentloaded" });
  await page
    .getByText("status", { exact: true })
    .first()
    .waitFor({ timeout: 10000 });
  assert.deepEqual(results, [
    ["approve", 409, "no_pending_approval"],
    ["approve", 409, "no_pending_approval"],
    ["reject", 200, null],
  ]);
  assert.equal(await card.count(), 0);
  console.log("reloaded cards", await card.count());
} finally {
  child.stdin.end();
  await browser.close();
  for (;;) {
    const { done, value } = await lines.next();
    if (done) break;
    if (value.startsWith('{"event"')) console.log(value);
  }
}
