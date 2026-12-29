# Gmail setup

Gmail authorization uses Google OAuth 2.0 and the Gmail API. The backend keeps
each browser's OAuth credentials separate and encrypts them before storing them
in SQLite. The SQLite file must live on persistent storage. This implementation
expects one backend instance; multiple instances need a shared token database.

## Google Cloud configuration

1. Create or select a Google Cloud project and enable the Gmail API.
2. Configure the OAuth consent screen and add the people who will use the app as
   test users if the app is still in testing.
3. Create an OAuth client with type **Web application**.
4. Add the app origin to **Authorized JavaScript origins** and the backend
   callback URL to **Authorized redirect URIs**. The callback must be exactly
   `https://<your-backend-host>/auth/gmail/callback` in deployment. For local
   development, use `http://localhost:8000/auth/gmail/callback`.
5. Download the client-secrets JSON. Keep it outside source control; by default
   the backend expects it at `backend/client_secret.json`.

The app requests `openid`,
`https://www.googleapis.com/auth/userinfo.email`, and
`https://www.googleapis.com/auth/gmail.send`.

## Model configuration

Set `NVIDIA_API_KEY` in `backend/.env` to a key from https://build.nvidia.com
(`NVIDIA_API` also works). The default model is
`nvidia/nemotron-3.5-super-vl-120b-a12b`; set `NVIDIA_MODEL` to use another one.

Without an NVIDIA key, the backend uses OpenRouter with `OPENROUTER_API_KEY` (or
`OPENAI_API_KEY`) and `OPENROUTER_MODEL`, which defaults to `openai/gpt-4o-mini`.

`LLM_TEMPERATURE` defaults to `0.4`. `LLM_MAX_TOKENS` caps each model response
and defaults to `2000`. `NVIDIA_REQUESTS_PER_MINUTE` spaces out requests to stay
under the free quota and defaults to `60`; lower it if batches report rate limits.

## Create the local `.env`

With `agents_env` active, run these commands from the `backend` folder:

```powershell
python -m pip install -r requirements.txt
python setup_gmail.py
```

This creates `backend/.env` with the local callback and frontend URLs and
generates the signing and encryption keys. The backend loads this file when it
starts. Keep it private and do not regenerate its keys while Gmail accounts
should remain connected. Losing the encryption key makes saved credentials
unreadable.

The generated setting `ENV=dev` enables OAuth's insecure-transport switch only
for local loopback callback requests. Do not set `ENV=dev` in deployment; use
HTTPS for the deployed callback. Keep
`GOOGLE_REDIRECT_URI=http://localhost:8000/auth/gmail/callback` identical to
the callback URL registered in Google Cloud Console. Start the frontend at
`http://localhost:5173` and use `localhost` consistently (do not mix it with
`127.0.0.1`) so the OAuth redirect and session cookie use the same host.
If `backend/.env` already existed before this setting was added, add `ENV=dev`
to it manually; `setup_gmail.py` leaves existing configuration untouched.

Next, download the Google OAuth Web client JSON from Google Cloud and save it
as `backend/client_secret.json`. Add this exact redirect URI in the OAuth
client settings:

```text
http://localhost:8000/auth/gmail/callback
```

Open the app at `http://localhost:5173` so the browser origin matches the local
cookie configuration.

## Generate emails from an internship workbook

Upload your resume in Step 1 and choose an `.xlsx` workbook in the bulk
spreadsheet section. The app scans all worksheets for internship subject,
company, and contact-email columns. An optional filter searches every cell in a
row (for example, `BIO`, `Maroc`, or `AI`); leave it blank to include all valid
rows. Each matching row gets its own personalized email based on the internship
details and your resume. Rows without a company, subject, or valid contact
email are listed as skipped.

Drafts are written three at a time (`BULK_CONCURRENCY`) and appear as soon as they
are ready. You can stop a batch and retry failed rows. After three failures in a
row the remaining rows are not attempted. Batches are kept in memory only: a
backend restart clears them, and finished batches expire after an hour.

Every draft lists the claims it makes about you with the resume line that proves
each one. Select the drafts you want and choose **Send selected**; nothing is sent
without that confirmation.

The app remembers who you emailed as keyed hashes, not as addresses. A second email
to the same contact is blocked until you choose **Send anyway**. If the connection
breaks while sending, the contact is treated as possibly emailed: check Gmail Sent
mail before sending again.

Emails include your Step 1 resume as an attachment (up to 2.5 MB) unless you
clear **Attach resume**.

For deployment, store environment variables in the hosting provider's secret
settings, not in the local `.env`. Configure the deployed callback URL, frontend
URL/origin, persistent SQLite path, and `GMAIL_COOKIE_SECURE=true`. If the
frontend and backend are on different sites, also set
`GMAIL_COOKIE_SAMESITE=none`. Preserve both generated keys in the provider's
secret storage.

## Install and run

```powershell
Set-Location backend
conda activate agents_env
uvicorn main:app --host 127.0.0.1 --port 8000
```

In another terminal, run the frontend with `npm run dev` from `frontend`.
Connect Gmail in the email editor, enter the recipient, then send the current
subject and edited body. The backend reports success only after Gmail returns a
message ID. If the network fails during sending, check Gmail's Sent folder before
retrying because the provider may have accepted the message.

Disconnecting removes the local encrypted token and asks Google to revoke it.
If Google cannot be reached during revocation, remove the app's access from your
Google Account security settings as well.
