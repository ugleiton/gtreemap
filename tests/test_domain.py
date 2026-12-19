import unittest

from gtreemap.domain import naming
from gtreemap.domain.tree import build_tree


class BuildTreeTest(unittest.TestCase):
    def test_files_go_under_their_folders(self):
        tree = build_tree([
            {"Path": "Fotos", "Name": "Fotos", "IsDir": True, "ModTime": "2024-01-02T00:00:00Z", "ID": "d1"},
            {"Path": "Fotos/a.jpg", "Name": "a.jpg", "Size": 10, "ModTime": "2024-03-04T00:00:00Z", "ID": "f1"},
            {"Path": "Vídeos/2024/b.mp4", "Name": "b.mp4", "Size": 30},
        ], "Meu Drive")

        names = [n[0] for n in tree.nodes]
        self.assertEqual(names, ["Meu Drive", "Fotos", "a.jpg", "Vídeos", "2024", "b.mp4"])
        self.assertEqual(tree.nodes[1][4:6], ["2024-01-02", "d1"])
        self.assertEqual(tree.nodes[2], ["a.jpg", 1, 10, 0, "2024-03-04", "f1", 0])
        self.assertEqual(tree.nodes[5][1], 4)  # b.mp4 dentro de Vídeos/2024
        self.assertEqual((tree.files, tree.total_bytes), (2, 40))

    def test_google_docs_have_zero_size_and_flag(self):
        tree = build_tree([{"Path": "Nota", "Size": -1,
                            "MimeType": "application/vnd.google-apps.document"}], "R")
        self.assertEqual(tree.nodes[1][2], 0)
        self.assertEqual(tree.nodes[1][6], 1)

    def test_items_without_path_are_ignored(self):
        self.assertEqual(len(build_tree([{"Size": 5}], "R").nodes), 1)


class NamingTest(unittest.TestCase):
    def test_remote_names(self):
        self.assertEqual(naming.normalize_remote("gdrive"), "gdrive:")
        self.assertEqual(naming.normalize_remote("gdrive:pasta"), "gdrive:pasta")
        self.assertEqual(naming.remote_base("gdrive:pasta/sub"), "gdrive:")
        self.assertEqual(naming.report_file("gdrive:"), "treemap-gdrive.html")
        self.assertEqual(naming.listing_file("gdrive:a b"), "lista-gdrive_a_b.json")

    def test_report_file_validation(self):
        self.assertTrue(naming.is_report_file("treemap-gdrive.html"))
        self.assertTrue(naming.is_report_file("lista-gdrive.json"))
        self.assertFalse(naming.is_report_file("../config/rclone.conf"))
        self.assertFalse(naming.is_report_file("treemap-gdrive.html.tmp"))


if __name__ == "__main__":
    unittest.main()
