"""Single-user local study engine. All timestamps are UTC epoch seconds."""
import hashlib
import json
import os
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote

import duckdb

ROOT = Path(__file__).resolve().parent
SECTIONS = ("verbal","numerical","abstract","field","written")
OBJECTIVE_TYPES = ("mcq", "numeric")
IMAGE_EXTENSIONS = frozenset((".png", ".jpg", ".jpeg", ".gif", ".webp"))
PASSAGE_EXTENSIONS = frozenset((".txt",))
LOCK = threading.RLock()

class Store:
    def __init__(self, home=None):
        self.home = Path(home or os.getenv("EXAMPREP_DATA_DIR", str(Path.home()/".exam-prep")))
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home/"exam.duckdb"
        self.backups = Path(os.getenv("EXAMPREP_BACKUP_DIR", str(self.home/"backups")))
        self.asset_root = ROOT/"assets"/"questions"
        self.private_asset_root = ROOT/"data"/"private"/"assets"
        self.asset_archive_digest = None
        self._asset_archive_verified = False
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
        pass  # No persistent backups in the public demo.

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
        private_prefix = "data/private/assets/"
        shared_prefix = "assets/questions/"
        if reference.startswith(private_prefix):
            root = ROOT/"data"/"private"/"assets"
            mount = "/private-assets"
            relative_reference = reference[len(private_prefix):]
        else:
            root = ROOT/"assets"/"questions"
            mount = "/assets/questions"
            relative_reference = (
                reference[len(shared_prefix):]
                if reference.startswith(shared_prefix)
                else reference
            )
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
            "/private-assets": self.private_asset_root,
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
        pass  # No persistent backups in the public demo.

    def active(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("SELECT id FROM sessions WHERE status='active' ORDER BY started DESC LIMIT 1").fetchone()
        if r:
            self.expire(r[0])
            return r[0]
        return None

    def start(self, mode, section):
        if mode not in ("learn","practice","mock") or section not in (*SECTIONS,"all"):
            raise ValueError("Invalid session selection.")
        if mode=="mock" and section=="all":
            raise ValueError("Select a single section for a timed mock.")
        if mode=="mock" and section not in self.config["sections"]:
            raise ValueError("Mock timing is not configured for this section.")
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
                items=items  # Demonstration questions may be repeated.
                cfg=self.config["sections"][section]
                if len(items)<cfg["count"]:
                    raise ValueError(f"Need {cfg['count']} exam-style questions; available: {len(items)}.")
                items=items[:cfg["count"]]
                deadline=now+cfg["minutes"]*60
            else:
                items=items[:20]
            if not items:
                raise ValueError("No validated questions for this selection.")
            sid=str(uuid.uuid4())
            c.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",[sid,mode,section,now,deadline,None,"active",json.dumps(items)])
        pass  # No persistent backups in the public demo.
        return sid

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
        if r:
            pass  # No persistent backups in the public demo.
        return bool(r)

    def finish(self,sid):
        self.expire(sid)
        with LOCK, duckdb.connect(str(self.path)) as c:
            c.execute("UPDATE sessions SET status='finished',finished=? WHERE id=? AND status='active'",[time.time(),sid])
        pass  # No persistent backups in the public demo.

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
        pass  # No persistent backups in the public demo.
        return correct

    def metrics(self):
        with LOCK, duckdb.connect(str(self.path)) as c:
            r=c.execute("SELECT count(*), avg(CAST(correct AS INTEGER)) FROM attempts").fetchone()
        return {"attempts":r[0],"accuracy":r[1]}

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
            return c.execute("""SELECT json_extract_string(q.payload,'$.section'), count(*),avg(CAST(a.correct AS INTEGER)) FROM attempts a JOIN questions q ON a.question_id=q.id GROUP BY 1 ORDER BY 1""").fetchall()

    def _ensure_asset_archive(self):
        if self.asset_archive_digest is None:
            files = []
            digest = hashlib.sha256()
            asset_roots = (
                (self.asset_root, Path("assets")/"questions"),
                (self.private_asset_root, Path("data")/"private"/"assets"),
            )
            for asset_root, archive_prefix in asset_roots:
                if not asset_root.exists():
                    continue
                resolved_root = asset_root.resolve()
                try:
                    resolved_root.relative_to(ROOT.resolve())
                except ValueError as exc:
                    raise ValueError(
                        f"Question asset directory escapes the project: {asset_root}"
                    ) from exc
                for path in sorted(asset_root.rglob("*")):
                    if not path.is_file():
                        continue
                    try:
                        path.resolve().relative_to(resolved_root)
                    except (OSError, RuntimeError, ValueError) as exc:
                        raise ValueError(
                            f"Question asset escapes its directory: {path}"
                        ) from exc
                    relative = archive_prefix / path.relative_to(asset_root)
                    digest.update(relative.as_posix().encode("utf-8"))
                    digest.update(b"\0")
                    with path.open("rb") as source:
                        for chunk in iter(lambda: source.read(1024 * 1024), b""):
                            digest.update(chunk)
                    files.append((path, relative))
            self._asset_files = files
            self.asset_archive_digest = digest.hexdigest()

        archive_path = self.backups / (
            f"question-assets-{self.asset_archive_digest}.zip"
        )
        if archive_path.exists() and self._asset_archive_verified:
            return self.asset_archive_digest
        if archive_path.exists():
            try:
                self._verify_asset_archive(archive_path)
            except (OSError, RuntimeError, EOFError, zipfile.BadZipFile):
                pass
            else:
                self._asset_archive_verified = True
                return self.asset_archive_digest

        temporary = archive_path.with_suffix(".tmp")
        try:
            with zipfile.ZipFile(
                temporary, "w", compression=zipfile.ZIP_DEFLATED
            ) as archive:
                for path, relative in self._asset_files:
                    archive.write(
                        path, relative.as_posix()
                    )
            self._verify_asset_archive(temporary)
            os.replace(temporary, archive_path)
            self._asset_archive_verified = True
        finally:
            if temporary.exists():
                temporary.unlink()
        return self.asset_archive_digest

    def _verify_asset_archive(self, path):
        digest = hashlib.sha256()
        with zipfile.ZipFile(path, "r") as archive:
            for name in sorted(archive.namelist()):
                digest.update(name.encode("utf-8"))
                digest.update(b"\0")
                with archive.open(name) as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
        if digest.hexdigest() != self.asset_archive_digest:
            raise OSError("Question asset backup failed verification.")

    def snapshot(self):
        # Every committed change gets an independent checkpointed copy.
        # Atomic rename prevents a partially written backup appearing valid.
        with LOCK:
            tmp=None
            try:
                self.backups.mkdir(parents=True,exist_ok=True)
                asset_digest = self._ensure_asset_archive()
                with duckdb.connect(str(self.path)) as c:
                    c.execute("CHECKPOINT")
                target=self.backups/(
                    "epso-"
                    + time.strftime("%Y%m%d-%H%M%S",time.gmtime())
                    + "-"
                    + uuid.uuid4().hex[:8]
                    + "-"
                    + asset_digest
                    + ".duckdb"
                )
                tmp=target.with_suffix(".tmp")
                shutil.copyfile(self.path,tmp)
                with duckdb.connect(str(tmp),read_only=True) as check:
                    check.execute("SELECT count(*) FROM sessions").fetchone()
                os.replace(tmp,target)
                self.warning=""
            except Exception as exc:
                self.warning="Backup failed: "+str(exc)
                if tmp and tmp.exists():
                    tmp.unlink(missing_ok=True)

    def backup_status(self):
        if self.warning:
            return self.warning
        return "Database snapshot and question assets saved locally. Verify off-device synchronization separately."
