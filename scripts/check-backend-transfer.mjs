import assert from "node:assert/strict";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { pathToFileURL } from "node:url";

// Only the disposable account created by this run is ever modified.
export async function verifyTransfers(origin, afterWriting) {
  const password = "Cv9!" + randomBytes(20).toString("hex");
  const account = { email: "transfer-" + randomUUID() + "@example.com", password };
  async function request(method, path, options = {}, status = 200) {
    const response = await fetch(new URL(path, origin), {
      ...options, method, redirect: "error", signal: AbortSignal.timeout(120_000),
    });
    const route = path.startsWith("/api/public/shares/") ? "public share" : path;
    assert.equal(response.status, status, method + " " + route + " returned " + response.status);
    return response;
  }
  const json = (data, headers = {}) => ({
    headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  async function login() {
    const response = await request("POST", "/api/auth/login", json(account));
    const { access_token } = await response.json();
    assert.equal(typeof access_token, "string");
    return { Authorization: "Bearer " + access_token };
  }
  function multipart(bytes) {
    const body = new FormData();
    body.append("file", new Blob([bytes]), "persist.bin");
    return body;
  }
  async function checkBytes(path, headers, bytes) {
    const response = await request("GET", path, { headers });
    assert.equal(response.headers.get("X-Content-SHA256"), createHash("sha256").update(bytes).digest("hex"));
    assert(Buffer.from(await response.arrayBuffer()).equals(bytes), "Downloaded bytes differ from the fixture");
  }

  await request("GET", "/api/auth/me", {}, 401);
  await request("POST", "/api/auth/register", json({ ...account, full_name: "Transfer test", confirm_password: password }), 201);
  let headers;
  try {
    headers = await login();
    const folder = await (await request("POST", "/api/folders", json({ name: "Recovered folder" }, headers), 201)).json();
    const bytes = randomBytes(9 * 1024 * 1024 + 17);
    const uploaded = await request("POST", "/api/files/upload?folder_id=" + folder.id, { headers, body: multipart(bytes) }, 201);
    const file = await uploaded.json();
    assert.equal(file.checksum, createHash("sha256").update(bytes).digest("hex"));
    const filePath = "/api/files/" + file.id;
    const link = await (await request("POST", filePath + "/share-links",
      json({ permission: "download", password, max_downloads: 1 }, headers), 201)).json();
    const revision = Buffer.from("version two, retained at the target");
    await request("POST", filePath + "/versions", { headers, body: multipart(revision) }, 201);
    await afterWriting?.();

    await request("GET", "/api/auth/me", { headers });
    headers = await login();
    const metadata = await (await request("GET", filePath, { headers })).json();
    assert.equal(metadata.folder_id, folder.id);
    await checkBytes(filePath + "/download", headers, revision);
    const versions = await (await request("GET", filePath + "/versions", { headers })).json();
    const original = versions.find(version => version.version_number === 1);
    assert(original, "The original revision is missing");
    await checkBytes(filePath + "/versions/" + original.id + "/download", headers, bytes);
    await checkBytes("/api/public/shares/" + link.token + "/download", { "X-Share-Password": password }, revision);
    console.log("PASS account, folder, revision history, private and password-protected downloads,", bytes.length, "original bytes and SHA-256");
  } finally {
    headers ??= await login();
    await request("DELETE", "/api/users/me", json({ current_password: password }, headers));
    console.log("PASS disposable account deleted");
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const url = new URL(process.argv[2]);
  const sha = process.argv[3];
  assert(url.protocol === "https:" && !url.username && !url.password && url.href === url.origin + "/",
    "Supply the candidate's HTTPS origin without credentials");
  assert(/^[a-f0-9]{40}$/.test(sha), "Supply the full expected API revision");
  for (const [path, expected] of [["/health", { status: "healthy", storage_backend: "s3" }],
    ["/health/ready", { status: "ready", revision: sha }]]) {
    const response = await fetch(url.origin + path, { redirect: "error", signal: AbortSignal.timeout(120_000) });
    assert.equal(response.status, 200, path);
    const data = await response.json();
    for (const [key, value] of Object.entries(expected)) assert.equal(data[key], value, path + " " + key);
  }
  await verifyTransfers(url.origin);
}
