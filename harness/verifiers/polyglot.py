"""Pinned Aider exercise loader and fail-closed, offline Docker verifier."""
import json
import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from harness.guards import digest, polyglot_signature, stable_json

class InfrastructureError(RuntimeError):
    pass

def extract_fenced_code(reply, lang):
    """Find the last complete matching or generic fence outside reasoning."""
    if not isinstance(reply, str):
        raise ValueError("expected text")
    tags = {"python": {"python", "py"}, "javascript": {"javascript", "js"},
            "go": {"go", "golang"}}[lang] | {""}
    fence_re = re.compile(r"^[ \t]{0,3}(" + chr(96) + r"{3,})[ \t]*(.*)$")
    block = None
    source = []
    best = None
    thinking = False
    for line in reply.splitlines(keepends=True):
        if block is None:
            while thinking or "<think>" in line or "</think>" in line:
                if thinking:
                    _, end, line = line.partition("</think>")
                    if not end:
                        break
                    thinking = False
                elif "</think>" in line and ("<think>" not in line or line.index("</think>") < line.index("<think>")):
                    _, _, line = line.partition("</think>")
                else:
                    _, _, line = line.partition("<think>")
                    thinking = True
            if thinking:
                continue
            marker = fence_re.match(line.rstrip("\r\n"))
            if marker:
                block = (len(marker[1]), marker[2].strip().casefold())
                source = []
        else:
            marker = fence_re.match(line.rstrip("\r\n"))
            if marker and len(marker[1]) >= block[0] and not marker[2].strip():
                candidate = "".join(source)
                if block[1] in tags and candidate.strip():
                    best = candidate
                block = None
            else:
                source.append(line)
    if best is None:
        raise ValueError("no complete matching-language or generic code fence")
    return best


def read_file(root, name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "." not in path.name:
        raise ValueError(f"unsafe fixture name: {name}")
    real=(root/name).resolve(strict=True)
    if root not in real.parents or not real.is_file():
        raise ValueError(f"invalid fixture name: {name}")
    return real.read_text(encoding="utf-8")

@dataclass
class Task:
    task_id: str
    lang: str
    instructions: str
    starter: dict
    tests: dict
    support: dict
    gold: dict
    image: str
    expected: tuple = ()

    @property
    def suite(self):
        return "polyglot"

    @property
    def fingerprint(self):
        return digest([self.task_id,self.instructions,self.starter,self.tests,self.support,self.gold])

    def prompt(self):
        if len(self.starter) != 1:
            raise ValueError("fenced contract requires one editable file")
        path, starter = next(iter(self.starter.items()))
        tag = {"python": "python", "javascript": "javascript", "go": "go"}[self.lang]
        fence = chr(96) * 3
        return (self.instructions + f"\n\nReplace {path} in full. Do not edit any other file. "
                f"Return the complete replacement in a single {fence}{tag} fenced block. "
                f"Do not return a diff or JSON wrapper.\n\nStarter {path}:\n{fence}{tag}\n"
                f"{starter}\n{fence}")

    def parse(self, obj):
        if isinstance(obj, str):
            obj = {"files": {next(iter(self.starter)): extract_fenced_code(obj, self.lang)}}
        if not isinstance(obj, dict) or set(obj) != {"files"}:
            raise ValueError("expected files object")
        f = obj["files"]
        if not isinstance(f, dict) or set(f) != set(self.starter):
            raise ValueError("provide exactly the editable paths")
        if not all(isinstance(src, str) and "\x00" not in src and len(src.encode("utf-8")) <= 128_000
                   for src in f.values()):
            raise ValueError("invalid source encoding or size")
        return f

    def signature(self, files):
        return polyglot_signature(files)

    def grade(self, files):
        if not re.fullmatch(r"sha256:[a-f0-9]{64}",self.image):
            raise InfrastructureError("grade needs a local immutable Docker image ID")
        if set(files)!=set(self.starter):
            raise ValueError("candidate file set changed")
        label="paper2-v2-"+uuid.uuid4().hex
        with TemporaryDirectory(prefix=".paper2-v2-case-",dir=Path.home()) as folder:
            root=Path(folder).resolve()
            root.chmod(0o755)
            for name, source in {**self.tests,**self.support,**files}.items():
                p=root/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(source,encoding="utf-8")
                p.chmod(0o444)
            cmd=["docker","run","--rm","--name",label,"--pull=never","--network=none",
                 "--read-only","--cap-drop=ALL","--security-opt=no-new-privileges",
                 "--pids-limit=128","--cpus=2","--memory=1g","--user=65534:65534",
                 "--ulimit",("fsize=33554432:33554432" if self.lang == "go" else "fsize=8388608:8388608"),
                 "--tmpfs","/tmp:rw,exec,nosuid,nodev,size=256m,mode=1777",
                 "--mount",f"type=bind,src={root},dst=/case,readonly","--workdir=/case",
                 self.image,self.lang,*sorted(self.tests)]
            try:
                p=subprocess.run(cmd,capture_output=True,text=True,timeout=105)
            except subprocess.TimeoutExpired as exc:
                subprocess.run(["docker","rm","-f",label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
                raise InfrastructureError("outer Docker timeout") from exc
            if p.returncode:
                raise InfrastructureError(p.stderr[-900:] or f"grader exit {p.returncode}")
            try:
                return json.loads(p.stdout)
            except ValueError as exc:
                raise InfrastructureError("bad grader receipt") from exc

    def certify(self):
        result=self.grade(self.gold)
        checks=result["checks"]
        if result["code"] != 0 or not checks or not all(checks.values()):
            raise InfrastructureError(f"reference check failed for {self.task_id}: {result['detail'][-700:]}")
        self.expected=tuple(sorted(checks))

    def verify(self, files):
        if not self.expected:
            raise InfrastructureError("task must be reference-certified before inference")
        result=self.grade(files)
        passed=result["code"]==0 and result["checks"]==dict.fromkeys(self.expected,True)
        feedback={"status":result["code"],"checks":result["checks"],"detail":result["detail"]}
        if result["code"]==124:
            # Do not permanently falsify timing failures.
            return False,stable_json(feedback),False
        return passed,stable_json(feedback),True

def fixtures(snapshot, rev, tracks, image):
    root=Path(snapshot).resolve()
    def git(*cmd):
        return subprocess.check_output(["git","-C",str(root),*cmd],text=True).strip()
    if git("rev-parse","HEAD")!=rev or git("status","--porcelain","--untracked-files=all"):
        raise ValueError("use a clean checkout of the pinned Polyglot revision")
    tasks=[]
    for lang in tracks:
        for ex in sorted((root/lang/"exercises/practice").glob("*")):
            cfg=ex/".meta/config.json"
            docs=sorted((ex/".docs").glob("instructions*.md"))
            if not cfg.is_file() or not docs:
                continue
            files=json.loads(cfg.read_text())["files"]
            base={n:read_file(ex,n) for n in files["solution"]}
            original={n:read_file(ex,n) for n in files["test"]}
            gold={}
            for name in files.get("example",[]):
                names=[n for n in base if Path(n).suffix==Path(name).suffix]
                if len(names)==1 and names[0] not in gold:
                    gold[names[0]]=read_file(ex,name)
            if set(base)!=set(gold) or not original:
                continue
            support={}
            if lang=="go":
                if not (ex/"go.mod").is_file():
                    continue
                support["go.mod"]=read_file(ex,"go.mod")
                for p in sorted(ex.glob("*.go")):
                    if p.name not in base and p.name not in original:
                        support[p.name]=read_file(ex,p.name)
            elif lang=="javascript":
                if not (ex/"babel.config.js").is_file():
                    continue
                support["babel.config.js"]=read_file(ex,"babel.config.js")
                if ex.name == "grep":
                    for name in ("data/iliad.txt", "data/midsummer-night.txt", "data/paradise-lost.txt"):
                        support[name] = read_file(ex, name)
                # Aider's public protocol enables all exercise tests.
                original={n:re.sub(r"\b(?:x(test|it|describe)|(test|it|describe)\.skip)(?=\s*\()",lambda m:m[1] or m[2],s)
                          for n,s in original.items()}
            if set(base) & (set(original)|set(support)):
                raise ValueError("editable path shadows verifier")
            tasks.append(Task(f"{lang}/{ex.name}",lang,"\n".join(p.read_text() for p in docs),base,original,support,gold,image))
    return tasks
