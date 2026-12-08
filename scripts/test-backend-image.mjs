import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { setTimeout } from "node:timers/promises";

const image = process.argv[2];
const network = process.env.CLOUDVAULT_TEST_NETWORK;
assert(image && network && process.env.GITHUB_SHA, "Supply the built image, CI service network and source revision");
const origin = "http://127.0.0.1:18800";
const docker = (...args) => execFileSync("docker", args, { encoding: "utf8" }).trim();
const volume = docker("volume", "create");
let container;

async function start() {
  container = docker("run", "--rm", "-d", "--network", network, "-p", "127.0.0.1:18800:18800",
    "-e", "PORT=18800", "-e", "ENVIRONMENT=test", "-e", "STORAGE_BACKEND=local",
    "-e", "DATABASE_URL=postgresql+psycopg://postgres@postgres:5432/cloudvault",
    "-e", "LOCAL_STORAGE_PATH=/data", "--mount", `source=${volume},target=/data`, image);
  for (let attempt = 0; attempt < 60; attempt++) {
    const ready = await fetch(origin + "/health/ready", { signal: AbortSignal.timeout(3000) }).catch(() => null);
    if (ready?.ok) {
      assert.equal((await ready.json()).revision, process.env.GITHUB_SHA);
      return;
    }
    await ready?.body?.cancel();
    if (docker("inspect", "-f", "{{.State.Running}}", container) !== "true") break;
    await setTimeout(1000);
  }
  throw new Error("The new API container did not become ready");
}

const password = "Cv9!" + randomBytes(18).toString("hex");
const account = { email: "image-" + randomUUID() + "@example.com", password };
async function post(path, data) {
  const res = await fetch(origin + path, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data) });
  assert(res.ok, path + " returned " + res.status);
  return res.json();
}
async function login() {
  const { access_token } = await post("/api/auth/login", account);
  return { Authorization: "Bearer " + access_token };
}

try {
  await start();
  await post("/api/auth/register", { ...account, full_name: "Container test", confirm_password: password });
  const bytes = randomBytes(5 * 1024 * 1024 + 17);
  const checksum = createHash("sha256").update(bytes).digest("hex");
  const form = new FormData();
  form.append("file", new Blob([bytes]), "persist.bin");
  const uploaded = await fetch(origin + "/api/files/upload", { method: "POST", headers: await login(), body: form });
  assert.equal(uploaded.status, 201);
  const file = await uploaded.json();
  assert.equal(file.checksum, checksum);
  docker("stop", container);
  container = undefined;

  await start();
  const headers = await login();
  const downloaded = await fetch(origin + "/api/files/" + file.id + "/download", { headers });
  assert.equal(downloaded.status, 200);
  assert.equal(downloaded.headers.get("X-Content-SHA256"), checksum);
  assert(Buffer.from(await downloaded.arrayBuffer()).equals(bytes));
  const deleted = await fetch(origin + "/api/users/me", { method: "DELETE",
    headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify({ current_password: password }) });
  assert.equal(deleted.status, 200);
  console.log(`PASS PostgreSQL account and ${bytes.length} bytes survived container replacement. SHA-256 ${checksum}`);
} finally {
  try {
    if (container) docker("stop", container);
  } finally {
    docker("volume", "rm", volume);
  }
}
