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
        return (self.instructions + "\n\nReplace each listed solution file in full, independently "
            "of all prior proposals. Files not listed cannot be edited. Output exactly "
            '{"files":{"path":"full source", ...}} with all listed paths. Do not use patches.\n'
            + stable_json(self.starter))

    def parse(self, obj):
        if not isinstance(obj,dict) or set(obj)!={"files"}:
            raise ValueError("expected files object")
        f=obj["files"]
        if not isinstance(f,dict) or set(f)!=set(self.starter) or not all(isinstance(x,str) for x in f.values()):
            raise ValueError("provide full source for exactly the editable paths")
        for src in f.values():
            if "\x00" in src or len(src.encode("utf-8"))>128_000:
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
                 "--ulimit","fsize=8388608:8388608",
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
                # Aider's public protocol enables all exercise tests.
                original={n:re.sub(r"\b(?:x(test|it|describe)|(test|it|describe)\.skip)(?=\s*\()",lambda m:m[1] or m[2],s)
                          for n,s in original.items()}
            if set(base) & (set(original)|set(support)):
                raise ValueError("editable path shadows verifier")
            tasks.append(Task(f"{lang}/{ex.name}",lang,"\n".join(p.read_text() for p in docs),base,original,support,gold,image))
    return tasks
