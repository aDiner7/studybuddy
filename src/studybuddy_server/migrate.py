"""`python -m studybuddy_server.migrate`: bring the schema to head. Fly runs it
as the release command before each deploy."""
from studybuddy_server.db import migrate

if __name__ == "__main__":
    migrate()
    print("schema at head")
