"""Conservative signatures scoped to one task, one immutable base and one verifier."""
import ast
import hashlib
import json
import re

def stable_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(stable_json(value).encode()).hexdigest()

def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON member")
        obj[key] = value
    return obj

def parse_json(reply):
    # Strip only a complete leading thought block, never markup inside editable code.
    reply = reply.strip()
    if reply.startswith("<think>"):
        _, close, reply = reply.partition("</think>")
        if not close:
            raise ValueError("unfinished thinking block")
        reply = reply.strip()
    fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", reply, re.S | re.I)
    if fence:
        reply = fence[1]
    return json.loads(reply, object_pairs_hook=unique_object)

def polyglot_signature(files):
    canon = []
    for path, code in sorted(files.items()):
        representation = ["source", code.replace("\r\n", "\n").rstrip(" \t\r\n")]
        # Preserve indentation, newlines within a file, and literal contents.
        if path.endswith(".py"):
            try:
                representation = ["python_ast", ast.dump(ast.parse(code.encode("utf-8"), type_comments=True), include_attributes=False)]
            except (SyntaxError, ValueError, RecursionError):
                pass
        canon.append([path, representation])
    return digest(canon)

def discrete_signature(edits):
    return digest(sorted(edits.items()))

class FailureRegistry:
    def __init__(self):
        self.failed = set()

    def repeat(self, signature):
        return signature in self.failed

    def reject(self, signature):
        self.failed.add(signature)
