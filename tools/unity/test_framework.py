"""Offline runner regressions. No board, compiler, or external service needed."""
import copy
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import arm_gcov
import mutations
import quality_report
import run


class FrameworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.spec = dict(expect="example", signature="Expected 5 Was 1")
        run.save(self.work / "target.json", dict(cases=["example"], board="scm7", modules={}, elfSha256="abc"))

    def execute(self, status="PASS", message="", times=1, code=0, marker="example", teardown=False):
        root = ET.Element("robot")
        suite = ET.SubElement(root, "suite")
        for _ in range(times):
            test = ET.SubElement(suite, "test", name="example")
            if status == "PASS":
                ET.SubElement(test, "msg").text = f"UNITY_PASS [{marker}]\n1 Tests 0 Failures 0 Ignored"
            ET.SubElement(test, "status", status=status).text = message
        if teardown:
            kw = ET.SubElement(suite, "kw", type="TEARDOWN")
            ET.SubElement(kw, "status", status="FAIL")
        ET.ElementTree(root).write(self.work / "output.xml", encoding="utf-8")
        return run.check_results(self.work, ["example"], code)

    def test_reject_incomplete_results(self):
        for params in [dict(times=0), dict(times=2), dict(status="SKIP"), dict(marker="wrong"),
                       dict(code=2), dict(teardown=True)]:
            with self.subTest(params=params):
                result = self.execute(**params)
                self.assertFalse(result["complete"])
                self.assertEqual("error", mutations.classify(result, self.spec)[0])

    def test_assertion_identity(self):
        def verdict(msg):
            return mutations.classify(self.execute("FAIL", msg, code=1), self.spec)[0]
        msg = "UNITY_ASSERT [example] file.c... FAIL: Expected 5 Was 1\n1 Tests 1 Failures 0 Ignored"
        self.assertEqual("detected", verdict(msg))
        self.assertEqual("error", verdict(msg.replace("5 Was", "6 Was")))
        self.assertEqual("error", verdict(msg.replace("[example]", "[other]")))
        self.assertEqual("error", verdict("Connection refused"))
        self.assertEqual("survived", mutations.classify(self.execute(), self.spec)[0])

    def test_boot_signal(self):
        spec = dict(expect="BOOT_EVENT_MASK")
        def verdict(msg):
            return mutations.classify(self.execute("FAIL", msg, code=1), spec)[0]
        msg = "BOOT_EVENT_MASK core=0 callbacks=0 GetEvent calls=4 rc=0 mask=0x0 expected=0x1"
        self.assertEqual("detected", verdict(msg))
        self.assertEqual("error", verdict(msg.replace("calls=4", "calls=0")))
        self.assertEqual("error", verdict("Renode did not start"))

    def test_mutation_scope_and_match(self):
        tree = self.work / "src"
        tree.mkdir()
        path = tree / "module.c"
        path.write_bytes(b"return 7;")
        spec = dict(source="module.c", find="7", replace="0", occurrences=1)
        for bad in [dict(source="../module.c"), dict(occurrences=2), dict(find="9"), dict(replace="7")]:
            with self.assertRaises(ValueError):
                mutations.inject(tree, dict(spec, **bad))
        _, before = mutations.inject(tree, spec)
        self.assertEqual(before, b"return 7;")
        self.assertEqual(path.read_bytes(), b"return 0;")

    def test_coverage_baseline(self):
        stats = {key: dict(hit=90, total=100) for key in ("lines", "branches", "functions")}
        base = dict(board="scm7", modules={"module": stats}, files={"a.c": {}})
        current = copy.deepcopy(base)
        self.assertEqual([], arm_gcov.regressions(current, base))
        current["modules"]["module"]["branches"]["total"] += 1
        self.assertEqual(1, len(arm_gcov.regressions(current, base)))
        with self.assertRaises(ValueError):
            arm_gcov.regressions(dict(current, files={}), base)
        with self.assertRaises(ValueError):
            arm_gcov.regressions(dict(current, board="mcm7"), base)

    def test_missing_coverage(self):
        with self.assertRaises(ValueError):
            arm_gcov.write_counts(self.work, [])

    def test_report_failure_escaped(self):
        self.execute()
        quality_report.render(self.work, "<b>failed</b>")
        report = (self.work / "quality.html").read_text(encoding="utf-8")
        self.assertIn("&lt;b&gt;failed&lt;/b&gt;", report)
        self.assertIn('<html lang="en">', report)
        self.assertIn('<b class="bad">Failed</b>', report)


if __name__ == "__main__":
    unittest.main()
