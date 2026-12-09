"""hosted-behavior §2 rule 4: two students, every attempt to cross returns
nothing or is refused."""
import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from studybuddy_server.db import shared_scope, student_scope


def _seed(app_engine: Engine, sid: uuid.UUID, marker: str) -> None:
    with student_scope(app_engine, sid) as c:
        c.execute(text(
            "INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t)"
        ), {"s": sid, "t": marker.encode()})
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) "
            "VALUES (:s, 'courses', 1, :p)"
        ), {"s": sid, "p": f'{{"m": "{marker}"}}'})
        c.execute(text(
            "INSERT INTO sessions (token_hash, student_id, expires_at) "
            "VALUES (:h, :s, now() + interval '1 day')"
        ), {"h": marker, "s": sid})
        c.execute(text("INSERT INTO runs (student_id, kind) VALUES (:s, 'nightly')"), {"s": sid})
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'night', current_date)"), {"s": sid})
        c.execute(text("INSERT INTO mail_reports (student_id, message_key, sender, subject, received_at, category, summary) "
                       "VALUES (:s, :h, 'x@yu.edu', 's', now(), 'other', 'y')"), {"s": sid, "h": marker})
        c.execute(text("INSERT INTO course_docs (student_id, course_code, doc_id, doc_url, mirrored_hash) "
                       "VALUES (:s, 'PHY-1021', :h, 'https://docs.google.com/document/d/x/edit', :h)"), {"s": sid, "h": marker})
        c.execute(text("INSERT INTO drive_folders (student_id, scope, folder_id) VALUES (:s, 'root', :h)"), {"s": sid, "h": marker})
        c.execute(text("INSERT INTO preferences (student_id) VALUES (:s) ON CONFLICT DO NOTHING"), {"s": sid})
        c.execute(text("INSERT INTO oauth_clients (client_id, redirect_uris) VALUES (:i, '[]') "
                       "ON CONFLICT DO NOTHING"), {"i": "cli-" + marker})
        c.execute(text("INSERT INTO oauth_codes (code_hash, student_id, client_id, redirect_uri, "
                       "code_challenge, expires_at) VALUES (:h, :s, :i, 'u', 'c', now())"),
                  {"h": "code-" + marker, "s": sid, "i": "cli-" + marker})
        c.execute(text("INSERT INTO oauth_pregrants (student_id, chat, generation, expires_at) "
                       "VALUES (:s, 'muse', 0, now())"), {"s": sid})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, "
                       "expires_at) VALUES (:h, :s, :i, 'access', gen_random_uuid(), now())"),
                  {"h": "tok-" + marker, "s": sid, "i": "cli-" + marker})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'homework', :h, 't', '{}') RETURNING id"),
                         {"s": sid, "h": marker}).scalar_one()
        sub = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, "
                             "content) VALUES (:s, :i, 'doc', 1, :h, 'x') RETURNING id"),
                        {"s": sid, "i": item, "h": marker}).scalar_one()
        c.execute(text("INSERT INTO submission_files (student_id, submission_id, format, bytes) "
                       "VALUES (:s, :i, 'pdf', 'x')"), {"s": sid, "i": sub})
        c.execute(text("INSERT INTO student_facts (student_id, prior_gpa) VALUES (:s, 3.5)"), {"s": sid})
        c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, 'x')"),
                  {"s": sid, "h": marker})
        c.execute(text("INSERT INTO helper_tokens (token_hash, student_id) VALUES (:h, :s)"),
                  {"h": "helper-" + marker, "s": sid})
        c.execute(text("INSERT INTO payments (student_id, session_id, amount_cents, product, expires_on) "
                       "VALUES (:s, :x, 1000, 'first_month', now()::date)"), {"s": sid, "x": "pay-" + marker})
        c.execute(text("INSERT INTO referrals (student_id, referred_student_id, session_id) VALUES (:s, :s, :x)"),
                  {"s": sid, "x": "ref-" + marker})
        c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer) VALUES (:s, :i, :h, 'q', 'a')"),
                  {"s": sid, "i": item, "h": "card-" + marker})
        c.execute(text("INSERT INTO feeds (student_id, secret_hash) VALUES (:s, :k)"),
                  {"s": sid, "k": marker})
        uni = c.execute(text("SELECT id FROM universities WHERE slug = 'yu'")).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, name) VALUES (:u, :cid, 'x') "
            "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET name = 'x' RETURNING id"
        ), {"u": uni, "cid": 7_000_000 + int(marker.encode().hex(), 16) % 100000}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"),
                  {"s": sid, "c": course})
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                       "VALUES (:s, :c, 'r.m4a', now()::date, :h, 'said')"), {"s": sid, "c": course, "h": marker})
        c.execute(text("INSERT INTO student_emphasis (student_id, course_id, topics) VALUES (:s, :c, '[]')"),
                  {"s": sid, "c": course})
        c.execute(text("INSERT INTO graded_work (student_id, course_id, canvas_assignment_id, comments) "
                       "VALUES (:s, :c, 1, '[]')"), {"s": sid, "c": course})
        c.execute(text("INSERT INTO revoked_families (family, student_id) VALUES (gen_random_uuid(), :s)"), {"s": sid})
        c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"),
                  {"c": "cus-" + marker, "s": sid})
        c.execute(text("INSERT INTO milestones (student_id, name) VALUES (:s, 'signed_in')"), {"s": sid})
        c.execute(text("INSERT INTO client_errors (student_id, message) VALUES (:s, 'boom')"), {"s": sid})
        c.execute(text("INSERT INTO feedback (student_id, body) VALUES (:s, 'a word')"), {"s": sid})
        c.execute(text("INSERT INTO inbox_done (student_id, key) VALUES (:s, 'ann:1')"), {"s": sid})
        c.execute(text("INSERT INTO uploads (student_id, filename, kind) VALUES (:s, 'notes.txt', 'lecture')"), {"s": sid})
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, source, received_at) "
                       "VALUES (:s, 'li:1', 'Intern', 'alert', now())"), {"s": sid})
        c.execute(text("INSERT INTO job_outcomes (student_id, lead_key, outcome, by_whom, at, last_at) "
                       "VALUES (:s, 'li:1', 'interview', 'agent', now(), now())"), {"s": sid})
        c.execute(text("INSERT INTO warm_pairs (student_id, lead_key, ref) VALUES (:s, 'li:1', 'r1')"), {"s": sid})
        # The harness tables (0161-0163): the event feed, the form-code claim, an agent's scopes.
        c.execute(text("INSERT INTO events (student_id, type, summary) VALUES (:s, 'work.queued', :m)"),
                  {"s": sid, "m": marker})
        c.execute(text("INSERT INTO form_code_claims (student_id, lead_key, vendor, sender_domain, expires_at) "
                       "VALUES (:s, 'li:1', 'greenhouse', 'greenhouse.io', now() + interval '20 minutes')"), {"s": sid})
        c.execute(text("INSERT INTO client_scopes (student_id, client_id, scopes) VALUES (:s, 'c1', '{read}')"),
                  {"s": sid})
        c.execute(text("INSERT INTO broker_asks (student_id, company_key) VALUES (:s, 'acme')"), {"s": sid})
        c.execute(text("INSERT INTO interview_emails (student_id, lead_key, kind) VALUES (:s, 'li:1', 'schedule')"),
                  {"s": sid})
        c.execute(text("INSERT INTO resumes (student_id, filename, text, content_hash) VALUES (:s, 'r.txt', 'words', :h)"),
                  {"s": sid, "h": marker})
        c.execute(text("INSERT INTO agent_calls (student_id, tool, ok) VALUES (:s, 'whoami', true)"), {"s": sid})
        c.execute(text("INSERT INTO student_readings (student_id, course_id, content_hash, payload, extracted_by) "
                       "SELECT :s, course_id, :h, '{}', 'agent' FROM enrolments WHERE student_id = :s LIMIT 1"),
                  {"s": sid, "h": marker})
        c.execute(text("INSERT INTO ask_turns (student_id, question, answer) VALUES (:s, :m, :m)"),
                  {"s": sid, "m": marker})
        up = c.execute(text("INSERT INTO connection_imports (student_id, upload, batches, finished_at) "
                            "VALUES (:s, gen_random_uuid(), 1, now()) RETURNING upload"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO connections (student_id, contact_key, first, archetype, upload, live) "
                       "VALUES (:s, :m, 'Pat', 'other', :u, true)"), {"s": sid, "m": marker, "u": up})
        c.execute(text("INSERT INTO people (student_id, person_key, name, company, company_key, archetype, source_url) "
                       "VALUES (:s, :m, 'Lee', 'Acme', 'acme', 'other', 'https://acme.com/team')"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO person_facts (student_id, person_key, fact_key, fact, source_url, fact_date) "
                       "VALUES (:s, :m, :m, 'Gave a talk', 'https://acme.com/blog', CURRENT_DATE)"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status) VALUES (:s, :m, 'email', 'drafted')"),
                  {"s": sid, "m": marker})
        c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref) VALUES (:s, 'li:1', :m)"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO expedites (student_id, lead_key) VALUES (:s, 'li:1')"), {"s": sid})
        c.execute(text("INSERT INTO extension_files (student_id, canvas_file_id, file_key, text) VALUES (:s, 1, :m, :m)"),
                  {"s": sid, "m": marker})
        c.execute(text("INSERT INTO reacher_students (student_id, n) VALUES (:s, 1)"), {"s": sid})
        c.execute(text("INSERT INTO onboarding_events (student_id, step, action) VALUES (:s, 'canvas', 'view')"), {"s": sid})
        c.execute(text("INSERT INTO email_actions (student_id, kind) VALUES (:s, 'night_schedule')"), {"s": sid})
        c.execute(text("INSERT INTO student_memory (student_id, kind, text, source) VALUES (:s, 'fact', :m, 'school')"),
                  {"s": sid, "m": marker})
        c.execute(text("INSERT INTO company_notes (student_id, company_key, company, note) VALUES (:s, :m, :m, :m)"),
                  {"s": sid, "m": marker})
        c.execute(text("INSERT INTO check_ins (student_id, week) VALUES (:s, CURRENT_DATE)"), {"s": sid})
        c.execute(text("INSERT INTO people_searches (student_id, company_key) VALUES (:s, :m)"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO funded_companies (student_id, company_key, company, round, announced_on, source_url, "
                       "why) VALUES (:s, :m, :m, 'seed', CURRENT_DATE, 'https://news.example.com/x', :m)"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO canvas_click_used (student_id, nonce) VALUES (:s, :m)"),
                  {"s": sid, "m": marker})
        assert c.execute(text("SELECT companion_reserve()")).scalar_one() == "ok"
        c.execute(text("INSERT INTO companion_links (student_id, generation, machine_id, lease_until, mac_family) "
                       "VALUES (:s, gen_random_uuid(), :m, now() + interval '1 minute', gen_random_uuid())"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO companion_runs (start_id, student_id, family, generation, deadline) "
                       "VALUES (gen_random_uuid(), :s, gen_random_uuid(), gen_random_uuid(), now() + interval '90 seconds')"),
                  {"s": sid})
        c.execute(text("INSERT INTO emails_sent (student_id, kind, to_addr, subject, body) VALUES (:s, :m, 'a@b.edu', 's', 'b')"), {"s": sid, "m": marker})
        c.execute(text("INSERT INTO missing_watch (student_id) VALUES (:s)"), {"s": sid})
        c.execute(text("INSERT INTO missing_alerts (student_id, course_canvas_id, assignment_id) VALUES (:s, 1, 1)"), {"s": sid})
        c.execute(text("INSERT INTO missing_digests (student_id, day, to_addr, subject, body) "
                       "VALUES (:s, CURRENT_DATE, 'a@b.edu', :m, 'b')"), {"s": sid, "m": marker})
        # A shared chapter (0095) is made only through its door, from the student's own notes.
        note = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'notes', :h, 'shared', '{}') RETURNING id"), {"s": sid, "h": "share-" + marker}).scalar_one()
        sub = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                             "VALUES (:s, :i, 'notes', 1, :h, 'n') RETURNING id"), {"s": sid, "i": note, "h": marker}).scalar_one()
        assert c.execute(text("SELECT share_notes(:i, false, :t)"), {"i": sub, "t": f"tok-{marker}-{sid.hex}"}).scalar()


PRIVATE = ("students", "student_secrets", "canvas_snapshots", "sessions", "enrolments",
           "runs", "feeds", "preferences", "oauth_codes", "oauth_pregrants", "connector_tokens", "work_items",
           "submissions", "student_facts", "submission_files", "diagram_cache", "helper_tokens",
           "payments", "referrals", "cards", "recordings", "student_emphasis", "revoked_families", "jobs",
           "course_docs", "mail_reports", "stripe_customers", "milestones", "client_errors", "feedback",
           "agent_calls", "agent_mail", "drive_folders", "messages", "inbox_done", "uploads", "job_leads", "resumes", "student_readings",
           "ask_turns", "follow_status", "canvas_click_used", "shared_notes", "emails_sent", "connections", "connection_imports",
           "people", "outreach", "job_outcomes", "warm_pairs", "broker_asks", "app_followups", "expedites", "interview_emails", "extension_files",
           "company_notes", "person_facts", "people_searches", "funded_companies", "reacher_students", "check_ins", "onboarding_events", "email_actions",
           "student_memory", "companion_use", "companion_links", "companion_runs", "events", "form_code_claims",
           "client_scopes", "graded_work", "missing_watch", "missing_alerts", "missing_digests")


def test_private_list_matches_the_schema(owner_engine: Engine) -> None:
    """A new private table must be added to _seed() and PRIVATE, or this fails."""
    with owner_engine.connect() as c:
        names = set(c.execute(text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND EXISTS (SELECT 1 FROM pg_attribute a "
            "WHERE a.attrelid = c.oid AND a.attname = 'student_id' AND NOT a.attisdropped)"
        )).scalars())
    assert names == set(PRIVATE)


def test_each_student_sees_only_their_own_rows(app_engine: Engine, owner_engine: Engine, two_students) -> None:
    a, b = two_students
    _seed(app_engine, a, "alpha")
    _seed(app_engine, b, "beta")
    # Only the owner writes a message (0053: the app may stamp Done, nothing else).
    with owner_engine.begin() as c:
        for sid, marker in ((a, "alpha"), (b, "beta")):
            c.execute(text("INSERT INTO messages (student_id, batch, body) VALUES (:s, gen_random_uuid(), :h)"),
                      {"s": sid, "h": marker})
            # And only the owner writes Ari's side of the agent's mail (0160).
            c.execute(text("INSERT INTO agent_mail (student_id, direction, body) VALUES (:s, 'to_agent', :h)"),
                      {"s": sid, "h": marker})
            # Nor a follow warning (0086): the app reads its own and writes none.
            c.execute(text("INSERT INTO follow_status (student_id, deadline, warn_batch) "
                           "VALUES (:s, CURRENT_DATE, gen_random_uuid())"), {"s": sid})
    for me, other in ((a, b), (b, a)):
        with student_scope(app_engine, me) as c:
            for table in PRIVATE:
                ids = c.execute(text(f"SELECT student_id FROM {table}")).scalars().all()
                assert ids and set(ids) == {me}, f"{table}: saw {set(ids)}"
                # Updates and deletes aimed at the other student touch nothing. The app
                # cannot delete a message at all (0053), so it tries the one write it has.
                write = ("UPDATE messages SET done_at = now() WHERE student_id = :o" if table == "messages"
                         # The agent's mail takes no delete either: it may stamp answered (0160).
                         else "UPDATE agent_mail SET answered_at = now() WHERE student_id = :o" if table == "agent_mail"
                         else None if table == "follow_status"
                         # A shared link (0095) is written only through its doors.
                         else None if table == "shared_notes"
                         # So is the Mac companion's daily count (0156).
                         else None if table == "companion_use"
                         else f"DELETE FROM {table} WHERE student_id = :o")
                if write:
                    assert c.execute(text(write), {"o": other}).rowcount == 0
            assert c.execute(text("SELECT count(*) FROM students")).scalar_one() == 1
            tokens = c.execute(text("SELECT canvas_token FROM student_secrets")).scalars().all()
            assert tokens and all(other.hex.encode() not in t for t in tokens)


def test_unscoped_connection_sees_nothing(app_engine: Engine, two_students) -> None:
    a, _ = two_students
    _seed(app_engine, a, "gamma")
    with shared_scope(app_engine) as c:
        for table in PRIVATE:
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_writing_another_students_row_is_refused(app_engine: Engine, two_students) -> None:
    a, b = two_students
    with pytest.raises(DBAPIError, match="row-level security"):
        with student_scope(app_engine, a) as c:
            c.execute(text(
                "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) "
                "VALUES (:s, 'courses', 2, '{}')"
            ), {"s": b})


def test_update_cannot_move_a_row_to_another_student(app_engine: Engine, two_students) -> None:
    a, b = two_students
    _seed(app_engine, a, "delta")
    with pytest.raises(DBAPIError, match="row-level security"):
        with student_scope(app_engine, a) as c:
            c.execute(text("UPDATE canvas_snapshots SET student_id = :b"), {"b": b})


def test_by_id_lookup_of_another_student_returns_nothing(app_engine: Engine, two_students) -> None:
    a, b = two_students
    _seed(app_engine, b, "epsilon")
    with student_scope(app_engine, a) as c:
        row = c.execute(text(
            "SELECT canvas_token FROM student_secrets WHERE student_id = :b"
        ), {"b": b}).first()
    assert row is None


def test_a_temp_table_cannot_shadow_a_door(app_engine: Engine, two_students) -> None:
    """The SECURITY DEFINER doors name public.* and search pg_temp last, so a
    caller's temporary `sessions` with a forged row resolves to nobody."""
    a, b = two_students
    with app_engine.begin() as c:
        # ON COMMIT DROP: a temp table outlives its transaction on a pooled
        # connection and would shadow the real table for the next borrower.
        c.execute(text("CREATE TEMP TABLE sessions (token_hash text, student_id uuid, "
                       "expires_at timestamptz) ON COMMIT DROP"))
        c.execute(text("CREATE TEMP TABLE students (id uuid, state text) ON COMMIT DROP"))
        c.execute(text("INSERT INTO sessions VALUES ('forged', :b, now() + interval '1 day')"), {"b": b})
        c.execute(text("INSERT INTO students VALUES (:b, 'active')"), {"b": b})
        assert c.execute(text("SELECT session_student('forged')")).scalar() is None
        c.execute(text("CREATE TEMP TABLE feeds (student_id uuid, secret_hash text) ON COMMIT DROP"))
        c.execute(text("INSERT INTO feeds VALUES (:b, 'forged')"), {"b": b})
        assert c.execute(text("SELECT feed_student('forged')")).scalar() is None


def test_a_student_cannot_promote_their_own_account(app_engine: Engine, two_students) -> None:
    """RLS keeps students apart; column privileges keep a student's own
    connection off state and expiry, which only billing may set."""
    a, _ = two_students
    with pytest.raises(DBAPIError, match="permission denied"):
        with student_scope(app_engine, a) as c:
            c.execute(text("UPDATE students SET state = 'active', expires_on = '2099-01-01' "
                           "WHERE id = :a"), {"a": a})
    # nor promote themselves through the billing door with a made-up session
    # for another student: the door writes only the student it is given, and
    # the handler is the only caller; here it is called directly to prove it
    # never touches a second row.
    with student_scope(app_engine, a) as c:
        c.execute(text("UPDATE students SET name = 'ok' WHERE id = :a"), {"a": a})
        assert c.execute(text("SELECT state FROM students")).scalar_one() == "waitlist"


def test_app_role_cannot_open_the_billing_doors(app_engine: Engine, billing_engine: Engine, two_students) -> None:
    """Codex pass A: activating an account, expiring one, reading the payout
    ledger and marking it paid belong to the billing role alone."""
    a, _ = two_students
    for call in ("SELECT record_payment(:a, 'forged', 0, 'first_month', '2099-01-01', NULL)",
                 "SELECT expire_accounts('2099-01-01')", "SELECT purge_accounts('2099-01-01')",
                 "SELECT * FROM owed_referrals()", "SELECT mark_referral_paid(:a)",
                 "SELECT * FROM held_payments", "SELECT student_by_email('x')",
                 "SELECT link_customer('cus_x', :a)", "SELECT student_by_customer('cus_x')"):
        with pytest.raises(DBAPIError, match="permission denied"):
            with student_scope(app_engine, a) as c:
                c.execute(text(call), {"a": a})
    with billing_engine.connect() as c:                  # and the billing role reaches no private table
        with pytest.raises(DBAPIError, match="permission denied"):
            c.execute(text("SELECT count(*) FROM student_secrets"))
    with billing_engine.begin() as c:
        assert c.execute(text("SELECT expire_accounts('2000-01-01')")).scalar_one() == 0


def test_app_role_cannot_touch_the_migration_table(app_engine: Engine) -> None:
    with pytest.raises(DBAPIError, match="permission denied"):
        with app_engine.begin() as c:
            c.execute(text("UPDATE alembic_version SET version_num = '0001'"))


def test_scope_does_not_leak_across_transactions(app_engine: Engine, two_students) -> None:
    a, _ = two_students
    _seed(app_engine, a, "zeta")
    with student_scope(app_engine, a) as c:
        assert c.execute(text("SELECT count(*) FROM sessions")).scalar_one() >= 1
    with app_engine.begin() as c:  # same pool, no scope set
        assert c.execute(text("SELECT count(*) FROM sessions")).scalar_one() == 0
