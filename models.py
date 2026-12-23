from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


class Snippet(db.Model):
    __tablename__ = "snippets"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    lang = db.Column(db.String(30), nullable=False)
    code = db.Column(db.Text, nullable=False)
    time_c = db.Column(db.String(40), nullable=False)
    space_c = db.Column(db.String(40), nullable=False)
    prompt_q = db.Column(db.String(250), nullable=False)
    ans = db.Column(db.Text, nullable=False)
    why = db.Column(db.Text, nullable=False)
    attempts = db.relationship(
        "Attempt",
        backref="snippet",
        cascade="all, delete-orphan",
        lazy=True,
    )


class Attempt(db.Model):
    __tablename__ = "attempts"

    id = db.Column(db.Integer, primary_key=True)
    snippet_id = db.Column(
        db.Integer,
        db.ForeignKey("snippets.id"),
        nullable=False,
    )
    is_ok = db.Column(db.Boolean, nullable=False)
