"""StudyBuddy Careers uses the student's own Apollo, through their own agent (plan
00-inbox/2026-10-12-careers-uses-the-students-apollo-plan.md, A1): an address Apollo verified is kept as `apollo`,
after one the student has or the company printed and before StudyBuddy's own guess."""
import uuid

from sqlalchemy import text

from studybuddy_server import careers_mcp, careers_people
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _found, _people_student, _person
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _contacts(client, token) -> dict:
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    (clay,) = got["companies"]
    return {p["name"]: p for p in clay["contacts"]}


def test_an_apollo_address_needs_no_page_and_ranks_between_a_real_one_and_a_guess(client, app_engine):
    token, sid = _people_student(client, app_engine)
    # Apollo is the source: no page is needed, and none is invented for a person with no email.
    _found(client, token, {"name": "Ana Lee", "title": "University Recruiter", "email": "Ana@Clay.com",
                           "email_basis": "apollo"})
    msg, err = _call(client, token, "submit_people", {"company": "Clay", "people": [{"name": "Ben Ito"}]})
    assert err and "source_url" in msg
    ana = _contacts(client, token)["Ana Lee"]
    assert ana["email"] == "ana@clay.com" and ana["email_basis"] == "apollo"
    # A later guess never replaces it; the company printing the address does.
    _found(client, token, _person("Ana Lee", "University Recruiter"), examples=[{"name": "Kim Park", "email": "kpark@clay.com"}])
    assert _contacts(client, token)["Ana Lee"]["email_basis"] == "apollo"
    _found(client, token, _person("Ana Lee", "University Recruiter", email="ana.lee@clay.com", basis="published"))
    assert _contacts(client, token)["Ana Lee"]["email"] == "ana.lee@clay.com"
    # And an Apollo address never replaces one the company printed, but does replace a guess.
    _found(client, token, {"name": "Ana Lee", "email": "ana@clay.com", "email_basis": "apollo"})
    assert _contacts(client, token)["Ana Lee"]["email_basis"] == "published"
    with student_scope(app_engine, sid) as c:      # and it still cites the page that printed it (Codex, PR 203)
        assert c.execute(text("SELECT source_url FROM people WHERE name = 'Ana Lee'")).scalar_one() == "https://clay.com/team"
    # The same in one call: the printed address and its page stand over an Apollo one for the same person.
    _found(client, token, _person("Dee Moss", "Engineer", email="dee@clay.com", basis="published"),
           {"name": "Dee Moss", "email": "dmoss@clay.com", "email_basis": "apollo"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT email, email_basis, source_url FROM people WHERE name = 'Dee Moss'")).one() == \
            ("dee@clay.com", "published", "https://clay.com/team")
    _found(client, token, _person("Cy Ward", "Engineer"), examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    assert _contacts(client, token)["Cy Ward"]["email_basis"] == "guessed"
    _found(client, token, {"name": "Cy Ward", "email": "cward@clay.com", "email_basis": "apollo"})
    cy = _contacts(client, token)["Cy Ward"]
    assert (cy["email"], cy["email_basis"]) == ("cward@clay.com", "apollo")


def test_messages_go_first_to_real_addresses_then_apollo_then_linkedin_then_a_guess(client, app_engine):
    token, sid = _people_student(client, app_engine)
    _found(client, token, _person("Guessed Gil", "Engineer"), examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    _found(client, token, {"name": "Apollo Ada", "title": "Engineer", "email": "ada@clay.com", "email_basis": "apollo"})
    _found(client, token, _person("Printed Pat", "Engineer", email="pat@clay.com", basis="published"))
    with student_scope(app_engine, sid) as c:
        up = uuid.uuid4()
        c.execute(text("INSERT INTO connection_imports (student_id, upload, batches, finished_at) "
                       "VALUES (:s, :u, 1, now())"), {"s": sid, "u": up})
        c.execute(text("INSERT INTO connections (student_id, contact_key, first, last, company, company_key, archetype, "
                       "upload, live) VALUES (:s, 'k1', 'Link', 'Lou', 'Clay', 'clay', 'alum', :u, true)"),
                  {"s": sid, "u": up})
        got = careers_people.new_messages(c, sid, ["clay"], 10)
    assert [m["name"] for m in got] == ["Printed Pat", "Apollo Ada", "Link Lou", "Guessed Gil"]
    assert [m["channel"] for m in got] == ["email", "email", "linkedin", "email"]
    assert got[1]["email_basis"] == "apollo"


def test_the_agent_is_told_how_to_use_apollo_and_the_student_is_told_the_risk(client, app_engine):
    rules = careers_mcp.RULES
    for words in ("Apollo", "sequence", "reveal", "this week's messages"):
        assert words in rules, words
    playbook = careers_mcp.PLAYBOOK.read_text()
    assert "Apollo" in playbook and "business" in playbook and "close the" in playbook     # the sign-up line, honest


def test_the_apollo_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    with owner.begin() as c:
        s = c.execute(text("INSERT INTO students (google_sub, email) VALUES ('g', 'm@y.edu') RETURNING id")).scalar_one()
        c.execute(text("INSERT INTO people (student_id, person_key, name, company, company_key, archetype, source_url, "
                       "email, email_basis) VALUES (:s, 'p:a', 'Ana', 'Clay', 'clay', 'recruiter', 'https://www.apollo.io', "
                       "'ana@clay.com', 'apollo')"), {"s": s})
    command.downgrade(cfg, "0107")         # an Apollo address cannot be kept under the old check: it is dropped
    with owner.connect() as c:
        assert c.execute(text("SELECT email, email_basis FROM people")).one() == (None, None)
    command.upgrade(cfg, "head")
    owner.dispose()
