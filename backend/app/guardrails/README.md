# guardrails/ - deterministic safety

No LLM judgement here.

| File | Checks |
|---|---|
| `input_guardrails.py` | Length, control chars, script allow-list, NFKC + zero-width stripping, injection/jailbreak/prompt-leak/delimiter-escape rules, optional HF classifier, then PII masking |
| `pii.py` | Email, card (Luhn), SSN, Aadhaar, phone, IPv4 masking |
| `sql_validator.py` | sqlglot AST: single SELECT, no comments/DML/DDL/set operations/system catalogs/dangerous functions, table+column existence and permission, `SELECT *` rule, row filters, LIMIT, complexity caps |
| `python_validator.py` | `ast` scan: import allow-list, blocked calls and risky dunder attributes, SQL passed to SQL helpers re-validated |
| `general_validator.py` | General mode: sqlglot parse in the chosen dialect, always-blocked constructs, policy-driven statement types, UPDATE/DELETE need WHERE |
| `output_guardrails.py` | Secrets, PII and policy strings in generated output |

Error messages deliberately do not reveal whether a forbidden table/column exists. Limits: regex PII/injection detection is bypassable; columns from CTEs are not resolved statically.
