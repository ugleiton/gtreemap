import os
import tempfile
import unittest

from gtreemap.application.cleanup import CleanupCandidates
from gtreemap.domain import naming
from gtreemap.domain.cleanup import find_candidates, is_inside
from gtreemap.infrastructure.report_files import ReportFiles


def d(path, id_=""):
    return {"Path": path, "IsDir": True, "ID": id_ or "id-" + path, "ModTime": "2024-05-06T00:00:00Z"}


def f(path, size):
    return {"Path": path, "Size": size}


ITEMS = [
    d("app"), d("app/node_modules"), d("app/node_modules/lib"),
    f("app/node_modules/lib/a.js", 100), f("app/node_modules/b.js", 50),
    d("app/node_modules/lib/node_modules"), f("app/node_modules/lib/node_modules/c.js", 7),
    d("py"), d("py/meuambiente"), f("py/meuambiente/pyvenv.cfg", 1),
    d("py/meuambiente/lib/__pycache__"), f("py/meuambiente/lib/__pycache__/x.pyc", 9),
    d("py/src/__pycache__"), f("py/src/__pycache__/y.pyc", 3),
    d("proj/.git"), f("proj/.git/HEAD", 2),
    d("docs/env"), f("docs/env/notas.txt", 5),  # "env" sem pyvenv.cfg não é ambiente Python
]


class FindCandidatesTest(unittest.TestCase):
    def test_finds_outermost_folders_with_totals(self):
        found = {c.path: c for c in find_candidates(ITEMS)}
        self.assertEqual(set(found), {"app/node_modules", "py/meuambiente", "py/src/__pycache__",
                                      "proj/.git"})
        nm = found["app/node_modules"]
        self.assertEqual((nm.category, nm.size, nm.files, nm.id), ("node_modules", 157, 3,
                                                                   "id-app/node_modules"))
        env = found["py/meuambiente"]
        self.assertEqual((env.category, env.size, env.files), ("python_env", 10, 2))
        self.assertEqual(found["py/src/__pycache__"].category, "python_cache")
        self.assertEqual(found["proj/.git"].category, "git")
        self.assertEqual(nm.modified, "2024-05-06")

    def test_sorted_by_size(self):
        sizes = [c.size for c in find_candidates(ITEMS)]
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_is_inside(self):
        self.assertTrue(is_inside("gdrive:a/b", ["gdrive:a"]))
        self.assertTrue(is_inside("gdrive:a", ["gdrive:a"]))
        self.assertFalse(is_inside("gdrive:ab", ["gdrive:a"]))

    def test_join_remote(self):
        self.assertEqual(naming.join_remote("gdrive:", "a/b"), "gdrive:a/b")
        self.assertEqual(naming.join_remote("gdrive:pasta", "a"), "gdrive:pasta/a")
        self.assertEqual(naming.join_remote("gdrive:", ""), "gdrive:")


class CleanupCandidatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ReportFiles(self.tmp.name)
        self.cleanup = CleanupCandidates(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_get_without_scan(self):
        self.assertIsNone(self.cleanup.get("gdrive:"))

    def test_get_builds_cache_and_forget_removes_trashed(self):
        self.store.write_json(self.store.path("lista-gdrive.json"), ITEMS)
        data = self.cleanup.get("gdrive:")
        self.assertTrue(os.path.isfile(self.store.path("limpeza-gdrive.json")))
        self.assertIn("gdrive:app/node_modules", [i["full"] for i in data["items"]])
        cats = {c["key"]: c["count"] for c in data["categories"]}
        self.assertEqual(cats, {"node_modules": 1, "python_env": 1, "python_cache": 1, "git": 1})

        # Apagar uma pasta acima também tira o que está dentro dela.
        self.cleanup.forget(["gdrive:app", "gdrive:proj/.git"])
        left = [i["path"] for i in self.cleanup.get("gdrive:")["items"]]
        self.assertEqual(sorted(left), ["py/meuambiente", "py/src/__pycache__"])


if __name__ == "__main__":
    unittest.main()
