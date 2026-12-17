"""Isolated temporary visitor study engine. All timestamps are UTC epoch seconds."""
import json
import threading
import time
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote

import duckdb

ROOT = Path(__file__).resolve().parent
SECTIONS = ("verbal","numerical","abstract","field","written")
ORIGINS = ("official", "unofficial", "synthetic")
OBJECTIVE_TYPES = ("mcq", "numeric")
IMAGE_EXTENSIONS = frozenset((".png", ".jpg", ".jpeg", ".gif", ".webp"))
PASSAGE_EXTENSIONS = frozenset((".txt",))
LOCK = threading.RLock()

class Store:
    def __init__(self, home):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home/"exam.duckdb"
        self.asset_root = ROOT/"assets"/"questions"
        self.config = json.loads((ROOT/"config/exam.json").read_text(encoding="utf-8"))
        self.warning = ""
        with LOCK, duckdb.connect(str(self.path)) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS questions(id VARCHAR PRIMARY KEY, payload JSON);
            CREATE TABLE IF NOT EXISTS sessions(id VARCHAR PRIMARY KEY, mode VARCHAR, section VARCHAR, started DOUBLE, deadline DOUBLE, finished DOUBLE, status VARCHAR, items JSON);
            CREATE TABLE IF NOT EXISTS attempts(session_id VARCHAR, question_id VARCHAR, response VARCHAR, correct BOOLEAN, submitted DOUBLE, elapsed DOUBLE, PRIMARY KEY(session_id,question_id));""")
            # Validate the entire batch before inserting any questions.
            items = list(self.read_questions(ROOT/"data/questions"))
            c.execute("BEGIN")
            for q in items:
                c.execute("INSERT INTO questions VALUES (?,?) ON CONFLICT DO NOTHING",[q["id"],json.dumps(q)])
            c.execute("COMMIT")

    @classmethod
    def read_questions(cls, directory):
        """Discover validated JSONL recursively in deterministic path order."""
        for path in sorted(Path(directory).rglob("*.jsonl")):
            if not path.is_file():
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    q = json.loads(line)
                    cls.validate(q)
                except (ValueError, TypeError, KeyError) as exc:
                    raise ValueError(f"{path}:{number}: {exc}") from exc
                yield q

    @classmethod
    def local_file_details(cls, reference, extensions):
        if (
            not isinstance(reference, str)
            or not reference.strip()
            or "\\" in reference
            or "\0" in reference
        ):
            raise ValueError("Asset paths must be relative POSIX paths.")
        shared_prefix = "assets/questions/"
        if reference.startswith("data/private/"):
            raise ValueError("Private assets are not supported.")
        root = ROOT/"assets"/"questions"
        mount = "/assets/questions"
        relative_reference = reference[len(shared_prefix):] if reference.startswith(shared_prefix) else reference
        parts = relative_reference.split("/")
        posix_path = PurePosixPath(relative_reference)
        windows_path = PureWindowsPath(relative_reference)
        if (
            posix_path.is_absolute()
            or windows_path.is_absolute()
            or windows_path.drive
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError("Asset paths must stay inside a configured asset directory.")

        project_root = ROOT.resolve()
        try:
            root = root.resolve()
            root.relative_to(project_root)
            path = root.joinpath(*parts).resolve()
            path.relative_to(root)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError("Asset path escapes its configured directory.") from exc
        if path.suffix.lower() not in extensions:
            raise ValueError("Unsupported local asset file type.")
        if not path.is_file():
            raise ValueError(f"Local asset does not exist: {reference}")
        return path, mount, PurePosixPath(*parts).as_posix()

    @classmethod
    def resolve_local_file(cls, reference, extensions):
        return cls.local_file_details(reference, extensions)[0]

    @classmethod
    def option_values(cls, q):
        return [
            option if isinstance(option, str) else option["id"]
            for option in q.get("options", [])
        ]

    def asset_url(self, reference):
        _, mount, relative = self.local_file_details(
            reference, IMAGE_EXTENSIONS
        )
        return mount + "/" + quote(relative, safe="/")

    def static_asset_directories(self):
        roots = {
            "/assets/questions": self.asset_root,
        }
        result = {}
        project_root = ROOT.resolve()
        for mount, path in roots.items():
            if not path.exists():
                continue
            resolved = path.resolve()
            try:
                resolved.relative_to(project_root)
            except ValueError as exc:
                raise ValueError(
                    f"Static asset directory escapes the project: {path}"
                ) from exc
            result[mount] = resolved
        return result

    @classmethod
    def read_passage(cls, reference):
        path = cls.resolve_local_file(reference, PASSAGE_EXTENSIONS)
        try:
            return path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Passage is not UTF-8 text: {reference}") from exc

    @classmethod
    def validate(cls, q):
        if not isinstance(q, dict):
            raise ValueError("Question must be a JSON object.")
        for key in ("id","section","topic","purpose","origin","language","type","stem","answer","validated"):
            if key not in q:
                raise ValueError("Missing question field: "+key)
        if q["validated"] is not True or q["section"] not in SECTIONS or q["purpose"] not in ("foundational","exam-style") or q["type"] not in ("mcq","numeric","text"):
            raise ValueError("Invalid or unvalidated question: "+str(q["id"]))
        if q["origin"] != "synthetic":
            raise ValueError("Only synthetic questions are allowed in this demonstration.")
        if q["type"] == "mcq":
            options = q.get("options")
            if not isinstance(options, list) or not options:
                raise ValueError("MCQ questions require a non-empty options list.")
            values = []
            for option in options:
                if isinstance(option, str) and option.strip():
                    values.append(option)
                    continue
                if not isinstance(option, dict):
                    raise ValueError("MCQ options must be strings or option objects.")
                option_id = option.get("id")
                if not isinstance(option_id, str) or not option_id.strip():
                    raise ValueError("Image-based options require a non-empty id.")
                if not option.get("text") and not option.get("image"):
                    raise ValueError("Option objects require text or an image.")
                if "text" in option and not isinstance(option["text"], str):
                    raise ValueError("Option text must be a string.")
                if "alt" in option and not isinstance(option["alt"], str):
                    raise ValueError("Option alt text must be a string.")
                if option.get("image"):
                    cls.resolve_local_file(option["image"], IMAGE_EXTENSIONS)
                    if not option.get("alt", option.get("text", "")).strip():
                        raise ValueError("Image options require descriptive alt text.")
                values.append(option_id)
            if len(set(values)) != len(values) or q["answer"] not in values:
                raise ValueError("MCQ answer must match one unique option value.")
        if q["type"]=="numeric":
            float(q["answer"])
        if "figure" in q:
            cls.resolve_local_file(q["figure"], IMAGE_EXTENSIONS)
        if "figure_alt" in q and not isinstance(q["figure_alt"], str):
            raise ValueError("Figure alt text must be a string.")
        if "figure" in q and not q.get("figure_alt", "").strip():
            raise ValueError("Question figures require descriptive figure_alt text.")
        if "figure_caption" in q and not isinstance(q["figure_caption"], str):
            raise ValueError("Figure captions must be strings.")
        if "passage_file" in q:
            cls.read_passage(q["passage_file"])
        if "passage_title" in q and not isinstance(q["passage_title"], str):
            raise ValueError("Passage title must be a string.")
        tables = q.get("tables", [])
        if not isinstance(tables, list):
            raise ValueError("Tables must be a list.")
        for table in tables:
            if not isinstance(table, dict):
                raise ValueError("Each table must be an object.")
            headers = table.get("headers")
            rows = table.get("rows")
            if (
                not isinstance(headers, list)
                or not headers
                or not isinstance(rows, list)
                or any(not isinstance(header, (str, int, float)) for header in headers)
                or any(
                    not isinstance(row, list)
                    or len(row) != len(headers)
                    or any(not isinstance(cell, (str, int, float)) for cell in row)
                    for row in rows
                )
            ):
                raise ValueError("Tables need headers and rows with matching columns.")
            if "caption" in table and not isinstance(table["caption"], str):
                raise ValueError("Table captions must be strings.")

    def ingest(self, questions):
        items=list(questions)
        for q in items:
            self.validate(q)
        with LOCK, duckdb.connect(str(self.path)) as c:
            c.execute("BEGIN")
            for q in items:
                c.execute("INSERT INTO questions VALUES (?,?) ON CONFLICT DO NOTHING",[q["id"],json.dumps(q)])
            c.execute("COMMIT")

    def active(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("SELECT id FROM sessions WHERE status='active' ORDER BY started DESC LIMIT 1").fetchone()
        if r:
            self.expire(r[0])
            return r[0]
        return None

    def start(self, mode, section, selection_policy="prioritize_unseen"):
        if mode not in ("learn","practice","mock") or section not in (*SECTIONS,"all"):
            raise ValueError("Invalid session selection.")
        if mode=="mock" and section=="all":
            raise ValueError("Select a single section for a timed mock.")
        if mode=="mock" and section not in self.config["sections"]:
            raise ValueError("Mock timing is not configured for this section.")
        if mode=="mock" and selection_policy not in (
            "prioritize_unseen", "unseen_only", "all"
        ):
            raise ValueError("Invalid simulation question selection policy.")
        with LOCK, duckdb.connect(str(self.path)) as c:
            now=time.time()
            c.execute("UPDATE sessions SET status='expired', finished=deadline WHERE status='active' AND deadline<=?",[now])
            if c.execute("SELECT count(*) FROM sessions WHERE status='active'").fetchone()[0]:
                raise ValueError("Finish the current session before starting another.")
            purpose="foundational" if mode=="learn" else "exam-style"
            rows=c.execute("SELECT payload FROM questions WHERE json_extract_string(payload,'$.purpose')=? AND (?='all' OR json_extract_string(payload,'$.section')=?) ORDER BY random()",[purpose,section,section]).fetchall()
            items=[json.loads(r[0]) for r in rows]
            deadline=None
            if mode=="mock":
                seen={r[0] for r in c.execute("SELECT DISTINCT question_id FROM attempts").fetchall()}
                cfg=self.config["sections"][section]
                unseen_items=[q for q in items if q["id"] not in seen]
                if len(items)<cfg["count"]:
                    required_label = (
                        "question" if cfg["count"] == 1 else "questions"
                    )
                    available_label = (
                        "question" if len(items) == 1 else "questions"
                    )
                    available_verb = "is" if len(items) == 1 else "are"
                    raise ValueError(
                        f"A simulation requires {cfg['count']} "
                        f"{required_label}, but "
                        f"only {len(items)} total validated exam-style "
                        f"{available_label} {available_verb} available "
                        f"(short by {cfg['count']-len(items)})."
                    )
                if selection_policy=="unseen_only":
                    if len(unseen_items)<cfg["count"]:
                        required_label = (
                            "question" if cfg["count"] == 1 else "questions"
                        )
                        raise ValueError(
                            f"Unseen-only selection needs {cfg['count']} "
                            f"{required_label}; "
                            f"{len(unseen_items)} unseen of {len(items)} total "
                            f"available (short by "
                            f"{cfg['count']-len(unseen_items)})."
                        )
                    items=unseen_items
                elif selection_policy=="prioritize_unseen":
                    items=unseen_items+[q for q in items if q["id"] in seen]
                items=items[:cfg["count"]]
                deadline=now+cfg["minutes"]*60
            else:
                # Prioritize unseen, then prior errors, then other seen questions.
                latest = {qid: (correct, submitted) for qid, correct, submitted in
                          c.execute("""SELECT question_id, correct, submitted FROM attempts
                              QUALIFY row_number() OVER (PARTITION BY question_id
                                  ORDER BY submitted DESC, session_id DESC)=1""").fetchall()}
                def priority(q):
                    last = latest.get(q["id"])
                    return (0, 0) if last is None else (1 if last[0] is False else 2, last[1])
                items = sorted(items, key=priority)[:20]
            if not items:
                raise ValueError("No validated questions for this selection.")
            sid=str(uuid.uuid4())
            c.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",[sid,mode,section,now,deadline,None,"active",json.dumps(items)])
        return sid

    def study_question_counts(self, mode, section):
        if mode not in ("learn", "practice") or section not in (*SECTIONS, "all"):
            raise ValueError("Invalid study selection.")
        purpose = "foundational" if mode == "learn" else "exam-style"
        with LOCK, duckdb.connect(str(self.path)) as c:
            row = c.execute("""SELECT count(*),
                    count(*) FILTER (WHERE a.question_id IS NULL)
                FROM questions q LEFT JOIN
                    (SELECT DISTINCT question_id FROM attempts) a ON a.question_id=q.id
                WHERE json_extract_string(q.payload,'$.purpose')=?
                  AND (?='all' OR json_extract_string(q.payload,'$.section')=?)""",
                [purpose, section, section]).fetchone()
        return {"available": row[0], "unseen": row[1]}

    def study_coverage(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            return c.execute("""SELECT json_extract_string(q.payload,'$.section'),
                count(*), count(DISTINCT a.question_id)
                FROM questions q LEFT JOIN
                    (SELECT DISTINCT a.question_id FROM attempts a
                     JOIN sessions s ON a.session_id=s.id
                     WHERE s.mode IN ('learn','practice')) a ON a.question_id=q.id
                GROUP BY 1 ORDER BY 1""").fetchall()

    def simulation_question_counts(self, section):
        with LOCK, duckdb.connect(str(self.path)) as c:
            row = c.execute(
                """SELECT count(*),
                          count(*) FILTER (WHERE a.question_id IS NULL)
                   FROM questions q
                   LEFT JOIN (
                       SELECT DISTINCT question_id FROM attempts
                   ) a ON a.question_id=q.id
                   WHERE json_extract_string(q.payload,'$.purpose')='exam-style'
                     AND json_extract_string(q.payload,'$.section')=?""",
                [section],
            ).fetchone()
        return {"available": row[0], "unseen": row[1]}

    def session(self,sid):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("SELECT * FROM sessions WHERE id=?",[sid]).fetchone()
        if not r:
            return None
        return dict(zip(("id","mode","section","started","deadline","finished","status","items"),(*r[:7],json.loads(r[7]))))

    def response(self,sid,qid):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("SELECT response,correct FROM attempts WHERE session_id=? AND question_id=?",[sid,qid]).fetchone()
        return {"response":r[0],"correct":r[1]} if r else None

    def remaining(self,sid):
        s=self.session(sid)
        if not s or s["deadline"] is None:
            return None
        return max(0,int(s["deadline"]-time.time())) if s["status"]=="active" else 0

    def expire(self,sid):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("UPDATE sessions SET status='expired', finished=deadline WHERE id=? AND status='active' AND deadline<=? RETURNING id",[sid,time.time()]).fetchone()
        return bool(r)

    def finish(self,sid):
        self.expire(sid)
        with LOCK, duckdb.connect(str(self.path)) as c:
            c.execute("UPDATE sessions SET status='finished',finished=? WHERE id=? AND status='active'",[time.time(),sid])

    def save(self,sid,qid,value,elapsed=None):
        if self.expire(sid):
            raise ValueError("Time expired.")
        s=self.session(sid)
        if not s or s["status"]!="active":
            raise ValueError("Session is closed.")
        q=next((x for x in s["items"] if x["id"]==qid),None)
        if q is None or value is None or not str(value).strip():
            raise ValueError("Select or enter an answer.")
        value=str(value).strip()
        correct=None
        if q["type"]=="mcq":
            if value not in self.option_values(q):
                raise ValueError("Invalid option.")
            correct=value==q["answer"]
        elif q["type"]=="numeric":
            try:
                correct=abs(float(value)-float(q["answer"]))<=float(q.get("tolerance",1e-8))
            except ValueError:
                raise ValueError("Enter a valid number.")
        with LOCK, duckdb.connect(str(self.path)) as c:
            now=time.time()
            status,deadline=c.execute("SELECT status,deadline FROM sessions WHERE id=?",[sid]).fetchone()
            if status!="active" or (deadline is not None and now>=deadline):
                raise ValueError("Session is closed or expired.")
            c.execute("""INSERT INTO attempts VALUES (?,?,?,?,?,?) ON CONFLICT(session_id,question_id) DO UPDATE SET response=excluded.response,correct=excluded.correct,submitted=excluded.submitted,elapsed=excluded.elapsed""",[sid,qid,value,correct,now,elapsed])
        return correct

    def metrics(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r = c.execute(
                """SELECT
                    (SELECT count(*) FROM attempts),
                    (SELECT count(*) FROM sessions WHERE mode IN ('learn','practice')),
                    (SELECT count(*) FROM sessions
                     WHERE mode='mock' AND status IN ('finished','expired'))"""
            ).fetchone()
        return {
            "attempts": r[0],
            "study_sessions": r[1],
            "completed_simulations": r[2],
        }

    def question_bank_summary(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            total = c.execute("SELECT count(*) FROM questions").fetchone()[0]
            origins = c.execute(
                """SELECT COALESCE(
                              NULLIF(json_extract_string(payload,'$.origin'),''),
                              'Unknown'),
                          count(*)
                   FROM questions
                   GROUP BY 1 ORDER BY 1"""
            ).fetchall()
            sections = c.execute(
                """SELECT COALESCE(
                              NULLIF(json_extract_string(payload,'$.section'),''),
                              'Unknown'),
                          count(*)
                   FROM questions
                   GROUP BY 1 ORDER BY 1"""
            ).fetchall()
        origin_counts = {origin: 0 for origin in ORIGINS}
        for origin, count in origins:
            if origin not in origin_counts:
                raise ValueError(
                    f"Unsupported question origin in database: {origin}"
                )
            origin_counts[origin] += count
        return {
            "total": total,
            "by_origin": origin_counts,
            "by_section": dict(sections),
        }

    def reset_performance_history(self):
        with LOCK:
            sid = self.active()
            current = self.session(sid) if sid else None
            if current and current["status"] == "active":
                raise ValueError(
                    "Finish the active session before resetting performance history."
                )

            try:
                with duckdb.connect(str(self.path)) as c:
                    c.execute("BEGIN")
                    committed = False
                    try:
                        now = time.time()
                        c.execute(
                            """UPDATE sessions
                               SET status='expired', finished=deadline
                               WHERE status='active' AND deadline IS NOT NULL
                                 AND deadline<=?""",
                            [now],
                        )
                        if c.execute(
                            "SELECT id FROM sessions WHERE status='active' LIMIT 1"
                        ).fetchone():
                            raise ValueError(
                                "Finish the active session before resetting performance history."
                            )
                        c.execute("DELETE FROM attempts")
                        c.execute("DELETE FROM sessions")
                        c.execute("COMMIT")
                        committed = True
                    finally:
                        if not committed:
                            c.execute("ROLLBACK")
            except duckdb.Error as exc:
                raise RuntimeError(
                    "Could not reset performance history; the database transaction failed."
                ) from exc

            return True

    def mock_score(self, sid):
        current = self.session(sid)
        if not current or current["mode"] != "mock":
            raise ValueError("A mock session is required.")
        objective = [
            question
            for question in current["items"]
            if question["type"] in OBJECTIVE_TYPES
        ]
        correct = 0
        for question in objective:
            saved = self.response(sid, question["id"])
            if saved and saved["correct"] is True:
                correct += 1
        return correct, len(objective)

    def by_section(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            return c.execute(
                """SELECT json_extract_string(q.payload,'$.section'), count(*),
                          avg(CAST(a.correct AS INTEGER))
                   FROM attempts a
                   JOIN questions q ON a.question_id=q.id
                   JOIN sessions s ON a.session_id=s.id
                   WHERE s.mode IN ('learn','practice')
                   GROUP BY 1 ORDER BY 1"""
            ).fetchall()

    def simulation_results(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            sessions = c.execute(
                """SELECT id, section, started, finished, status, items
                   FROM sessions
                   WHERE mode='mock' AND status IN ('finished','expired')
                   ORDER BY finished DESC"""
            ).fetchall()
            correct_by_session = dict(
                c.execute(
                    """SELECT session_id, count(*) FILTER (WHERE correct IS TRUE)
                       FROM attempts
                       GROUP BY session_id"""
                ).fetchall()
            )

        results = []
        for sid, section, started, finished, status, items_json in sessions:
            items = json.loads(items_json)
            total = sum(
                question["type"] in OBJECTIVE_TYPES for question in items
            )
            correct = correct_by_session.get(sid, 0)
            settings = self.config["sections"][section]
            score_max = settings["score_max"]
            score = correct / total * score_max if total else None
            manual_assessment = (
                settings.get("assessment") == "manual"
                or any(question["type"] == "text" for question in items)
            )
            passed = (
                score >= settings["pass_score"]
                if score is not None
                and settings.get("pass_score") is not None
                and not manual_assessment
                else None
            )
            results.append(
                {
                    "id": sid,
                    "section": section,
                    "started": started,
                    "finished": finished,
                    "status": status,
                    "correct": correct,
                    "total": total,
                    "score": score,
                    "score_max": score_max,
                    "manual_assessment": manual_assessment,
                    "passed": passed,
                }
            )
        return results

