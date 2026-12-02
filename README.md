# Incremental job runner

Run a local workflow expressed as a directed graph. A change to an input reruns the affected job and its dependents. Independent jobs can reuse their cached results. The runner uses Python 3.10 or later and the standard library.

## Try it

Run these commands from this folder. On Windows, use `py -3` in place of `python3` if needed.

```console
python3 -B -m jobrunner examples/workflow.json
python3 -B -m jobrunner examples/workflow.json
python3 -B -m unittest discover -s tests -v
```

The first run computes a report containing `BATCH TOTAL` and `80`, plus an independent note. An unchanged second run should report every job as `cached`. Edit one value in `examples/numbers.txt` and run again. The total and report are recalculated, while the title and note remain cached.

Use `--cache PATH` to choose a separate cache directory for a clean comparison. The default is `.jobcache` beside the workflow. The command writes JSON results to standard output in execution order. Status 0 means all jobs succeeded, 1 means a job failed or was blocked, and 2 means the workflow or cache could not be opened.

## Define a workflow

A workflow is a JSON object with a `jobs` array. Each job has a unique `id`, an `operation`, an optional `inputs` array of UTF-8 file paths relative to the workflow directory, and an optional `depends_on` array of job IDs. An operation receives the input files in order, followed by dependency outputs in order. The runner executes ready jobs alphabetically and rejects unknown dependencies and cycles.

| Operation | Result |
|---|---|
| `concat` | Concatenate all input text as-is. |
| `uppercase` | Concatenate all input text and convert it to uppercase. |
| `sum-integers` | Add all lines as integers and return the total with a trailing newline. |

Each cache key includes the operation, raw input hashes, dependency cache keys, and a cache format version. Cache entries include a checksum and are published atomically after success. A failed job blocks its dependents, and unrelated branches can still complete. The built-in operations run sequentially in memory. Keep input files steady during a run.
