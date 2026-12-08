import { execFileSync } from "node:child_process";
import { setTimeout } from "node:timers/promises";

const head = process.env.GITHUB_SHA;
if (!head || !/^[a-f0-9]{40}$/.test(head)) throw new Error("GITHUB_SHA must name the revision to verify.");
const frontend = process.env.CLOUDVAULT_TEST_URL;
const backend = process.env.CLOUDVAULT_BACKEND_URL;
const revisions = (dir) => new Set([head, execFileSync("git", ["rev-list", "-1", head, "--", dir, "render.yaml"], { encoding: "utf8" }).trim()]);
const webRevisions = revisions("frontend");
const apiRevisions = revisions("backend");
async function checkRevision(name, url, accepted, readRevision, deadline) {
  let response;
  try {
    const timeout = Math.min(120_000, Math.max(1, deadline - Date.now()));
    response = await fetch(url, { signal: AbortSignal.timeout(timeout) });
    const revision = response.ok ? await readRevision(response) : null;
    const known = /^[a-f0-9]{40}$/.test(revision);
    console.log(name, "HTTP", response.status, known ? revision : "revision unavailable");
    return response.ok && known && accepted.has(revision);
  } catch (error) {
    console.log(name, response ? `HTTP ${response.status}` : "request failed", error.name, error.cause?.code || "");
    return false;
  } finally {
    if (response?.body && !response.bodyUsed) await response.body.cancel().catch(() => {});
  }
}

const deadline = Date.now() + 15 * 60_000;
for (;;) {
  const [webReady, apiReady] = await Promise.all([
    checkRevision("Frontend /login", new URL("/login", frontend), webRevisions,
      response => response.headers.get("X-CloudVault-Revision"), deadline),
    checkRevision("Backend /health/ready", new URL("/health/ready", backend), apiRevisions,
      async response => {
        const data = await response.json();
        return data.status === "ready" ? data.revision : null;
      }, deadline),
  ]);
  if (webReady && apiReady) break;
  const remaining = deadline - Date.now();
  if (remaining <= 0) throw new Error("The hosts did not serve the expected healthy revisions within 15 minutes.");
  await setTimeout(Math.min(20_000, remaining));
}
