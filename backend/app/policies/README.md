# policies/

`policy.yaml` is the governance source of truth: validator limits, Python import allow-list, and per-role access.

```yaml
roles:
  viewer:
    tables: { products: "*", orders: [id, status, total_amount] }
    row_filters: { orders: "status <> 'cancelled'" }
```
- `tables: "*"` = everything; a table mapped to `"*"` = all columns; a list = column allow-list.
- `row_filters` are AND-ed into every SELECT touching that table.
- Bump `version` on every change; it is written to each audit record and part of the cache key.
- `general:` section controls General mode (`allowed_statements`, size limits, local file reads in Python). DROP/ALTER/TRUNCATE/GRANT/COPY are always blocked.
- Unknown roles are denied. Role names must match `users.role`.
