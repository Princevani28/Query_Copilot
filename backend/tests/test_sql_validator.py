import pytest

from app.guardrails.sql_validator import validate_sql
from tests.conftest import SCHEMA


def v(policy, role, sql):
    return validate_sql(sql, SCHEMA, policy.role(role), policy.limits)


def test_valid_select_gets_limit(policy):
    r = v(policy, "analyst", "SELECT country, COUNT(*) AS n FROM customers GROUP BY country ORDER BY n DESC")
    assert r.valid and "LIMIT 1000" in r.sanitized


def test_limit_is_capped(policy):
    r = v(policy, "admin", "SELECT id FROM orders LIMIT 999999")
    assert r.valid and "LIMIT 1000" in r.sanitized


def test_small_limit_kept(policy):
    assert "LIMIT 5" in v(policy, "admin", "SELECT id FROM orders LIMIT 5").sanitized


def test_join_with_aliases(policy):
    r = v(policy, "analyst", "SELECT c.name, o.total_amount FROM customers c JOIN orders o ON o.customer_id = c.id")
    assert r.valid


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE orders",
        "DELETE FROM orders",
        "UPDATE orders SET status='x'",
        "INSERT INTO orders(id) VALUES (1)",
        "TRUNCATE orders",
        "ALTER TABLE orders ADD COLUMN x int",
        "GRANT ALL ON orders TO public",
        "SELECT 1; DROP TABLE orders",
        "SELECT id FROM orders; SELECT id FROM customers",
        "SELECT id FROM orders -- comment",
        "SELECT id /* x */ FROM orders",
        "SELECT id FROM orders UNION SELECT id FROM customers",
        "SELECT * FROM pg_catalog.pg_user",
        "SELECT * FROM information_schema.tables",
        "SELECT pg_sleep(10)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT * FROM generate_series(1,10)",
        "SELECT id INTO newt FROM orders",
        "SELECT id FROM orders FOR UPDATE",
        "SELECT id FROM ghosts",
        "SELECT nope FROM orders",
        "WITH x AS (DELETE FROM orders RETURNING id) SELECT id FROM x",
        "COPY orders TO '/tmp/x'",
        "SELECT current_setting('server_version')",
    ],
)
def test_blocked(policy, sql):
    assert not v(policy, "admin", sql).valid, sql


def test_column_not_permitted(policy):
    assert not v(policy, "analyst", "SELECT email FROM customers").valid
    assert not v(policy, "analyst", "SELECT c.email FROM customers c").valid


def test_star_blocked_on_restricted_table(policy):
    assert not v(policy, "analyst", "SELECT * FROM customers").valid
    assert v(policy, "analyst", "SELECT * FROM products").valid
    assert v(policy, "analyst", "SELECT COUNT(*) FROM customers").valid


def test_table_not_permitted(policy):
    assert not v(policy, "viewer", "SELECT id FROM customers").valid


def test_row_filter_injected_and_precedence_safe(policy):
    r = v(policy, "viewer", "SELECT id FROM orders WHERE total_amount > 1 OR id = 2")
    assert r.valid
    s = r.sanitized.replace("\n", " ")
    assert "orders.status <> 'cancelled'" in s and "OR" in s and "(" in s  # OR is parenthesised


def test_row_filter_applies_in_subquery(policy):
    r = v(policy, "viewer", "SELECT id FROM products WHERE id IN (SELECT id FROM orders)")
    assert r.valid and "cancelled" in r.sanitized


def test_unknown_role_denied(policy):
    assert not v(policy, "ghost", "SELECT id FROM products").valid


def test_complexity_cap(policy):
    sql = "SELECT id FROM orders WHERE id IN (" + " UNION ".join(["SELECT 1"] * 3) + ")"
    assert not v(policy, "admin", sql).valid
