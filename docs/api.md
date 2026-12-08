# CloudVault REST API Specification

## 1. Overview

The CloudVault backend exposes a REST API powered by FastAPI.

- Local backend origin `http://localhost:8000`. Paths in the tables below are relative to this origin.
- **Interactive Documentation**:
  - Swagger UI: `http://localhost:8000/docs`
  - ReDoc: `http://localhost:8000/redoc`
- **Authentication**: JWT Bearer tokens in `Authorization: Bearer <token>` header or HttpOnly session cookies.

---

## 2. API Endpoints

### 2.1 Authentication & Profile (`/api/auth`, `/api/users`)

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/auth/register` | Register a new user | No |
| `POST` | `/api/auth/login` | Authenticate with email and password | No |
| `POST` | `/api/auth/refresh` | Rotate a valid refresh token from a cookie or JSON body | Refresh token |
| `POST` | `/api/auth/logout` | Revoke the supplied session and clear cookies | Current token or cookie when present |
| `GET` | `/api/auth/me` | Get current user's profile | Yes |
| `PATCH` | `/api/users/me` | Update full name or profile fields | Yes |
| `DELETE` | `/api/users/me` | Delete the account and its data with the current password | Yes |
| `POST` | `/api/auth/change-password` | Change account password | Yes |

---

### 2.2 Files Management (`/api/files`)

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/files` | List files with filtering, sorting, pagination | Yes |
| `POST` | `/api/files/upload` | Multipart file upload | Yes |
| `POST` | `/api/files/upload/initiate` | Initiate a direct upload and obtain a signed PUT when supported | Yes |
| `POST` | `/api/files/upload/complete` | Verify and publish a staged direct upload | Yes |
| `POST` | `/api/files/upload/resumable/{receipt}` | Start or look up a transfer | Yes |
| `PUT` | `/api/files/upload/resumable/{receipt}` | Append a checksummed part at the committed offset | Yes |
| `POST` | `/api/files/upload/resumable/{receipt}/complete` | Verify the manifest and publish the assembled file | Yes |
| `GET` | `/api/files/{id}` | Get file metadata | Yes |
| `PATCH` | `/api/files/{id}` | Rename file or toggle star | Yes |
| `POST` | `/api/files/{id}/move` | Move file to a different folder | Yes |
| `DELETE` | `/api/files/{id}` | Soft delete (move to Trash) | Yes |
| `GET`, `POST` | `/api/files/{id}/download` | Stream verified file content | Yes |
| `GET` | `/api/files/{id}/preview` | Stream file for browser preview | Yes |
| `POST` | `/api/files/{id}/copy` | Verify and copy bytes to an owned folder | Yes |
| `POST` | `/api/files/{id}/favorite` | Toggle favorite status | Yes |
| `DELETE` | `/api/files/{id}/favorite` | Remove from favorites | Yes |
| `POST` | `/api/files/bulk-action` | Batch trash, move, or delete | Yes |

---

### 2.3 File Versioning (`/api/files/{id}/versions`)

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/files/{id}/versions` | List all historical versions of a file | Yes |
| `POST` | `/api/files/{id}/versions` | Upload a new revision of the file | Yes |
| `GET` | `/api/files/{id}/versions/{v_id}/download` | Download verified historical bytes as owner or editor | Yes |
| `DELETE` | `/api/files/{id}/versions/{v_id}` | Owner removes an inactive revision | Yes |
| `POST` | `/api/files/{id}/versions/{v_id}/restore` | Restore file to a previous version | Yes |

---

### 2.4 Folders Management (`/api/folders`)

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/folders` | List subfolders in a directory | Yes |
| `POST` | `/api/folders` | Create a new folder | Yes |
| `GET` | `/api/folders/{id}` | Get folder metadata | Yes |
| `PATCH` | `/api/folders/{id}` | Rename folder | Yes |
| `POST` | `/api/folders/{id}/move` | Move folder (prevents descendant loops) | Yes |
| `DELETE` | `/api/folders/{id}` | Soft delete folder and contents | Yes |
| `GET` | `/api/folders/{id}/breadcrumbs` | Get ancestor path for navigation | Yes |

---

### 2.5 Sharing & Access Control (`/api/files/{id}/shares`, `/api/public/shares`)

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/files/{id}/shares` | Share file with another user by email | Yes |
| `GET` | `/api/files/{id}/shares` | List active direct shares on file | Yes |
| `DELETE` | `/api/shares/{share_id}` | Revoke direct user share | Yes |
| `GET` | `/api/shared-with-me` | Files shared with current user | Yes |
| `GET` | `/api/shared-by-me` | Files current user has shared | Yes |
| `POST` | `/api/files/{id}/share-links` | Create a tokenized public share link | Yes |
| `GET` | `/api/files/{id}/share-links` | List public share links on file | Yes |
| `DELETE` | `/api/share-links/{link_id}` | Revoke public share link | Yes |
| `GET` | `/api/public/shares/{token}` | Get metadata including password requirement and remaining downloads | Link token |
| `POST` | `/api/public/shares/{token}/verify` | Verify password for protected link | No |
| `GET`, `POST` | `/api/public/shares/{token}/download` | Download verified bytes from a download-enabled link | Link token and password when set |
| `GET`, `POST` | `/api/public/shares/{token}/preview` | Preview a supported file | Link token and password when set |

Each protected transfer checks the password again. Pass it in `X-Share-Password` or in the JSON body of a POST. The metadata endpoint exposes the filename and size to the holder of the link.

---

### 2.6 Dashboard, Storage & System

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/dashboard/stats` | Aggregate stats, file distribution, recent items | Yes |
| `GET` | `/api/dashboard/recent` | Recent uploaded files | Yes |
| `GET` | `/api/storage/usage` | Current quota and storage consumption | Yes |
| `GET` | `/api/trash` | List trashed files | Yes |
| `GET` | `/api/trash/folders` | List trashed folders | Yes |
| `POST` | `/api/trash/folders/{id}/restore` | Restore the folder's deletion batch | Yes |
| `DELETE` | `/api/trash/folders/{id}/permanent` | Purge a trashed folder | Yes |
| `POST` | `/api/trash/{id}/restore` | Restore file from trash | Yes |
| `DELETE` | `/api/trash/{id}/permanent` | Purge file permanently | Yes |
| `DELETE` | `/api/trash/empty` | Purge all items in trash | Yes |
| `GET` | `/api/favorites` | List starred files | Yes |
| `GET` | `/api/activity` | User audit log feed | Yes |
| `GET` | `/api/notifications` | User notifications list | Yes |
| `PATCH` | `/api/notifications/{id}` | Set read status | Yes |
| `POST` | `/api/notifications/read-all` | Mark all unread notifications as read | Yes |
| `GET`, `POST` | `/api/tags` | List or create account tags | Yes |
| `POST` | `/api/files/{id}/tags` | Replace the file's tag assignments | Yes |
| `GET` | `/health` | API process health | No |
| `GET` | `/health/ready` | Execute a database query and return the running revision when available | No |

## Search and upload protocol

`GET /api/files` supports `search`, `folder_id`, `category`, `tag`, `extension`, inclusive UTC dates `modified_from` and `modified_to`, and `all_folders=true`. Sort by `original_filename`, `size_bytes`, `created_at` or `updated_at`. Files with no explicit modification date use their creation timestamp. Default page size is 50, maximum 200.

The profile returns `max_upload_bytes`. The multipart upload and version routes accept a UUID `Idempotency-Key`. New-file responses include `duplicate_of` when another live file in the same account matches the size and SHA-256.

1. Choose a random transfer UUID. POST to `/api/files/upload/resumable/{receipt}` with filename, size_bytes, mime_type, folder_id and manifest_checksum. The manifest is SHA-256 over the concatenated **raw** SHA-256 digests of ordered 4 MiB parts. The last part can be shorter.
2. Read received_bytes and chunk_bytes. PUT each remaining binary part to the same route with `?offset=<received_bytes>` and an `X-Part-SHA256` header. Each response acknowledges durable progress. Repeating the initial POST returns the current offset.
3. POST to `/api/files/upload/resumable/{receipt}/complete`. The server verifies each part, assembles the file on temporary disk and atomically publishes the revision, quota and upload receipt. A completed transfer returns the same file on retry. An idle incomplete transfer expires after 24 hours.
4. For S3 direct uploads, POST `/api/files/upload/initiate`, PUT the declared number of bytes to the returned URL, then POST `/api/files/upload/complete`. Only the owner can complete a session. The published object uses a different private key from the temporary PUT.

`DELETE /api/users/me` takes a JSON body with `current_password`. The API clears cookies and removes database sessions, metadata and permissions in a single transaction. Provider deletion failures are retried.
