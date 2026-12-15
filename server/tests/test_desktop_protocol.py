import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import xxhash
import database as db
import processing
import startup
import sync_api as api


class DesktopProtocol(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.conn = db.open_db(self.root / "test.db")
        self.addCleanup(self.conn.close)
        for key, value in [("_conn", self.conn), ("_staging_dir", self.root),
                           ("_archive_dir", self.root / "archive")]:
            self.swap(api, key, value)
        self.swap(processing.romm_meta, "try_auto_match_async", lambda *_: None)
        self.auth = api.TrustedDevice("PC01", "user")
        self.swap(api, "_require_device_auth", lambda _: self.auth)
        self.title = "0100123412340000"

    def swap(self, obj, key, value):
        mock = patch.object(obj, key, value)
        mock.start()
        self.addCleanup(mock.stop)

    def start(self, data, strict=True, parent=None):
        tid, sid = db.create_inbound_transaction(self.conn, self.auth.device_id, self.title,
                                                len(data), parent, owner_user_id="user")
        body = api.ManifestBody(checkpoint_size=api.CHECKPOINT_SIZE,
                                checkpoint_ledger=[xxhash.xxh32(data).intdigest()],
                                archive_sha256=hashlib.sha256(data).hexdigest() if strict else None)
        self.assertTrue(api.post_manifest(UUID(sid), body, None)["ok"])
        return tid, sid, body

    def process(self, tid, sid, data):
        folder = self.root / sid
        folder.mkdir()
        (folder / "save.zip").write_bytes(data)
        db.advance_server_verified(self.conn, sid, len(data))
        db.transition_to_processing(self.conn, sid)
        processing._run(tid, sid, self.root, self.root / "archive", self.conn.path)
        return api.transaction_status(UUID(tid), None)

    def test_manifest(self):
        tid, sid, body = self.start(b"abc")
        db.advance_server_verified(self.conn, sid, 3)
        reply = api.post_manifest(UUID(sid), body, None)
        self.assertEqual(reply["server_verified_bytes"], 3)
        self.assertEqual(reply["archive_sha256"], body.archive_sha256)
        body.archive_sha256 = hashlib.sha256(b"xyz").hexdigest()
        self.assertEqual(api.post_manifest(UUID(sid), body, None).status_code, 409)
        self.auth = api.TrustedDevice("PC02", "user")
        self.assertEqual(api.transaction_status(UUID(tid), None).status_code, 404)
        self.assertEqual(api.post_manifest(UUID(sid), body, None).status_code, 404)

    def test_two_devices(self):
        a,b,_ = self.start(b"one")
        self.auth = api.TrustedDevice("PC02", "user")
        c,d,_ = self.start(b"two")
        self.auth = api.TrustedDevice("PC01", "user")
        first = self.process(a,b,b"one")
        self.assertEqual(first["snapshot_sequence"], 1)
        self.assertEqual(first["sha256"], hashlib.sha256(b"one").hexdigest())
        self.auth = api.TrustedDevice("PC02", "user")
        self.assertEqual(self.process(c,d,b"two")["state"], "FAILED")
        self.assertEqual(db.get_head_sequence(self.conn, self.title), 1)
        self.assertEqual((self.root / "archive" / c / "save.zip").read_bytes(), b"two")

    def test_wrong_content(self):
        a,b,_ = self.start(b"one")
        self.assertEqual(self.process(a,b,b"two")["state"], "FAILED")
        self.assertIsNone(db.get_head_sequence(self.conn, self.title))

    def staged_commit(self, data, strict=True, parent=None):
        tid, sid, _ = self.start(data, strict=strict, parent=parent)
        staging = self.root / sid / "save.zip"
        staging.parent.mkdir()
        staging.write_bytes(data)
        db.advance_server_verified(self.conn, sid, len(data))
        self.assertEqual(db.transition_to_processing(self.conn, sid), tid)
        return tid, sid, staging

    def recover(self):
        startup._recover_interrupted_processing(self.conn, self.root, self.root / "archive")

    def test_restart_after_commit_before_worker_move(self):
        data = b"save before restart"
        tid, sid, staging = self.staged_commit(data)
        self.assertEqual(api.transaction_status(UUID(tid), None)["state"], "PROCESSING")
        self.recover()
        self.recover()  # Subsequent restarts must not create another snapshot.
        result = api.transaction_status(UUID(tid), None)
        self.assertEqual(result["snapshot_sequence"], 1)
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual((self.root / "archive" / tid / "save.zip").read_bytes(), data)
        self.assertFalse(staging.exists())
        self.assertEqual(db.get_head_sequence(self.conn, self.title), 1)

    def test_restart_recovers_legacy_upload_after_archive_move(self):
        data = b"legacy upload"
        tid, sid, staging = self.staged_commit(data, strict=False)
        archive = self.root / "archive" / tid / "save.zip"
        archive.parent.mkdir(parents=True)
        staging.rename(archive)
        self.recover()
        self.assertEqual(api.transaction_status(UUID(tid), None)["snapshot_sequence"], 1)
        self.assertEqual(archive.read_bytes(), data)

    def test_restart_does_not_publish_a_truncated_staging_file(self):
        tid, sid, staging = self.staged_commit(b"complete save")
        staging.write_bytes(b"partial")
        self.recover()
        self.assertEqual(api.transaction_status(UUID(tid), None)["state"], "PROCESSING")
        self.assertIsNone(db.get_head_sequence(self.conn, self.title))
        self.assertTrue(staging.is_file())

    def test_restart_keeps_strict_stale_parent_candidate_unpublished(self):
        tid, sid, staging = self.staged_commit(b"interrupted candidate")
        other, session, _ = self.start(b"new accepted head")
        self.assertEqual(self.process(other, session, b"new accepted head")["snapshot_sequence"], 1)
        self.recover()
        self.assertEqual(api.transaction_status(UUID(tid), None)["state"], "FAILED")
        self.assertEqual(db.get_head_sequence(self.conn, self.title), 1)
        self.assertEqual(
            (self.root / "archive" / tid / "save.zip").read_bytes(), b"interrupted candidate"
        )

    def test_legacy(self):
        a,b,body = self.start(b"one", False)
        body.checkpoint_ledger = [0]
        self.assertEqual(api.post_manifest(UUID(b), body, None).status_code, 409)
        self.assertEqual(self.process(a,b,b"one")["snapshot_sequence"], 1)


if __name__ == "__main__":
    unittest.main()
