import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "import.db"))
os.environ.setdefault("PRIVATE_DIR", tempfile.mkdtemp())
os.environ.setdefault("MEDIA_DIR", tempfile.mkdtemp())
