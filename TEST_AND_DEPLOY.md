# Test and Deploy Guide

How to run the Run Pool app locally and deploy to Render.

---

## Testing locally

### 1. Create a virtual environment

```bash
cd Apr-27-RUN-POOL
python -m venv venv
source venv/bin/activate   # On Windows: venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set up environment variables

Create a `.env` file in the project root:

```env
FLASK_ENV=development
SECRET_KEY=any-secret-string-for-local-dev
DATABASE_URI=sqlite:///run_pool.db
```

### 4. Run the app

```bash
python3 app.py
```

The app runs at **http://127.0.0.1:5001** (port 5001 is used in development to avoid conflicts with macOS AirPlay on 5000).

### 5. Quick smoke test

- Open http://127.0.0.1:5001
- Register an account
- Log in
- Go to **Create Game**
- Create a game (choose a team, add players, set start date, submit)

If the game is created and you see the scorecard, the main flow works.

---

## Deploying to Render

### Prerequisites

- A [Render](https://render.com) account
- The project in a GitHub (or GitLab) repo

### 1. Connect the repo to Render

1. Go to [Render Dashboard](https://dashboard.render.com)
2. Click **New** → **Web Service**
3. Connect your GitHub account and select the `Apr-27-RUN-POOL` repo

### 2. Configure the service

Render will read settings from [render.yaml](render.yaml). You can adjust them in the dashboard if needed:

| Setting | Value |
|---------|-------|
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `gunicorn app:app` |
| **Plan** | free |

### 3. Set environment variables (Render Dashboard)

In your Render service → **Environment**:

| Key | Value / Source |
|-----|----------------|
| `SECRET_KEY` | Generate in Render (or use a random string) |
| `DATABASE_URI` | `sqlite:///run_pool.db` (or a PostgreSQL connection if you add a DB) |
| `FLASK_ENV` | `production` |

### 4. Push changes to trigger deploy

Once the service is linked, every push to the default branch deploys automatically:

```bash
git add .
git commit -m "Your commit message"
git push origin main   # or 'master', depending on your branch name
```

### 5. Check the deploy

1. In Render Dashboard → your service → **Logs**
2. Wait for the build and start steps to finish
3. Use the URL Render shows (e.g. `https://pools.calculatorwise.com`)

### Deploy troubleshooting

| Issue | Check |
|-------|-------|
| 500 errors | Look at **Logs** in Render for stack traces |
| Build fails | Confirm Python 3.11+ and all deps install (see build logs) |
| Static files 404 | Ensure `static/` and routes are correct |
| DB errors | Verify `DATABASE_URI` and that the DB is initialized |

---

## Summary

| Action | Command / step |
|--------|-----------------|
| Test locally | `python app.py` → open http://127.0.0.1:5001 |
| Deploy to live | `git push origin main` (with Render connected to the repo) |
