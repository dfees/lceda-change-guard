"""Self-contained synthetic networks."""
import unittest
from test_circuit import circuit
from eda_pair.effects import analyze_board


def snapshot(*rows):
    values, nets = {}, {}
    for ref, val, a, b in rows:
        values[ref] = val
        nets[ref, "1"], nets[ref, "2"] = a, b
    s = circuit(values, nets)
    for (ref, number), net in nets.items():
        key = ref + "." + number
        s[1][ref]["includeInBom"] = True
        s[1][ref]["pins"]["items"][int(number)-1].update(number=number, id=key)
        s[5].setdefault(net, {})[key] = (ref, ref, key, "sheet")
    return s


def estimates(a, b, ref="R1"):
    rows = [dict(area="component", ref=ref, field="value")]
    return [n for n in analyze_board("board", a, b, rows) if "estimate" in n]


class Divider(unittest.TestCase):
    def network(self, v, *extra):
        return snapshot(("R1", v, "3V3", "IN"), ("R2", "1k", "GND", "IN"), *extra)

    def test_fraction(self):
        n, = estimates(self.network("1k"), self.network("3k"))
        self.assertEqual(n["code"], "divider")
        self.assertEqual(n["estimate"]["before"], "0.5")
        self.assertEqual(n["estimate"]["after"], "0.25")

    def test_extra_resistor(self):
        self.assertFalse(estimates(*(self.network(v, ("R3", "2k", "IN", "VCC")) for v in ("1k", "3k"))))

    def test_incomplete(self):
        for i, key, v in [(1, "id", "replacement"), (1, "dnp", True), (2, "Value", "7k")]:
            b = self.network("3k")
            b[i]["R2"][key] = v
            self.assertFalse(estimates(self.network("1k"), b))

    def test_moved_peer(self):
        self.assertFalse(estimates(self.network("1k"), self.network("3k", ("U1", "IC", "IN", "GND"))))


class Pull(unittest.TestCase):
    def network(self, rail, value, peer="U1"):
        return snapshot(("R1", value, "LINE", rail), (peer, "IC", "LINE", "GND"))

    def test_up_down(self):
        for rail, code in [("VDD", "pull_up"), ("AGND", "pull_down")]:
            n, = estimates(self.network(rail, "2k"), self.network(rail, "8k"))
            self.assertEqual(n["code"], code)
            self.assertEqual(float(n["estimate"]["currentRatio"]), .25)

    def test_ambiguous_names(self):
        for rail in ("VDD_EN", "GND_TEST", "SDA", "VOUT"):
            self.assertFalse(estimates(self.network(rail, "2k"), self.network(rail, "8k")))

    def test_missing_peer(self):
        self.assertFalse(estimates(*(snapshot(("R1", v, "VCC", "LINE")) for v in ("1k", "2k"))))

    def test_rewired_or_passive_only(self):
        self.assertFalse(estimates(self.network("VCC", "1k"), self.network("GND", "4k")))
        self.assertFalse(estimates(*(self.network("VCC", v, "C2") for v in ("1k", "2k"))))


class ParallelCaps(unittest.TestCase):
    def network(self, val, *extra):
        return snapshot(("C1", val, "3V3", "GND"), ("C2", "900nF", "GND", "3V3"),
                        ("C3", "9uF", "3V3", "AGND"), ("C4", "1mF", "VCC", "GND"), *extra)

    def test_exact_rails(self):
        n, = estimates(self.network("100nF"), self.network("1.1uF"), "C1")
        d = n["estimate"]
        self.assertEqual(d["beforeCount"], 2)
        self.assertEqual([float(d[k]) for k in ("before", "after", "ratio")], [1, 2, 2])

    def test_no_partial_total(self):
        for i, key, value in [(1, "dnp", True), (2, "Value", ""), (1, "id", "replacement")]:
            b = self.network("3uF")
            b[i]["C2"][key] = value
            d = estimates(self.network("1nF"), b, "C1")[0]["estimate"]
            self.assertEqual(d["status"], "not_comparable")
            self.assertNotIn("ratio", d)

    def test_no_total_when_members_change(self):
        a = self.network("1nF")
        b = self.network("1nF", ("C5", "1nF", "3V3", "GND"))
        n, = estimates(a, b, "C5")
        self.assertNotIn("after", n["estimate"])

    def test_not_a_rail(self):
        self.assertFalse(estimates(*(snapshot(("C1", v, "ADC_IN", "GND")) for v in ("1nF","1uF")), "C1"))
