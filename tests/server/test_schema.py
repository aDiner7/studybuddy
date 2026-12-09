"""Every table with a student_id column is locked by private_table()."""
from sqlalchemy import Engine, text

CHECK = """
SELECT c.relname,
       c.relrowsecurity,
       c.relforcerowsecurity,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
  AND EXISTS (SELECT 1 FROM pg_attribute a
              WHERE a.attrelid = c.oid AND a.attname = 'student_id' AND NOT a.attisdropped)
"""


def test_every_private_table_has_forced_rls_and_a_policy(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        rows = c.execute(text(CHECK)).all()
    assert rows, "no private tables found"
    bad = [r.relname for r in rows
           if not (r.relrowsecurity and r.relforcerowsecurity and r.policies >= 1)]
    assert bad == [], f"private tables without forced RLS: {bad}"


def test_every_private_policy_keys_on_the_scoped_student(owner_engine: Engine) -> None:
    """A policy exists is not enough: USING (true) would pass the test above."""
    with owner_engine.connect() as c:
        rows = c.execute(text(
            "SELECT c.relname, p.polname, pg_get_expr(p.polqual, p.polrelid) AS q, "
            "pg_get_expr(p.polwithcheck, p.polrelid) AS w, p.polroles "
            "FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid")).all()
    by_table: dict[str, list] = {}
    for r in rows:
        by_table.setdefault(r.relname, []).append(r)
    assert by_table, "no policies at all"
    for table, pols in by_table.items():
        own = [p for p in pols if p.polname == "own_rows"]
        assert len(own) == 1, table
        assert own[0].q == "(student_id = studybuddy_student())", (table, own[0].q)
        assert own[0].w == "(student_id = studybuddy_student())", (table, own[0].w)
    with owner_engine.connect() as c:
        roles = c.execute(text(
            "SELECT DISTINCT r.rolname FROM pg_policy p, unnest(p.polroles) AS pr(oid) "
            "JOIN pg_roles r ON r.oid = pr.oid WHERE p.polname = 'own_rows'")).scalars().all()
    assert roles == ["studybuddy_app"], roles


def test_app_login_cannot_bypass_rls(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        r = c.execute(text(
            "SELECT rolsuper, rolbypassrls, "
            "pg_has_role('studybuddy_app_login', 'studybuddy_owner', 'MEMBER') AS is_owner "
            "FROM pg_roles WHERE rolname = 'studybuddy_app_login'")).one()
    assert not r.rolsuper and not r.rolbypassrls and not r.is_owner


def test_pooled_tables_carry_no_student_column(owner_engine: Engine) -> None:
    pooled = {"universities", "terms", "courses", "course_materials", "course_extracts"}
    with owner_engine.connect() as c:
        names = {r[0] for r in c.execute(text(CHECK))}
    assert not (pooled & names)


def test_app_role_is_not_the_owner(owner_engine: Engine) -> None:
    with owner_engine.connect() as c:
        owners = c.execute(text(
            "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname='public'"
        )).scalars().all()
    assert "studybuddy_app" not in owners
