# FORTHZEN website backend

Receives the contact form from the website and emails it to you.

## Folders

| File                           | What it does                                                       |
| ------------------------------ | ------------------------------------------------------------------ |
| `main.py`                    | The three addresses the website calls                              |
| `config/.env`                | Your settings and email password                                   |
| `config/config.py`           | Reads the settings                                                 |
| `config/models.py`           | The form fields and their rules                                    |
| `utility/utils.py`           | Form token, website check, rate limits                             |
| `utility/mail.py`            | Builds and sends the email                                         |
| `utility/enquiry_email.html` | The design of the email                                            |
| `rate_limit.db`              | Remembers recent messages for the rate limits (made automatically) |

## Settings: `config/.env`

```
BRAVO_API=true
BRAVO_API_KEY=xkeysib-...
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_USER=you@gmail.com
SMTP_PASSWORD=your-app-password
MAIL_TO=you@gmail.com
ALLOWED_ORIGINS=http://localhost:5173,https://forthzen.com
DB_PATH=
RATE_LIMIT_PER_IP=5
RATE_LIMIT_PER_EMAIL=3
RATE_LIMIT_TOTAL=30
RATE_WINDOW_MINUTES=10
TOKEN_MIN_SECONDS=3
TOKEN_MAX_MINUTES=120
```

| Setting                          | Meaning                                                                               |
| -------------------------------- | ------------------------------------------------------------------------------------- |
| `BRAVO_API`                    | `true` (the default) sends every email over Brevo's HTTP API, so a host that blocks outgoing SMTP ports cannot stop it. `false` falls back to SMTP |
| `BRAVO_API_KEY`                | The Brevo API key (`xkeysib-...`). The address in `MAIL_FROM` must be a verified sender in that Brevo account |
| `SMTP_HOST`, `SMTP_PORT`     | Your email provider's mail server. Port `465` (SSL, always encrypted)               |
| `SMTP_USER`, `SMTP_PASSWORD` | The mailbox that sends the emails. Gmail needs an "app password", not your normal one |
| `MAIL_TO`                      | Where enquiries arrive. Can be the same mailbox                                       |
| `ALLOWED_ORIGINS`              | The website addresses allowed to use the form, separated by commas                    |
| `DB_PATH`                      | Where `zen_db.db` is kept. Empty = the `backend` folder (local work). **On a host that rebuilds the app on restart (Render, Docker, Heroku) point this at a persistent disk, e.g. `/var/data/zen_db.db`, or every restart starts with an empty database** |
| `RATE_LIMIT_PER_IP`            | Messages allowed from one IP address in the window                                    |
| `RATE_LIMIT_PER_EMAIL`         | Messages allowed with one email address in the window                                 |
| `RATE_LIMIT_TOTAL`             | Messages allowed from everyone together in the window                                 |
| `RATE_WINDOW_MINUTES`          | Length of the window. Older messages are forgotten                                    |
| `TOKEN_MIN_SECONDS`            | A form sent faster than this after opening the page is refused (robots)               |
| `TOKEN_MAX_MINUTES`            | How long a form token stays valid                                                     |

Never share the `.env` file: it holds your email password.

## Run it

```
cd backend
venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --port 8000
```

Then run the website (`npm run dev`). It passes `/api/...` requests to this backend.
Open http://127.0.0.1:8000/api/health to see whether email is set up.

Run it as one process only (do not add `--workers`).

## How the form works

1. The contact page opens and asks `GET /api/token` for a form token.
2. The visitor fills in the form and sends it to `POST /api/contact` with that token.
3. The backend checks, in this order:
   - the request comes from our website (`ALLOWED_ORIGINS`)
   - the token is ours, at least 3 seconds old and not expired
   - the hidden spam field is empty
   - the rate limits are not reached
4. If all is fine, the email is sent and the visitor sees "Thank you".

The form fields are name, company, email, phone (optional, with country code), service and message.

## Form token

The token is a JWT that holds only the time it was made, signed with a secret key.
The key is random, made new each time the backend starts, and kept only in memory.
A token that is fake, changed, too new or too old is refused.

## Messages the visitor can see

| Code | Message                                                     | When                                                         |
| ---- | ----------------------------------------------------------- | ------------------------------------------------------------ |
| 401  | Your session expired. Please reload the page and try again. | Bad or expired token (the form first retries once by itself) |
| 403  | This form can only be used from our website.                | Sent from another website                                    |
| 413  | Message is too large.                                       | Over 100 KB                                                  |
| 422  | Please check what you entered for: ...                      | A field is wrong, e.g. phone or email                        |
| 429  | Too many messages. Please try again in a few minutes.       | A rate limit is reached                                      |
| 502  | We could not send your message. Please email us directly.   | Mail server problem                                          |
| 503  | Email is not set up on the server yet.                      | Mail settings missing in `.env`                            |

## Going live

- The website's host must send `/api/...` requests to this backend, the same way the dev server does.
- Add your live website address to `ALLOWED_ORIGINS`.
- Use HTTPS.
