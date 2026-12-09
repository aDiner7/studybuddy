"""Pull new StudyBuddy signups into a local Twenty CRM as People.

Runs on Ariel's Mac (task crm-twenty-sync). It reads the hosted StudyBuddy
Postgres through the read-only `crm_signups` door (migration 0135) over a
`fly proxy` tunnel, and upserts each signup into Twenty's REST API keyed on a
`studybuddyUserId` custom field, so a rerun never duplicates. Hosted StudyBuddy never
calls Twenty; the pull is entirely on the Mac.

Nothing here is imported by `studybuddy_server`; it is a standalone operator tool.
"""
