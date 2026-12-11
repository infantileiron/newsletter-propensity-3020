import tempfile
import unittest
from pathlib import Path

from app.access import Actor
from app.service import CatalogService

PUBLISHER = Actor("test-publisher", "publisher")
EDITOR = Actor("test-editor", "editor")
VIEWER = Actor("demo-viewer", "viewer")


class CatalogCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="streetline-tests-")
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "streetline.sqlite3"
        self.service = CatalogService(self.database)

    def seed(self):
        return self.service.seed()
