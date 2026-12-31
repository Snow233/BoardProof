"""Bindings must differ when identical counts conceal a different review."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest

import boardproof


EX = Path(__file__).resolve().parents[1] / "examples"


def run(*args):
    flags = boardproof._arguments(list(map(str, args)))[1]
    case, = boardproof._cases(flags)
    return case["result"]


class ScopeTests(unittest.TestCase):
    def test_tracking_scope_is_independent_of_output_and_argument_order(self):
        original = [EX / "base", EX / "shift", "--placement", "J1"]
        a = run(*original, "--placement", "J2", "--watch", "J1")
        b = run(*original, "--placement", "C1", "--watch", "J1")
        c = run(*original, "--placement", "J2", "--watch", "J2")
        d = run(EX / "base", EX / "shift", "--watch", "J1", "--placement", "J2",
                "--placement", "J1", "--html", "unused.html", "--details")
        self.assertEqual(a["review_scope"], d["review_scope"])
        for result in (b, c):
            self.assertEqual(a["issues"], result["issues"])
            self.assertEqual(a["review_scope"]["boards_sha256"], result["review_scope"]["boards_sha256"])
            self.assertNotEqual(a["review_scope"]["checks_sha256"], result["review_scope"]["checks_sha256"])
        scope = a["review_scope"]
        self.assertEqual(scope["options"], ["placement", "watch"])
        for secret in ("J1", "J2", "Main", "shift", str(EX)):
            self.assertNotIn(secret, json.dumps(scope))
        for option in ("--impact", "--bom", "--strict"):
            self.assertNotEqual(run(*original, option)["review_scope"], run(*original)["review_scope"])

    def test_angle_layer_and_document_survive_same_v1_parts_digest(self):
        with TemporaryDirectory() as folder:
            pcb = Path(folder) / "Main.epcb2"
            raw = (EX / "base/pcb/Main.epcb2").read_text(encoding="utf-8")
            pcb.write_text(raw, encoding="utf-8")
            a = run(EX / "base", pcb)
            for initial, replacement in [('"layerId":1', '"layerId":2'), ('"angle":0', '"angle":90'),
                                         ("ba01000000000002", "ba01000000000003")]:
                with self.subTest(field=initial):
                    pcb.write_text(raw.replace(initial, replacement, 1), encoding="utf-8")
                    b = run(EX / "base", pcb)
                    self.assertEqual(a["after"], b["after"])
                    self.assertEqual(a["issues"], b["issues"])
                    self.assertNotEqual(a["review_scope"]["boards_sha256"], b["review_scope"]["boards_sha256"])
                    self.assertEqual(a["review_scope"]["checks_sha256"], b["review_scope"]["checks_sha256"])

    def test_changed_nc_reason_and_plan_targets_with_identical_counts(self):
        with TemporaryDirectory() as folder:
            plan = Path(folder) / "check.csv"
            def nc(reason):
                plan.write_text("ref,pin,uid,reason\nJ1,4,connector-1,"+reason+"\n", encoding="utf-8")
                return run(EX/"spare.json", "--lint", "--nc", plan)
            a, b = nc("保留备用"), nc("仅供测试")
            self.assertEqual(a["lint"]["counts"], b["lint"]["counts"])
            self.assertNotEqual(a["review_scope"], b["review_scope"])
            self.assertNotIn("保留备用", str(a["review_scope"]))
            def changes(ref, pin):
                plan.write_text(f"kind,ref,pin,before,after\nnet,{ref},{pin},GND,X\n", encoding="utf-8")
                return run(EX/"base", EX/"base", "--intent", plan)
            a, b = changes("J1", 2), changes("J2", 1)
            self.assertEqual(a["intent"]["matched"], b["intent"]["matched"])
            self.assertEqual(len(a["intent"]["missing"]), len(b["intent"]["missing"]))
            self.assertNotEqual(a["review_scope"], b["review_scope"])

    def test_no_scope_drift_when_only_output_directory_changes(self):
        a = run("--sync", EX / "schematic.net", EX / "base", "--json", "a/one.json")
        b = run("--sync", EX / "schematic.net", EX / "base", "--json", "b/two.json", "--details")
        self.assertEqual(a["review_scope"], b["review_scope"])
        self.assertEqual(a["review_scope"]["options"], [])
        self.assertNotEqual(a["review_scope"]["checks_sha256"],
                            run(EX / "base", EX / "base")["review_scope"]["checks_sha256"])


if __name__ == "__main__":
    unittest.main()
