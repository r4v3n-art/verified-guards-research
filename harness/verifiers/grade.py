"""Trusted container entry point. Translate three public test runners to named passes."""
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

def main():
    lang, *tests = sys.argv[1:]
    log = Path("/tmp/log")
    result = Path("/tmp/result")
    cmds = {
        "python":["python3","-m","pytest","-q","--tb=short","-p","no:cacheprovider",
                  "--junitxml="+str(result),*tests],
        "javascript":["/tools/node_modules/.bin/jest","--config","{}","--runInBand",
                      "--no-cache","--json","--outputFile="+str(result),"--runTestsByPath",*tests],
        "go":["go","test","-json","-count=1","-timeout=20s","."],
    }
    # Never fetch dependencies during a verification.
    os.environ.update(HOME="/tmp",GOCACHE="/tmp/go-cache",GOPATH="/tmp/go",
                      GOPROXY="off",GOSUMDB="off",GOFLAGS="-mod=readonly",
                      PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1",
                      PYTHONHASHSEED="0", NODE_PATH="/tools/node_modules")
    with log.open("wb") as out:
        try:
            rc = subprocess.run(cmds[lang], stdout=out,stderr=out,timeout=70).returncode
        except subprocess.TimeoutExpired:
            rc = 124
    blob=log.read_bytes()
    rows={}
    if lang=="python" and result.exists():
        for t in ET.parse(result).iter("testcase"):
            key=t.get("classname","")+"::"+t.get("name","")
            rows[key] = not any(t.find(x) is not None for x in ("failure","error","skipped"))
    elif lang=="javascript" and result.exists():
        for suite in json.loads(result.read_bytes())["testResults"]:
            for t in suite["assertionResults"]:
                rows[t["fullName"]]=t["status"]=="passed"
    elif lang=="go":
        for line in blob.splitlines():
            try:
                e=json.loads(line)
                if e.get("Test") and e.get("Action") in ("pass","fail","skip"):
                    rows[e["Test"]]=e["Action"]=="pass"
            except (ValueError,AttributeError):
                continue
    detail=blob[-2600:].decode(errors="replace")
    # Canonicalize Go's dynamic timing metadata and pytest timing footer.
    detail=re.sub(r'"Time":"[^"]*"','"Time":"<time>"',detail)
    detail=re.sub(r'\d+(?:\.\d+)?s\b','<time>',detail)
    print(json.dumps({"code":rc,"checks":rows,"detail":detail if rc else ""}, sort_keys=True))

if __name__=="__main__":
    main()
