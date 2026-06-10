"""
WhatsApp Invoice Capture — a small Flask server.

Flow (one HTTP request per photo):
  1. Twilio POSTs an inbound WhatsApp message to /whatsapp (form-encoded).
  2. We download the photo from Twilio's media URL (needs Basic auth).
  3. We send the image to Claude, which returns the invoice details as JSON.
  4. We upload the photo to a Google Drive "_Inbox" folder.
  5. We append a row of the details to a Google Sheet.
  6. We reply on WhatsApp with a confirmation (via TwiML).

Everything client-specific lives in environment variables (.env locally,
Railway variables in production) — so the same code serves any project/client.
"""

import base64
import io
import json
import os

import requests
from anthropic import Anthropic
from dotenv import load_dotenv
from flask import Flask, request, Response
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

load_dotenv()

# ── Configuration (from environment) ─────────────────────────────────────────
ANTHROPIC_API_KEY   = os.environ["ANTHROPIC_API_KEY"]
TWILIO_ACCOUNT_SID  = os.environ["TWILIO_ACCOUNT_SID"]
TWILIO_AUTH_TOKEN   = os.environ["TWILIO_AUTH_TOKEN"]
GDRIVE_INBOX_FOLDER_ID = os.environ["GDRIVE_INBOX_FOLDER_ID"]
GSHEET_ID           = os.environ["GSHEET_ID"]
GSHEET_TAB          = os.environ.get("GSHEET_TAB", "invoices")
CLAUDE_MODEL        = os.environ.get("CLAUDE_MODEL", "claude-haiku-4-5")

# The Claude extraction instructions live in a separate file so they're easy to tweak.
with open("claude_prompt.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()

# ── Google auth (Service Account — no 7-day token expiry) ────────────────────
# Locally: a file named google-service-account.json (gitignored).
# On Railway: the same JSON pasted into the GOOGLE_SERVICE_ACCOUNT_JSON variable.
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]

def google_credentials():
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if raw:
        info = json.loads(raw)
        return Credentials.from_service_account_info(info, scopes=GOOGLE_SCOPES)
    return Credentials.from_service_account_file(
        "google-service-account.json", scopes=GOOGLE_SCOPES
    )

creds = google_credentials()
drive_service  = build("drive", "v3", credentials=creds)
sheets_service = build("sheets", "v4", credentials=creds)

anthropic = Anthropic(api_key=ANTHROPIC_API_KEY)
app = Flask(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────
def download_twilio_media(media_url):
    """Download the photo bytes from Twilio (media URLs require account auth)."""
    resp = requests.get(media_url, auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN), timeout=30)
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "image/jpeg")


def extract_invoice(image_bytes, media_type):
    """Send the image to Claude and return the parsed JSON dict."""
    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    message = anthropic.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {
                    "type": "base64", "media_type": media_type, "data": b64}},
                {"type": "text",
                 "text": "Extract this invoice as a single JSON object following the system instructions exactly."},
            ],
        }],
    )
    text = message.content[0].text
    # Claude (esp. Haiku) sometimes wraps JSON in ```json fences — keep the first {...} block.
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def upload_to_drive(image_bytes, media_type, filename):
    """Save the photo to the Drive _Inbox folder; return a viewable link."""
    media = MediaIoBaseUpload(io.BytesIO(image_bytes), mimetype=media_type, resumable=False)
    file = drive_service.files().create(
        body={"name": filename, "parents": [GDRIVE_INBOX_FOLDER_ID]},
        media_body=media,
        fields="id, webViewLink",
        supportsAllDrives=True,
    ).execute()
    return file["webViewLink"]


def append_to_sheet(row):
    """Append one row of invoice details to the Google Sheet."""
    sheets_service.spreadsheets().values().append(
        spreadsheetId=GSHEET_ID,
        range=f"{GSHEET_TAB}!A:M",
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": [row]},
    ).execute()


def twiml_reply(text):
    """Return a TwiML response so Twilio sends `text` back to the sender."""
    xml = f"<?xml version='1.0' encoding='UTF-8'?><Response><Message>{text}</Message></Response>"
    return Response(xml, mimetype="application/xml")


# ── Routes ───────────────────────────────────────────────────────────────────
@app.route("/", methods=["GET"])
def health():
    return "WhatsApp Invoice Capture is running.", 200


@app.route("/whatsapp", methods=["POST"])
def whatsapp():
    from datetime import datetime, timezone

    num_media = int(request.form.get("NumMedia", 0))
    if num_media == 0:
        return twiml_reply("Please send a photo of an invoice.")

    media_url = request.form.get("MediaUrl0")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    try:
        image_bytes, media_type = download_twilio_media(media_url)
        data = extract_invoice(image_bytes, media_type)

        if data.get("error"):
            return twiml_reply("That doesn't look like an invoice. Please resend a clear photo.")

        photo_link = upload_to_drive(image_bytes, media_type, f"Invoice_{stamp}.jpg")

        # Row order MUST match the Sheet headers (see CLAUDE.md / README).
        # date_captured | supplier | invoice_number | invoice_date | excl | vat | incl |
        # category | description | confidence | photo_link | project(blank) | notes
        append_to_sheet([
            today,
            data.get("supplier_name", ""),
            data.get("invoice_number", ""),
            data.get("invoice_date", ""),
            data.get("amount_excl_vat", ""),
            data.get("vat_amount", ""),
            data.get("amount_incl_vat", ""),
            data.get("category", ""),
            data.get("description", ""),
            data.get("confidence", ""),
            photo_link,
            "",                       # project — office fills this in when filing
            data.get("notes", ""),
        ])

        supplier = data.get("supplier_name") or "Unknown"
        total    = data.get("amount_incl_vat") or "?"
        date     = data.get("invoice_date") or "?"
        return twiml_reply(
            f"Invoice saved. Supplier: {supplier} | Amount: R{total} | Date: {date}. "
            "Photo is in the inbox — move it to the project folder when ready."
        )

    except Exception as e:
        # Never crash silently — tell the sender and log the error for debugging.
        app.logger.exception("Failed to process invoice")
        return twiml_reply(f"Sorry, something went wrong processing that invoice ({type(e).__name__}). Please try again.")


if __name__ == "__main__":
    # Local dev server. In production Railway runs gunicorn (see Procfile).
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
