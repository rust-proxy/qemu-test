import hashlib
import json
import uuid
from contextlib import contextmanager


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextmanager
def result_report(target, results):
    evidence = {"target": target, "run": uuid.uuid4().hex, "passed": False}
    folder = results / f"{target}-{evidence['run'][:12]}"
    folder.mkdir(parents=True)
    try:
        yield evidence
        evidence["passed"] = True
    except Exception as err:
        evidence["error"] = str(err)
        raise
    finally:
        path = folder / "result.json"
        path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(path, flush=True)
