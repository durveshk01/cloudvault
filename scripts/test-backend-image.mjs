import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { setTimeout } from "node:timers/promises";

const image = process.argv[2];
const network = process.env.CLOUDVAULT_TEST_NETWORK;
const postgres = process.env.CLOUDVAULT_TEST_POSTGRES_CONTAINER;
assert(image && network && postgres && process.env.GITHUB_SHA, "Supply the CI image, service network, database container and revision");
const origin = "http://127.0.0.1:18800";
const docker = (...args) => execFileSync("docker", args, { encoding: "utf8" }).trim();
const volume = docker("volume", "create");
let container;

async function start(database) {
  container = docker("run", "--rm", "-d", "--network", network, "-p", "127.0.0.1:18800:18800",
    "-e", "PORT=18800", "-e", "ENVIRONMENT=test", "-e", "STORAGE_BACKEND=local",
    "-e", `DATABASE_URL=postgresql+psycopg://postgres@postgres:5432/${database}`,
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
async function post(path, data, headers = {}) {
  const res = await fetch(origin + path, { method: "POST", headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify(data) });
  assert(res.ok, path + " returned " + res.status);
  return res.json();
}
async function login() {
  const { access_token } = await post("/api/auth/login", account);
  return { Authorization: "Bearer " + access_token };
}

try {
  await start("cloudvault");
  await post("/api/auth/register", { ...account, full_name: "Container test", confirm_password: password });
  const sourceAuth = await login();
  const folder = await post("/api/folders", { name: "Recovered folder" }, sourceAuth);
  const bytes = randomBytes(5 * 1024 * 1024 + 17);
  const checksum = createHash("sha256").update(bytes).digest("hex");
  const form = new FormData();
  form.append("file", new Blob([bytes]), "persist.bin");
  const uploaded = await fetch(origin + "/api/files/upload?folder_id=" + folder.id, { method: "POST", headers: sourceAuth, body: form });
  assert.equal(uploaded.status, 201);
  const file = await uploaded.json();
  assert.equal(file.checksum, checksum);
  const filePath = "/api/files/" + file.id;
  const link = await post(filePath + "/share-links", { permission: "download", password, max_downloads: 1 }, sourceAuth);
  const nextVersion = new FormData();
  const updatedBytes = Buffer.from("version two, retained at the target");
  nextVersion.append("file", new Blob([updatedBytes]), "persist.bin");
  const revision = await fetch(origin + filePath + "/versions", { method: "POST", headers: sourceAuth, body: nextVersion });
  assert.equal(revision.status, 201);
  docker("stop", container);
  container = undefined;

  docker("exec", postgres, "pg_dump", "-U", "postgres", "--format=custom", "--no-owner", "--no-acl",
    "--file=/tmp/cloudvault-metadata.dump", "cloudvault");
  docker("exec", postgres, "createdb", "-U", "postgres", "cloudvault_recovered");
  docker("exec", postgres, "pg_restore", "-U", "postgres", "--exit-on-error", "--single-transaction",
    "--no-owner", "--no-acl", "--dbname=cloudvault_recovered", "/tmp/cloudvault-metadata.dump");
  await start("cloudvault_recovered");
  const headers = await login();
  const metadata = await fetch(origin + filePath, { headers });
  assert.equal(metadata.status, 200);
  assert.equal((await metadata.json()).folder_id, folder.id);
  const current = await fetch(origin + filePath + "/download", { headers });
  assert.equal(current.status, 200);
  assert(Buffer.from(await current.arrayBuffer()).equals(updatedBytes));
  const versions = await fetch(origin + filePath + "/versions", { headers });
  assert.equal(versions.status, 200);
  const original = (await versions.json()).find(v => v.version_number === 1);
  assert(original, "Restored database contains the original revision");
  const downloaded = await fetch(origin + filePath + "/versions/" + original.id + "/download", { headers });
  assert.equal(downloaded.status, 200);
  assert.equal(downloaded.headers.get("X-Content-SHA256"), checksum);
  assert(Buffer.from(await downloaded.arrayBuffer()).equals(bytes));
  const shared = await fetch(origin + "/api/public/shares/" + link.token + "/download", { headers: { "X-Share-Password": password } });
  assert.equal(shared.status, 200);
  assert(Buffer.from(await shared.arrayBuffer()).equals(updatedBytes));
  const deleted = await fetch(origin + "/api/users/me", { method: "DELETE",
    headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify({ current_password: password }) });
  assert.equal(deleted.status, 200);
  console.log(`PASS PostgreSQL dump/restore and container replacement preserved the account, folder, share, both versions and ${bytes.length} original bytes. SHA-256 ${checksum}`);
} finally {
  try {
    if (container) docker("stop", container);
  } finally {
    docker("volume", "rm", volume);
  }
}
