# ADR 0004: Two embedding backends

Status: accepted

`fastembed` (real local model) is the default in settings. `hashing` is a deterministic offline stand-in for CI. Retrieval numbers from `hashing` only gate the stand-in and must be re-recorded with a real model (spike S1).
