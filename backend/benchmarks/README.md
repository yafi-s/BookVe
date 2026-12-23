# Latency and query counts

`api_latency.py` explains what is measured. `results/` holds the raw output of three alternating runs of v1 (commit
`caf3b48`) and the current version on a shared 4-core cloud VM, each run alone on the machine under a lock. To repeat v1:

```
git archive caf3b48 backend | tar x -C /tmp/v1
python3.11 -m venv /tmp/v1/venv && /tmp/v1/venv/bin/pip install -r /tmp/v1/backend/requirements.txt
/tmp/v1/venv/bin/python benchmarks/api_latency.py --app-dir /tmp/v1/backend --requests 50 --label v1
python benchmarks/api_latency.py --requests 50
```

"Mongo reads" counts `find`, `aggregate` and `getMore` commands seen by the driver. A shelf of 200 needs a couple of
extra `getMore` batches.

The `v2_tastes` files are the current ranker, which splits a shelf into tastes, and are the ones the main README quotes. The
`v2` files were measured before that change.
