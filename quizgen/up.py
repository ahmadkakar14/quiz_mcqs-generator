def sub(f, old, new):
    s = open(f).read()
    assert s.count(old) == 1, (f, old)
    open(f, "w").write(s.replace(old, new))
g = "generator.py"
sub(g, "def offline(source, count, level):", r'''def definitions(source):
    """Find (term, description, sentence) where the text defines or names something."""
    found, seen = [], set()
    term = r"([A-Za-z][\w-]*(?: [A-Za-z][\w-]*){0,2}?)"
    for s in re.split(r"(?<=[.!?])\s+", source):
        m = re.match(rf"(?:(?:A|An|The) )?{term} (?:is|are|refers to|means) ((?:a|an|the) .{{12,220}}?)\.$", s)
        if m:
            name, desc = m.group(1), m.group(2)
        else:
            m = re.match(r"(.{15,220}?) (?:known as|called) (?:the |a |an )?([\w-]+(?: [\w-]+)?)\.$", s)
            if not m:
                continue
            name, desc = m.group(2), m.group(1) + " called _____"
        if name.split()[0].lower() in ("it", "this", "that", "these", "those", "they", "there", "which", "he", "she"):
            continue
        if name.lower() not in seen and name.lower() not in desc.lower():
            seen.add(name.lower())
            found.append((name[0].upper() + name[1:], desc, s))
    return found

def offline(source, count, level):
    """Built-in writer: definition questions first, fill-in-the-blank only to make up the number."""
    defs, out = definitions(source), []
    plain = [d for d in defs if "_____" not in d[1]]
    for name, desc, s in random.sample(defs, len(defs)):
        if level != "easy" and "_____" not in desc and len(plain) >= 4:
            right = desc[0].upper() + desc[1:]
            wrong = [d[0].upper() + d[1:] for _, d, _ in plain if d != desc]
            stem = f"Which description best fits “{name}”?"
        else:
            right, wrong = name, [n for n, _, _ in defs if n != name]
            stem = (f"Which term completes this statement? “{desc}.”" if "_____" in desc
                    else f"Which term is described here: “{desc}”?")
        if len(wrong) < 3:
            continue
        options = random.sample(wrong, 3) + [right]
        random.shuffle(options)
        q = {"question": stem, "options": options, "answer": options.index(right),
             "evidence": s, "explanation": "The source says: " + s}
        if len(out) < count and valid(q, source, out):
            out.append(q)
    used = {q["evidence"] for q in out}
    for q in cloze(source, count, level):
        if len(out) < count and q["evidence"] not in used and valid(q, source, out):
            out.append(q)
    return out

def cloze(source, count, level):''')
s = open(g).read()
s = s.replace('''SequenceMatcher(None, norm(q["question"]), norm(k["question"])).ratio() < .85''',
    '''SequenceMatcher(None, norm(q["question"] + " " + q["options"][q["answer"]]),
                        norm(k["question"] + " " + k["options"][k["answer"]])).ratio() < .85''')
s = s.replace('note = "No API key, so these are basic offline questions, not AI questions. "',
              'note = "Made by the built-in generator. Check each question before publishing. "')
open(g, "w").write(s)

open("templates/configure.html", "w").write('''{% extends "base.html" %}{% block body %}<h1>{{ src.title }}</h1>
<form method="post" class="card"><input type="hidden" name="csrf" value="{{ session.csrf }}">
<label>Topic <select name="topic"><option value="all">All topics</option>
{% for s in sections %}<option value="{{ loop.index0 }}">{{ s.topic }}</option>{% endfor %}</select></label>
<p><b>Difficulty</b></p><div class="roles">{% for d in ["easy", "medium", "hard"] %}<label><input type="radio" name="difficulty" value="{{ d }}" {% if loop.first %}checked{% endif %}> {{ d|capitalize }}</label>{% endfor %}</div>
<p><b>Question type</b></p><div class="roles"><label><input type="radio" name="type" value="mcq" checked> Multiple choice</label>
<label><input type="radio" name="type" value="tf"> True or false</label></div>
<label>Number of questions <input type="number" name="count" min="1" max="20" value="5"></label>
<button class="wide">Generate quiz</button></form>
<h2>Extracted text</h2>{% for s in sections %}<details><summary>{{ s.topic }}</summary><p>{{ s.text }}</p></details>{% endfor %}{% endblock %}
''')
sub("templates/result.html", "<h1>{{ a.score }} out of {{ a.total }} ({{ (100 * a.score / a.total)|round|int }}%)</h1>",
'''{% set pct = (100 * a.score / a.total)|round|int %}<div class="score"><svg viewBox="0 0 42 42" role="img" aria-label="{{ pct }} percent">
<circle class="track" cx="21" cy="21" r="15.915"/><circle class="fill" cx="21" cy="21" r="15.915" stroke-dasharray="{{ pct }} {{ 100 - pct }}" stroke-dashoffset="25"/>
<text x="21" y="23.5">{{ pct }}%</text></svg><div><h1>{{ a.score }} out of {{ a.total }}</h1>
<p>{{ "Excellent work." if pct >= 80 else "Good effort. Review the ones you missed." if pct >= 50 else "Read the explanations below, then try again." }}</p>
<a class="button" href="/take/{{ a.quiz }}">Try again</a> <a href="/">Dashboard</a></div></div>''')
sub("templates/take.html", '<progress id="bar"', '{% for q in questions %}<a class="dot" href="#q{{ loop.index0 }}">{{ loop.index }}</a>{% endfor %}<progress id="bar"')
sub("templates/take.html", "<fieldset><legend>", '<fieldset id="q{{ n }}"><legend>')
sub("templates/take.html", "count();\n", '''const paint = () => document.querySelectorAll(".dot").forEach((d, i) =>
  d.classList.toggle("done", !!quiz.querySelector(`[name=q${i}]:checked`)));
count(); paint();
''')
sub("templates/take.html", "quiz.onchange = () => { count();", "quiz.onchange = () => { count(); paint();")
open("static/style.css", "a").write('''body{background-image:radial-gradient(60rem 30rem at 100% 0,rgba(79,110,230,.14),transparent),radial-gradient(40rem 25rem at 0 100%,rgba(194,47,69,.08),transparent);background-attachment:fixed}
button,.button{box-shadow:0 4px 14px rgba(36,71,179,.25);transition:transform .15s,filter .15s}
button:hover,.button:hover{transform:translateY(-2px)}
.grid li,.stats div,fieldset,.card{box-shadow:0 8px 24px rgba(20,32,58,.07)}
.grid li{transition:transform .15s,border-color .15s}.grid li:hover{transform:translateY(-4px);border-color:var(--blue)}
.opt{transition:border-color .15s,background .15s}.opt:hover{border-color:var(--blue)}
fieldset{scroll-margin-top:11rem}
.dot{display:inline-block;width:2.2rem;line-height:2.2rem;text-align:center;border:1px solid var(--rule);border-radius:50%;margin:0 .3rem .3rem 0;text-decoration:none;background:var(--card)}
.dot.done{background:var(--blue);color:var(--on)}
.score{display:flex;gap:2rem;align-items:center;flex-wrap:wrap;background:var(--card);border-radius:16px;padding:1.5rem 2rem}
.score svg{width:10rem}.score circle{fill:none;stroke-width:4}.track{stroke:var(--rule)}.fill{stroke:var(--green)}
.score text{fill:var(--ink);font:700 8px Literata,serif;text-anchor:middle}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
''')
open("test_app.py", "a").write('''
def test_built_in_writer_uses_definitions():
    for level in ("easy", "hard"):
        qs = generator.offline(TEXT, 4, level)
        assert len(qs) == 4
        assert not any(q["question"].startswith("Fill in") for q in qs)
''')
