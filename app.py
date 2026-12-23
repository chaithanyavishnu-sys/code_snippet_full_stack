import os
from difflib import SequenceMatcher

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from models import Attempt, Snippet, db


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "local-development-only")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///../sandbox.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)


STARTER_SNIPPETS = [
    {
        "title": "Mutable Default Argument",
        "lang": "Python",
        "code": "def add_item(item, items=[]):\n    items.append(item)\n    return items\n\nprint(add_item('apple'))\nprint(add_item('banana'))",
        "time_c": "O(1)",
        "space_c": "O(n)",
        "prompt_q": "What surprising result do the two calls produce, and why?",
        "ans": "The second call returns ['apple', 'banana'], not just ['banana'].",
        "why": "Default argument expressions are evaluated once when the function is defined. Both calls therefore reuse the same list. Use None as the default and create a fresh list inside the function.",
    },
    {
        "title": "Division by Zero on Empty List",
        "lang": "Python",
        "code": "def average(values):\n    return sum(values) / len(values)\n\nprint(average([]))",
        "time_c": "O(n)",
        "space_c": "O(1)",
        "prompt_q": "What happens when average receives an empty list?",
        "ans": "It raises ZeroDivisionError because len(values) is 0.",
        "why": "The sum of an empty iterable is 0, and its length is 0. Guard the empty case or define the behavior explicitly before dividing.",
    },
    {
        "title": "String Concatenation in a Loop",
        "lang": "Python",
        "code": "def join_words(words):\n    result = ''\n    for word in words:\n        result += word\n    return result",
        "time_c": "O(n^2)",
        "space_c": "O(n)",
        "prompt_q": "Why can building a long string this way take quadratic time?",
        "ans": "Each concatenation may allocate a new string and copy the current contents, so earlier characters are copied repeatedly.",
        "why": "Across n appends, the copied prefix sizes can sum to 1 + 2 + ... + n, yielding O(n^2) time. Collect pieces and use ''.join(words) for linear-time assembly.",
    },
    {
        "title": "Binary Search Midpoint Overflow",
        "lang": "Python / C",
        "code": "/* In a fixed-width signed integer type: */\nint mid = (low + high) / 2;",
        "time_c": "O(log n)",
        "space_c": "O(1)",
        "prompt_q": "What can go wrong when low and high are both large?",
        "ans": "In fixed-width integer languages such as C, low + high can overflow and produce an incorrect midpoint.",
        "why": "The sum may exceed the largest representable signed integer before it is divided by two. A safer expression is low + (high - low) / 2, assuming the bounds are non-negative and ordered. Python integers do not overflow this way.",
    },
    {
        "title": "Deleting While Iterating",
        "lang": "Python",
        "code": "def remove_evens(values):\n    for value in values:\n        if value % 2 == 0:\n            values.remove(value)\n    return values\n\nprint(remove_evens([2, 4, 6, 7]))",
        "time_c": "O(n^2)",
        "space_c": "O(1)",
        "prompt_q": "Which values remain, and why is this mutation pattern risky?",
        "ans": "The result can be [4, 7]: after removing 2, the 4 shifts into the current index and the iterator advances past it.",
        "why": "Removing an element shifts later elements and can cause adjacent matches to be skipped. Each list.remove also scans the list, giving O(n^2) worst-case time. Build a new filtered list or iterate over a copy.",
    },
]


def seed_data():
    if Snippet.query.count() == 0:
        db.session.add_all(Snippet(**data) for data in STARTER_SNIPPETS)
        db.session.commit()


def accuracy_for(snippet):
    total = len(snippet.attempts)
    correct = sum(attempt.is_ok for attempt in snippet.attempts)
    return {
        "correct": correct,
        "total": total,
        "percent": round(correct * 100 / total) if total else None,
    }


def check_guess(guess, expected_ans):
    def normalize(text):
        cleaned = "".join(
            character.lower()
            for character in text
            if character.isalnum() or character.isspace()
        )
        return " ".join(cleaned.split())

    guess_normalized = normalize(guess)
    expected_normalized = normalize(expected_ans)
    if not guess_normalized or not expected_normalized:
        return False, 0, "Not quite"

    similarity = SequenceMatcher(
        None,
        guess_normalized,
        expected_normalized,
    ).ratio()

    guess_tokens = guess_normalized.split()
    guess_phrases = set(guess_tokens)
    for phrase_length in range(2, min(4, len(guess_tokens)) + 1):
        guess_phrases.update(
            "".join(guess_tokens[index:index + phrase_length])
            for index in range(len(guess_tokens) - phrase_length + 1)
        )

    key_terms = {
        token
        for token in expected_normalized.split()
        if len(token) >= 5
    }
    for term in key_terms:
        term_similarity = max(
            SequenceMatcher(None, term, phrase).ratio()
            for phrase in guess_phrases
        )
        similarity = max(similarity, term_similarity)

    score_pct = round(similarity * 100)
    is_ok = similarity >= 0.65
    if similarity >= 0.85:
        verdict_label = "Correct!"
    elif is_ok:
        verdict_label = "Close — almost there!"
    else:
        verdict_label = "Not quite"
    return is_ok, score_pct, verdict_label


def get_snippet_form_data():
    return {
        "title": request.form.get("title", "").strip(),
        "lang": request.form.get("lang", "").strip(),
        "code": request.form.get("code", ""),
        "time_c": request.form.get("time_c", "").strip(),
        "space_c": request.form.get("space_c", "").strip(),
        "prompt_q": request.form.get("prompt_q", "").strip(),
        "ans": request.form.get("ans", "").strip(),
        "why": request.form.get("why", "").strip(),
    }


def validate_snippet_data(data):
    limits = {
        "title": 120,
        "lang": 30,
        "time_c": 40,
        "space_c": 40,
        "prompt_q": 250,
    }
    errors = [
        f"{field.replace('_', ' ').capitalize()} is required."
        for field, value in data.items()
        if not value.strip()
    ]
    errors.extend(
        f"{field.replace('_', ' ').capitalize()} must be {limit} characters or fewer."
        for field, limit in limits.items()
        if len(data[field]) > limit
    )
    return errors


@app.route("/")
def index():
    snippets = Snippet.query.order_by(Snippet.id).all()
    return render_template(
        "index.html",
        snippets=snippets,
        accuracy_for=accuracy_for,
    )


@app.route("/snippet/<int:sid>")
def snippet_detail(sid):
    snippet = db.get_or_404(Snippet, sid)
    guesses = session.get("snippet_guesses", {})
    return render_template(
        "snippet.html",
        snippet=snippet,
        accuracy=accuracy_for(snippet),
        guess_state=guesses.get(str(snippet.id)),
    )


@app.post("/snippet/<int:sid>/attempt")
def record_attempt(sid):
    snippet = db.get_or_404(Snippet, sid)
    guess = request.form.get("guess", "").strip()
    if not guess:
        flash("Enter your guess before checking the answer.", "error")
        return redirect(url_for("snippet_detail", sid=snippet.id))
    if len(guess) > 2000:
        abort(400, description="Your guess must be 2,000 characters or fewer.")

    is_ok, score_pct, verdict_label = check_guess(guess, snippet.ans)
    db.session.add(Attempt(snippet_id=snippet.id, is_ok=is_ok))
    db.session.commit()

    guesses = dict(session.get("snippet_guesses", {}))
    guesses[str(snippet.id)] = {
        "guess": guess,
        "is_ok": is_ok,
        "score_pct": score_pct,
        "verdict_label": verdict_label,
    }
    session["snippet_guesses"] = guesses
    return redirect(url_for("snippet_detail", sid=snippet.id))


@app.route("/add", methods=["GET", "POST"])
def add_snippet():
    if request.method == "POST":
        data = get_snippet_form_data()
        errors = validate_snippet_data(data)
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("add.html", form_data=data), 400

        snippet = Snippet(**data)
        db.session.add(snippet)
        db.session.commit()
        flash("Your snippet has been added.", "success")
        return redirect(url_for("index"))

    return render_template("add.html", form_data={})

@app.route("/health")
def health():
    return "ok", 200

with app.app_context():
    db.create_all()
    seed_data()
if __name__ == "__main__":
    app.run(debug=True)

if __name__ == "__main__":
    app.run(debug=True)
