import csv
import io
import os
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import app


class ExpenseTrackerAPITest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_db_path = os.environ.get("DATABASE_PATH")
        self._tmpdir = tempfile.TemporaryDirectory()
        os.environ["DATABASE_PATH"] = str(Path(self._tmpdir.name) / "test_expenses.db")
        self._client_ctx = TestClient(app)
        self.client = self._client_ctx.__enter__()

    def tearDown(self) -> None:
        self._client_ctx.__exit__(None, None, None)
        if self._old_db_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = self._old_db_path
        self._tmpdir.cleanup()

    def _register(self, name: str, email: str, password: str = "secret123") -> dict:
        res = self.client.post(
            "/auth/register",
            json={"name": name, "email": email, "password": password},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def _auth_header(self, token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def test_health_and_frontend(self) -> None:
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertEqual(health.json()["service"], "expense-tracker-api")

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("text/html", home.headers.get("content-type", ""))
        self.assertIn("Smart Expense", home.text)

    def test_auth_flow(self) -> None:
        reg = self._register("Amit Sharma", "Amit@Example.com", "pass1234")
        token = reg["access_token"]
        self.assertEqual(reg["token_type"], "bearer")
        self.assertEqual(reg["user"]["email"], "amit@example.com")

        dup = self.client.post(
            "/auth/register",
            json={"name": "Amit Two", "email": "amit@example.com", "password": "pass1234"},
        )
        self.assertEqual(dup.status_code, 409)

        bad_login = self.client.post(
            "/auth/login",
            json={"email": "amit@example.com", "password": "wrongpassword"},
        )
        self.assertEqual(bad_login.status_code, 401)

        login = self.client.post(
            "/auth/login",
            json={"email": "amit@example.com", "password": "pass1234"},
        )
        self.assertEqual(login.status_code, 200)
        login_token = login.json()["access_token"]

        me = self.client.get("/auth/me", headers=self._auth_header(login_token))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["name"], "Amit Sharma")

        missing = self.client.get("/auth/me")
        self.assertEqual(missing.status_code, 401)

        logout = self.client.post("/auth/logout", headers=self._auth_header(login_token))
        self.assertEqual(logout.status_code, 200)

        after_logout = self.client.get("/auth/me", headers=self._auth_header(login_token))
        self.assertEqual(after_logout.status_code, 401)

        # Earlier token remains valid until logged out
        still_valid = self.client.get("/auth/me", headers=self._auth_header(token))
        self.assertEqual(still_valid.status_code, 200)

    def test_expense_crud_and_validation(self) -> None:
        token = self._register("Riya", "riya@example.com")["access_token"]
        headers = self._auth_header(token)

        bad_amount = self.client.post(
            "/expenses",
            headers=headers,
            json={"title": "Invalid", "amount": -50, "category": "food", "spent_on": "2026-12-01"},
        )
        self.assertEqual(bad_amount.status_code, 422)

        e1 = self.client.post(
            "/expenses",
            headers=headers,
            json={
                "title": "Metro Pass",
                "amount": 500,
                "category": "Transport",
                "note": "Monthly commute",
                "spent_on": "2026-12-02",
            },
        )
        self.assertEqual(e1.status_code, 201)
        e1_data = e1.json()
        self.assertEqual(e1_data["category"], "transport")

        e2 = self.client.post(
            "/expenses",
            headers=headers,
            json={
                "title": "Lunch Thali",
                "amount": 180,
                "category": "food",
                "note": "Office canteen",
                "spent_on": "2026-12-03",
            },
        )
        self.assertEqual(e2.status_code, 201)

        e3 = self.client.post(
            "/expenses",
            headers=headers,
            json={
                "title": "Dinner Biryani",
                "amount": 320,
                "category": "food",
                "note": "Weekend treat",
                "spent_on": "2026-12-04",
            },
        )
        self.assertEqual(e3.status_code, 201)

        # Category filter
        food_list = self.client.get("/expenses?category=food", headers=headers)
        self.assertEqual(food_list.status_code, 200)
        self.assertEqual(food_list.json()["total"], 2)

        # Search filter + min_amount
        search_res = self.client.get("/expenses?search=canteen", headers=headers)
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual(search_res.json()["total"], 1)
        self.assertEqual(search_res.json()["items"][0]["title"], "Lunch Thali")

        min_res = self.client.get("/expenses?min_amount=300", headers=headers)
        self.assertEqual(min_res.status_code, 200)
        self.assertEqual(min_res.json()["total"], 2)

        # Pagination
        page = self.client.get("/expenses?limit=2&offset=1", headers=headers)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.json()["total"], 3)
        self.assertEqual(len(page.json()["items"]), 2)
        self.assertEqual(page.json()["items"][0]["title"], "Lunch Thali")

        # Get by ID
        single = self.client.get(f"/expenses/{e1_data['id']}", headers=headers)
        self.assertEqual(single.status_code, 200)
        self.assertEqual(single.json()["title"], "Metro Pass")

        # Empty update rejected
        empty_put = self.client.put(f"/expenses/{e1_data['id']}", headers=headers, json={})
        self.assertEqual(empty_put.status_code, 400)

        # Partial update
        updated = self.client.put(
            f"/expenses/{e1_data['id']}",
            headers=headers,
            json={"amount": 600, "note": "Updated monthly pass"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["amount"], 600.0)
        self.assertEqual(updated.json()["title"], "Metro Pass")
        self.assertEqual(updated.json()["note"], "Updated monthly pass")

        # Delete & confirm 404 after delete
        deleted = self.client.delete(f"/expenses/{e1_data['id']}", headers=headers)
        self.assertEqual(deleted.status_code, 200)
        missing = self.client.get(f"/expenses/{e1_data['id']}", headers=headers)
        self.assertEqual(missing.status_code, 404)

    def test_user_isolation(self) -> None:
        token_a = self._register("User A", "a@example.com")["access_token"]
        token_b = self._register("User B", "b@example.com")["access_token"]
        headers_a = self._auth_header(token_a)
        headers_b = self._auth_header(token_b)

        created = self.client.post(
            "/expenses",
            headers=headers_a,
            json={"title": "Private Book", "amount": 450, "category": "education", "spent_on": "2026-12-05"},
        )
        self.assertEqual(created.status_code, 201)
        exp_id = created.json()["id"]

        list_b = self.client.get("/expenses", headers=headers_b)
        self.assertEqual(list_b.status_code, 200)
        self.assertEqual(list_b.json()["total"], 0)

        self.assertEqual(self.client.get(f"/expenses/{exp_id}", headers=headers_b).status_code, 404)
        self.assertEqual(
            self.client.put(f"/expenses/{exp_id}", headers=headers_b, json={"title": "Hacked"}).status_code,
            404,
        )
        self.assertEqual(self.client.delete(f"/expenses/{exp_id}", headers=headers_b).status_code, 404)

    def test_analytics_and_csv_export(self) -> None:
        token = self._register("Sagar", "sagar@example.com")["access_token"]
        headers = self._auth_header(token)

        # Empty analytics
        empty_summary = self.client.get("/analytics/summary", headers=headers)
        self.assertEqual(empty_summary.status_code, 200)
        self.assertEqual(empty_summary.json()["total_spent"], 0.0)
        self.assertEqual(empty_summary.json()["expense_count"], 0)
        self.assertIsNone(empty_summary.json()["highest_expense"])
        self.assertIsNone(empty_summary.json()["top_category"])
        self.assertEqual(empty_summary.json()["by_category"], [])
        self.assertEqual(empty_summary.json()["monthly_trend"], [])

        # 3 expenses across 2 categories and 2 months
        items = [
            {"title": "Groceries", "amount": 500, "category": "food", "spent_on": "2026-11-15"},
            {"title": "Train Ticket", "amount": 200, "category": "transport", "spent_on": "2026-11-20"},
            {"title": "Dinner", "amount": 300, "category": "food", "spent_on": "2026-12-01"},
        ]
        for item in items:
            res = self.client.post("/expenses", headers=headers, json=item)
            self.assertEqual(res.status_code, 201)

        summary_res = self.client.get("/analytics/summary", headers=headers)
        self.assertEqual(summary_res.status_code, 200)
        s = summary_res.json()

        self.assertEqual(s["total_spent"], 1000.0)
        self.assertEqual(s["expense_count"], 3)
        self.assertEqual(s["average_expense"], 333.33)
        self.assertEqual(s["highest_expense"]["title"], "Groceries")
        self.assertEqual(s["top_category"], "food")

        self.assertEqual(
            s["by_category"],
            [
                {"category": "food", "total": 800.0, "count": 2, "percentage": 80.0},
                {"category": "transport", "total": 200.0, "count": 1, "percentage": 20.0},
            ],
        )
        self.assertEqual(
            s["monthly_trend"],
            [
                {"month": "2026-11", "total": 700.0, "count": 2},
                {"month": "2026-12", "total": 300.0, "count": 1},
            ],
        )

        # CSV export
        csv_res = self.client.get("/expenses/export.csv", headers=headers)
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.headers.get("content-type", ""))
        self.assertIn("expenses.csv", csv_res.headers.get("content-disposition", ""))

        rows = list(csv.reader(io.StringIO(csv_res.text)))
        self.assertEqual(rows[0], ["id", "title", "amount", "category", "note", "spent_on", "created_at"])
        self.assertEqual(len(rows), 4)
        titles = {r[1] for r in rows[1:]}
        self.assertEqual(titles, {"Groceries", "Train Ticket", "Dinner"})


if __name__ == "__main__":
    unittest.main()
