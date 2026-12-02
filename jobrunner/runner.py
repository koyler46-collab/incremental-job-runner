import hashlib
import heapq
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile


JOB_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
CACHE_FORMAT = 1


class WorkflowError(ValueError):
    """The workflow is invalid or contains a dependency cycle."""


def _concat(parts):
    return "".join(parts)


def _uppercase(parts):
    return _concat(parts).upper()


def _sum_integers(parts):
    total = sum(int(line) for part in parts for line in part.splitlines())
    return f"{total}\n"


OPERATIONS = {
    "concat": _concat,
    "uppercase": _uppercase,
    "sum-integers": _sum_integers,
}


@dataclass(frozen=True)
class Job:
    id: str
    operation: str
    inputs: tuple[str, ...]
    depends_on: tuple[str, ...]


def _string_list(spec, field, job_id):
    values = spec.get(field, [])
    if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
        raise WorkflowError(f"Job {job_id} needs a list of nonempty strings for {field}")
    return tuple(values)


def load_jobs(workflow):
    spec = json.loads(workflow.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or set(spec) != {"jobs"} or not isinstance(spec["jobs"], list):
        raise WorkflowError("Workflow must contain a jobs list")
    jobs = {}
    for entry in spec["jobs"]:
        if not isinstance(entry, dict) or set(entry) - {"id", "operation", "inputs", "depends_on"}:
            raise WorkflowError("A job has unsupported fields")
        identifier, operation = entry.get("id"), entry.get("operation")
        if not isinstance(identifier, str) or not JOB_ID.fullmatch(identifier):
            raise WorkflowError("Each job needs an ID starting with a letter")
        if identifier in jobs:
            raise WorkflowError(f"Duplicate job ID: {identifier}")
        if not isinstance(operation, str) or operation not in OPERATIONS:
            raise WorkflowError(f"Unsupported operation for job {identifier}")
        inputs = _string_list(entry, "inputs", identifier)
        dependencies = _string_list(entry, "depends_on", identifier)
        if len(dependencies) != len(set(dependencies)):
            raise WorkflowError(f"Job {identifier} lists a dependency twice")
        jobs[identifier] = Job(identifier, operation, inputs, dependencies)
    return jobs


def topological_order(jobs):
    followers = {job_id: [] for job_id in jobs}
    remaining = {}
    for job_id, job in jobs.items():
        remaining[job_id] = len(job.depends_on)
        for dependency in job.depends_on:
            if dependency not in jobs:
                raise WorkflowError(f"Job {job_id} depends on unknown job {dependency}")
            followers[dependency].append(job_id)
    ready = [job_id for job_id, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        job_id = heapq.heappop(ready)
        order.append(job_id)
        for follower in followers[job_id]:
            remaining[follower] -= 1
            if remaining[follower] == 0:
                heapq.heappush(ready, follower)
    if len(order) != len(jobs):
        blocked = ", ".join(sorted(job_id for job_id, count in remaining.items() if count))
        raise WorkflowError(f"Dependency cycle blocks: {blocked}")
    return order


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read_input(root, name):
    relative = Path(name)
    path = (root / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root):
        raise WorkflowError(f"Input must be inside the workflow directory: {name}")
    return path.read_bytes()


def _cache_location(cache, operation, inputs, dependencies):
    description = [CACHE_FORMAT, operation, [_sha256(data) for data in inputs], dependencies]
    key = _sha256(json.dumps(description, separators=(",", ":")).encode("utf-8"))
    return cache / f"{key}.json"


def _read_cached(path):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(record, dict):
            output = record.get("output")
            if isinstance(output, str) and _sha256(output.encode("utf-8")) == record.get("checksum"):
                return output
    except (FileNotFoundError, ValueError):
        pass
    return None


def _write_cached(path, output):
    record = {"output": output, "checksum": _sha256(output.encode("utf-8"))}
    staged_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as staged:
            staged_path = Path(staged.name)
            json.dump(record, staged)
        os.replace(staged_path, path)
    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)


def run_workflow(workflow, cache):
    workflow = Path(workflow).resolve()
    cache = Path(cache).resolve()
    jobs = load_jobs(workflow)
    order = topological_order(jobs)
    cache.mkdir(parents=True, exist_ok=True)
    results = {}
    cache_keys = {}
    for job_id in order:
        job = jobs[job_id]
        unavailable = [name for name in job.depends_on if name not in cache_keys]
        if unavailable:
            results[job_id] = {"status": "blocked", "dependencies": unavailable}
            continue
        try:
            inputs = [_read_input(workflow.parent, name) for name in job.inputs]
            dependencies = [cache_keys[name] for name in job.depends_on]
            location = _cache_location(cache, job.operation, inputs, dependencies)
            output = _read_cached(location)
            if output is None:
                parts = [data.decode("utf-8") for data in inputs]
                parts.extend(results[name]["output"] for name in job.depends_on)
                output = OPERATIONS[job.operation](parts)
                _write_cached(location, output)
                status = "executed"
            else:
                status = "cached"
        except (OSError, ValueError) as error:
            results[job_id] = {"status": "failed", "error": str(error)}
            continue
        cache_keys[job_id] = location.stem
        results[job_id] = {"status": status, "output": output}
    return results
