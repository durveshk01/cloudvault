import { execFileSync } from "node:child_process";
import { setTimeout } from "node:timers/promises";

const head = process.env.GITHUB_SHA;
if (!head || !/^[a-f0-9]{40}$/.test(head)) throw new Error("GITHUB_SHA must name the revision to verify.");
const frontend = process.env.CLOUDVAULT_TEST_URL;
const backend = process.env.CLOUDVAULT_BACKEND_URL;
const revisions = (dir) => new Set([head, execFileSync("git", ["rev-list", "-1", head, "--", dir, "render.yaml"], { encoding: "utf8" }).trim()]);
const webRevisions = revisions("frontend");
const apiRevisions = revisions("backend");
const deadline = Date.now() + 15 * 60_000;
while (Date.now() < deadline) {
  try {
    const [web, api] = await Promise.all([
      fetch(new URL("/login", frontend), { signal: AbortSignal.timeout(45_000) }),
      fetch(new URL("/health/ready", backend), { signal: AbortSignal.timeout(45_000) }),
    ]);
    const webRevision = web.headers.get("X-CloudVault-Revision");
    const apiRevision = api.ok ? (await api.json()).revision : null;
    await web.body?.cancel();
    console.log("Frontend", web.status, webRevision || "unknown revision", "backend", api.status, apiRevision || "unknown revision");
    if (web.ok && api.ok && webRevisions.has(webRevision) && apiRevisions.has(apiRevision)) process.exit(0);
  } catch (error) {
    console.log("Waiting for the public services", error.message);
  }
  await setTimeout(20_000);
}
throw new Error("Render has not served the requested revisions. Check both service deploy logs.");
