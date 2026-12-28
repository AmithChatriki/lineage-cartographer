// Opens the built demo in Chrome and presses what a visitor would press. Run after build.py, where Chrome is installed.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const TYPES = {
  ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript",
  ".json": "application/json", ".wasm": "application/wasm", ".woff2": "font/woff2",
};
// GitHub Pages serves the site from a folder, so an address that starts at the root would break only there.
const FOLDER = "/lineage-cartographer/";
const dist = new URL("./dist/", import.meta.url);

let server, browser, address;
before(async () => {
  server = createServer(async ({ url }, answer) => {
    const path = url.startsWith(FOLDER) ? url.slice(FOLDER.length) || "index.html" : "outside the folder";
    try {
      const content = await readFile(new URL(path, dist));
      answer.writeHead(200, { "Content-Type": TYPES[extname(path)] ?? "application/octet-stream" }).end(content);
    } catch {
      answer.writeHead(404).end();
    }
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  address = `http://127.0.0.1:${server.address().port}${FOLDER}`;
  browser = await chromium.launch({ channel: "chrome" });
});
after(async () => {
  await browser?.close();
  server.close();
});

/** Opens the page and collects what it should never do: log an error, or ask another site for anything. */
async function visit(size) {
  const page = await browser.newPage({ viewport: size });
  const wrong = [];
  page.on("console", message => message.type() === "error" && wrong.push(message.text()));
  page.on("pageerror", error => wrong.push(String(error)));
  page.on("request", request => {
    if (!request.url().startsWith(address) && !/^(data|blob):/.test(request.url())) wrong.push(request.url());
  });
  await page.goto(address);
  await page.locator("#map .stop").first().waitFor();
  return { page, wrong };
}

for (const size of [{ width: 1280, height: 900 }, { width: 375, height: 800 }]) {
  test(`every question can be followed to its last stop, ${size.width} pixels wide`, async () => {
    const { page, wrong } = await visit(size);
    const questions = page.locator("#questions button");
    assert.equal(await questions.count(), 3);
    for (const question of await questions.all()) {
      await question.click();
      const stops = await page.locator("#map .stop").count();
      for (let at = 1; at < stops; at++) await page.locator("#stop").getByRole("button", { name: "Next stop" }).click();
      await page.getByText(`Stop ${stops} of ${stops}`).waitFor();
      await page.locator("#stop").getByRole("button", { name: "Back to the start" }).click();
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(overflow <= 0, `the page is ${overflow} pixels too wide`);
    assert.deepEqual(wrong, []);
  });
}

test("the tool runs live on both examples and on a visitor's own file, and asks no other site for anything", async () => {
  const { page, wrong } = await visit({ width: 1280, height: 900 });
  const done = models => page.getByText(`Done. All ${models} tables were traced here`).waitFor({ timeout: 90_000 });
  const stops = page.locator("#own-map .stop");

  await page.getByRole("button", { name: "Healthcare example" }).click();
  await done(309);
  await page.locator("#finding", { hasText: "age_group is built through 12 earlier tables" }).waitFor();
  assert.equal(await stops.count(), 13);
  await page.getByRole("button", { name: "What a column changes" }).click();
  await page.locator("#finding", { hasText: "A change to birth_date reaches 5 other tables" }).waitFor();
  await page.locator("#column").selectOption("social_security_number");
  await page.locator("#finding", { hasText: "A change to social_security_number reaches" }).waitFor();
  assert.ok(await stops.count() > 1);

  await page.getByRole("button", { name: "Basketball example" }).click();
  await done(68);

  await page.locator("#file").setInputFiles({
    name: "manifest.json.gz", mimeType: "application/gzip",
    buffer: await readFile(fileURLToPath(new URL("../projects/tuva/manifest.json.gz", import.meta.url))),
  });
  await done(309);
  assert.deepEqual(wrong, []);
});
