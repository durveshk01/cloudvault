import { createHash, randomBytes, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test, type APIRequestContext } from "@playwright/test";

test("two accounts manage, share, revoke, recover and purge a real file", async ({ page, playwright, baseURL }) => {
  const run = randomUUID();
  const ownerEmail = "vault-owner-" + run + "@example.com";
  const readerEmail = "vault-reader-" + run + "@example.com";
  const password = "Cv9!" + randomBytes(20).toString("hex");
  const fixture = Buffer.from("CloudVault round trip " + run);
  const digest = createHash("sha256").update(fixture).digest("hex");
  const filename = "résumé.txt";
  const renamed = "reviewed résumé.txt";
  const folder = "Project notes";
  const origin = new URL(baseURL!).origin;
  const reader = await playwright.request.newContext({ baseURL, extraHTTPHeaders: { Origin: origin } });
  const guest = await playwright.request.newContext({ baseURL });
  const owner = page.context().request;
  const errors: string[] = [];
  const failed: string[] = [];
  page.on("pageerror", (error) => errors.push(error.name));
  const sessionProbe = (url: string) => /\/api\/auth\/(me|refresh)(?:\?|$)/.test(url);
  page.on("console", (message) => {
    if (message.type() === "error" && !sessionProbe(message.location().url)) errors.push(message.type());
  });
  page.on("response", (res) => {
    if (res.status() >= 400 && !(res.status() === 401 && sessionProbe(res.url()))) failed.push(res.status() + " " + new URL(res.url()).pathname);
  });
  page.on("requestfailed", (req) => { if (!req.failure()?.errorText.includes("ABORTED")) failed.push(new URL(req.url()).pathname); });
  page.on("dialog", (dialog) => dialog.accept());
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const action = async (file: string, name: string) => {
    await button("Actions for " + file).click();
    await button(name).click();
  };
  const cleanup = async (client: APIRequestContext, email: string) => {
    const headers = { Origin: origin };
    if (!(await client.get("/api/auth/me")).ok()) {
      const login = await client.post("/api/auth/login", { headers, data: { email, password } });
      expect(login.status(), "cleanup login").toBe(200);
    }
    const res = await client.delete("/api/users/me", { headers, data: { current_password: password } });
    expect(res.status(), "delete isolated test account").toBe(200);
  };
  let ownerCreated = false;
  let readerCreated = false;
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
    await page.goto("/register");
    await page.locator("#register-name").fill("Vault Owner");
    await page.locator("#register-email").fill(ownerEmail);
    await page.locator("#register-password").fill(password);
    await page.locator("#register-confirm-password").fill(password);
    const registered = page.waitForResponse((r) => r.url().endsWith("/api/auth/register") && r.request().method() === "POST");
    await page.locator("button[type=submit]").click();
    expect((await registered).status()).toBe(201);
    ownerCreated = true;
    await expect(page).toHaveURL(/\/dashboard$/);
    expect((await reader.post("/api/auth/register", { data: {
      full_name: "Vault Reader", email: readerEmail, password, confirm_password: password,
    } })).status()).toBe(201);
    readerCreated = true;
    expect((await reader.post("/api/auth/login", { data: { email: readerEmail, password } })).status()).toBe(200);

    await button("Open navigation menu").click();
    await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "My Files" }).click();
    await expect(page).toHaveURL(/\/files$/);
    await page.setViewportSize({ width: 820, height: 1180 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(821);
    await button("Upload File").click();
    const upload = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/files/upload");
    await page.getByLabel("Choose files to upload").setInputFiles({ name: filename, mimeType: "text/plain", buffer: fixture });
    await expect(page.getByRole("progressbar", { name: filename + " upload progress" })).toHaveAttribute("aria-valuenow", "100");
    const uploaded = await (await upload).json();
    expect(uploaded.checksum).toBe(digest);
    const path = "/api/files/" + uploaded.id;
    await button("Done").click();
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/dashboard");
    await expect(page.getByText(filename, { exact: true }).first()).toBeVisible();
    await page.goto("/files");
    await expect(page.getByRole("heading", { level: 1, name: "My Files" })).toHaveCount(1);
    const audioFilter = button("Audio");
    const audioList = page.waitForResponse((res) => {
      const url = new URL(res.url());
      return url.pathname === "/api/files" && url.searchParams.get("category") === "audio";
    });
    await audioFilter.click();
    expect((await (await audioList).json()).items).toHaveLength(0);
    await expect(audioFilter).toHaveAttribute("aria-pressed", "true");
    await button("Documents").click();
    await expect(button("Actions for " + filename)).toBeVisible();
    await button("All Files").click();
    await button("New Folder").click();
    await page.getByPlaceholder("e.g. Invoices, Project Assets").fill(folder);
    await button("Create Folder").click();
    await action(filename, "Move");
    const destination = page.getByRole("dialog");
    await destination.getByRole("button", { name: folder, exact: true }).click();
    await destination.getByRole("button", { name: "Move here", exact: true }).click();
    await expect(destination).toHaveCount(0);
    await button(folder).click();
    await action(filename, "Rename");
    await page.locator("#organize-name").fill(renamed);
    await page.getByRole("dialog").getByRole("button", { name: "Rename", exact: true }).click();
    const search = page.locator("#global-file-search");
    await search.fill(renamed);
    await search.press("Enter");
    await button(renamed).click();
    await expect(page.getByRole("dialog").locator("pre")).toHaveText(fixture.toString());
    const saving = page.waitForEvent("download");
    await button("Download file").click();
    const saved = await saving;
    expect(saved.suggestedFilename()).toBe(renamed);
    expect(createHash("sha256").update(await readFile((await saved.path())!)).digest("hex")).toBe(digest);
    await button("Close file preview").click();
    expect((await guest.get(path + "/download")).status()).toBe(401);
    expect([403, 404]).toContain((await reader.get(path + "/download")).status());
    await action(renamed, "Share");
    await page.getByLabel("Collaborator email address").fill(readerEmail);
    await page.getByRole("dialog").getByRole("button", { name: "Share", exact: true }).click();
    await expect(page.getByTitle("Revoke access")).toBeVisible();
    expect(await (await reader.get(path + "/download")).body()).toEqual(fixture);
    await page.getByTitle("Revoke access").click();
    await expect(page.getByTitle("Revoke access")).toHaveCount(0);
    expect([403, 404]).toContain((await reader.get(path + "/download")).status());
    await button("Close sharing dialog").click();
    const link = await owner.post(path + "/share-links", {
      headers: { Origin: origin }, data: { permission: "download", password, max_downloads: 2 },
    });
    expect(link.status()).toBe(201);
    const sharing = await link.json();
    const publicPath = "/api/public/shares/" + sharing.token + "/download";
    const shared = await guest.post(publicPath, { headers: { "X-Share-Password": password } });
    expect(shared.status()).toBe(200);
    expect(await shared.body()).toEqual(fixture);
    expect((await owner.delete("/api/share-links/" + sharing.id, { headers: { Origin: origin } })).ok()).toBe(true);
    expect([404, 410]).toContain((await guest.post(publicPath, { headers: { "X-Share-Password": password } })).status());
    const moveToTrash = async () => {
      const [response] = await Promise.all([
        page.waitForResponse(res => res.request().method() === "DELETE" && new URL(res.url()).pathname === path),
        action(renamed, "Move to Trash"),
      ]);
      expect(response.status()).toBe(200);
      await expect(button("Actions for " + renamed)).toHaveCount(0);
    };
    await moveToTrash();
    await page.goto("/trash");
    const row = page.getByRole("row").filter({ hasText: renamed });
    await row.getByRole("button", { name: "Restore" }).click();
    await expect(row).toHaveCount(0);
    expect(await (await owner.get(path + "/download")).body()).toEqual(fixture);
    await page.goto("/recent");
    await moveToTrash();
    await page.goto("/trash");
    await row.getByTitle("Delete Permanently").click();
    await expect(row).toHaveCount(0);
    await button("Open account menu").click();
    await button("Sign Out").click();
    await expect(page).toHaveURL(/\/login$/);
    await page.locator("#email").fill(ownerEmail);
    await page.locator("#password").fill(password);
    await page.locator("button[type=submit]").click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto("/files");
    await expect(button(folder)).toBeVisible();
    expect((await owner.get(path)).status()).toBe(404);
    expect(errors, "browser exceptions").toEqual([]);
    expect(failed, "unexpected server and network failures").toEqual([]);
  } finally {
    try {
      if (readerCreated) await cleanup(reader, readerEmail);
    } finally {
      if (ownerCreated) await cleanup(owner, ownerEmail);
      await reader.dispose();
      await guest.dispose();
    }
  }
});


test("a reselected file resumes at the committed offset and older versions download intact", async ({ page, baseURL }) => {
  const run = randomUUID();
  const email = "vault-transfer-" + run + "@example.com";
  const password = "Cv9!" + randomBytes(20).toString("hex");
  const origin = new URL(baseURL!).origin;
  const name = "transfer.bin";
  const block = 4 * 1024 * 1024;
  const bytes = randomBytes(2 * block + 57);
  const input = { name, mimeType: "application/octet-stream", buffer: bytes };
  const button = (text: string) => page.getByRole("button", { name: text, exact: true });
  const api = page.context().request;
  page.on("dialog", (dialog) => dialog.accept());
  expect((await api.post("/api/auth/register", { data: { full_name: "Transfer Test", email, password, confirm_password: password } })).status()).toBe(201);
  try {
    expect((await api.post("/api/auth/login", { headers: { Origin: origin }, data: { email, password } })).status()).toBe(200);
    let interrupted = false;
    const offsets: number[] = [];
    await page.route("**/api/files/upload/resumable/**", async (route) => {
      if (route.request().method() === "PUT") {
        const offset = Number(new URL(route.request().url()).searchParams.get("offset"));
        offsets.push(offset);
        if (!interrupted && offset === block) {
          interrupted = true;
          return route.abort("internetdisconnected");
        }
      }
      return route.continue();
    });
    await page.goto("/files");
    await button("Upload File").click();
    await page.getByLabel("Choose files to upload").setInputFiles(input);
    await expect(button("Retry")).toBeVisible();
    await page.reload();
    await button("Upload File").click();
    await page.getByLabel("Choose files to upload").setInputFiles(input);
    await expect(page.getByText("Uploaded", { exact: true })).toBeVisible({ timeout: 120_000 });
    expect(offsets).toEqual([0, block, block, 2 * block]);
    await button("Done").click();
    await button("Actions for " + name).click();
    await button("Version History").click();
    await button("Upload New Version").click();
    await page.getByLabel("Choose files to upload").setInputFiles({ ...input, buffer: Buffer.from("new revision") });
    await expect(page.getByText("Uploaded", { exact: true })).toBeVisible();
    await button("Done").click();
    const historicalVersion = button("Download version 1");
    await expect(historicalVersion).toBeVisible({ timeout: 90_000 });
    const [original] = await Promise.all([page.waitForEvent("download", { timeout: 120_000 }), historicalVersion.click()]);
    expect(await readFile((await original.path())!)).toEqual(bytes);
    await button("Delete version 1").click();
    await expect(button("Download version 1")).toHaveCount(0);
    const usage = await api.get("/api/storage/usage");
    expect((await usage.json()).used_bytes).toBe(Buffer.byteLength("new revision"));
  } finally {
    const result = await api.delete("/api/users/me", { headers: { Origin: origin }, data: { current_password: password } });
    expect(result.status(), "delete transfer test account").toBe(200);
  }
});
