# backend/scripts

Operational scripts for the DPDP Scout backend. Not part of the runtime.
Each script is a standalone Python module runnable via `python -m`.

## audit_presidio_collisions.py

Quantifies how often Presidio's predefined recognizers fire on random
Indian-shape numerics (9-digit, 10-digit, 12-digit, etc.). Output is a
markdown table that can be pasted into PR descriptions or commit messages.

**When to run:**
- After bumping `presidio-analyzer` or its model files.
- Before adding any new bare-numeric Indian recognizer (audit which
  Presidio defaults already claim that shape).
- As a CI sanity check after editing
  `PIIClassifier._strip_presidio_*_recognizers`.

**Usage:**
```bash
# All shapes, all entities, 50 samples each (default).
python -m scripts.audit_presidio_collisions

# Just 9-digit numerics, 100 samples.
python -m scripts.audit_presidio_collisions --shape 9digit --samples 100

# Only Australian recognizers.
python -m scripts.audit_presidio_collisions --filter AU_
```

**What it measures:** for each generated random sample, the script asks
Presidio's analyzer for any recognizers firing at score >= 0.5. A high
hit rate on Indian shapes indicates a Presidio default that should be
considered for stripping (see
`PIIClassifier._strip_presidio_australian_recognizers` for an example).

**Determinism:** RNG seed is fixed (default 42). Repeated runs with the
same arguments produce identical output. Override with `--seed <n>` if
you need to vary.
