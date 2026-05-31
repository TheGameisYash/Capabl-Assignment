# Email Intelligence Hub

AI-powered email dashboard that connects to Gmail, fetches your latest emails, and uses Groq AI (LLaMA 3.3 70B) to summarize, categorize, and prioritize them.

---

## Local Development

### Prerequisites

- Python 3.10+
- Node.js 18+
- A [Google Cloud Project](https://console.cloud.google.com/) with:
  - **Gmail API** enabled
  - **OAuth 2.0 Web Application** client ID
  - Redirect URI: `http://localhost:8000/api/auth/callback`
- A [Groq API key](https://console.groq.com/)

### 1. Backend Setup

```bash
cd backend
cp .env.example .env          # Edit .env with your GROQ_API_KEY
pip install -r requirements.txt
```

Place your Google OAuth `credentials.json` in the `backend/` folder.

### 2. Frontend Setup

```bash
cd frontend
npm install
```

### 3. Run Locally

**Terminal 1 — Backend:**
```bash
cd backend
uvicorn main:app --reload
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Open [http://localhost:5173](http://localhost:5173), click **Connect Gmail**, and go!

---

## Production Deployment

### Architecture

```
Browser → Frontend (Vercel/Netlify) → Backend API (Railway/Render)
                                          ↓
                                    Gmail API + Groq AI
```

### Backend (Railway / Render / VPS)

1. Set environment variables on your hosting platform:

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | Your Groq API key |
   | `GROQ_MODEL` | `llama-3.3-70b-versatile` |
   | `BACKEND_URL` | `https://your-api.railway.app` |
   | `FRONTEND_URL` | `https://your-app.vercel.app` |
   | `ENVIRONMENT` | `production` |
   | `GOOGLE_CREDENTIALS_PATH` | `credentials.json` |

2. Upload `credentials.json` to your server.

3. Update your Google Cloud Console:
   - Add `https://your-api.railway.app/api/auth/callback` as an authorized redirect URI.

4. Start command:
   ```bash
   uvicorn main:app --host 0.0.0.0 --port $PORT
   ```

### Frontend (Vercel / Netlify)

1. Set the environment variable:

   | Variable | Value |
   |---|---|
   | `VITE_API_BASE_URL` | `https://your-api.railway.app` |

2. Build command: `npm run build`
3. Output directory: `dist`

### Self-Hosted (single server)

Build the frontend and let FastAPI serve it:

```bash
cd frontend && npm run build
cd ../backend
ENVIRONMENT=production uvicorn main:app --host 0.0.0.0 --port 8000
```

FastAPI will automatically detect `frontend/dist/` and serve it at `/`.

---

## Features

| Feature | Details |
|---|---|
| ⚡ At a Glance | Top 5 AI-extracted action items |
| 📂 Smart Categories | Action Required, Invoices, Newsletters, Social, Personal, Other |
| 📝 AI Summaries | 1-2 sentence summary per email |
| 🔴🟠🟢 Priority | Visual high/medium/low indicators |
| 🌙 Dark Mode | Automatic via system preference |
| 🔒 OAuth 2.0 + PKCE | Secure Gmail authentication |
| 🚀 Single API Call | All 50 emails processed in one request |

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python FastAPI |
| AI | Groq API (LLaMA 3.3 70B Versatile) |
| Auth | Google OAuth 2.0 with PKCE |
| Frontend | React (Vite), vanilla CSS |
| Email | Gmail API via google-api-python-client |
