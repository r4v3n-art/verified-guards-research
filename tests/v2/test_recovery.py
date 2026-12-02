from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harness.journal import Journal
from harness.verifiers.polyglot import extract_fenced_code


class RecoveryTests(unittest.TestCase):
    def test_last_eligible_fence(self):
        f=chr(96)*3
        raw=f"<think>\n{f}python\nbad\n{f}\n</think>\n{f}js\nwrong\n{f}\n{f}python\nfirst\n{f}\n{f}\nlast\n{f}\n"
        self.assertEqual(extract_fenced_code(raw,"python"),"last\n")
        self.assertEqual(extract_fenced_code(f"prose\n{f}python\nx = '<think>'\n{f}","python"),"x = '<think>'\n")
        self.assertEqual(extract_fenced_code(f"</think>\n{f}python\nok\n{f}\n{f}python\nincomplete","python"),"ok\n")
        for raw in [f"<think>\n{f}python\nbad\n{f}",f"{f}js\nwrong\n{f}",f"{f}python\nopen"]:
            with self.assertRaises(ValueError):
                extract_fenced_code(raw,"python")

    def test_recorded_request_is_not_resent(self):
        with TemporaryDirectory() as d:
            key=("polyglot","go/example","guarded_continue",101)
            manifest={"snapshot":"pinned"}
            j=Journal(Path(d),manifest)
            answer=["x","x",1,1,"stop"]
            self.assertEqual(j.request(key,1,["prompt"],lambda:answer),answer)
            j.close()
            j=Journal(Path(d),manifest)
            self.assertEqual(j.request(key,1,["prompt"],lambda:self.fail("resent")),answer)
            with self.assertRaises(RuntimeError):
                j.request(key,1,["changed"],lambda:self.fail("resent"))
            j.save(key,{"step":1,"trial_complete":True,"verifier_passed":False})
            self.assertIs(j.completed(key),False)
            j.close()

    def test_unknown_request_fails_closed(self):
        with TemporaryDirectory() as d:
            key=("polyglot","go/example","soft_continue",101)
            j=Journal(Path(d),{})
            with self.assertRaises(TimeoutError):
                def timeout():
                    raise TimeoutError
                j.request(key,1,[],timeout)
            j.close()
            with self.assertRaisesRegex(RuntimeError,"unknown model request"):
                Journal(Path(d),{})
