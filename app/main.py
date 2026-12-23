from contextlib import asynccontextmanager
import csv
from datetime import datetime, timezone
import io
from pathlib import Path
import sqlite3
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app.auth import (
    create_session_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.database import get_db, init_db
from app.schemas import (
    AnalyticsSummary,
    AuthResponse,
    CategoryBreakdown,
    ExpenseCreate,
    ExpenseListResponse,
    ExpenseOut,
    ExpenseUpdate,
    LoginRequest,
    MonthlyTotal,
    RegisterRequest,
    UserOut,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_UPDATE_FIELDS = {"title", "amount", "category", "note", "spent_on"}


def _row_to_expense(row: sqlite3.Row) -> ExpenseOut:
    return ExpenseOut(
        id=row["id"],
        title=row["title"],
        amount=round(float(row["amount"]), 2),
        category=row["category"],
        note=row["note"] or "",
        spent_on=row["spent_on"],
        created_at=row["created_at"],
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Smart Expense & Analytics Tracker API",
    description="REST API with authentication, expense CRUD, filtering, CSV export, and spending analytics.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok", "service": "expense-tracker-api"}


@app.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register_user(payload: RegisterRequest):
    created_at = datetime.now(timezone.utc).isoformat()
    password_hash = hash_password(payload.password)

    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            (payload.email,),
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
            )

        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (payload.name, payload.email, password_hash, created_at),
        )
        user_id = cursor.lastrowid
        token = create_session_token(conn, user_id)

    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user_id,
            name=payload.name,
            email=payload.email,
            created_at=created_at,
        ),
    )


@app.post("/auth/login", response_model=AuthResponse, tags=["Auth"])
def login_user(payload: LoginRequest):
    with get_db() as conn:
        user_row = conn.execute(
            "SELECT id, name, email, password_hash, created_at FROM users WHERE email = ?",
            (payload.email,),
        ).fetchone()

        if user_row is None or not verify_password(payload.password, user_row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        token = create_session_token(conn, user_row["id"])

    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user_row["id"],
            name=user_row["name"],
            email=user_row["email"],
            created_at=user_row["created_at"],
        ),
    )


@app.post("/auth/logout", tags=["Auth"])
def logout_user(current_user: dict = Depends(get_current_user)):
    with get_db() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (current_user["token"],))
    return {"message": "Logged out successfully"}


@app.get("/auth/me", response_model=UserOut, tags=["Auth"])
def get_me(current_user: dict = Depends(get_current_user)):
    return UserOut(
        id=current_user["id"],
        name=current_user["name"],
        email=current_user["email"],
        created_at=current_user["created_at"],
    )


@app.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED, tags=["Expenses"])
def create_expense(payload: ExpenseCreate, current_user: dict = Depends(get_current_user)):
    created_at = datetime.now(timezone.utc).isoformat()
    spent_on_str = payload.spent_on.isoformat()
    amount_val = round(float(payload.amount), 2)

    with get_db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO expenses (user_id, title, amount, category, note, spent_on, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                current_user["id"],
                payload.title,
                amount_val,
                payload.category,
                payload.note,
                spent_on_str,
                created_at,
            ),
        )
        row = conn.execute(
            "SELECT id, title, amount, category, note, spent_on, created_at FROM expenses WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()

    return _row_to_expense(row)


@app.get("/expenses", response_model=ExpenseListResponse, tags=["Expenses"])
def list_expenses(
    category: Optional[str] = Query(default=None),
    min_amount: Optional[float] = Query(default=None, ge=0),
    max_amount: Optional[float] = Query(default=None, ge=0),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
):
    conditions = ["user_id = ?"]
    params: list = [current_user["id"]]

    if category and category.strip():
        conditions.append("category = ?")
        params.append(category.strip().lower())

    if min_amount is not None:
        conditions.append("amount >= ?")
        params.append(float(min_amount))

    if max_amount is not None:
        conditions.append("amount <= ?")
        params.append(float(max_amount))

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        conditions.append("(LOWER(title) LIKE ? OR LOWER(COALESCE(note, '')) LIKE ?)")
        params.extend([pattern, pattern])

    where_clause = " AND ".join(conditions)

    with get_db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM expenses WHERE {where_clause}",
            params,
        ).fetchone()["cnt"]

        rows = conn.execute(
            f"""
            SELECT id, title, amount, category, note, spent_on, created_at
            FROM expenses
            WHERE {where_clause}
            ORDER BY spent_on DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    return ExpenseListResponse(
        total=int(total),
        limit=limit,
        offset=offset,
        items=[_row_to_expense(row) for row in rows],
    )


# Must stay declared before /expenses/{expense_id} so "export.csv" isn't parsed as an int ID.
@app.get("/expenses/export.csv", tags=["Expenses"])
def export_expenses_csv(current_user: dict = Depends(get_current_user)):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, title, amount, category, note, spent_on, created_at
            FROM expenses
            WHERE user_id = ?
            ORDER BY spent_on DESC, id DESC
            """,
            (current_user["id"],),
        ).fetchall()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "title", "amount", "category", "note", "spent_on", "created_at"])
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["title"],
                f"{float(row['amount']):.2f}",
                row["category"],
                row["note"] or "",
                row["spent_on"],
                row["created_at"],
            ]
        )

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"},
    )


@app.get("/expenses/{expense_id}", response_model=ExpenseOut, tags=["Expenses"])
def get_expense(expense_id: int, current_user: dict = Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT id, title, amount, category, note, spent_on, created_at
            FROM expenses
            WHERE id = ? AND user_id = ?
            """,
            (expense_id, current_user["id"]),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    return _row_to_expense(row)


@app.put("/expenses/{expense_id}", response_model=ExpenseOut, tags=["Expenses"])
def update_expense(
    expense_id: int,
    payload: ExpenseUpdate,
    current_user: dict = Depends(get_current_user),
):
    raw_updates = payload.model_dump(exclude_unset=True)
    if not raw_updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields provided for update",
        )

    set_clauses: list[str] = []
    values: list = []

    for field, value in raw_updates.items():
        if field not in ALLOWED_UPDATE_FIELDS:
            continue
        if field in {"title", "amount", "category", "spent_on"} and value is None:
            raise HTTPException(
                status_code=422,
                detail=f"Field '{field}' cannot be null",
            )
        if field == "amount":
            value = round(float(value), 2)
        elif field == "spent_on":
            value = value.isoformat()
        elif field == "note" and value is None:
            value = ""

        set_clauses.append(f"{field} = ?")
        values.append(value)

    if not set_clauses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No valid fields provided for update",
        )

    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, current_user["id"]),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

        conn.execute(
            f"UPDATE expenses SET {', '.join(set_clauses)} WHERE id = ? AND user_id = ?",
            [*values, expense_id, current_user["id"]],
        )
        updated = conn.execute(
            """
            SELECT id, title, amount, category, note, spent_on, created_at
            FROM expenses
            WHERE id = ? AND user_id = ?
            """,
            (expense_id, current_user["id"]),
        ).fetchone()

    return _row_to_expense(updated)


@app.delete("/expenses/{expense_id}", tags=["Expenses"])
def delete_expense(expense_id: int, current_user: dict = Depends(get_current_user)):
    with get_db() as conn:
        cursor = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, current_user["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    return {"message": "Expense deleted", "id": expense_id}


@app.get("/analytics/summary", response_model=AnalyticsSummary, tags=["Analytics"])
def get_analytics_summary(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]

    with get_db() as conn:
        totals = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total_spent, COUNT(*) AS expense_count
            FROM expenses
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        total_spent = round(float(totals["total_spent"]), 2)
        expense_count = int(totals["expense_count"])

        if expense_count == 0:
            return AnalyticsSummary(
                total_spent=0.0,
                expense_count=0,
                average_expense=0.0,
                highest_expense=None,
                top_category=None,
                by_category=[],
                monthly_trend=[],
            )

        highest_row = conn.execute(
            """
            SELECT id, title, amount, category, note, spent_on, created_at
            FROM expenses
            WHERE user_id = ?
            ORDER BY amount DESC, id DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()

        category_rows = conn.execute(
            """
            SELECT category, SUM(amount) AS total, COUNT(*) AS count
            FROM expenses
            WHERE user_id = ?
            GROUP BY category
            ORDER BY total DESC, category ASC
            """,
            (user_id,),
        ).fetchall()

        monthly_rows = conn.execute(
            """
            SELECT substr(spent_on, 1, 7) AS month, SUM(amount) AS total, COUNT(*) AS count
            FROM expenses
            WHERE user_id = ?
            GROUP BY month
            ORDER BY month ASC
            """,
            (user_id,),
        ).fetchall()

    by_category = [
        CategoryBreakdown(
            category=row["category"],
            total=round(float(row["total"]), 2),
            count=int(row["count"]),
            percentage=round((float(row["total"]) / total_spent) * 100, 1) if total_spent > 0 else 0.0,
        )
        for row in category_rows
    ]

    monthly_trend = [
        MonthlyTotal(
            month=row["month"],
            total=round(float(row["total"]), 2),
            count=int(row["count"]),
        )
        for row in monthly_rows
    ]

    return AnalyticsSummary(
        total_spent=total_spent,
        expense_count=expense_count,
        average_expense=round(total_spent / expense_count, 2),
        highest_expense=_row_to_expense(highest_row) if highest_row else None,
        top_category=by_category[0].category if by_category else None,
        by_category=by_category,
        monthly_trend=monthly_trend,
    )
