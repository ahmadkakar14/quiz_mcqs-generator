import os, io, csv, sqlite3, mimetypes, random, json, time, secrets, sqlite3
from functools import wraps
from datetime import datetime, timezone
from flask import Flask, g, request, session, redirect, url_for, render_template, flash, abort, Response
from werkzeug.security import generate_password_hash, check_password_hash
import content, generator, bank

mimetypes.add_type("text/css", ".css")  # some Windows PCs report the wrong type

def local_key():
    """Keep one secret across restarts, so open pages and logins stay valid."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".secret")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read()

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or local_key(),
                  DB=os.getenv("DB_PATH", "quiz_v2.db"), MAX_CONTENT_LENGTH=5 * 1024 * 1024,
                  SESSION_COOKIE_SAMESITE="Lax")
FAILED = {}  # login failures, kept in memory: one server process only

@app.after_request
def headers(resp):
    resp.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Referrer-Policy": "same-origin",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "frame-ancestors 'none'; form-action 'self'"})
    if "uid" in session:
        resp.headers["Cache-Control"] = "no-store"
    return resp

def error_page(e):
    code = getattr(e, "code", 500)
    message = {400: "Your session expired. Go back, refresh the page and try again.",
               403: "You don't have access to this page.", 404: "This page doesn't exist.",
               429: "Too many failed logins. Wait 15 minutes and try again."}
    return render_template("error.html", code=code,
                           message=message.get(code, "Something went wrong. Try again.")), code

for code in (400, 403, 404, 429, 500):
    app.register_error_handler(code, error_page)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, owner INTEGER, title TEXT, sections TEXT);
CREATE TABLE IF NOT EXISTS quizzes(id INTEGER PRIMARY KEY, owner INTEGER, title TEXT, difficulty TEXT,
  questions TEXT, published INTEGER DEFAULT 0,
  assigned TEXT DEFAULT '', minutes INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS starts(quiz INTEGER, student INTEGER, at REAL, PRIMARY KEY(quiz, student));
CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY, quiz INTEGER, student INTEGER,
  answers TEXT, score INTEGER, total INTEGER, late INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DB"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.executescript(SCHEMA + bank.TABLE +
            "CREATE INDEX IF NOT EXISTS i_quiz ON attempts(quiz);"
            "CREATE INDEX IF NOT EXISTS i_student ON attempts(student);"
            "CREATE TABLE IF NOT EXISTS drafts(quiz INTEGER, student INTEGER, answers TEXT, PRIMARY KEY(quiz, student));")
        g.db.executescript("""CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY, owner INTEGER, name TEXT, code TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS members(class INTEGER, student INTEGER, PRIMARY KEY(class, student));""")
        for column in ("negative REAL DEFAULT 0", "class_id INTEGER DEFAULT 0",
                       "deadline TEXT DEFAULT ''", "source INTEGER DEFAULT 0", "qtype TEXT DEFAULT 'mcq'"):
            try:  # upgrade databases made by earlier versions
                g.db.execute("ALTER TABLE quizzes ADD COLUMN " + column)
            except sqlite3.OperationalError:
                pass
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()

def one(sql, *a):
    return db().execute(sql, a).fetchone() or abort(404)

def run(sql, *a):
    cur = db().execute(sql, a)
    db().commit()
    return cur.lastrowid

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)

def need(role=None):
    def deco(f):
        @wraps(f)
        def wrapped(*a, **k):
            if "uid" not in session:
                return redirect(url_for("login"))
            if role and session["role"] != role:
                abort(403)
            return f(*a, **k)
        return wrapped
    return deco

def allowed(quiz):
    if quiz["class_id"] and not db().execute("SELECT 1 FROM members WHERE class=? AND student=?",
                                             (quiz["class_id"], session["uid"])).fetchone():
        return False
    emails = quiz["assigned"].split()
    return not emails or one("SELECT email FROM users WHERE id=?", session["uid"])["email"] in emails

def closed(quiz):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    return bool(quiz["deadline"]) and now > quiz["deadline"]

@app.errorhandler(413)
def too_big(_):
    flash("File is too large. The limit is 5 MB.")
    return redirect(url_for("home"))

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        pw, role = request.form["password"], request.form.get("role")
        code = os.getenv("INSTRUCTOR_CODE", "teach123")
        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Enter a valid email address.")
        elif len(pw) < 8:
            flash("Password needs at least 8 characters.")
        elif role not in ("student", "instructor"):
            flash("Choose a role.")
        elif role == "instructor" and request.form.get("code") != code:
            flash("Instructor code is incorrect.")
        else:
            try:
                run("INSERT INTO users(email,password,role) VALUES(?,?,?)",
                    email, generate_password_hash(pw), role)
                session.clear()
                session.update(uid=one("SELECT id FROM users WHERE email=?", email)["id"], role=role)
                return redirect(url_for("home"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.")
    return render_template("auth.html", signup=True)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        key = (request.remote_addr, request.form["email"].strip().lower())
        recent = [t for t in FAILED.get(key, []) if time.time() - t < 900]
        if len(recent) >= 5:
            abort(429)
        u = db().execute("SELECT * FROM users WHERE email=?",
                         (request.form["email"].strip().lower(),)).fetchone()
        if u and check_password_hash(u["password"], request.form["password"]):
            FAILED.pop(key, None)
            session.clear()
            session.update(uid=u["id"], role=u["role"])
            return redirect(url_for("home"))
        FAILED[key] = recent + [time.time()]
        flash("Email or password is incorrect.")
    return render_template("auth.html", signup=False)

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
def home():
    if "uid" not in session:
        return render_template("landing.html")
    uid, teacher = session["uid"], session["role"] == "instructor"
    if teacher:
        sources = db().execute("SELECT * FROM sources WHERE owner=? ORDER BY id DESC", (uid,)).fetchall()
        quizzes = db().execute("SELECT * FROM quizzes WHERE owner=? ORDER BY id DESC", (uid,)).fetchall()
        history = db().execute("""SELECT a.*, q.title, u.email FROM attempts a JOIN quizzes q ON q.id=a.quiz
            JOIN users u ON u.id=a.student WHERE q.owner=? ORDER BY a.id DESC""", (uid,)).fetchall()
    else:
        sources = []
        quizzes = db().execute("SELECT * FROM quizzes WHERE published=1 ORDER BY id DESC").fetchall()
        quizzes = [q for q in quizzes if allowed(q)]
        history = db().execute("""SELECT a.*, q.title FROM attempts a JOIN quizzes q ON q.id=a.quiz
            WHERE a.student=? ORDER BY a.id DESC""", (uid,)).fetchall()
    return render_template("home.html", teacher=teacher, sources=sources, quizzes=quizzes, history=history)

@app.post("/sources")
@need("instructor")
def add_source():
    try:
        sections = content.load(request.files.get("file"), request.form.get("text", ""))
    except ValueError as e:
        flash(str(e))
        return redirect(url_for("home"))
    title = request.form.get("title", "").strip() or "Untitled material"
    sid = run("INSERT INTO sources(owner,title,sections) VALUES(?,?,?)",
              session["uid"], title, json.dumps(sections))
    return redirect(url_for("configure", sid=sid))

@app.route("/sources/<int:sid>", methods=["GET", "POST"])
@need("instructor")
def configure(sid):
    src = one("SELECT * FROM sources WHERE id=? AND owner=?", sid, session["uid"])
    sections = json.loads(src["sections"])
    if request.method == "POST":
        topic = request.form.get("topic", "all")
        chosen = sections if topic == "all" else [s for i, s in enumerate(sections) if str(i) == topic]
        level = request.form.get("difficulty", "easy")
        count = min(max(request.form.get("count", 5, type=int), 1), 20)
        questions, note = generator.generate(" ".join(s["text"] for s in chosen), count, level, request.form.get("type", "mcq"))
        if note:
            flash(note)
        if questions:
            name = src["title"] if topic == "all" or not chosen else f'{src["title"]}: {chosen[0]["topic"]}'
            qid = run("INSERT INTO quizzes(owner,title,difficulty,questions) VALUES(?,?,?,?)",
                      session["uid"], name, level, json.dumps(questions))
            run("UPDATE quizzes SET source=?, qtype=? WHERE id=?", sid, request.form.get("type", "mcq"), qid)
            return redirect(url_for("review", qid=qid))
        flash("No questions could be made. Choose a longer section or add more material.")
    return render_template("configure.html", src=src, sections=sections)

@app.route("/quizzes/<int:qid>", methods=["GET", "POST"])
@need("instructor")
def review(qid):
    quiz = one("SELECT * FROM quizzes WHERE id=? AND owner=?", qid, session["uid"])
    questions = json.loads(quiz["questions"])
    if request.method == "POST":
        drop = set(request.form.getlist("drop"))
        kept = []
        for i, q in enumerate(questions):
            if str(i) in drop:
                continue
            new = {**q, "question": request.form.get(f"text{i}", "").strip(),
                   "options": [request.form.get(f"opt{i}_{j}", "").strip() for j in range(len(q["options"]))],
                   "answer": request.form.get(f"ans{i}", -1, type=int),
                   "explanation": request.form.get(f"why{i}", "").strip()}
            if (not new["question"] or not all(new["options"]) or new["answer"] not in range(len(q["options"]))
                    or len({o.lower() for o in new["options"]}) != len(q["options"])):
                flash(f"Not saved: question {i + 1} needs text and different options.")
                return redirect(url_for("review", qid=qid))
            kept.append(new)
        questions = kept
        publish = int("publish" in request.form and bool(questions))
        emails = " ".join(request.form.get("assigned", "").replace(",", " ").lower().split())
        minutes = min(max(request.form.get("minutes", 0, type=int), 0), 180)
        run("UPDATE quizzes SET questions=?, published=?, assigned=?, minutes=? WHERE id=?",
            json.dumps(questions), publish, emails, minutes, qid)
        negative = min(max(request.form.get("negative", 0, type=float), 0), 1)
        run("UPDATE quizzes SET negative=? WHERE id=?", negative, qid)
        class_id = request.form.get("class_id", 0, type=int)
        if class_id:
            one("SELECT id FROM classes WHERE id=? AND owner=?", class_id, session["uid"])
        deadline = request.form.get("deadline", "")
        try:
            deadline = datetime.fromisoformat(deadline).strftime("%Y-%m-%dT%H:%M") if deadline else ""
        except ValueError:
            abort(400)
        run("UPDATE quizzes SET class_id=?, deadline=? WHERE id=?", class_id, deadline, qid)
        run("DELETE FROM drafts WHERE quiz=?", qid)
        flash("Quiz saved and visible to students." if publish else "Quiz saved as a draft.")
        return redirect(url_for("review", qid=qid))
    classes = db().execute("SELECT * FROM classes WHERE owner=?", (session["uid"],)).fetchall()
    return render_template("review.html", quiz=quiz, questions=questions, classes=classes)

def owned(qid):
    return one("SELECT * FROM quizzes WHERE id=? AND owner=?", qid, session["uid"])

def results_of(qid):
    return db().execute("""SELECT a.*, u.email FROM attempts a JOIN users u ON u.id=a.student
        WHERE a.quiz=? ORDER BY a.id DESC""", (qid,)).fetchall()

@app.route("/quizzes/<int:qid>/results")
@need("instructor")
def analytics(qid):
    quiz, rows, stats = owned(qid), results_of(qid), {}
    for r in rows:  # grouped by wording, so later edits don't mix up questions
        data = json.loads(r["answers"])
        for q, a in zip(data["questions"], data["answers"]):
            s = stats.setdefault(q["question"], [0, 0])
            s[0] += a == q["answer"]
            s[1] += 1
    hardest = sorted(((t, round(100 * c / n), n) for t, (c, n) in stats.items()), key=lambda x: x[1])
    return render_template("analytics.html", quiz=quiz, rows=rows, hardest=hardest)

@app.route("/quizzes/<int:qid>/export.csv")
@need("instructor")
def export(qid):
    owned(qid)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["student", "score", "total", "late", "submitted (UTC)"])
    for r in results_of(qid):
        email = r["email"]
        if email.startswith(("=", "+", "-", "@")):  # stop spreadsheet formulas
            email = "'" + email
        w.writerow([email, r["score"], r["total"], "yes" if r["late"] else "no", r["created"]])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=quiz-{qid}.csv"})

@app.post("/quizzes/<int:qid>/delete")
@need("instructor")
def delete_quiz(qid):
    owned(qid)
    for table, col in (("attempts", "quiz"), ("drafts", "quiz"), ("starts", "quiz"), ("quizzes", "id")):
        run(f"DELETE FROM {table} WHERE {col}=?", qid)
    flash("Quiz and its results deleted.")
    return redirect(url_for("home"))

@app.route("/classes", methods=["GET", "POST"])
@need()
def classes():
    uid, teacher = session["uid"], session["role"] == "instructor"
    if request.method == "POST" and teacher:
        name = request.form.get("name", "").strip()
        if name:
            run("INSERT INTO classes(owner,name,code) VALUES(?,?,?)", uid, name[:80], secrets.token_hex(4))
    elif request.method == "POST":
        row = db().execute("SELECT id FROM classes WHERE code=?",
                           (request.form.get("code", "").strip().lower(),)).fetchone()
        if row:
            run("INSERT OR IGNORE INTO members VALUES(?,?)", row["id"], uid)
        flash("You joined the class." if row else "No class has that code.")
    if teacher:
        rows = db().execute("SELECT * FROM classes WHERE owner=?", (uid,)).fetchall()
        report = {c["id"]: db().execute("""SELECT u.email, COUNT(a.id) n, ROUND(AVG(100.0 * a.score / a.total)) avg
            FROM members m JOIN users u ON u.id=m.student
            LEFT JOIN attempts a ON a.student=u.id AND a.quiz IN (SELECT id FROM quizzes WHERE class_id=m.class)
            WHERE m.class=? GROUP BY u.id""", (c["id"],)).fetchall() for c in rows}
    else:
        rows = db().execute("SELECT c.* FROM classes c JOIN members m ON m.class=c.id WHERE m.student=?", (uid,)).fetchall()
        report = {}
    return render_template("classes.html", teacher=teacher, rows=rows, report=report)

@app.post("/quizzes/<int:qid>/regenerate/<int:i>")
@need("instructor")
def regenerate(qid, i):
    quiz = owned(qid)
    questions = json.loads(quiz["questions"])
    src = db().execute("SELECT sections FROM sources WHERE id=? AND owner=?",
                       (quiz["source"], session["uid"])).fetchone()
    fresh = None
    if src and i < len(questions):
        text = " ".join(s["text"] for s in json.loads(src["sections"]))
        level = quiz["difficulty"]
        found, _ = generator.generate(text, len(questions) + 3, level, quiz["qtype"])
        used = {q.get("evidence") for q in questions}
        fresh = next((q for q in found if q["evidence"] not in used), None)
    if fresh:
        questions[i] = fresh
        run("UPDATE quizzes SET questions=?, published=0 WHERE id=?", json.dumps(questions), qid)
        run("DELETE FROM drafts WHERE quiz=?", qid)
        flash("Question replaced. Check it, then publish again.")
    else:
        flash("No unused sentence was found for a replacement. Edit the question instead.")
    return redirect(url_for("review", qid=qid))

@app.route("/bank", methods=["GET", "POST"])
@need("instructor")
def question_bank():
    if request.method == "POST":
        ids = request.form.getlist("pick", type=int)[:50]
        rows = db().execute(f"SELECT * FROM bank WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        if not rows:
            flash("Select at least one question.")
            return redirect(url_for("question_bank"))
        questions = []
        for r in rows:
            options = [r["correct"], r["d1"], r["d2"], r["d3"]]
            random.shuffle(options)
            questions.append({"question": r["question"], "options": options,
                              "answer": options.index(r["correct"]), "evidence": r["support"],
                              "explanation": r["support"] or "Correct answer: " + r["correct"]})
        qid = run("INSERT INTO quizzes(owner,title,difficulty,questions) VALUES(?,?,?,?)", session["uid"],
                  request.form.get("title", "").strip() or "Question bank quiz", "mixed", json.dumps(questions))
        return redirect(url_for("review", qid=qid))
    term = request.args.get("q", "").strip()
    like = f"%{term}%"
    where = "FROM bank WHERE question LIKE ? OR correct LIKE ?"
    total = db().execute("SELECT COUNT(*) " + where, (like, like)).fetchone()[0]
    pages = max((total + 24) // 25, 1)
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    rows = db().execute(f"SELECT * {where} ORDER BY id LIMIT 25 OFFSET ?", (like, like, (page - 1) * 25)).fetchall()
    return render_template("bank.html", rows=rows, total=total, page=page, pages=pages, term=term)

@app.route("/take/<int:qid>", methods=["GET", "POST"])
@need("student")
def take(qid):
    quiz = one("SELECT * FROM quizzes WHERE id=? AND published=1", qid)
    if not allowed(quiz):
        abort(403)
    questions = json.loads(quiz["questions"])
    if closed(quiz):
        flash("The deadline for this quiz has passed.")
        return redirect(url_for("home"))
    key = (qid, session["uid"])
    run("INSERT OR IGNORE INTO starts VALUES(?,?,?)", *key, time.time())
    elapsed = time.time() - one("SELECT at FROM starts WHERE quiz=? AND student=?", *key)["at"]
    limit = quiz["minutes"] * 60
    if request.method == "POST":
        answers = [request.form.get(f"q{i}", -1, type=int) for i in range(len(questions))]
        right = sum(a == q["answer"] for a, q in zip(answers, questions))
        wrong = sum(a >= 0 and a != q["answer"] for a, q in zip(answers, questions))
        score = round(max(right - quiz["negative"] * wrong, 0), 2)
        late = int(bool(limit) and elapsed > limit + 15)
        aid = run("INSERT INTO attempts(quiz,student,answers,score,total,late) VALUES(?,?,?,?,?,?)",
                  *key, json.dumps({"answers": answers, "questions": questions}),
                  score, len(questions), late)
        run("DELETE FROM starts WHERE quiz=? AND student=?", *key)
        run("DELETE FROM drafts WHERE quiz=? AND student=?", *key)
        return redirect(url_for("result", aid=aid))
    left = max(int(limit - elapsed), 0) if limit else None
    draft = db().execute("SELECT answers FROM drafts WHERE quiz=? AND student=?", key).fetchone()
    saved = json.loads(draft["answers"]) if draft else {}
    return render_template("take.html", quiz=quiz, questions=questions, left=left, saved=saved)

@app.post("/take/<int:qid>/save")
@need("student")
def autosave(qid):
    quiz = one("SELECT * FROM quizzes WHERE id=? AND published=1", qid)
    if closed(quiz) or not allowed(quiz):
        abort(403)
    saved = {k: v for k, v in request.form.items() if k[0] == "q" and k[1:].isdigit()}
    run("INSERT OR REPLACE INTO drafts VALUES(?,?,?)", qid, session["uid"], json.dumps(saved))
    return "", 204

@app.route("/result/<int:aid>")
@need("student")
def result(aid):
    a = one("SELECT * FROM attempts WHERE id=? AND student=?", aid, session["uid"])
    data = json.loads(a["answers"])
    return render_template("result.html", a=a, rows=list(zip(data["questions"], data["answers"])))

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
