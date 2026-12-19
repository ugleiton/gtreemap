import time
import unittest

from gtreemap.application.accounts import Accounts
from gtreemap.application.auth import AuthService
from gtreemap.application.ports import TrashFailed
from gtreemap.application.trash import TrashService, TrashTarget
from gtreemap.domain.models import Remote


class FakeGateway:
    def __init__(self, scope="drive", kind="drive", items=None):
        self.scope = scope
        self.kind = kind
        self.items = items or {}  # caminho -> {"ID", "IsDir"}
        self.trashed = []
        self.fail = set()
        self.started = None

    def list_remotes(self):
        return [Remote("gdrive:", self.kind)]

    def remote_settings(self, remote):
        return {"type": self.kind, "scope": self.scope, "client_id": "cid", "client_secret": "sec"}

    def stat(self, path):
        return self.items.get(path)

    def trash(self, path, is_dir):
        if path in self.fail:
            raise TrashFailed("recusado")
        self.trashed.append((path, is_dir))

    def start_authorization(self, client, scope):
        self.started = (client, scope)
        raise RuntimeError("sem rclone no teste")


def wait(service):
    for _ in range(200):
        state, log = service.snapshot()
        if not state.running:
            return state, log
        time.sleep(0.01)
    raise AssertionError("o lote não terminou")


class TrashServiceTest(unittest.TestCase):
    def make(self, **kw):
        self.gw = FakeGateway(**kw)
        self.forgotten = []
        return TrashService(self.gw, Accounts(self.gw), on_trashed=self.forgotten.extend)

    def test_validate(self):
        s = self.make()
        self.assertEqual(s.validate([]), "Nada selecionado.")
        self.assertIn("raiz", s.validate([TrashTarget("gdrive:", "x")]))
        self.assertIn("ID", s.validate([TrashTarget("gdrive:a", "")]))
        self.assertIn("não está conectado", s.validate([TrashTarget("outro:a", "x")]))
        self.assertIsNone(s.validate([TrashTarget("gdrive:a", "x")]))

    def test_validate_needs_write_scope_and_drive(self):
        self.assertIn("permissão de escrita",
                      self.make(scope="drive.readonly").validate([TrashTarget("gdrive:a", "x")]))
        self.assertIn("Google Drive", self.make(kind="local").validate([TrashTarget("gdrive:a", "x")]))

    def test_trashes_only_items_whose_id_still_matches(self):
        s = self.make(items={
            "gdrive:ok": {"ID": "1", "IsDir": True},
            "gdrive:arquivo.txt": {"ID": "2", "IsDir": False},
            "gdrive:mudou": {"ID": "outro", "IsDir": True},
            "gdrive:recusa": {"ID": "4", "IsDir": True},
        })
        self.gw.fail.add("gdrive:recusa")
        targets = [TrashTarget("gdrive:ok", "1", 100), TrashTarget("gdrive:arquivo.txt", "2", 5),
                   TrashTarget("gdrive:mudou", "3", 7), TrashTarget("gdrive:sumiu", "9", 1),
                   TrashTarget("gdrive:recusa", "4", 1)]
        self.assertTrue(s.start(targets))
        state, log = wait(s)

        self.assertEqual(sorted(self.gw.trashed), [("gdrive:arquivo.txt", False), ("gdrive:ok", True)])
        self.assertEqual((state.total, state.done, state.failed, state.freed), (5, 5, 3, 105))
        self.assertEqual(sorted(self.forgotten), ["gdrive:arquivo.txt", "gdrive:ok"])
        self.assertIn("3 itens", state.error)
        self.assertTrue(any("não é o mesmo" in l for l in log))
        self.assertTrue(any("não encontrado" in l for l in log))


class EnableWriteTest(unittest.TestCase):
    def test_reuses_saved_client_with_write_scope(self):
        gw = FakeGateway(scope="drive.readonly")
        auth = AuthService(gw, Accounts(gw))
        state = auth.enable_write("gdrive:")
        self.assertEqual(state.status, "error")  # o falso não tem rclone para abrir o login
        client, scope = gw.started
        self.assertEqual((client.client_id, client.client_secret, scope), ("cid", "sec", "drive"))


if __name__ == "__main__":
    unittest.main()
