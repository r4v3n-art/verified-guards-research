import unittest

from harness.guards import FailureRegistry, parse_json, polyglot_signature, stable_json
from harness.runner import ARMS, load_prompts, run_trial
from harness.verifiers.discrete_repair import fixtures

class GuardTests(unittest.TestCase):
    def test_exact_path_and_ast(self):
        f=polyglot_signature
        self.assertEqual(f({"a.py":"x = 1 # note\n","b.js":"1"}),f({"b.js":"1","a.py":"x=1\n"}))
        self.assertNotEqual(f({"x.py":"s='a b'"}), f({"x.py":"s='ab'"}))
        self.assertNotEqual(f({"x.js":"const x='a b'"}),f({"x.js":"const x='ab'"}))
        self.assertNotEqual(f({"x.py":"pass"}),f({"y.py":"pass"}))
        self.assertEqual(f({"x.py":"def ("}),f({"x.py":"def ("}))

    def test_parser(self):
        self.assertEqual(parse_json('<think>discard</think>\n```json\n{"value":"<think>keep"}\n```'),{"value":"<think>keep"})
        for bad in ['<think>unfinished','{"a":1,"a":2}','{"a":1} prose']:
            with self.assertRaises(ValueError):
                parse_json(bad)

    def test_discrete_canonical_and_references(self):
        tasks=fixtures()
        self.assertEqual(len({t.fingerprint for t in tasks}),60)
        for t in tasks:
            self.assertTrue(t.verify(t.reference())[0])
            self.assertFalse(t.verify({})[0])
        t=tasks[0]
        a={str(i):v for i,v in t.reference().items()}
        b={"0":t.baseline[0],**dict(reversed(list(a.items())))}
        self.assertEqual(t.signature(t.parse({"edits":a})),t.signature(t.parse({"edits":b})))
        with self.assertRaises(ValueError):
            t.parse({"edits":{"0":True}})

    def test_budget_block_and_actual_reanchor(self):
        task=fixtures()[0]
        cfg={"max_model_calls":8,"reanchor_after_calls":2}
        prompts=load_prompts()
        for arm in ARMS:
            seen=[]
            rows=[]
            def gen(messages,_seed,_step):
                seen.append(messages[-1]["content"])
                raw=stable_json({"edits":{}})
                return raw,raw,10,2,"stop"
            self.assertFalse(run_trial(task,arm,5,cfg,prompts,gen,rows.append))
            self.assertEqual(len(rows),8)
            self.assertEqual(sum(r["is_repeat"] for r in rows),7)
            self.assertEqual(sum(r["verifier_called"] for r in rows),1 if arm.startswith("guarded") else 8)
            self.assertEqual(sum(r["guard_blocked"] for r in rows),7 if arm.startswith("guarded") else 0)
            self.assertTrue(rows[-1]["trial_complete"])
            self.assertNotIn("pre_reset",seen[1])
            self.assertEqual("pre_reset" in seen[2],arm.endswith("reanchor"))
            if arm.endswith("reanchor"):
                self.assertNotIn('"candidate"',seen[2])

    def test_success_stops_and_registries_are_independent(self):
        t=fixtures()[0]
        rows=[]
        def gen(_,__,step):
            raw=stable_json({"edits": t.reference() if step==2 else {}})
            return raw,raw,50,3,"stop"
        for _ in range(2):
            self.assertTrue(run_trial(t,"guarded_continue",5,{"max_model_calls":8,"reanchor_after_calls":2},
                                     load_prompts(),gen,rows.append))
        self.assertEqual([r["step"] for r in rows],[1,2,1,2])
        self.assertFalse(any(r["guard_blocked"] for r in rows))

    def test_guard_registry_scope(self):
        a,b=FailureRegistry(),FailureRegistry()
        a.reject("same")
        self.assertTrue(a.repeat("same"))
        self.assertFalse(b.repeat("same"))

    def test_openai_compat_payload_and_usage(self):
        from harness.runner import API
        from unittest.mock import Mock
        import io
        import json
        cfg={"max_tokens":4096,"model":{"name":"test","temperature":.7,"timeout_s":12}}
        api=API("http://127.0.0.1:8000/v1",cfg)
        response={"choices":[{"message":{"content":"{}","reasoning_content":"thinking"},"finish_reason":"stop"}],
                  "usage":{"prompt_tokens":19,"completion_tokens":4}}
        api.opener.open=Mock(side_effect=lambda *_a,**_k:io.BytesIO(json.dumps(response).encode()))
        msg=[{"role":"user","content":"ping"}]
        values=api(msg,7,2,task_id="a")
        self.assertEqual(values,("{}","<think>thinking</think>\n{}",19,4,"stop"))
        payload=json.loads(api.opener.open.call_args.args[0].data)
        self.assertEqual(payload["chat_template_kwargs"],{"enable_thinking":True})
        self.assertEqual(payload["max_tokens"],4096)
        api(msg,7,2,task_id="b")
        self.assertNotEqual(json.loads(api.opener.open.call_args.args[0].data)["seed"],payload["seed"])
        with self.assertRaises(ValueError):
            API("https://example.com/v1?unexpected=1",cfg)
