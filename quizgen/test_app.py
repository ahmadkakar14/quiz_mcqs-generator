import io, pytest, content, generator
from app import app

TEXT = ("Photosynthesis is the process by which green plants convert light energy into chemical energy. "
        "Chlorophyll is the pigment inside chloroplasts that absorbs light for this process. "
        "Plants take carbon dioxide from the atmosphere through small openings called stomata. "
        "Water travels from the roots to the leaves through tissue known as xylem. "
        "Glucose produced during photosynthesis provides energy for growth and repair.")

@pytest.mark.parametrize("level", ["easy", "medium", "hard"])
def test_questions_valid_and_grounded(level):
    qs = generator.offline(TEXT, 4, level)
    assert qs
    assert len({q["question"] for q in qs}) == len(qs)
    for i, q in enumerate(qs):
        assert generator.valid(q, TEXT, qs[:i])

def test_bad_files():
    with pytest.raises(ValueError):
        content.extract("a.exe", b"x")
    with pytest.raises(ValueError):
        content.extract("a.pdf", b"not a pdf")
    with pytest.raises(ValueError):
        content.load(None, "")

def test_password_hashed_and_role_protected(tmp_path):
    app.config["DB"] = str(tmp_path / "t.db")
    c = app.test_client()
    def post(url, **data):
        c.get("/login")
        with c.session_transaction() as s:
            data["csrf"] = s["csrf"]
        return c.post(url, data=data)
    post("/signup", email="s@x.com", password="secret123", role="student")
    post("/login", email="s@x.com", password="secret123")
    assert post("/sources", title="t", text=TEXT).status_code == 403
    import sqlite3
    stored = sqlite3.connect(app.config["DB"]).execute("SELECT password FROM users").fetchone()[0]
    assert "secret123" not in stored

def test_full_flow(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("INSTRUCTOR_CODE", "code")
    app.config["DB"] = str(tmp_path / "f.db")
    def user(email, role):
        c = app.test_client()
        def post(url, **data):
            c.get("/login")
            with c.session_transaction() as s:
                data["csrf"] = s["csrf"]
            return c.post(url, data=data)
        post("/signup", email=email, password="secret123", role=role, code="code")
        post("/login", email=email, password="secret123")
        return c, post
    t, tpost = user("t@x.com", "instructor")
    s, spost = user("s@x.com", "student")
    o, _ = user("o@x.com", "student")
    assert tpost("/sources", title="Bio", text=TEXT).status_code == 302
    assert b"Generate quiz" in t.get("/sources/1").data
    assert tpost("/sources/1", topic="all", count="2", difficulty="easy").status_code == 302
    assert s.get("/take/1").status_code == 404  # draft is hidden
    form = {"publish": "on", "assigned": "s@x.com", "minutes": "5"}
    for i in range(2):
        form.update({f"text{i}": f"Question {i}", f"ans{i}": "0", f"why{i}": "because"})
        form.update({f"opt{i}_{j}": f"choice {j}" for j in range(4)})
    tpost("/quizzes/1", **form)
    assert b"choice 3" in t.get("/quizzes/1").data
    assert o.get("/take/1").status_code == 403  # not assigned
    assert b"Time left" in s.get("/take/1").data
    r = spost("/take/1", q0="0", q1="1")
    assert b"1 out of 2" in s.get(r.location).data
    assert o.get(r.location).status_code == 404
    assert b"s@x.com" in t.get("/").data
    assert b"50% correct" not in t.get("/quizzes/1/results").data
    assert b"100% correct" in t.get("/quizzes/1/results").data
    assert b"s@x.com,1,2" in t.get("/quizzes/1/export.csv").data
    assert s.get("/quizzes/1/export.csv").status_code == 403
    assert tpost("/quizzes/1/delete").status_code == 302
    assert t.get("/quizzes/1").status_code == 404

def test_lockout_and_headers(tmp_path):
    app.config["DB"] = str(tmp_path / "l.db")
    c = app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        data = {"csrf": s["csrf"], "email": "nobody@x.com", "password": "wrong"}
    codes = [c.post("/login", data=data).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert c.get("/login").headers["X-Frame-Options"] == "DENY"

def test_bank_with_ten_thousand_records(tmp_path, monkeypatch):
    import bank
    from app import db
    monkeypatch.setenv("INSTRUCTOR_CODE", "code")
    app.config["DB"] = str(tmp_path / "b.db")
    rows = [{"question": f"Sample question {i}?", "correct_answer": "a", "distractor1": "b",
             "distractor2": "c", "distractor3": "d"} for i in range(10000)]
    with app.app_context():
        assert bank.insert(db(), rows, "train") == 10000
        assert bank.insert(db(), rows, "train") == 0
    c = app.test_client()
    def post(url, **data):
        c.get("/login")
        with c.session_transaction() as s:
            data["csrf"] = s["csrf"]
        return c.post(url, data=data)
    post("/signup", email="b@x.com", password="secret123", role="instructor", code="code")
    assert b"10,000 questions" in c.get("/bank").data
    assert b"Page 400 of 400" in c.get("/bank?page=999").data
    assert post("/bank", pick=["1", "2"]).status_code == 302

def test_true_false_autosave_negative_marking(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("INSTRUCTOR_CODE", "code")
    app.config["DB"] = str(tmp_path / "n.db")
    qs = generator.true_false(TEXT, 2)
    assert [q["answer"] for q in qs] == [0, 1]
    def user(email, role):
        c = app.test_client()
        def post(url, **data):
            c.get("/login")
            with c.session_transaction() as s:
                data["csrf"] = s["csrf"]
            return c.post(url, data=data)
        post("/signup", email=email, password="secret123", role=role, code="code")
        return c, post
    t, tpost = user("t2@x.com", "instructor")
    s, spost = user("s2@x.com", "student")
    tpost("/sources", title="Bio", text=TEXT)
    tpost("/sources/1", count="2", type="tf", difficulty="easy")
    form = {"publish": "on", "negative": "0.5"}
    for i in range(2):
        form.update({f"text{i}": f"Statement {i}", f"opt{i}_0": "True", f"opt{i}_1": "False", f"ans{i}": "0"})
    tpost("/quizzes/1", **form)
    assert spost("/take/1/save", q0="0").status_code == 204
    assert b"checked" in s.get("/take/1").data
    r = spost("/take/1", q0="0", q1="1")
    assert b"0.5 out of 2" in s.get(r.location).data

def test_class_deadline_and_replace(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("INSTRUCTOR_CODE", "code")
    app.config["DB"] = str(tmp_path / "c.db")
    def user(email, role):
        c = app.test_client()
        def post(url, **data):
            c.get("/login")
            with c.session_transaction() as s:
                data["csrf"] = s["csrf"]
            return c.post(url, data=data)
        post("/signup", email=email, password="secret123", role=role, code="code")
        return c, post
    t, tpost = user("t3@x.com", "instructor")
    s, spost = user("s3@x.com", "student")
    tpost("/classes", name="Biology")
    code = t.get("/classes").data.split(b"Join code: <b>")[1][:8].decode()
    tpost("/sources", title="Bio", text=TEXT)
    tpost("/sources/1", count="1", difficulty="easy")
    assert b"Question replaced" in t.get(tpost("/quizzes/1/regenerate/0").location).data
    form = {"publish": "on", "class_id": "1", "text0": "Q", "ans0": "0", "deadline": ""}
    form.update({f"opt0_{j}": f"c{j}" for j in range(4)})
    tpost("/quizzes/1", **form)
    assert s.get("/take/1").status_code == 403
    spost("/classes", code=code)
    assert s.get("/take/1").status_code == 200
    assert b"s3@x.com" in t.get("/classes").data
    tpost("/quizzes/1", **{**form, "deadline": "2000-01-01T00:00"})
    assert s.get("/take/1").status_code == 302

def test_ai_answers_are_verified(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    def item(n, stem):
        return {"question": stem, "options": ["a", "b", "c", "d"], "answer": n,
                "explanation": "why", "evidence": TEXT.split(". ")[0]}
    written = [item(0, "Which pigment captures sunlight?"), item(1, "Where does water travel from?")]
    def fake(system, prompt):
        if "reviewer" in system:  # agrees with the first key, disagrees with the second
            return [{"id": 0, "answer": 0, "ok": True}, {"id": 1, "answer": 3, "ok": True}]
        return written
    monkeypatch.setattr(generator, "ask", fake)
    out, note = generator.generate(TEXT, 1, "medium")
    assert [q["question"] for q in out] == [written[0]["question"]] and note == ""

def test_gemini_reply_is_read(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    class Reply:
        def raise_for_status(self): pass
        def json(self): return {"candidates": [{"content": {"parts": [{"text": '[{"a": 1}]'}]}}]}
    monkeypatch.setattr(generator.requests, "post", lambda url, **kw: Reply())
    assert generator.ask("s", "p") == [{"a": 1}]

def test_built_in_writer_uses_definitions():
    for level in ("easy", "hard"):
        qs = generator.offline(TEXT, 4, level)
        assert len(qs) == 4
        assert not any(q["question"].startswith("Fill in") for q in qs)
