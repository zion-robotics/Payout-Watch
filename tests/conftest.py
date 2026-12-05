import os
import tempfile

# Must run before any payout_guard import, so tests never touch a real database.
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
