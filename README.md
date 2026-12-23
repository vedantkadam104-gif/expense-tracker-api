# Smart Expense & Analytics Tracker API

A clean, beginner-friendly yet production-structured **FastAPI + SQLite** backend project with authentication, expense CRUD, filtering, CSV export, spending analytics, automated tests, and a built-in minimal web interface.

---

## 1. Project Architecture & Features

- **Authentication & Sessions:** Register, login, logout, and `/auth/me` using salted **PBKDF2-SHA256** password hashing (Python stdlib `hashlib` + `hmac.compare_digest`) and database-backed bearer tokens.
- **Data Isolation:** Every expense query is scoped by `user_id`, so users can only view, update, delete, or export their own data.
- **Expense CRUD + Search & Pagination:** Create, read, partially update (`PUT`), delete, filter by category / amount range / search text, and paginate results.
- **Data Analytics (MSc Data Science Edge):** `/analytics/summary` computes total spent, count, average expense, highest expense, top category, percentage breakdown by category, and monthly trend.
- **CSV Export:** `/expenses/export.csv` streams a downloadable CSV report for analysis in Excel, Pandas, or Power BI.
- **Zero Extra Heavy Dependencies:** Built using `fastapi`, `uvicorn`, `pydantic`, `httpx`, and Python 3.12 standard library (`sqlite3`, `hashlib`, `hmac`, `secrets`, `csv`, `unittest`).
- **Built-in Web App:** Self-contained dashboard at `/` plus interactive Swagger API docs at `/docs`.

### Folder Structure

```text
expense-tracker-api/
├── app/
│   ├── __init__.py
│   ├── auth.py          # Password hashing & bearer token auth dependency
│   ├── database.py      # SQLite connection context manager & schema init
│   ├── main.py          # FastAPI routes, filtering, CSV export, analytics
│   ├── schemas.py       # Pydantic v2 request/response validation models
│   └── static/
│       └── index.html   # Built-in web UI (no external CDN needed)
├── tests/
│   ├── __init__.py
│   └── test_api.py      # End-to-end API tests with isolated temp DB
├── Dockerfile
├── render.yaml
├── requirements.txt
├── .gitignore
└── README.md
```

---

## 2. API Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | No | Built-in Expense Tracker web dashboard |
| `GET` | `/docs` | No | Interactive Swagger UI API documentation |
| `GET` | `/health` | No | Health check endpoint (`{"status": "ok"}`) |
| `POST` | `/auth/register` | No | Register a new account and get a bearer token (`201`) |
| `POST` | `/auth/login` | No | Verify credentials and create a session token (`200`) |
| `POST` | `/auth/logout` | Yes | Delete current bearer token from database |
| `GET` | `/auth/me` | Yes | Get current logged-in user profile |
| `POST` | `/expenses` | Yes | Create a new expense (`201`) |
| `GET` | `/expenses` | Yes | List expenses (`category`, `min_amount`, `max_amount`, `search`, `limit`, `offset`) |
| `GET` | `/expenses/export.csv` | Yes | Download all user expenses as a CSV file |
| `GET` | `/expenses/{expense_id}` | Yes | Get one expense by ID (`404` if missing / other user) |
| `PUT` | `/expenses/{expense_id}` | Yes | Partially update an expense |
| `DELETE` | `/expenses/{expense_id}` | Yes | Delete an expense |
| `GET` | `/analytics/summary` | Yes | Total, average, highest, category breakdown, and monthly trend |

---

## 3. Run Locally & Run Tests

Open a terminal inside `expense-tracker-api`:

```bash
# 1. Activate the virtual environment (Windows PowerShell)
.\.venv\Scripts\activate

# 2. Start the API server
uvicorn app.main:app --reload
```

*(If `.venv` doesn't exist yet: `python -m venv .venv`, activate it, then `pip install -r requirements.txt`.)*

Then open in your browser:
- Web Dashboard: `http://127.0.0.1:8000`
- Swagger API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health`

Run automated tests:

```bash
python -m unittest discover -s tests -v
```

---

## 4. Deploy Free on Render (GitHub → Render.com → Live URL)

1. **Push this project to GitHub:**
   ```bash
   git init
   git add .
   git commit -m "Initial FastAPI expense tracker backend"
   git branch -M main
   git remote add origin https://github.com/<your-username>/expense-tracker-api.git
   git push -u origin main
   ```
2. **Create a Web Service on [Render.com](https://render.com):**
   - Sign in with GitHub → click **New +** → **Web Service** (or **Blueprint** to auto-read `render.yaml`).
   - Select your `expense-tracker-api` repo.
   - Verify settings:
     - **Runtime:** Python 3
     - **Build Command:** `pip install -r requirements.txt`
     - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
     - **Health Check Path:** `/health`
     - **Plan:** Free
3. **Click Deploy:** Render gives you a live HTTPS URL like `https://expense-tracker-api.onrender.com` with working `/` UI and `/docs` Swagger!

> **Note:** On Render's free tier, local SQLite storage resets on redeploy/restart. For persistent production storage, you can later point the app to PostgreSQL (e.g., Neon or Supabase free tier).

---

## 5. Simple English Interview Explanation

Practice saying these **5 short points** out loud:

1. **What it is:** *"I built a Smart Expense and Analytics Tracker backend using FastAPI and SQLite, with a built-in web UI and Swagger documentation."*
2. **Auth & Security:** *"I implemented user registration and login using salted PBKDF2-SHA256 password hashing and bearer session tokens stored in the database."*
3. **CRUD & Validation:** *"All request inputs are validated with Pydantic v2 models, and every database query uses parameterized SQL to prevent SQL injection."*
4. **Data Isolation & Analytics:** *"Every expense query checks `user_id`, so users can only access their own data. I also built an `/analytics/summary` endpoint for category percentages and monthly trends, plus CSV export."*
5. **Testing & Deployment:** *"I wrote end-to-end automated tests using FastAPI TestClient with an isolated temporary database, and prepared `render.yaml` and a `Dockerfile` for deployment."*

### Common Follow-Up Q&A

- **Q: Why did you declare `/expenses/export.csv` before `/expenses/{expense_id}`?**
  - **A:** *"Because FastAPI matches routes top to bottom. If `{expense_id}` came first, FastAPI would try to parse `'export.csv'` as an integer and return a validation error."*
- **Q: How do you prevent one user from viewing another user's expenses?**
  - **A:** *"Every SELECT, UPDATE, and DELETE query filters by both `id` and the authenticated `user_id` from the bearer token, returning 404 if another user tries to access it."*
- **Q: How would you scale this for production?**
  - **A:** *"I would switch from SQLite to PostgreSQL using SQLAlchemy/Alembic migrations, add rate limiting and JWT refresh tokens, and restrict CORS origins to the frontend domain."*
