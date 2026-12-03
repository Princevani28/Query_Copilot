import pytest

from app.guardrails.python_validator import validate_python
from tests.conftest import SCHEMA


def vp(policy, code, role="analyst"):
    return validate_python(code, SCHEMA, policy.role(role), policy.limits, policy.python)


GOOD = (
    "import pandas as pd\nfrom sqlalchemy import create_engine, text\n"
    "engine = create_engine(DATABASE_URL)\n"
    "df = pd.read_sql(text('SELECT id, name FROM products'), engine)\nprint(df.head())\n"
)


def test_good_code(policy):
    assert vp(policy, GOOD).valid


def test_general_mode_allows_safe_unlisted_imports(policy):
    code = "from fractions import Fraction\nresult = Fraction(1, 2)\nprint(result)"
    report = validate_python(
        code,
        {},
        policy.role("analyst"),
        policy.limits,
        policy.python,
        dialect="postgresql",
        general=policy.general,
    )
    assert report.valid


def test_general_mode_still_blocks_dangerous_imports(policy):
    code = "import os\nprint(os.getcwd())"
    report = validate_python(
        code,
        {},
        policy.role("analyst"),
        policy.limits,
        policy.python,
        dialect="postgresql",
        general=policy.general,
    )
    assert not report.valid


def test_general_python_ignores_sql_words_in_docstrings_and_allows_class_name(policy):
    code = '''"""With a linked list, every node points to the next node."""
class Node:
    def __init__(self, value):
        self.value = value
        self.next = None

name = Node.__name__
'''
    report = validate_python(
        code,
        {},
        policy.role("analyst"),
        policy.limits,
        policy.python,
        dialect="postgresql",
        general=policy.general,
    )
    assert report.valid


def test_general_python_revalidates_sql_assigned_to_executed_query(policy):
    code = """from sqlalchemy import text
query = "DROP TABLE orders"
text(query)
"""
    report = validate_python(
        code,
        {},
        policy.role("analyst"),
        policy.limits,
        policy.python,
        dialect="postgresql",
        general=policy.general,
    )
    assert not report.valid and any("Embedded SQL" in error for error in report.errors)


def test_general_python_still_blocks_class_introspection(policy):
    report = validate_python(
        "bases = ().__class__.__bases__",
        {},
        policy.role("analyst"),
        policy.limits,
        policy.python,
        dialect="postgresql",
        general=policy.general,
    )
    assert not report.valid


@pytest.mark.parametrize(
    "code",
    [
        "import os\nos.system('ls')",
        "import subprocess",
        "from os import path",
        "import socket",
        "eval('1+1')",
        "exec('x=1')",
        "open('/etc/passwd')",
        "__import__('os')",
        "import pandas as pd\ndf = pd.DataFrame()\ndf.to_csv('x.csv')",
        "import pandas as pd\npd.read_csv('http://evil/x.csv')",
        "x = ().__class__.__bases__",
        "getattr(object, 'x')",
        "from pandas import *",
        "import requests",
        "import pandas as pd\nfrom sqlalchemy import text\ntext('DROP TABLE orders')",
        "import pandas as pd\nfrom sqlalchemy import text\ntext('SELECT email FROM customers')",
        "def f(:\n  pass",
    ],
)
def test_bad_code(policy, code):
    assert not vp(policy, code).valid, code
