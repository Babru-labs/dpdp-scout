# DECISIONS.md

Architecture and tooling decisions, with rationale. Add an entry whenever a
non-obvious choice is made so future contributors understand the why.

---

## DEP-001 — spaCy 3.8.14 instead of 3.7.5

**Date:** 2026-04-19
**Status:** Decided

**Decision:** Pin `spacy==3.8.14` in `requirements.txt`.

**Rationale:** spaCy 3.7.x predates Python 3.13 and ships no pre-built wheel
for it. pip falls back to building from source, which requires the `blis` BLAS
library to compile — blis in turn requires LLVM/clang, which is not present in
a standard Windows Python install. The build fails immediately. spaCy 3.8.x
ships native wheels for Python 3.13 on all platforms (Windows/macOS/Linux) and
is a drop-in replacement for our usage (Presidio recognizer pipeline is
unaffected).

**Alternatives considered:**
- Install LLVM on Windows and build 3.7.5 from source — fragile, adds a
  heavy dev dependency, not portable.
- Downgrade to Python 3.11 — unnecessary; 3.13 is available and supported.

---

## STY-001 — ASCII-only output in CLI scripts

**Date:** 2026-04-19
**Status:** Decided

**Decision:** Use only printable ASCII characters in `print()` calls within
CLI and demo scripts. Replace Unicode arrows (`→`), decorative symbols (`⚡`),
em-dashes (`—`), etc. with ASCII equivalents (`->`, `**`, `--`).

**Rationale:** Windows uses cp1252 as the default console encoding. Any
non-cp1252 character in a `print()` call raises `UnicodeEncodeError` at
runtime, crashing the script. This affects `demo_mock_scan.py` and any future
CLI tooling. Setting `PYTHONIOENCODING=utf-8` would also fix it, but requires
every developer to remember the env var. ASCII-only output is unconditional and
requires no environment setup.

**Applies to:** All scripts meant to be run directly from the terminal
(`demo_*.py`, future CLI entry points). Internal log strings processed by
`structlog` are not affected since structlog handles encoding separately.
