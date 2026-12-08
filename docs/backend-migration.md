# Move the CloudVault API to another host

The existing FastAPI container can run on Fly.io, Railway or a Docker host. Neon can hold the PostgreSQL metadata. The existing private Supabase S3 bucket can serve the same object keys. The Next.js frontend can keep its current Render address. The API host needs space for temporary transfer files and must accept the configured file size, including multipart version uploads.

## Preserve the existing vault

1. Obtain a backup of the existing CloudVault PostgreSQL database or its direct connection URL from the Render database dashboard. If Render has suspended or expired the database, check its backup and recovery options before starting a new vault. The object bucket contains file bytes. Accounts, ownership, folder structure, version mapping, quotas and sharing records live in PostgreSQL.
2. Create an empty PostgreSQL database and an application role on Neon. Use TLS. Choose a region close to the API and object storage. For a final cutover, pause writes to the old application and take the final backup. Keep the old database and bucket until the replacement passes verification.
3. Run the following with compatible PostgreSQL client tools in a private operator environment. The Render blueprint sets `ipAllowList: []`. Use a service on Render's private network for the export, or temporarily allow the operator's specific egress IP and remove it after the backup. Use TLS for external connections. Supply the two direct PostgreSQL URLs through the environment. Keep the backup outside the source checkout.

```bash
pg_dump --format=custom --no-owner --no-acl --file=cloudvault-metadata.dump "$SOURCE_DIRECT_URL"
pg_restore --list cloudvault-metadata.dump
pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname="$TARGET_DIRECT_URL" cloudvault-metadata.dump
```

Run the following counts on both databases at the same write cutoff. Compare the retained file and version checksums for representative accounts. If the restored metadata refers to missing objects, restore the original bytes at their recorded keys from a file backup and verify their SHA-256 before switching traffic. Only the counts need to leave the database console.

```sql
SELECT 'users' AS kind, count(*) AS records FROM users
UNION ALL SELECT 'folders', count(*) FROM folders
UNION ALL SELECT 'files', count(*) FROM files
UNION ALL SELECT 'file_versions', count(*) FROM file_versions
UNION ALL SELECT 'file_shares', count(*) FROM file_shares
UNION ALL SELECT 'share_links', count(*) FROM share_links;
```

## Run the container

The **Publish backend container** GitHub workflow migrates PostgreSQL 16 and exercises the production API against a private MinIO bucket. It checks anonymous object access, replaces both containers, restores a custom-format dump to a second database, and downloads both versions by checksum. Deleting the disposable account must empty the bucket. A successful run publishes `ghcr.io/durveshk01/cloudvault-api:<full-commit-sha>`. A host can also build the `backend` directory directly from GitHub.

On Railway, create a project, add a service using that image or the repository's `backend` root, and generate a public HTTPS domain. Set the service health path to `/health/ready`. The image migrates on startup and listens on the host-provided `PORT`, with 8000 as the fallback. For the initial migration, start a single replica. A host that scales to zero needs an external schedule for maintenance.

| Backend variable | Value |
|---|---|
| `ENVIRONMENT`, `COOKIE_SECURE`, `DEBUG` | `production`, `true`, `false` |
| `DATABASE_URL` | Secret TLS URL for the restored database. Use Neon's direct endpoint for the initial migration. |
| `APP_SECRET` | Existing deployment signing secret to preserve valid sessions. Changing it requires users to sign in again. |
| `FRONTEND_URL`, `CORS_ORIGINS` | Exact public frontend origin, currently `https://cloudvault-frontend-tnwe.onrender.com` |
| `BACKEND_URL` | New API HTTPS origin |
| `STORAGE_BACKEND`, `S3_CREATE_BUCKET` | `s3`, `false` |
| `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET` | Existing Supabase S3 endpoint, `us-west-1`, `cloudvault-files` |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Server-only S3 credentials for that bucket, stored in the new host's secret manager |
| `MAX_FILE_SIZE_MB` | `50` for the existing storage plan |
| `CLOUDVAULT_RELEASE_SHA` | Git SHA for source builds without provider Git metadata. Published container images include the revision. |

### Deploy the verified image on Fly.io

1. In a Fly.io organization with compute capacity, use `fly apps create <app-name> --org <org-slug>` to reserve a dedicated API app. The manifest runs one always-on machine in Seattle for background cleanup. Review the organization's machine pricing before enabling billing.
2. Put the values of `DATABASE_URL`, `APP_SECRET`, `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` and `BACKEND_URL` into a private dotenv file outside the repository. Set `BACKEND_URL` to the app's assigned HTTPS origin. Import the file with `fly secrets import --app <app-name> < /private/path/cloudvault.env` from a POSIX shell. The manifest already configures the current frontend origin, secure cookies, S3 and the 50 MiB file limit. Adjust the two frontend origin settings if using another frontend.
3. In GitHub Actions repository settings, set the variable `FLY_APP_NAME` to the Fly app name and the secret `FLY_API_TOKEN` to an app-scoped deploy token from `fly tokens create deploy --app <app-name>`. The database password and storage credentials stay on Fly.
4. Run **Actions → Deploy backend to Fly.io → Run workflow** on `main`. Enter the 40-character revision from a successful **Publish backend container** run. The workflow copies that image into the app's registry, deploys by digest, checks the live API revision, and uses a disposable account to verify a 9 MiB transfer, version history, sharing and account cleanup. Deployment and verification use the candidate's own hostname.
5. Check the restored existing account and its known files using the procedure below. For a separate transfer check, run `node scripts/check-backend-transfer.mjs https://<app-name>.fly.dev <full-revision>`. Use the app's Fly dashboard for machine logs and resource usage.

[Fly deployment manifest](../deploy/fly.toml) · [Deploy backend to Fly.io](https://github.com/durveshk01/cloudvault/actions/workflows/fly-backend.yml) · [Fly app pricing](https://fly.io/docs/about/pricing/)

## Verify and switch the frontend

Use `/health` for liveness and `/health/ready` for a database query and deployed SHA. Before switching live traffic, check an existing account and download a known file and an old version. Compare their bytes with the stored SHA-256. Use disposable accounts for new uploads, sharing, revocation and deletion. Restart the candidate API and verify the same object again.

Set the frontend build variable `INTERNAL_BACKEND_URL` to the verified new HTTPS origin, keep `NEXT_PUBLIC_API_URL` empty and rebuild. Update the corresponding value in `render.yaml` if the frontend is blueprint-managed. In GitHub **Settings → Secrets and variables → Actions → Variables**, set `CLOUDVAULT_BACKEND_URL` and, if the frontend moved, `CLOUDVAULT_FRONTEND_URL`. Run **Actions → Production smoke → Run workflow**. It verifies both revisions, the frontend proxy and the full browser lifecycle. Resume writes after the checks pass. Rollback to the previous backend requires reconciling any writes accepted since cutover.

[Deployment settings and storage endpoint](deployment.md) · [Backend container builds](https://github.com/durveshk01/cloudvault/actions/workflows/backend-image.yml) · [Neon restore guide](https://neon.com/docs/import/migrate-from-postgres-dump-restore)
