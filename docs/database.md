# CloudVault Database Schema & Models Documentation

## 1. Overview

CloudVault uses a relational data model designed with **SQLAlchemy 2.0** and managed with **Alembic** migrations. The schema supports strict referential integrity, cascading soft deletes, cryptographic hashing, and granular access control.

---

## 2. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    USERS ||--o{ FILES : owns
    USERS ||--o{ FOLDERS : owns
    USERS ||--o{ FILE_SHARES : shares_or_receives
    USERS ||--o{ ACTIVITY_LOGS : performs
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUTH_SESSIONS : authenticates
    USERS ||--o{ UPLOAD_SESSIONS : stages
    UPLOAD_SESSIONS ||--o{ UPLOAD_PARTS : contains

    FOLDERS ||--o{ FOLDERS : contains
    FOLDERS ||--o{ FILES : contains

    FILES ||--o{ FILE_VERSIONS : retains
    FILES ||--o{ FILE_SHARES : shared_via
    FILES ||--o{ SHARE_LINKS : shared_via
    FILES ||--o{ FILE_TAGS : tagged_with
    TAGS ||--o{ FILE_TAGS : associates
```

---

## 3. Detailed Table Specifications

### 3.1 `users`
Represents registered users in the system.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `UUID` | PRIMARY KEY | Unique user identifier |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL, INDEX | Primary login email |
| `password_hash` | `VARCHAR(255)` | NOT NULL | Argon2id cryptographic hash |
| `full_name` | `VARCHAR(255)` | NOT NULL | User's display name |
| `storage_quota_bytes` | `BIGINT` | NOT NULL | Quota assigned at registration from `DEFAULT_STORAGE_QUOTA_BYTES`. Application default 1 GiB, sample environment 5 GiB. |
| `storage_used_bytes` | `BIGINT` | NOT NULL, DEFAULT 0 | Current aggregated storage |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT TRUE | Account active flag |
| `created_at` | `TIMESTAMP` | NOT NULL, DEFAULT NOW() | Account creation timestamp |
| `updated_at` | `TIMESTAMP` | NULLABLE | Last profile update |

---

### 3.2 `folders`
Represents hierarchical folder trees.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `UUID` | PRIMARY KEY | Unique folder identifier |
| `name` | `VARCHAR(255)` | NOT NULL | Folder directory name |
| `owner_id` | `UUID` | FK -> `users.id`, NOT NULL | Folder creator |
| `parent_id` | `UUID` | FK -> `folders.id`, NULLABLE | Self-referencing parent folder |
| `is_trashed` | `BOOLEAN` | NOT NULL, DEFAULT FALSE | Soft delete flag |
| `trashed_at` | `TIMESTAMP` | NULLABLE | Soft delete timestamp |
| `created_at` | `TIMESTAMP` | NOT NULL, DEFAULT NOW() | Creation timestamp |
| `updated_at` | `TIMESTAMP` | NULLABLE | Last update timestamp |

---

### 3.3 `files`
Stores master file metadata.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `UUID` | PRIMARY KEY | Unique file identifier |
| `owner_id` | `UUID` | FK -> `users.id`, NOT NULL | File creator/owner |
| `folder_id` | `UUID` | FK -> `folders.id`, NULLABLE | Parent folder location |
| `original_filename` | `VARCHAR(255)` | NOT NULL | Client's original filename |
| `storage_key` | `VARCHAR(512)` | NOT NULL, UNIQUE | Internal blob storage reference |
| `mime_type` | `VARCHAR(255)` | NULLABLE | Stored MIME type |
| `size_bytes` | `BIGINT` | NOT NULL | File size in bytes |
| `checksum` | `VARCHAR(128)` | NULLABLE | Hex SHA-256 of file contents |
| `is_starred` | `BOOLEAN` | NOT NULL, DEFAULT FALSE | Favorite/star flag |
| `is_trashed` | `BOOLEAN` | NOT NULL, DEFAULT FALSE | Soft delete flag |
| `trashed_at` | `TIMESTAMP` | NULLABLE | Deletion timestamp |
| `current_version` | `INTEGER` | NOT NULL, DEFAULT 1 | Active version number |
| `created_at` | `TIMESTAMP` | NOT NULL, DEFAULT NOW() | Upload timestamp |
| `updated_at` | `TIMESTAMP` | NULLABLE | Last metadata update |

---

### 3.4 `file_versions`
Retains complete historical version snapshots.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `UUID` | PRIMARY KEY | Unique version identifier |
| `file_id` | `UUID` | FK -> `files.id`, NOT NULL | Parent file record |
| `version_number` | `INTEGER` | NOT NULL | Incremental version number |
| `storage_key` | `VARCHAR(512)` | NOT NULL | Storage key for this specific snapshot |
| `size_bytes` | `BIGINT` | NOT NULL | Snapshot size in bytes |
| `checksum` | `VARCHAR(128)` | NULLABLE | Hex SHA-256 of this version |
| `uploaded_by` | `UUID` | FK -> `users.id`, NULLABLE | Uploader of this revision |
| `created_at` | `TIMESTAMP` | NOT NULL, DEFAULT NOW() | Revision timestamp |

---

### 3.5 `file_shares` & `share_links`
Manages direct user-to-user sharing and public link generation.

- **`file_shares`**: Direct user authorization (`permission`: `viewer` or `editor`).
- **`share_links`**: Public tokenized URLs (`permission`: `view` or `download`), optional Argon2id `password_hash`, optional `expires_at`, and `max_downloads` with `download_count` tracking.

---

### 3.6 `tags` & `file_tags`
Enables arbitrary tag-based indexing and categorization.

- **`tags`**: Unique tag label per user.
- **`file_tags`**: Many-to-many junction table between `files` and `tags`.

---

### 3.7 `activity_logs`
Chronological audit trail of all file and security events (e.g., `file_upload`, `file_download`, `file_share`, `file_trash`, `version_restore`).

## Upload receipts and deletion recovery

`auth_sessions` binds the user to an expiry, revocation time and hash of the rotating refresh token. `trash_batch_id` groups files and folders removed together so restoring a parent can preserve earlier, independent deletions.

Revision `004_storage_cleanup` adds a cleanup table keyed by object key with an indexed due time. Upload, copy and revision writes create a durable cleanup lease before writing bytes. The transaction that publishes the metadata removes the lease. A deleted file or version enqueues the physical object in the same transaction as its quota update. The maintenance worker retries failed provider deletions.

`upload_sessions` also records the resumable manifest and committed byte offset. `upload_parts` has a composite primary key on upload ID and offset. Each part owns a temporary storage key, size and SHA-256. `file_versions.deleted_at` retains an idempotency receipt for removed revisions. History, restore and quota calculations exclude those revisions. The owner/checksum index supports tenant-scoped duplicate detection. Trash timestamps are indexed for retention sweeps.
