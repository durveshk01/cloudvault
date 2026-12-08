# CloudVault web security

## Identity and permissions

FastAPI hashes passwords with Argon2id. HS256 access tokens include a subject, expiry and session ID. The API checks the active user and database session on protected requests. Refresh tokens rotate through an atomic comparison against a stored hash. Logout revokes the session. A password change revokes the user's sessions. Account deletion requires the current password.

The browser holds its access token in memory. Session cookies are HttpOnly with configurable Secure and SameSite attributes. Production requires HTTPS URLs, secure cookies, debug off and a deployment-specific secret. Mutating browser calls are subject to origin checks. CORS uses an explicit origin list. The API sends no-store on private responses, no-referrer, nosniff and HSTS in production.

File and folder operations derive identity from authentication. A direct share grants viewer or editor access. Owners control sharing, deletion and favorites. A viewer can read the current shared file. Owners and editors can download historical content. Only the owner may permanently remove an obsolete revision.

Public links store a hash of the capability token and an optional Argon2id password hash. The API enforces revocation, expiration, file state and permissions before serving bytes. Download counters are claimed atomically. View-only links restrict the download endpoint. A recipient can retain bytes delivered for preview.

## Bytes and storage

The application keeps object credentials on the server. New object keys use opaque random UUIDs under an owner prefix. The local adapter resolves paths under its configured root. Filenames are sanitized for display and encoded for Content-Disposition. Production requires a private bucket or explicitly mounted persistent storage. The storage backend retains user files, including archives, without extracting or executing them.

Multipart requests have a byte cap before form spooling. Uploads enforce the file limit and quota. The resumable route checks part size, offset, owner and SHA-256. Previews allow supported image, text, media and PDF types. Active markup is displayed as text. Downloads use verified spooled bytes. A missing object or mismatched checksum produces an error.

An in-process rate limiter applies per trusted client address. Separate process instances keep independent counters. Compose exposes PostgreSQL, MinIO and the diagnostic API on loopback. The ingress replaces forwarded client addresses. App-level production logs use route templates, and the Compose gateway redacts public link tokens. Hosting-provider access logs and retention are managed separately.

Content malware scanning requires a separate service. Operators manage off-site backups, recovery testing and hosting retention.
