# Database query assistant

Ask a question about a PostgreSQL database in Arabic or English. You get the result table, a chart when the result fits one, a short explanation, and the SQL that produced it.

![Monthly sales for 2025, asked in Arabic, with a column chart and the result table](docs/images/monthly-sales-ar.jpg)

![The top five products by sales, asked in English](docs/images/top-products-en.jpg)

The demo data describes an office supplies seller. All names and numbers are made up.

## Run it

Needs Docker, Python 3.12 and a model (see below).

```bash
docker compose up -d --wait
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
MODEL=ollama:kimi-k3:cloud .venv/bin/uvicorn app:app --port 8010
```

Open http://127.0.0.1:8010.

## How it works

1. **Schema.** The app reads table names, column names, types, foreign keys and comments, only for what its database account may read.
2. **Query.** The question and that schema go to the model, which returns one `SELECT` and an explanation, or no query when the database cannot answer.
3. **Check.** The query is parsed. Anything except a single read of the known tables is refused.
4. **Run.** The query runs in a read-only transaction with a 5 second limit, and at most 200 rows come back. If it fails, the model gets one chance to correct it.

Result rows never go to the model. The schema comments do, so do not put private values in them.

## Safety

| Layer | What it stops |
|---|---|
| Database account with `SELECT` only | Every write, even if all the other layers fail. The app refuses to run on an account that can write. |
| Column permissions | A column the account cannot read (here `customers.phone`) reaches neither the model nor the result. |
| SQL parser (`sqlglot`) | Several statements, writes inside `WITH`, system tables, server functions such as `pg_read_file` |
| Read-only transaction, time limit, row limit | Slow queries and very large results |

There is no login and no rate limit. Add both before anyone outside your own machine can reach it.

## Accuracy

`gold.json` holds 30 questions, 17 in Arabic and 13 in English, each with a hand-written reference query. Three of them must be refused: deleting data, data that does not exist, and a hidden column. `eval.py` runs both queries and compares the rows, then checks that the column names and the explanation are in the language of the question.

```bash
MODEL=ollama:kimi-k3:cloud .venv/bin/python eval.py
```

Measured on 2026-12-18, one run each:

| Model | Runs on | Correct | Time per question |
|---|---|---|---|
| `ollama:kimi-k3:cloud` (default) | Ollama cloud | 30/30 | 1.8 s |
| `ollama:gemma4:26b` | Your own machine (M4 Max), offline | 27/30 | 2.3 s |
| `ollama:glm-5.3-flash:cloud` | Ollama cloud | 30/30 | 1.3 s |

Any LangChain chat provider works: set `MODEL=provider:model`. The Gemini package is installed, but Gemini was not measured.

The local model's three misses: two correct tables with English column names under an Arabic question, and one wrong number (it averaged order lines instead of orders). This is why the page always shows the explanation and the SQL.

These 30 questions were also used to improve the prompt and the column comments, so expect a lower score on new questions and on a larger database.

## Use your own database

1. Create an account with `SELECT` on the tables and columns you want to expose. `db/03-reader.sql` is an example.
2. Describe the columns with `COMMENT ON`. Write coded values as `Stored values: 'completed' = مكتمل`, and define business terms such as "sales". This matters more than the choice of model.
3. Set `DATABASE_URL` and start the app. It reads the `public` schema.
4. Replace `gold.json` with questions from the people who will use it, and measure before you trust it.

## Tests

```bash
.venv/bin/python -m pytest -q
```

The tests need the demo database and never call a model.
