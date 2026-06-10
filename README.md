# WhatsApp Invoice Capture

A small Python (Flask) server that turns a WhatsApp photo of an invoice into a
saved photo + a structured spreadsheet row — with no Make.com in the middle.

Built to be **reusable across projects and clients**: everything specific lives
in environment variables, so the same code serves any Google Drive folder and
any Google Sheet.

## What it does

```
Phone → WhatsApp → Twilio → THIS server → Claude → Google Drive + Google Sheet → WhatsApp reply
```

1. Twilio POSTs an inbound WhatsApp photo to `/whatsapp`.
2. The server downloads the photo, sends it to Claude, and gets back the invoice details as JSON.
3. The photo is saved to a Google Drive `_Inbox` folder.
4. A row of details is appended to a Google Sheet.
5. A WhatsApp confirmation is sent back to the sender.

The office later drags each photo from `_Inbox` into the correct project folder
and fills in the **project** column in the Sheet.

## The Google Sheet

Create one tab (default name `invoices`) with these headers in row 1, columns A–M:

| A | B | C | D | E | F | G | H | I | J | K | L | M |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| date_captured | supplier_name | invoice_number | invoice_date | amount_excl_vat | vat_amount | amount_incl_vat | category | description | confidence | photo_link | project | notes |

Column **L (project)** is filled in by hand when filing.

## Setup

See `CLAUDE.md` for the full step-by-step (Google Service Account, Twilio,
Railway deploy). Short version:

1. `pip install -r requirements.txt`
2. Copy `.env.example` → `.env` and fill in the values.
3. Put the Google Service Account key at `./google-service-account.json`.
4. Run locally: `python app.py` (then expose it with ngrok for Twilio to reach).
5. Deploy: push to GitHub → connect the repo on Railway → set the same variables.

## Reuse for another project/client

Change only the environment variables — a different `GDRIVE_INBOX_FOLDER_ID`
and `GSHEET_ID`. No code changes. Edit `claude_prompt.txt` if the category list
needs to differ.
