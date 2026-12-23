import json, unittest
from consentmesh import Mesh, Denied, redact

class T(unittest.TestCase):
    def setUp(self):
        self.m = Mesh()
        self.m.ingest("r1", "p1", "The clinic is far. Call 98765 43210.", ["research"], ["analyst"])

    def test_denials(self):
        for args in [("r1", "reviewer", "research"), ("r1", "analyst", "marketing"),
                     ("none", "analyst", "research")]:
            with self.assertRaises(Denied): self.m.read(*args)
        with self.assertRaises(Denied): self.m.read("r1", "analyst", "research", agent="synthesis")

    def test_expired(self):
        self.m.ingest("r2", "p2", "x", ["research"], ["analyst"], days=-1)
        with self.assertRaises(Denied): self.m.read("r2", "analyst", "research")

    def test_review_and_revoke(self):
        c = self.m.propose("r1", "analyst", "research")[0]
        self.assertEqual(self.m.export(), [])
        self.m.decide(c, "asha", True)
        self.assertEqual(self.m.export()[0]["accountable"], "asha")
        self.m.revoke("r1")
        self.assertEqual(self.m.export(), [])
        with self.assertRaises(Denied): self.m.read("r1", "analyst", "research")

    def test_expired_not_exported(self):
        c = self.m.propose("r1", "analyst", "research")[0]
        self.m.decide(c, "asha", True)
        self.m.db.execute("update record set expires=0")
        self.assertEqual(self.m.export(), [])

    def test_redact(self):
        self.assertNotIn("43210", redact("Call +91 98765 43210"))

    def test_tamper(self):
        self.assertTrue(self.m.verify())
        self.m.db.execute("update ledger set entry=replace(entry,'intake','someone')")
        self.assertFalse(self.m.verify())

unittest.main()
