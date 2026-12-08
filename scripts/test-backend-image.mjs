import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { verifyTransfers } from "./check-backend-transfer.mjs";
import { setTimeout } from "node:timers/promises";

const image = process.argv[2];
const network = process.env.CLOUDVAULT_TEST_NETWORK;
const postgres = process.env.CLOUDVAULT_TEST_POSTGRES_CONTAINER;
assert(image && network && postgres && process.env.GITHUB_SHA, "Supply the CI image, service network, database container and revision");
const origin = "http://127.0.0.1:18800";
const testEnv = {
  ...process.env,
  MINIO_ROOT_USER: "cloudvault-ci",
  MINIO_ROOT_PASSWORD: randomBytes(24).toString("hex"),
  APP_SECRET: randomBytes(32).toString("hex"),
};
testEnv.S3_ACCESS_KEY_ID = testEnv.MINIO_ROOT_USER;
testEnv.S3_SECRET_ACCESS_KEY = testEnv.MINIO_ROOT_PASSWORD;
const docker = (...args) => execFileSync("docker", args, { encoding: "utf8", env: testEnv }).trim();
const storageEnv = ["-e", "STORAGE_BACKEND=s3", "-e", "S3_BUCKET=cloudvault-ci",
  "-e", "S3_ENDPOINT_URL=http://objects:9000", "-e", "S3_REGION=us-east-1",
  "-e", "S3_ACCESS_KEY_ID", "-e", "S3_SECRET_ACCESS_KEY", "-e", "S3_CREATE_BUCKET=false"];
const volume = docker("volume", "create");
let container;
let objectStore;

async function startObjectStore() {
  objectStore = docker("run", "--rm", "-d", "--network", network, "--network-alias", "objects",
    "--mount", `source=${volume},target=/data`, "-e", "MINIO_ROOT_USER", "-e", "MINIO_ROOT_PASSWORD",
    "--health-cmd", "curl -fsS http://localhost:9000/minio/health/ready", "--health-interval", "1s",
    "--health-timeout", "3s", "--health-retries", "45", "cloudvault-minio:ci");
  for (let attempt = 0; attempt < 60; attempt++) {
    if (docker("inspect", "-f", "{{.State.Health.Status}}", objectStore) === "healthy") return;
    await setTimeout(1000);
  }
  throw new Error("The private object store did not become ready");
}

function checkBucket(code) {
  docker("run", "--rm", "--network", network, ...storageEnv, image, "python", "-c",
    "from app.storage import get_storage_provider\ns = get_storage_provider()\n" + code);
}

async function start(database) {
  container = docker("run", "--rm", "-d", "--network", network, "-p", "127.0.0.1:18800:18800",
    "-e", "PORT=18800", "-e", "ENVIRONMENT=production", "-e", "APP_SECRET", "-e", "COOKIE_SECURE=true",
    "-e", "FRONTEND_URL=https://web.example.test", "-e", "BACKEND_URL=https://api.example.test", ...storageEnv,
    "-e", `DATABASE_URL=postgresql+psycopg://postgres@postgres:5432/${database}`,
    image);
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

async function replaceServices() {
  checkBucket(`from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen
objects = s.client.list_objects_v2(Bucket=s.bucket)["Contents"]
assert len(objects) == 2
url = s.client.meta.endpoint_url + "/" + s.bucket + "/" + quote(objects[0]["Key"])
try:
    with urlopen(url, timeout=5):
        raise AssertionError("A private test object allowed an anonymous read")
except HTTPError as error:
    assert error.code == 403, error.code`);
  docker("stop", container);
  container = undefined;
  docker("stop", objectStore);
  objectStore = undefined;

  docker("exec", postgres, "pg_dump", "-U", "postgres", "--format=custom", "--no-owner", "--no-acl",
    "--file=/tmp/cloudvault-metadata.dump", "cloudvault");
  docker("exec", postgres, "createdb", "-U", "postgres", "cloudvault_recovered");
  docker("exec", postgres, "pg_restore", "-U", "postgres", "--exit-on-error", "--single-transaction",
    "--no-owner", "--no-acl", "--dbname=cloudvault_recovered", "/tmp/cloudvault-metadata.dump");
  await startObjectStore();
  await start("cloudvault_recovered");
}

try {
  await startObjectStore();
  checkBucket("s.client.create_bucket(Bucket=s.bucket)");
  await start("cloudvault");
  await verifyTransfers(origin, replaceServices);
  checkBucket('assert s.client.list_objects_v2(Bucket=s.bucket)["KeyCount"] == 0');
  console.log("PASS PostgreSQL restore, private object-store replacement and deletion of both stored versions");
} finally {
  try {
    if (container) docker("stop", container);
  } finally {
    try {
      if (objectStore) docker("stop", objectStore);
    } finally {
      docker("volume", "rm", volume);
    }
  }
}
