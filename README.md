# Hybrid — Production-Grade Self-Hosted Music Streaming Platform

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-cyan.svg)](LICENSE)
[![Tests: 48 Passed](https://img.shields.io/badge/tests-48%20passed-brightgreen.svg)](#running-automated-tests)

**Hybrid** is a modern, self-hosted web music listener, shared catalog, and streaming platform built with **Python 3.12+**, **Flask**, **SQLite**, **Waitress**, **Mutagen**, **yt-dlp**, and a responsive cyber-dark **HTML5 / CSS3 / Vanilla JavaScript** interface.

No Node.js runtime, npm packages, or external frontend frameworks (React, Vue, Angular) are required. Everything runs directly on standard native web standards with zero build step needed for web serving.

---

## Key Features

- **Spotify-Styled Shared Music Catalog**:
  - **Smart 2-Tier Search**: When a user searches for a song, Hybrid checks the local database catalog first for instant (0ms) playback.
  - **Automatic Top-Recommendation Ingestion**: If a song is not in the database, Hybrid queries YouTube via `yt-dlp`, selects the single #1 top recommendation, and automatically downloads the audio, cover art, and time-synced lyrics into the shared catalog so it is immediately available to all users without re-downloading.
  - **Strict Typo-Tolerant Search**: Levenshtein distance matching identifies genuine spelling typos (e.g. `beliver` &rarr; `Believer`, `starboyy` &rarr; `Starboy`) while strictly rejecting unrelated song queries (so new songs trigger catalog fetching).
- **Time-Synced Lyrics & Captions**:
  - Automatic extraction and caching of timestamped lyrics (LRC / JSON).
  - Full-stage synced lyrics panel that auto-scrolls and highlights lines in real time during playback.
  - Interactive lyrics jumping: click any line to seek directly to that moment in the track.
- **Recently Heard & Listening History**:
  - Automatically records every streamed track in user playback history.
  - Fresh user accounts start with a clean empty state, populated naturally as tracks are played.
- **Playlist Management & Top-Played Integration**:
  - Create, rename, delete playlists, and reorder tracks with instant AJAX updates.
  - Quick "+ Add to Playlist" button on all search result items with a dedicated playlist selection modal.
  - Sidebar dynamically surfaces the user's **Top Two Most Played Playlists** based on listening counts.
- **Audio Streaming with HTTP Range Requests**:
  - Full seek scrubber support powered by RFC 7233 HTTP 206 Partial Content streaming.
- **Production & Testing Server CLI Modes**:
  - `python app.py --test`: Starts development server with Werkzeug and debug mode enabled.
  - `python app.py --prod`: Starts high-concurrency WSGI production server with Waitress (debug disabled).
  - Flexible binding with `--host` and `--port` parameters.
  - Defaults to production server mode if no flag is provided.
- **Defense-in-Depth Security**:
  - Scrypt / PBKDF2 password hashing via Werkzeug.
  - HttpOnly, SameSite session cookies.
  - Cryptographic CSRF token validation on all state-changing endpoints.
  - Rate limiting and brute-force protection on authentication routes.
  - SSRF protection: remote URL imports block private/internal IP ranges (RFC 1918, loopback, link-local).
  - Strict path traversal defense on all file operations.
  - Security headers: Content-Security-Policy, X-Frame-Options, X-Content-Type-Options.
- **Administrator Dashboard**:
  - System health metrics: registered users, catalog songs, playlists, and storage usage.
  - User account management with cascading cleanup of associated data and audio files.

---

## Project Structure

```
Hybrid/
├── app.py                     # Application factory & CLI server mode launcher (--test, --prod)
├── config.py                  # Environment-driven configuration (Config, TestConfig)
├── requirements.txt           # Production and testing Python dependencies
├── .env.example               # Example environment configuration template
├── .env                       # Active environment configuration
├── .gitignore                 # Version control exclusions
├── LICENSE                    # MIT License
├── README.md                  # System documentation
│
├── database/
│   ├── __init__.py
│   ├── connection.py          # SQLite connection manager (WAL mode, foreign keys, migrations)
│   └── schema.sql             # Complete database schema, tables, and indexes
│
├── models/
│   ├── __init__.py
│   ├── user.py                # User credentials, subscription, and storage tracking
│   ├── song.py                # Song catalog, strict typo tolerance, and deduplication
│   ├── playlist.py            # Playlist CRUD, track associations, and play counter
│   └── history.py             # Listening history tracking and Recently Heard queries
│
├── routes/
│   ├── __init__.py
│   ├── auth.py                # Signup, login, logout, and CSRF token endpoints
│   ├── music.py               # Home, songs, search API, recently heard, audio & cover streaming
│   ├── playlists.py           # Playlist management, reordering, and playback endpoints
│   ├── admin.py               # Administrator dashboard and account management
│   └── errors.py              # Custom HTTP error pages (400, 401, 403, 404, 413, 429, 500)
│
├── services/
│   ├── __init__.py
│   ├── auth_service.py        # Authentication & rate-limiting logic
│   ├── audio_service.py       # Upload validation, Mutagen metadata parsing, Range streaming
│   └── youtube_service.py     # Safe yt-dlp execution, top recommendation caching & lyrics
│
├── utils/
│   ├── __init__.py
│   ├── decorators.py          # @login_required, @admin_required, @csrf_protect
│   ├── security.py            # Password hashing, CSRF tokens, safe filenames, headers
│   └── validators.py          # Input validation, username/email/password, audio magic bytes
│
├── templates/
│   ├── base.html              # Base cyber-dark layout with sidebar & bottom audio player
│   ├── auth/
│   │   ├── login.html         # Custom standalone login page
│   │   └── signup.html        # Custom standalone registration page
│   ├── music/
│   │   ├── home.html          # Main dashboard, quick tiles, and recently heard songs
│   │   ├── songs.html         # Full Recently Heard catalog view
│   │   ├── youtube_search.html# Search & stream page with Split View and playlist modal
│   │   ├── upload.html        # Audio file upload page
│   │   └── import_url.html    # URL import view
│   ├── playlists/
│   │   ├── playlists.html     # User playlists listing
│   │   └── playlist.html      # Playlist detail view & track sequencer
│   ├── admin/
│   │   ├── login.html         # Dedicated administrator login
│   │   └── dashboard.html     # Administrator system metrics & user management
│   └── errors/
│       ├── 400.html, 401.html, 403.html, 404.html, 413.html, 429.html, 500.html
│
├── static/
│   ├── css/
│   │   ├── style.css          # Design system, layout, cards, playlist modal, animations
│   │   ├── player.css         # Bottom audio player bar, scrubber, volume slider, lyrics drawer
│   │   ├── auth.css           # Modern login/signup form styles
│   │   └── admin.css          # Admin dashboard & metrics styles
│   ├── js/
│   │   ├── main.js            # Toast notifications, modal helpers, CSRF injection
│   │   ├── player.js          # Audio player engine, lyrics sync, queue drawer, shortcuts
│   │   ├── youtube_search.js  # Search handler, progressive stream, playlist modal
│   │   ├── playlists.js       # Playlist AJAX actions, reordering, track removal
│   │   ├── upload.js          # Drag & drop upload, progress bar
│   │   └── admin.js           # Admin AJAX actions & user deletion confirmation
│   └── images/
│       ├── logo.svg           # Hybrid vector logo
│       └── default-cover.svg  # Default album artwork
│
├── uploads/
│   ├── audio/                 # Permanent downloaded & uploaded audio files
│   ├── covers/                # Album cover artwork images
│   └── live_cache/            # Pre-buffered progressive stream cache & lyrics
│
└── tests/
    ├── conftest.py            # Pytest fixtures with isolated temporary SQLite databases
    ├── test_auth.py           # Signup, login, logout, password hashing
    ├── test_playlists.py      # Playlist CRUD, authorization & IDOR prevention
    ├── test_songs.py          # Song upload validation, authorization & streaming
    ├── test_admin.py          # Admin auth, user deletion with cascade cleanup
    ├── test_security.py       # CSRF protection, path traversal, SSRF guards
    ├── test_subscription.py   # Subscription and storage limits
    ├── test_server_modes.py   # CLI server flags (--test, --prod, default)
    └── test_youtube_search.py # Search, auto-download, typo tolerance, history, sidebar
```

---

## Installation & Setup

### 1. Prerequisites
- **Python 3.12+**
- Optional: `ffmpeg` installed and in your system PATH (for high-fidelity MP3 audio conversion). If not present, Hybrid automatically falls back to native high-quality streams (e.g. M4A/AAC).

### 2. Create and Activate Virtual Environment

On Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

On Linux / macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```

Edit `.env` to configure your initial administrator credentials and secret key:
```ini
APP_NAME=Hybrid
SECRET_KEY=generate-a-strong-random-secret-key
DATABASE_PATH=database/music.db
UPLOAD_FOLDER=uploads/audio
COVERS_FOLDER=uploads/covers
MAX_CONTENT_LENGTH=524288000

# Initial Admin Account (Auto-created during first startup)
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@hybrid.local
ADMIN_PASSWORD=YourStrongAdminPassword!2026

SESSION_COOKIE_SECURE=False  # Set to True when running over HTTPS
RATELIMIT_ENABLED=True
```

---

## Server Execution & CLI Options

Hybrid includes built-in command-line arguments to easily toggle between **Production** and **Testing** server environments, and to bind to custom **network hosts** and **ports**.

### Server Modes Comparison

| Mode | CLI Flag | Aliases | Server WSGI Engine | Debug Mode | Use Case |
|------|----------|---------|---------------------|------------|----------|
| **Production** *(Default)* | `--prod` | `-p`, `--production` | **Waitress** | Disabled | High-concurrency production serving, hardened security, and LAN streaming |
| **Testing / Dev** | `--test` | `-t`, `--testing`, `--dev` | **Werkzeug** | Enabled | Development, live code reloading, and interactive stack-trace debugger |

> **Important**: If you run `python app.py` without any mode flag, Hybrid automatically defaults to **Production mode** (`--prod`) for security and performance.

---

### Host and Port Options

You can configure the host interface and port number via CLI flags or environment variables:

| Argument | Flag | Environment Variable | Default | Description |
|----------|------|----------------------|---------|-------------|
| **Host** | `--host <ip>` | `HOST` | `0.0.0.0` | Network interface to bind to (`0.0.0.0` allows all network/Wi-Fi devices; `127.0.0.1` restricts access to localhost only) |
| **Port** | `--port <num>` | `PORT` | `80` *(fallback: `5000`)* | Port number to listen on. If port 80 is in use or requires elevated permissions, Hybrid automatically falls back to port `5000` |

---

### Command Examples

#### 1. Default Production Server
Starts the production server with Waitress on `0.0.0.0:80` (or fallback `5000`):
```bash
python app.py
```
Or explicitly:
```bash
python app.py --prod
```

#### 2. Testing / Development Server (with Live Reload & Debugger)
Starts the development server with live reload and debug mode enabled:
```bash
python app.py --test
# or shorthand:
python app.py -t
```

#### 3. Custom Port (e.g. 5000, 8080, 3000)
Run testing server on port 5000:
```bash
python app.py --test --port 5000
```
Run production server on port 8080:
```bash
python app.py --prod --port 8080
# or shorthand:
python app.py -p --port 8080
```

#### 4. Custom Host & Port (Localhost Only vs. Network Access)
- **Localhost only** (restricts listening to this computer only):
  ```bash
  python app.py --test --host 127.0.0.1 --port 5000
  ```
- **Local Network / Wi-Fi Streaming** (allows phones, tablets, or other devices on your home network to stream):
  ```bash
  python app.py --prod --host 0.0.0.0 --port 5000
  ```
  *When started on `0.0.0.0`, the console will print both your local loopback address (`http://127.0.0.1:5000`) and your LAN IP (e.g. `http://192.168.1.50:5000`) for mobile access.*

---

### First-Run Behavior & Database Auto-Creation
You do **not** need to manually create `music.db` or run SQLite migration scripts. On startup, Hybrid automatically:
1. Creates the `database/`, `uploads/audio/`, `uploads/covers/`, and `uploads/live_cache/` directories.
2. Initializes `database/music.db` with WAL mode and foreign key constraints enabled.
3. Executes `database/schema.sql` and applies any needed schema migrations.
4. Provisions the initial administrator account from `.env`.
5. Binds the server to the configured host and port, displaying both the local loopback and LAN IP for mobile streaming.

Open your browser at:
```
http://127.0.0.1:5000
```

---

## Running Automated Tests

Hybrid includes an automated test suite with **48 tests** using `pytest`. Tests run against isolated, temporary SQLite databases:

```bash
python -m pytest
```

To run a specific test suite with verbose output:
```bash
python -m pytest tests/test_youtube_search.py -v
```

The test suite validates:
- **Authentication**: Registration, login, logout, password hashing, validation rules.
- **Security**: CSRF tokens, path traversal prevention, SSRF defense, security headers.
- **Catalog & Search**: Exact matches, strict typo tolerance, YouTube scraping guards, auto-download workers.
- **Playlists**: CRUD operations, track reordering, play counters, top-two playlist sidebar injection.
- **Listening History**: Play tracking, Recently Heard retrieval, new account empty-state isolation.
- **Server Modes**: CLI flag parsing (`--test`, `--prod`, default, `--host`, `--port`) and config verification.

---

## Production Deployment Guide (Linux / Nginx)

For standard Linux server deployments:

### 1. Systemd Service Unit (`/etc/systemd/system/hybrid.service`)
```ini
[Unit]
Description=Hybrid Music Streaming Server
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/hybrid
EnvironmentFile=/var/www/hybrid/.env
ExecStart=/var/www/hybrid/.venv/bin/python app.py --prod
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 2. Nginx Reverse Proxy Configuration
```nginx
server {
    listen 80;
    server_name music.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name music.example.com;

    ssl_certificate /etc/letsencrypt/live/music.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/music.example.com/privkey.pem;

    client_max_body_size 500M;

    # Static assets
    location /static/ {
        alias /var/www/hybrid/static/;
        expires 30d;
        add_header Cache-Control "public, max-age=2592000";
    }

    # Audio streaming proxy
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

---

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.
