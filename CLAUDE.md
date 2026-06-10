# Project Instructions — WhatsApp Invoice Capture

## The What

A small **Python (Flask) server** that receives a WhatsApp invoice photo (via Twilio),
extracts the details with Claude, saves the photo to Google Drive, writes a row to a
Google Sheet, and replies on WhatsApp. **No Make.com** — the server replaces it.

Built as a **reusable product**: all client/project-specific values are environment
variables, so the same code serves any Drive folder + any Sheet.

**Stack:**
- Python + **Flask** (the web server) — `app.py`, ~130 lines, deliberately simple/readable
- **Twilio** WhatsApp (sandbox now → Meta Cloud API / 360dialog for production)
- **Claude** vision API (`claude-haiku-4-5`) for extraction
- **Google Drive** (photos) + **Google Sheets** (details), via a **Service Account** (no 7-day token expiry)
- Hosted on **Railway** (deploys from GitHub; free tier). `ngrok` for local testing.

**Files:**
```
app.py                 # the whole server
claude_prompt.txt      # Claude extraction instructions (edit to change categories)
requirements.txt       # Python packages
Procfile               # tells Railway to run: gunicorn app:app
.env.example           # names of required env vars (no values)
.env                   # real secrets — GITIGNORED
google-service-account.json  # Google key file — GITIGNORED
README.md
```

## The Why — context

This is a spin-off of the `reger-finley-invoice-system` (rig cost dashboard). That system
allocates each invoice to a rig; THIS one is the **simpler general-capture variant** for a
backlog of mixed old invoices across various projects. Constraint from the client: the photo
**must** be taken on a phone and sent via **WhatsApp** (workers won't adopt a new app). That
constraint is why a server (not a plain batch script) is needed — something must receive the
WhatsApp webhook.

**Locked design decisions:**
- Photos → Google Drive `/Invoices/General/_Inbox/` (one shared inbox).
- Details → ONE Google Sheet, all projects in one tab.
- Filing → manual: office drags photos into project folders + fills the `project` column later.
- Google auth → **Service Account** (not personal OAuth) so it never expires.
- Reply → via **TwiML** (the server returns XML; Twilio sends the message) — simpler than a second API call.

## The How — rules for Claude

- **Never commit secrets.** `.env` and `google-service-account.json` are gitignored. Never read `.env` — ask for a value if needed.
- **Simplicity first.** This is a learning project — keep `app.py` readable and well-commented over clever.
- **Surgical changes.** Only touch what a task needs.
- **Verify before claiming done.** Run it and test with a real request (see Testing).
- **Reusability:** anything client/project-specific is an env var, never hardcoded.

## Setup guide (do these in order)

### 1. Google Service Account (the no-expiry Google login)
1. Go to console.cloud.google.com → create a project (e.g. "Invoice Capture").
2. APIs & Services → Library → enable **Google Drive API** and **Google Sheets API**.
3. APIs & Services → Credentials → Create Credentials → **Service Account**. Name it, create.
4. Open the service account → Keys → Add Key → **JSON** → download it.
5. Rename the file to `google-service-account.json` and put it in this folder.
6. Copy the service account's email (looks like `name@project.iam.gserviceaccount.com`).
7. **Share access with that email:**
   - In Google Drive, share the `_Inbox` folder with the service-account email (Editor).
   - In the Google Sheet, click Share → add the service-account email (Editor).
   (The service account is a "robot user" — it can only see what you explicitly share with it.)

### 2. Google Drive + Sheet
1. Create the folder `/Invoices/General/_Inbox/` in Drive. Copy its **folder ID** (the part of the URL after `/folders/`).
2. Create the Google Sheet with the headers in `README.md` (columns A–M). Copy its **spreadsheet ID** (between `/d/` and `/edit`).

### 3. Twilio (already have a sandbox)
1. From console.twilio.com get the **Account SID** and **Auth Token**.
2. Later: set the WhatsApp sandbox's "When a message comes in" webhook to your server URL + `/whatsapp` (POST).

### 4. Local environment
1. `pip install -r requirements.txt`
2. Copy `.env.example` → `.env` and fill in: `ANTHROPIC_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `GDRIVE_INBOX_FOLDER_ID`, `GSHEET_ID`. Leave `GOOGLE_SERVICE_ACCOUNT_JSON` blank locally (the file is used instead).

### 5. Test locally
1. `python app.py` → starts on http://localhost:5000 (visit it: should say "running").
2. In another terminal: `ngrok http 5000` → gives a public `https://xxxx.ngrok.io` URL.
3. In Twilio sandbox settings, set the inbound webhook to `https://xxxx.ngrok.io/whatsapp`.
4. Send a WhatsApp photo to the sandbox number → check the reply, the Drive folder, and the Sheet row.

### 6. Deploy to Railway (production)
1. Push this repo to GitHub.
2. railway.app → New Project → Deploy from GitHub repo → pick this repo.
3. In Railway → Variables, add every var from `.env` PLUS `GOOGLE_SERVICE_ACCOUNT_JSON` = the full contents of `google-service-account.json` (one line). (Railway has no file, so the key goes in this variable instead.)
4. Railway gives a permanent URL → set that + `/whatsapp` as the Twilio webhook.

## Testing
- Health check: GET `/` returns "running".
- Real test: send a WhatsApp photo; expect a confirmation reply, a file in `_Inbox`, and a new Sheet row.
- On failure the server replies with the error type and logs a stack trace — check Railway logs.

## Notes & gotchas
- **GitHub push email:** use the no-reply email — `git config user.email "286752989+JeanetteStrydom@users.noreply.github.com"`. If a push is rejected with GH007, run `git commit --amend --reset-author --no-edit` then push.
- **Service account sees nothing by default** — you MUST share the Drive folder and the Sheet with its email, or you'll get 403/404 errors.
- **Claude wraps JSON in ```json fences sometimes** — `app.py` already strips to the first `{...}` block.
- **Shared Drives:** `supportsAllDrives=True` is set so it works with a business Shared Drive too.
- **Security (add before handover):** validate Twilio's `X-Twilio-Signature` header so only Twilio can call `/whatsapp`; add a sender allow-list of authorised numbers.

## Production WhatsApp (later)
Same as the rig system: move from Twilio sandbox to Meta Cloud API / 360dialog in the client's
name. Only the inbound webhook shape and the media-download step change; Claude + Drive + Sheets
logic is unchanged.

## Accounts
- GitHub repo: github.com/JeanetteStrydom/whatsapp-invoice-capture
- Railway: (create on deploy)
- Claude API: platform.claude.com
- Twilio: sandbox (Jeanette's account for now)
- Google Cloud: service account project
