# ADR 0003: Span redaction is local; Iki_PII_Masker is used for verification

Status: accepted

Iki_PII_Masker 1.2.0 is column oriented and has no free-text span redaction. `src.masking` redacts emails, cards (Luhn), ID numbers and phones with typed placeholders and runs Iki's email pattern as a second verification pass. Names inside free text are not detected (documented limit).
