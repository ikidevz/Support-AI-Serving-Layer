"""Drop every database, lake file and generated file for the configured environment. Needs --yes."""
import _bootstrap  # noqa: F401
import shutil
import sys

from src.lake import Lake
from src.log import say
from src.pg import drop_database
from src.settings import Names, load_settings

if __name__ == "__main__":
    if "--yes" not in sys.argv:
        say("This deletes the helpdesk database, the platinum database, the lake and all generated files. Re-run with --yes.")
        sys.exit(2)
    s = load_settings()
    if s.environment == "prod":
        say("Refusing to reset the prod environment.")
        sys.exit(2)
    n = Names(s)
    drop_database(n.oltp_db)
    drop_database(n.platinum_db)
    Lake(s).drop_everything()
    for d in ("lake", "fixtures", "extracts", "source_files", "state", "reports"):
        shutil.rmtree(s.path(d), ignore_errors=True)
    say(f"Reset complete for environment {s.environment}.")
