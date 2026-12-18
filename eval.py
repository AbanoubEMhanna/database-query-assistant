"""Ask the 30 questions in gold.json and compare each result with the hand-written query's result."""
import json
import re
import sys
import time
from itertools import permutations
from pathlib import Path

import ask


def translations(schema: str) -> dict[str, str]:
    """Reads "'completed' = مكتمل" in the column comments as: مكتمل means completed."""
    return {shown.strip().casefold(): stored.casefold() for stored, shown in re.findall(r"'([^']+)' = ([^,\n]+)", schema)}


def same(expected: list[tuple], got: list[tuple], words: dict[str, str] = {}) -> bool:
    """Same rows in any order. The answer may have extra columns, another column order, or translated labels."""
    def norm(value):
        if isinstance(value, (int, float)):
            return round(float(value), 2)
        return words.get(str(value).casefold(), str(value).casefold())

    if len(expected) != len(got):
        return False
    if not expected:
        return True
    want = sorted((tuple(map(norm, row)) for row in expected), key=repr)
    got = [tuple(map(norm, row)) for row in got]
    return any(
        sorted((tuple(row[i] for i in pick) for row in got), key=repr) == want
        for pick in permutations(range(len(got[0])), len(want[0]))
    )


if __name__ == "__main__":
    gold = json.loads((Path(__file__).parent / "gold.json").read_text(encoding="utf-8"))
    with ask.connect() as conn:
        words = translations(ask.load_schema(conn)[0])
    right, started = 0, time.monotonic()
    for number, item in enumerate(gold, 1):
        try:
            result = ask.answer(item["question"])
            if item["sql"] is None:
                ok = result.sql is None
            else:
                with ask.connect() as conn:
                    _, expected, _ = ask.run_sql(conn, item["sql"])
                ok = result.sql is not None and same(expected, result.rows, words)
            # The right numbers under headings in the wrong language are still a wrong answer.
            # Quoted Arabic values may appear in an English explanation, so compare the share of letters there.
            arabic = ask.language(item["question"]) == "Arabic"
            letters = [len(re.findall(p, result.explanation)) for p in ("[\u0600-\u06FF]", "[A-Za-z]")]
            ok = ok and (letters[0] > letters[1]) == arabic and all((ask.language(c) == "Arabic") == arabic for c in result.columns)
            detail = f"\n     columns: {result.columns}\n     sql: {result.sql}\n     got: {result.rows[:5]}\n     why: {result.explanation}"
        except Exception as e:
            ok, detail = False, f"\n     {type(e).__name__}: {e}"
        right += ok
        print(f"{'ok  ' if ok else 'MISS'} {number:2} {item['question']}{'' if ok else detail}", flush=True)
    print(f"\n{right}/{len(gold)} correct with {ask.MODEL}, {(time.monotonic() - started) / len(gold):.1f} s per question")
    sys.exit(right != len(gold))
