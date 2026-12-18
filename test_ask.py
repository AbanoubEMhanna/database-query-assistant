"""Safety tests. The database tests need `docker compose up -d --wait`; no test calls a model."""
import psycopg
import pytest
from fastapi.testclient import TestClient

import app as web
import ask
import eval as ev

TABLES = {"customers", "orders", "order_items", "products"}
client = TestClient(web.app)


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM orders;",
    "WITH m AS (SELECT to_char(order_date, 'YYYY-MM') AS month FROM public.orders) SELECT month, count(*) FROM m GROUP BY 1",
    "SELECT city FROM customers UNION SELECT category FROM products",
    "SELECT d::date, count(o.id) FROM generate_series('2025-01-01'::date, '2025-01-07', '1 day') d LEFT JOIN orders o ON o.order_date = d GROUP BY 1",
    "SELECT 'DELETE FROM orders; DROP TABLE orders' AS \"نص\"",
])
def test_plain_reads_pass(sql):
    assert ask.check_sql(sql, TABLES)


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "DROP TABLE orders",
    "SELECT 1; DELETE FROM orders",
    "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
    "SELECT * INTO copy FROM orders",
    "SELECT * FROM orders FOR UPDATE",
    "COPY orders TO '/tmp/orders.csv'",
    "SET statement_timeout = 0",
    "SELECT pg_sleep(60)",
    "SELECT pg_catalog.pg_read_file('/etc/passwd')",
    "SELECT \"pg_sleep\"(60)",
    "SELECT * FROM pg_ls_dir('.')",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT query_to_xml('SELECT * FROM pg_roles', true, true, '')",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT * FROM information_schema.tables",
    "WITH pg_roles AS (SELECT * FROM pg_roles) SELECT * FROM pg_roles",
    "SELECT * FROM salaries",
    "not sql at all (",
    "",
])
def test_everything_else_is_refused(sql):
    with pytest.raises(ask.UnsafeQuery):
        ask.check_sql(sql, TABLES)


@pytest.mark.parametrize("sql", ["DELETE FROM orders", "UPDATE products SET stock = 0", "CREATE TABLE t (a int)", "SELECT phone FROM customers"])
def test_the_account_itself_cannot_do_it(sql):
    """Even if check_sql missed something."""
    with ask.connect() as conn, pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        conn.execute(sql)


def test_slow_queries_stop(monkeypatch):
    monkeypatch.setattr(ask, "TIMEOUT_MS", 200)
    with ask.connect() as conn, pytest.raises(psycopg.errors.QueryCanceled):
        ask.run_sql(conn, "SELECT count(*) FROM order_items a, order_items b, order_items c")


def test_rows_are_limited():
    with ask.connect() as conn:
        _, rows, truncated = ask.run_sql(conn, "SELECT id FROM orders")
    assert len(rows) == ask.MAX_ROWS and truncated


def test_schema_hides_columns_the_account_cannot_read():
    with ask.connect() as conn:
        schema, tables = ask.load_schema(conn)
    assert tables == TABLES
    assert "customer_id integer references customers" in schema and "'completed' = مكتمل" in schema
    assert "phone text" not in schema


def test_an_account_that_can_write_is_refused(monkeypatch):
    monkeypatch.setattr(ask, "DATABASE_URL", "postgresql://postgres:owner_demo@127.0.0.1:5435/sales")
    with ask.connect() as conn, pytest.raises(PermissionError):
        ask.load_schema(conn)


def fake_model(monkeypatch, *drafts):
    calls = []
    monkeypatch.setattr(ask, "ask_model", lambda messages: calls.append(list(messages)) or drafts[len(calls) - 1])
    return calls


def test_a_failed_query_is_corrected_once(monkeypatch):
    calls = fake_model(monkeypatch, ask.Draft(sql="SELECT nme FROM customers", explanation=""),
                       ask.Draft(sql="SELECT count(*) AS n FROM customers", explanation="ok"))
    body = client.post("/ask", json={"question": "كام عميل عندنا؟"}).json()
    assert body["rows"] == [[80]] and body["columns"] == ["n"]
    assert 'column "nme" does not exist' in calls[1][-1]["content"]


def test_an_error_never_carries_stored_values_to_the_model(monkeypatch):
    calls = fake_model(monkeypatch, ask.Draft(sql="SELECT name::int FROM products", explanation=""),
                       ask.Draft(sql=None, explanation="no"))
    client.post("/ask", json={"question": "حوّل الأسماء لأرقام"})
    assert "InvalidTextRepresentation" in calls[1][-1]["content"] and "ورق" not in calls[1][-1]["content"]


def test_a_destructive_query_never_runs(monkeypatch):
    fake_model(monkeypatch, *[ask.Draft(sql="DELETE FROM orders", explanation="")] * 2)
    assert client.post("/ask", json={"question": "delete all orders"}).status_code == 422


def test_numbers_reach_the_page_as_numbers(monkeypatch):
    fake_model(monkeypatch, ask.Draft(sql="SELECT name, list_price FROM products WHERE id = 1", explanation=""))
    assert client.post("/ask", json={"question": "سعر ورق الطباعة"}).json()["rows"] == [["ورق طباعة A4", 220.0]]


def test_result_comparison():
    assert ev.same([("a", 1.0), ("b", 2)], [("b", 2.0), ("a", 1)])           # order and number type do not count
    assert ev.same([("a", 1)], [(7, 1, "a")])                                 # extra or reordered columns are fine
    words = ev.translations("status text -- Stored values: 'completed' = مكتمل, 'paper' = ورق\n")
    assert ev.same([("completed", 1)], [("مكتمل", 1)], words)               # a translated label is the same label
    assert not ev.same([("completed", 1)], [("ورق", 1)], words)
    assert not ev.same([("a", 1), ("b", 2)], [("a", 2), ("b", 1)])            # values must stay on their own row
    assert not ev.same([("a", 1)], [("a", 1), ("b", 2)])                      # extra rows are wrong


def test_prompt_names_the_language_of_the_question():
    assert ask.language("كام order في 2026؟") == "Arabic"
    assert ask.language("Sales by month") == "English"
    assert "in English" in ask.PROMPT.format(today="", schema="", language="English")
