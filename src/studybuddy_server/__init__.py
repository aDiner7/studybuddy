"""StudyBuddy hosted: the server side of docs/hosted-behavior.md.

The `studybuddy` package stays the library (ingest, extraction, grading,
calendar). This package holds what a server adds: Postgres with row-level
security, encrypted secrets, sign-in, the nightly job, the connector.
"""
