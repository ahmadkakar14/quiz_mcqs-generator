"""Question bank: cleaning and bulk import."""
TABLE = """CREATE TABLE IF NOT EXISTS bank(id INTEGER PRIMARY KEY, question TEXT UNIQUE, correct TEXT,
  d1 TEXT, d2 TEXT, d3 TEXT, support TEXT, split TEXT);"""
FIELDS = ("question", "correct_answer", "distractor1", "distractor2", "distractor3")

def clean(rows, split):
    for r in rows:
        values = [" ".join(str(r.get(k) or "").split()) for k in FIELDS]
        if all(values) and len({v.lower() for v in values[1:]}) == 4:
            yield (*values, str(r.get("support") or "").strip(), split)

def insert(conn, rows, split):
    before = conn.total_changes
    with conn:
        conn.executemany("INSERT OR IGNORE INTO bank(question,correct,d1,d2,d3,support,split) "
                         "VALUES(?,?,?,?,?,?,?)", clean(rows, split))
    return conn.total_changes - before
