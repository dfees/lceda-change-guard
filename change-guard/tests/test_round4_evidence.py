"""Synthetic regressions for round-4 evidence classification."""
import unittest

from verify_round4 import logical_agreement, native_class


class EvidenceTests(unittest.TestCase):
    def statuses(self):
        return [{"scope":{"kind":"schematic","uuid":page},"status":"pass"} for page in ("P1","P2")] + [
            {"scope":{"kind":"pcb","uuid":"PCB"},"status":"pass"}]

    def test_incomplete_or_different_native_scopes_are_never_silent(self):
        baseline = self.statuses()
        self.assertEqual(native_class({"before":baseline,"after":self.statuses()}), "native_clear")
        self.assertEqual(native_class({"before":baseline,"after":[]}), "not_verified")
        swapped = self.statuses()
        swapped[1]["scope"]["uuid"] = "other-page"
        self.assertEqual(native_class({"before":baseline,"after":swapped}), "not_verified")
        damaged = self.statuses()
        damaged[0]["status"] = "error"
        self.assertEqual(native_class({"before":baseline,"after":damaged}), "not_verified")

    def test_native_alert_is_retained_even_when_independent_evidence_exists(self):
        after = self.statuses()
        after[-1]["status"] = "violation"
        self.assertEqual(native_class({"before":self.statuses(),"after":after}), "native_alerted")

    def test_duplicate_schematic_net_membership_is_ambiguous(self):
        report = {"boards":[{"pcb":{}}]}
        with self.assertRaisesRegex(ValueError,"Ambiguous schematic endpoint"):
            logical_agreement(report,{"LINK":[{"pin":"R7.2"}],"OTHER":[{"pin":"R7.2"}]})


if __name__ == "__main__":
    unittest.main()
