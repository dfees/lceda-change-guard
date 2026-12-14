"""Synthetic schematic-only tests. No Tk, EDA, saved project or model required."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eda_pair import native, policy
from eda_pair.environment import verify_bootstrap


def sample(value):
    def rows(items):
        return {"status": "ok", "items": items}

    def part(ref, val):
        return {
            "type": "part", "designator": ref, "id": "obj" + ref, "uniqueId": "unique" + ref,
            "value": val, "includeInBom": True, "pins": rows([{"id": "p", "number": "1"}]),
        }

    parts = [part("R33", value), part("R34", "5k")]
    page = {"name": "demo", "uuid": "page", "components": rows(parts)}
    points = [{"designator": obj["designator"], "number": "1", "sourceComponentId": obj["id"],
               "sourcePinId": "p", "canvasMatch": "matched",
               "canvasCandidates": [{"componentId": obj["id"], "pinId": "p", "pageUuid": "page"}]} for obj in parts]
    nets = [{"name": "NET", "connections": points}]
    bom = [{"quantity": 1, "designators": [obj["designator"]],
            "fields": {"Value": obj["value"], "Comment": obj["value"]}} for obj in parts]
    export = {
        "activePageUuid": "page", "netlist": dict(rows(nets), exportedComponentCount=2), "bom": rows(bom),
        "netlistCrossCheck": {"status": "match", "jlcEdaCount": 2, "protel2Count": 2,
                              "onlyJlcEda": [], "onlyProtel2": []},
    }
    sch = {"name": "demo", "uuid": "sch", "status": "ok", "pages": [page], "exports": [export]}
    return {"readIssues": [], "boardCrossCheck": {"status": "match"}, "unassigned": {"schematics": []},
            "boards": [{"name": "board", "schematic": sch}]}


class PairTests(unittest.TestCase):
    def setUp(self):
        self.before = sample("3k")
        self.after = sample("4k")
        self.sch = self.after["boards"][0]["schematic"]
        self.parts = self.sch["pages"][0]["components"]["items"]
        self.export = self.sch["exports"][0]
        self.extra = ""

    def compare(self, ref="R33", old="3000 Ω"):
        def text(path, **kwargs):
            first = path.parent == Path("a")
            attr = {"key": "Value", "parentId": "objR33", "value": "3k" if first else "4k"}
            return '{"type":"ATTR"}||' + json.dumps(attr) + "|" + ("" if first else self.extra)

        with patch.object(Path, "read_text", text):
            return policy.compare(self.before, self.after, [Path("a/demo"), Path("b/demo")],
                                  [{"page.esch2": "synthetic"}] * 2, policy.permission(ref, old, "4 kΩ"))

    def test_allowed_and_same_value_comment(self):
        result = self.compare()
        self.assertEqual(result["decision"], "allowed")
        self.assertEqual([x["field"] for x in result["changes"] if x["classification"] == "derived"], ["Comment"])

    def test_changed_neighbor(self):
        self.parts[1]["value"] = "6k"
        self.export["bom"]["items"][1]["fields"].update(Value="6k", Comment="6k")
        self.assertEqual(self.compare()["outsideRefs"], ["R34"])
        self.assertEqual(self.compare()["decision"], "blocked")

    def test_independent_bom_text(self):
        self.export["bom"]["items"][0]["fields"]["Comment"] = "separate note"
        self.assertEqual(self.compare()["decision"], "blocked")

    def test_other_records(self):
        self.extra = '\n{"type":"TEXT"}||{"text":"note"}|'
        self.assertEqual(self.compare()["decision"], "blocked")

    def test_requested_value_mismatch(self):
        self.assertEqual(self.compare(old="2k")["decision"], "blocked")

    def test_unknown_ref(self):
        with self.assertRaises(native.Incomplete):
            self.compare(ref="R35")

    def test_incomplete_or_ambiguous(self):
        for bad in ("pins", "netlist", "bom", "duplicate", "page", "value"):
            with self.subTest(bad=bad), self.assertRaises(native.Incomplete):
                if bad == "pins":
                    self.parts[0]["pins"]["items"].clear()
                elif bad == "duplicate":
                    self.parts.append(self.parts[0])
                elif bad == "page":
                    self.sch["uuid"] = "different"
                elif bad == "value":
                    self.parts[0].pop("value")
                else:
                    self.export[bad]["items"].clear()
                self.compare()
            self.setUp()

    def test_exact_native_save_encoding(self):
        def page(client, stamp):
            return json.dumps({"type": "DOCHEAD"}) + "||" + json.dumps({
                "docType": "SCH_PAGE", "uuid": "page", "client": client, "updateTime": stamp,
                "version": str(stamp), "editVersion": "4.1.126"}) + "|"

        def line(key, value, parent="objR33"):
            return json.dumps({"type": "ATTR", "id": key}) + "||" + json.dumps(
                {"key": key, "value": value, "parentId": parent}) + "|"

        def fields(before, variant):
            items = [page("a"*16 if before else "b"*16, 1000000000000 + int(not before)),
                     line("Value", "3k" if before else "4k")]
            for key in sorted(policy.EMPTY_CATALOG):
                owner = "objR33"
                value = None if before else ""
                if key == "Supplier":
                    if variant == "neighbor":
                        owner = "objR34"
                    if variant == "real-text" and not before:
                        value = "new text"
                    if variant == "partial":
                        value = None
                items.append(line(key, value, owner))
            if variant == "other-page":
                items[0] = items[0].replace('"page"', '"other"')
            if variant == "extra" and not before:
                items.append(line("Note", "extra"))
            return "\n".join(items)

        for model in (self.before, self.after):
            row = model["boards"][0]["schematic"]["exports"][0]["bom"]["items"][0]
            row["fields"].update(dict.fromkeys(policy.EMPTY_CATALOG, ""))
        for case in ("exact", "neighbor", "real-text", "partial", "other-page", "extra", "nonempty-bom"):
            with self.subTest(case=case):
                if case == "nonempty-bom":
                    for model in (self.before, self.after):
                        model["boards"][0]["schematic"]["exports"][0]["bom"]["items"][0]["fields"]["Supplier"] = "kept"
                def read(path, **kwargs):
                    return fields(path.parent == Path("a"), case)

                with patch.object(Path, "read_text", read):
                    result = policy.compare(self.before, self.after, [Path("a/demo"), Path("b/demo")],
                                            [{"page.esch2": "synthetic"}]*2, policy.permission("R33", "3k", "4k"))
                self.assertEqual(result["decision"], "allowed" if case == "exact" else "blocked")
                self.assertFalse(result["remainingSourceIdentical"])
                self.assertEqual(len(result["sourceEncodingDifferences"]), 5 if case == "exact" else 0)

    def test_wrong_session_rejected(self):
        cli = native.BoundCli(Path("copy"))
        cli.owned = "test"
        with patch.object(native.c.Cli, "command", return_value=[{"sessionId":"other"}]):
            with self.assertRaises(native.Incomplete):
                cli.assert_bound("test")

    def test_current_workspace_uses_existing_lock_protocol(self):
        with patch.object(native, "BASE", native.ROOT), patch.object(native.c, "bridge_lock") as lock:
            with native.bridge():
                lock.assert_called_once_with()

    def test_packaged_bootstrap(self):
        class Contents:
            def read_bytes(self):
                return b'{"main":"./stage1-profile.js"}'

        script = ROOT / "scripts/release_profile.js"
        with patch("eda_pair.environment.checked", side_effect=[script, Contents()]):
            self.assertTrue(verify_bootstrap())


if __name__ == "__main__":
    unittest.main()
