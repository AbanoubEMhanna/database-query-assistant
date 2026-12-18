"""Ask a question about the database in Arabic or English, get the table, the query and a chart."""
import logging
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import ask as core

log = logging.getLogger("uvicorn.error")
app = FastAPI(title="Database query assistant")


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


# shortcut: no login and no rate limit; add both before this is reachable from outside one machine.
@app.post("/ask")
def ask(body: Question) -> core.Answer:
    try:
        return core.answer(body.question)
    except core.UnsafeQuery as e:
        log.warning("query refused: %s", e)
        raise HTTPException(422, "تم رفض الاستعلام لأنه لا يقتصر على قراءة الجداول المتاحة. جرّب صياغة أخرى.")
    except psycopg.errors.QueryCanceled:
        raise HTTPException(422, "استغرق الاستعلام وقتًا أطول من المسموح. جرّب فترة أقصر أو سؤالًا أبسط.")
    except (psycopg.OperationalError, PermissionError):
        log.exception("database unavailable")
        raise HTTPException(503, "تعذّر الاتصال بقاعدة البيانات بحساب للقراءة فقط. راجع سجل الخادم.")
    except psycopg.Error:
        log.exception("query failed")
        raise HTTPException(422, "لم ينجح الاستعلام. جرّب صياغة السؤال بطريقة أخرى.")
    except Exception:
        log.exception("model call failed")
        raise HTTPException(502, f"لم يصل رد صالح من النموذج {core.MODEL}. حاول مرة أخرى، أو راجع إعداداته وسجل الخادم.")
