# Margin Quiz: AI Quiz & MCQ Generator

## Run
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python app.py                    # open http://127.0.0.1:5000

Environment variables (all optional for local use):
- `ANTHROPIC_API_KEY`: turns on AI generation. Without it, questions are offline fill-in-the-blank.
- `AI_MODEL`: defaults to claude-haiku-5-5.
- `INSTRUCTOR_CODE`: needed to sign up as instructor (default `teach123`; change it).
- `SECRET_KEY`: set it to keep logins across restarts.

Test: `python -m pytest`

## Libraries
Flask (web app, password hashing through Werkzeug), SQLite (storage), pypdf (PDF text),
python-docx (DOCX text), requests (AI API), pytest (tests), datasets and pandas (dataset report).

## Dataset
[SciQ](https://huggingface.co/datasets/allenai/sciq), AllenAI: science exam questions with a question,
three distractors, a correct answer and supporting text. License listed as CC BY-NC 3.0 (check the card).
It is used as a reference for question format and for dataset evidence (`dataset_report.py`).
No model is trained on it. SciQ has no topic or difficulty labels.

## How it works
Text is cleaned and split at headings into topics. Each question must have 4 distinct options, one answer,
an explanation, an evidence sentence found in the source, and must not nearly duplicate another.
The instructor reviews questions before publishing. Published quizzes go to all students or only the listed emails. An optional timer auto-submits, and late submissions are marked.

## Limitations
- Heading detection is a simple heuristic. Scanned PDFs need OCR first.
- The evidence check does not prove the marked answer is correct, so review every question.
- Offline questions test word recall only.

## Not included
Password reset, email verification and background AI generation.
