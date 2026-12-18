"""Turn a business question into one checked, read-only PostgreSQL query and run it."""
import os
import re
from datetime import date
from decimal import Decimal

import psycopg
import sqlglot
from pydantic import BaseModel
from sqlglot import exp

# "provider:model" for any LangChain chat provider, e.g. google_genai:gemini-helium or ollama:gemma4:26b.
MODEL = os.environ.get("MODEL", "ollama:kimi-k3:cloud")
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://reader:reader_demo@127.0.0.1:5435/sales")
# With thinking on, gemma4:26b took 36 s per question and one call ran for 13 minutes. Off, it takes 2 s and scores higher.
# LangChain has no shared name for these limits.
MODEL_LIMITS = {"reasoning": False, "num_predict": 8000} if MODEL.startswith("ollama:") else {"max_tokens": 8000, "timeout": 60}
MAX_ROWS = 200
TIMEOUT_MS = 5000

PROMPT = """You answer business questions by writing one PostgreSQL SELECT query. Today is {today}.

The database, with the meaning of each table and column after "--":

{schema}

Return a JSON object with two keys, "sql" and "explanation".

Rules for "sql":
- Use only the tables and columns above, and follow the definitions in their comments.
- Return only the columns the question needs: the label first, then the numbers.
- Name each result column in {language}, in double quotes.
- Filter with a stored value exactly as it is quoted in the comments. In the result, show the comment's translation when it is in {language}.
- Write a month as text 'YYYY-MM' and a quarter as text 'YYYY-Q1'. Round money, averages and percentages to 2 decimals.
- If the database cannot answer the question, or the user asks to change data, set "sql" to null. Do not guess.

Rules for "explanation":
- One or two short sentences in {language}, for a reader who does not know SQL.
- Say what was counted and which filters apply. If "sql" is null, say why.
- You do not see the result, so never state a number from it."""


def language(text: str) -> str:
    """Named in the prompt, because a model told only "the language of the question" drifts to the Arabic in the schema."""
    return "Arabic" if re.search("[\u0600-\u06FF]", text) else "English"


SCHEMA_SQL = """
SELECT c.relname, obj_description(c.oid, 'pg_class'), a.attname, format_type(a.atttypid, a.atttypmod),
       col_description(c.oid, a.attnum),
       (SELECT k.confrelid::regclass::text FROM pg_constraint k
        WHERE k.contype = 'f' AND k.conrelid = c.oid AND k.conkey = ARRAY[a.attnum] LIMIT 1),
       has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') OR has_any_column_privilege(c.oid, 'INSERT, UPDATE')
FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm')
  AND a.attnum > 0 AND NOT a.attisdropped AND has_column_privilege(c.oid, a.attnum, 'SELECT')
ORDER BY c.relname, a.attnum"""

# Functions that read the server, change settings, or run SQL held in a string, where the checks below cannot see it.
BLOCKED_FUNCTION = re.compile(r"^(pg_|lo_|dblink|set_config|current_setting|(query|table|schema|database|cursor)_to_xml)", re.I)
BLOCKED_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock, exp.Command)


class UnsafeQuery(ValueError):
    """The query is not a plain read of the known tables."""


class Draft(BaseModel):
    sql: str | None
    explanation: str


class Answer(BaseModel):
    sql: str | None
    explanation: str
    columns: list[str] = []
    rows: list[tuple] = []
    truncated: bool = False


def connect() -> psycopg.Connection:
    return psycopg.connect(
        DATABASE_URL, connect_timeout=5, autocommit=True,  # no transaction stays open while the model thinks
        options=f"-c default_transaction_read_only=on -c statement_timeout={TIMEOUT_MS}",
    )


def load_schema(conn: psycopg.Connection) -> tuple[str, set[str]]:
    """The schema as prompt text, and the table names. Covers only what this account may read."""
    tables: dict[str, list[str]] = {}
    for table, table_note, column, type_, note, parent, writable in conn.execute(SCHEMA_SQL):
        if writable:
            raise PermissionError(f"The database account can write to {table}. Use an account with SELECT only.")
        lines = tables.setdefault(table, [f"TABLE {table}" + (f" -- {table_note}" if table_note else "")])
        lines.append(f"  {column} {type_}" + (f" references {parent}" if parent else "") + (f" -- {note}" if note else ""))
    if not tables:
        raise PermissionError("The database account cannot read any table in the public schema.")
    return "\n\n".join("\n".join(lines) for lines in tables.values()), set(tables)


def check_sql(sql: str, tables: set[str]) -> str:
    """Return the query without its final semicolon, or raise UnsafeQuery. The read-only account is the real barrier."""
    sql = sql.strip().rstrip(";")
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.SqlglotError as e:
        raise UnsafeQuery(f"The query could not be parsed: {e}") from e
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise UnsafeQuery("Only one SELECT statement is allowed.")
    query = statements[0]
    if found := query.find(*BLOCKED_NODES):
        raise UnsafeQuery(f"{found.key.upper()} is not allowed. The query must only read.")
    for function in query.find_all(exp.Anonymous):
        if BLOCKED_FUNCTION.match(function.name):
            raise UnsafeQuery(f"The function {function.name} is not allowed.")
    known = tables | {cte.alias for cte in query.find_all(exp.CTE) if not cte.alias.lower().startswith("pg_")}
    for table in query.find_all(exp.Table):
        if isinstance(table.this, exp.Func):  # such as generate_series(...) in FROM
            continue
        if table.name not in known or table.db not in ("", "public"):
            raise UnsafeQuery(f"The table {table.sql(dialect='postgres')} is not available.")
    return sql


def run_sql(conn: psycopg.Connection, sql: str) -> tuple[list[str], list[tuple], bool]:
    # A named cursor is a second check: PostgreSQL only opens one for a single plain SELECT.
    with conn.transaction(), conn.cursor(name="answer") as cur:
        cur.execute(sql)
        # Decimal would reach the browser as text, and the page could not tell it from a label.
        rows = [tuple(float(v) if isinstance(v, Decimal) else v for v in row) for row in cur.fetchmany(MAX_ROWS + 1)]
        return [c.name for c in cur.description], rows[:MAX_ROWS], len(rows) > MAX_ROWS


def ask_model(messages: list[dict]) -> Draft:
    from langchain.chat_models import init_chat_model

    # The provider comes from MODEL alone; its API key is read from that provider's usual environment variable.
    return init_chat_model(MODEL, temperature=0, **MODEL_LIMITS).with_structured_output(Draft).invoke(messages)


def answer(question: str) -> Answer:
    """Only the question and the schema go to the model. Result rows never do."""
    with connect() as conn:
        schema, tables = load_schema(conn)
        messages = [
            {"role": "system", "content": PROMPT.format(today=date.today(), schema=schema, language=language(question))},
            {"role": "user", "content": question},
        ]
        for last_try in (False, True):
            draft = ask_model(messages)
            if not draft.sql:
                return Answer(sql=None, explanation=draft.explanation)
            try:
                sql = check_sql(draft.sql, tables)
                columns, rows, truncated = run_sql(conn, sql)
                return Answer(sql=sql, explanation=draft.explanation, columns=columns, rows=rows, truncated=truncated)
            except (UnsafeQuery, psycopg.Error) as e:
                if last_try:
                    raise
                # Class 42 errors (bad syntax, unknown column) quote only the query. Others can quote a stored value.
                safe = isinstance(e, UnsafeQuery) or (e.sqlstate or "").startswith("42")
                messages += [
                    {"role": "assistant", "content": draft.model_dump_json()},
                    {"role": "user", "content": f"That query failed: {e if safe else type(e).__name__}\nAnswer the same question again with a corrected query."},
                ]
