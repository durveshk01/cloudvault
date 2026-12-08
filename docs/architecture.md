# CloudVault Architecture & System Design

## 1. Executive Summary

**CloudVault** is a cloud file storage and secure sharing platform engineered with high performance, modularity, and enterprise-grade security. It provides file management, recursive folder hierarchies, multi-version file lifecycle management, cryptographic integrity verification, granular access control, and expiring password-protected public share links.

---

## 2. System Architecture

CloudVault follows a clean, decoupled three-tier architecture:

```
┌────────────────────────────────────────────────────────┐
│                   Web Client (Browser)                 │
└──────────────────────────┬─────────────────────────────┘
                           │ HTTPS (REST / JSON)
                           ▼
┌────────────────────────────────────────────────────────┐
│             Next.js 15 Frontend Application            │
│   (App Router, React 18, Tailwind CSS, TypeScript)     │
└──────────────────────────┬─────────────────────────────┘
                           │ Reverse Proxy / API Client
                           ▼
┌────────────────────────────────────────────────────────┐
│                 FastAPI REST API Server                │
│ ┌────────────────────────────────────────────────────┐ │
│ │  API Routers (Auth, Files, Folders, Shares, etc.)  │ │
│ ├────────────────────────────────────────────────────┤ │
│ │  Service Layer (Business Logic & Transactions)     │ │
│ ├────────────────────────────────────────────────────┤ │
│ │  Storage Abstraction Layer                         │ │
│ └─────────┬──────────────────────────────┬───────────┘ │
└───────────┼──────────────────────────────┼─────────────┘
            │                              │
            ▼                              ▼
┌─────────────────────────┐   ┌──────────────────────────┐
│  PostgreSQL / SQLite    │   │     Storage Provider     │
│  (Metadata, Auth, ACL,  │   │  ┌────────────────────┐  │
│   Activity, Versions)   │   │  │ Local Filesystem   │  │
│                         │   │  ├────────────────────┤  │
│                         │   │  │ AWS S3 / MinIO /   │  │
│                         │   │  │ Cloudflare R2      │  │
│                         │   │  └────────────────────┘  │
└─────────────────────────┘   └──────────────────────────┘
```

---

## 3. Component Breakdown

### 3.1 Next.js 15 Frontend

- Next.js 15 App Router with React 18 and TypeScript.
- **Styling**: Tailwind CSS with CSS variable-driven light/dark theming and custom SaaS typography.
- **State & Context**:
  - `AuthProvider`: Reactive authentication state, session bootstrap, and auto-refresh.
  - `ThemeProvider`: Persistent light/dark mode preference via local storage and CSS classes.
- **Visualizations**: Recharts for interactive storage breakdown pie charts and category bar charts.
- **Key Modules**:
  - `files/page.tsx`: Full dual-mode (grid/list) file explorer with multi-select, breadcrumbs, search, and context menus.
  - `storage/page.tsx`: Storage quota breakdown and capacity analysis.
  - `activity/page.tsx`: Full audit log of all file operations.
  - `shared/[token]/page.tsx`: Secure unauthenticated public share download and preview portal.

### 3.2 FastAPI Backend

- **Framework**: FastAPI (Python 3.12) with asynchronous request processing and Pydantic v2 schemas.
- **Data Access**: SQLAlchemy 2.0 ORM with connection pooling, declarative models, and database-agnostic UUID handling.
- The API sends `X-Frame-Options: DENY` on ordinary responses and a sandboxed CSP with explicit frame ancestors on previews. It sends `nosniff`, uses configured CORS origins and enables HSTS in production.

### 3.3 Storage Abstraction Layer

`save_file_object(storage_key, content)` writes a seekable stream. `get_file_stream(storage_key)` supplies bounded chunks for verification and delivery. Small upload parts use `save_file(storage_key, content)`. Both adapters implement existence, size and deletion operations. [Storage interface](../backend/app/storage/base.py)

- **`LocalStorageProvider`**: Uses non-blocking `asyncio.to_thread` for asynchronous filesystem I/O, prevents directory traversal attacks via path resolution checks, and writes safely to `./storage_data/`.
- `S3StorageProvider` supports private S3-compatible buckets, multipart transfers and temporary signed PUTs. The download endpoint sends the exact spool it verified, including when the object store supports signed GETs.

---

## 4. Key Design Decisions

1. **Metadata vs. Blob Separation**: Database stores only file metadata, tags, permissions, and cryptographic checksums. Physical bytes are stored in the storage provider, ensuring lightweight database backups and seamless scale.
2. **Dual-Driver Database Auto-Detection**: SQLite for quick zero-configuration local development; PostgreSQL via `psycopg` v3 driver for production concurrency.
3. **Immutable File Versioning**: Uploading a new version creates a new `FileVersion` record and storage key, while keeping previous versions intact for instant rollback or auditing.

## Data transfer and cleanup

The web uploader authenticates to FastAPI through the same-origin frontend proxy. Small files and new versions use multipart requests. New files from 8 MiB use resumable uploads. Progress for those uploads is the byte offset committed by the API. File bytes go to the private storage adapter, and SQLAlchemy commits the file, initial version, quota and activity together.

A background task in each running API instance performs bounded cleanup. It expires old trash, reaps abandoned upload sessions and retries object deletion from the database queue. PostgreSQL workers use row locks when claiming deletion work. A sleeping host resumes cleanup when the application runs again.
