# CloudVault — Cloud File Storage & Secure Sharing Platform

[![Live App](https://img.shields.io/badge/Demo-Live%20Application-indigo.svg?style=for-the-badge)](https://cloudvault-frontend-tnwe.onrender.com)
[![API Docs](https://img.shields.io/badge/API-Swagger%20Docs-009688.svg?style=for-the-badge)](https://cloudvault-backend-wg5r.onrender.com/docs)
[![GitHub](https://img.shields.io/badge/GitHub-Repository-black.svg?style=for-the-badge&logo=github)](https://github.com/durveshk01/cloudvault)
[![Android APK](https://img.shields.io/badge/Android-APK%20Download-3DDC84.svg?style=for-the-badge&logo=android)](https://github.com/durveshk01/cloudvault/releases/latest)

[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg?style=flat&logo=fastapi)](https://fastapi.tiangolo.com)
[![Next.js 15](https://img.shields.io/badge/Frontend-Next.js_15-black.svg?style=flat&logo=next.js)](https://nextjs.org)
[![TypeScript](https://img.shields.io/badge/Language-TypeScript-3178C6.svg?style=flat&logo=typescript)](https://www.typescriptlang.org)
[![Python 3.12](https://img.shields.io/badge/Language-Python_3.12-3776AB.svg?style=flat&logo=python)](https://python.org)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL_16-4169E1.svg?style=flat&logo=postgresql)](https://www.postgresql.org)
[![Docker](https://img.shields.io/badge/Deployment-Docker_Compose-2496ED.svg?style=flat&logo=docker)](https://www.docker.com)
[![CloudVault CI](https://github.com/durveshk01/cloudvault/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/durveshk01/cloudvault/actions/workflows/ci.yml)

**CloudVault** is a cloud file storage and secure sharing platform built with **FastAPI**, **Next.js 15 App Router**, **TypeScript**, and **PostgreSQL**, with a separate encrypted on-device Android vault.

The current Android build bundles the complete interface with Capacitor and stores accounts and files in a native encrypted device vault. It works without a server or internet connection. Cloud integration is an explicit development build mode, not the release default. Published APKs are available in [GitHub Releases](https://github.com/durveshk01/cloudvault/releases/latest); locally verified builds are written to `artifacts/`.

---

## 🚀 Key Features

### 📁 File Management & Explorer
- **Dual View Modes**: Seamless toggle between interactive Grid cards and detailed Table/List rows.
- **Hierarchical Folders**: Create, rename, delete, and navigate nested folder structures with real-time breadcrumbs.
- **Drag-and-Drop Uploads**: Upload individual or multiple files with progress tracking, mime-type validation, and duplicate handling.
- **In-Browser Previews**: Native modal previewing for images, PDFs, code files, and plain text.
- **Verified Downloads**: Size and SHA-256 checks prevent missing, corrupted, or placeholder content from being saved as a document.
- Search by filename, then filter by folder, extension, modification date or category, including audio and video. The API also supports tag filtering.
- **Bulk Actions**: Multi-select toolbar for batch moves, soft-deletes, and restorations.
- **Interactive Feedback**: Native non-blocking toast notifications for uploads, bulk actions, and link sharing.
- **PWA Ready**: Web App Manifest and mobile viewport meta for progressive web installation.

New web uploads from 8 MiB resume in 4 MiB parts. After an interruption, select the same file in the same folder and account. Each part and the assembled file are hashed. The uploader reports when another file in the same vault has matching bytes. Separate entries keep their own history and quota.

### 🔒 Enterprise Sharing & Access Control
- **Direct User Sharing**: Share files with other registered users as a **Viewer** or **Editor**.
- **Expiring Public Links**: Generate tokenized share links with custom expiration dates (`expires_at`).
- **Download Limits**: Restrict link usage with a maximum download counter (`max_downloads`).
- **Password-Protected Links**: Enforce Argon2id password protection on sensitive public shared files.
- **Granular Permissions**: View-only links prevent direct downloads; download-enabled links allow full transfers.

### ⏱️ File Versioning & Rollback
- **Historical Snapshots**: Every new file revision is tracked with an immutable snapshot in `file_versions`.
- **Instant Rollback**: Restore any past version with a single click while preserving complete audit history.
- **SHA-256 Checksums**: Every uploaded revision has an automatic cryptographic checksum calculated to guarantee data integrity.

The web version-history dialog can download a specific revision and remove obsolete revisions. The active revision is protected. In **Settings → Profile**, the owner can delete a cloud account by confirming the current password.

### 📊 Storage & Audit Intelligence
- **Interactive Visualizations**: Recharts-powered pie charts and bar charts breaking down disk usage by file category.
- **Quota Tracking**: Real-time warnings when storage consumption reaches 75% or 90% of account limits.
- **Activity Log**: Account activity records uploads, edits, sharing changes and restorations.
- **Soft Delete & Trash Purge**: Two-stage trash management with instant restoration or permanent purging.

---

## 🛠️ Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 15 (App Router), React 18, TypeScript, Tailwind CSS, Lucide Icons, Recharts |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, Sliding-Window Rate Limiting, GZip |
| **Database** | PostgreSQL 16 (Production/Docker), SQLite (Zero-config local development) |
| **Storage Engine** | Abstract Storage Provider: Local Filesystem Storage & AWS S3 / MinIO Object Storage |
| **Authentication** | Argon2id Password Hashing, HMAC-SHA256 JWT, Secure HttpOnly SameSite Cookies |
| **DevOps & CI/CD**| Docker, Docker Compose, GitHub Actions CI/CD |

---

## 🏗️ System Architecture

```
Browser → NGINX gateway / Next.js 15 frontend (port 3000)
    │
    ▼ HTTPS / REST API
FastAPI Backend Server (@ Port 8000)
    ├── Auth & Users Router (Argon2id + JWT + HttpOnly Cookies)
    ├── Files & Folders Router (Search, Breadcrumbs, Bulk Actions)
    ├── Versioning Router (Snapshot creation & Rollback)
    ├── Shares Router (Direct ACL & Password-Protected Public Links)
    ├── Dashboard & Storage Router (Recharts analytics & Quota checks)
    └── Storage Abstraction Layer
            ├── LocalStorageProvider (Asyncio filesystem jail)
            └── S3StorageProvider (AWS S3 / MinIO / Cloudflare R2)
    │
    ▼ Database Layer
PostgreSQL 16 / SQLite (Metadata, ACL, Activity, Versions)
```

---

## ⚡ Quick Start

### Option A: Running with Docker Compose (Recommended)

Start the complete multi-container stack (PostgreSQL, MinIO, Backend, Frontend) with one command:

```bash
git clone https://github.com/durveshk01/cloudvault.git
cd cloudvault

# 2. Copy sample environment file
cp .env.example .env

# 3. Build and launch all services
docker compose up -d --build
```

- **Frontend App**: `http://localhost:3000`
- **Backend API Docs**: `http://localhost:8000/docs`
- **MinIO Console**: `http://localhost:9001` (user: `cloudvault_minio` / pass: `minio_secure_pass_123`)

Port 3000 is the same-origin NGINX gateway. It replaces untrusted client-IP
headers and the backend trusts only its private address; direct backend access
is limited to host loopback. See the [proxy deployment notes](./docs/deployment.md#14-client-identity-and-proxy-timeouts).

---

### Option B: Running Locally (Development Mode)

#### 1. Backend Setup
```bash
cd backend

# Create virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\Activate.ps1
# macOS/Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run migrations (creates SQLite cloudvault.db automatically)
alembic upgrade head

# Seed initial demo account and sample files
python -m app.scripts.seed

# Launch FastAPI server
uvicorn app.main:app --reload --port 8000
```

#### 2. Frontend Setup
```bash
cd frontend

# Install the lockfile with Node 22 or later
npm ci

# Start Next.js development server
npm run dev
```

Visit `http://localhost:3000` in your browser.

---

## 🔑 Demo Account Credentials

An explicitly seeded development installation creates this account.

- **Email**: `demo@cloudvault.com`
- **Password**: `DemoPassword123!`

Production signup and login use individual accounts.

---

## 🧪 Testing Suite

### Backend Unit & Integration Tests (Pytest)
```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest tests/ -v
ruff check app tests migrations
```
The backend suite executes against an isolated in-memory SQLite database covering:
- Authentication & registration workflows
- Data isolation between multiple users
- File uploads, downloads, and checksum verification
- Directory loops and path traversal prevention
- Direct file sharing and access revocation
- Tokenized public share links with passwords & download caps
- Storage adapter isolation & version rollback
- Missing/truncated/corrupted PDFs, verified public downloads, safe seed recovery, and cancellation cleanup
- S3 downloads without an integrity bypass, delivery-failure spool cleanup, and trusted proxy rate-limit identity

### Frontend Typechecking & Production Build
```bash
cd frontend
npm run build
npm run test:unit
npx playwright install chromium
npm run test:e2e
```
The browser suite tests PDF upload/preview/download, Unicode filenames, and rejection of corrupted or JSON responses using an isolated mocked API. Backend storage/API behavior is covered separately by Pytest. Build the web frontend before running the browser suite.

**Android build order:** `npm run build:android` creates and synchronizes the static device-vault frontend. Next.js uses `.next` internally even for this export, so do not run Android and web builds/tests concurrently. Run `npm run build` again afterward before starting or testing the web app. See [`scripts/android-release.py`](./scripts/android-release.py) for signed APK build and verification.

**Production storage:** Render requires a private durable S3-compatible bucket and its credentials. Temporary instance storage must not hold originals. See [deployment and lost-document recovery](./docs/deployment.md#4-render-configuration-and-document-recovery).

---

## 📚 Technical Documentation

Comprehensive engineering documentation is available in the [`docs/`](./docs) directory:

- [System Architecture & Design Decisions](./docs/architecture.md)
- [Database Schema & ER Models](./docs/database.md)
- [REST API Endpoint Specification](./docs/api.md)
- [Security Engineering & Defense-in-Depth](./docs/security.md)
- [Production Deployment & Infrastructure Guide](./docs/deployment.md)
- [Deploy the existing API to Fly.io with Neon PostgreSQL and private S3 storage](./docs/backend-migration.md)

---

## ⚖️ License

Distributed under the MIT License. Built for B.Tech Computer Science & Engineering Demonstration.


## Verify the web release

Install the Python dependencies from `backend/requirements-dev.txt`, run `npm ci` and `npm run build` in `frontend`, then install Chromium with `npx playwright install chromium`. From the repository root run `python scripts/test-system.py`. It starts both services, migrates a disposable database, drives two browser scenarios and checks a file after restarting the backend. The defaults are API port 8000 and frontend port 3101. To use another API port, set `INTERNAL_BACKEND_URL` when building the frontend and set `CLOUDVAULT_TEST_API_PORT` to that port for the runner. Use `CLOUDVAULT_TEST_WEB_PORT` to change the test frontend port.

The production smoke workflow waits for the expected Render revisions and exercises the public HTTPS URLs with disposable accounts. [Deployment guide](docs/deployment.md) · [API reference](docs/api.md) · [Security model](docs/security.md)
