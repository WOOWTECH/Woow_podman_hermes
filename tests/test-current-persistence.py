#!/usr/bin/env python3
"""Exercise v0.23.6's actual SQLite repositories inside an isolated CI container.

No legacy SessionDB internals or replacement persistence implementation are used.
The unpatched official image is the negative control for scoped prompt collection.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.environ.get("HERMES_SRC", "/opt/hermes"))
from persistence_assembly import open_persistence, profile_scope
from persistence.conversation.sessions import NewSession


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.scope = profile_scope(home=self.home)
        self.context = open_persistence(self.scope, eager=True)
        self.store = self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.path = self.home / "state.db"
        self.add("unrelated", "surviving-prompt")

    def sql(self, query, values=()):
        with sqlite3.connect(self.path) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            return conn.execute(query, values).fetchall()

    def prompt(self, text):
        digest = hashlib.sha256(text.encode()).hexdigest()
        self.sql("INSERT OR IGNORE INTO system_prompts(hash,prompt) VALUES(?,?)", (digest, text))
        return digest

    def add(self, sid, prompt=None, **kwargs):
        self.store.sessions.create(NewSession(session_id=sid, source="cli", system_prompt=prompt, **kwargs))
        # Creation has its own maintenance GC. Seed the unrelated orphan after
        # arranging each row so this suite isolates the deletion operation.
        self.orphan = self.prompt("unrelated-orphan")
        row = self.sql("SELECT system_prompt_hash FROM sessions WHERE id=?", (sid,))
        return row[0][0]

    def hashes(self):
        return {row[0] for row in self.sql("SELECT hash FROM system_prompts")}

    def assert_controls(self):
        self.assertIn(self.orphan, self.hashes())
        self.assertIsNotNone(self.store.sessions.get("unrelated"))
        self.assertEqual(self.sql("PRAGMA foreign_key_check"), [])

    def delete(self, sid, batch=False, **kwargs):
        if batch:
            return self.store.sessions.delete_many([sid], media_root=str(self.home), **kwargs)
        return self.store.sessions.delete(sid, media_root=str(self.home), **kwargs)

    def test_single_and_batch_reclaim_only_owned_prompts(self):
        for batch in (False, True):
            with self.subTest(batch=batch):
                sid = "owned-" + str(batch)
                digest = self.add(sid, sid)
                self.delete(sid, batch)
                self.assertNotIn(digest, self.hashes())
                self.assert_controls()

    def test_surviving_cross_column_reference_retains_prompt(self):
        digest = self.add("owned", "cross-column")
        self.sql("UPDATE sessions SET tool_names=? WHERE id='unrelated'", (digest,))
        self.delete("owned")
        self.assertIn(digest, self.hashes())
        self.assert_controls()

    def test_delegate_prompts_reclaimed_and_branch_survives(self):
        for batch in (False, True):
            sid = "root-" + str(batch)
            root = self.add(sid, sid)
            child = self.add(sid + "-delegate", sid + "-delegate", model_config={"_delegate_from": sid})
            branch = self.add(sid + "-branch", "surviving-branch", parent_session_id=sid,
                              model_config={"_branched_from": sid})
            self.delete(sid, batch)
            self.assertTrue({root, child}.isdisjoint(self.hashes()))
            self.assertIn(branch, self.hashes())
            self.assertIsNotNone(self.store.sessions.get(sid + "-branch"))
            self.assert_controls()

    def test_compression_chain_expansion_scopes_collection(self):
        self.add("root", "root")
        self.store.sessions.end("root", "compression")
        self.add("tip", "tip", parent_session_id="root")
        self.delete("tip", include_compression_chain=True)
        self.assertIsNone(self.store.sessions.get("root"))
        self.assertIsNone(self.store.sessions.get("tip"))
        self.assert_controls()

    def test_failed_gc_rolls_back_session_and_prompt_deletion(self):
        digest = self.add("owned", "owned")
        self.sql("CREATE TRIGGER fail_gc BEFORE DELETE ON system_prompts BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        with self.assertRaises(Exception) as caught:
            self.delete("owned")
        errors = []
        error = caught.exception
        while error is not None and error not in errors:
            errors.append(error)
            error = error.__cause__ or error.__context__
        self.assertTrue(any("synthetic failure" in str(error) for error in errors))
        self.assertIsNotNone(self.store.sessions.get("owned"))
        self.assertIn(digest, self.hashes())
        self.assert_controls()

    def test_absent_and_expected_set_mismatch_do_not_mutate(self):
        self.add("owned", "owned")
        before = self.hashes()
        self.assertFalse(self.delete("absent"))
        self.assertFalse(self.delete("owned", expected_ids=["different"]))
        self.assertEqual(self.hashes(), before)
        self.assertIsNotNone(self.store.sessions.get("owned"))
        self.assert_controls()


if __name__ == "__main__":
    os.environ["HERMES_HOME"] = "/tmp/hermes-current-persistence"
    unittest.main(verbosity=2)
