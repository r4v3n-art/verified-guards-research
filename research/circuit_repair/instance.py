"""Generate a public instance, solve a proposed scope, or independently replay a result."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from circuit import Circuit, generate
from justification import justify_scope
from repair import repair
from table_circuit import TableCircuit, generate_table
from verify import counterexample, replay_guard


def load(data):
    kind = TableCircuit if "spec_hex" in data else Circuit
    return kind(**data)


def check(c, result):
    if result["digest"] != c.digest():
        return False
    scope = result["scope"]
    if scope is not None and any(type(i) is not int or not 0 <= i < len(c.gates) for i in scope):
        return False
    if result["status"] == "equivalent":
        patch = {int(i): op for i, op in result["patch"].items()}
        return (scope is None or set(patch) <= set(scope)) and counterexample(c, patch) is None
    if result["status"] == "infeasible":
        guard = result["guard"]
        allowed = set(range(len(c.gates))) if scope is None else set(scope)
        return allowed.isdisjoint(guard) and replay_guard(c, guard, result["certificate_rows"])
    return False


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="cmd", required=True)
    g = cmds.add_parser("generate")
    for name in ("width", "budget", "seed"):
        g.add_argument(name, type=int)
    g.add_argument("--table-depth", type=int, default=0)
    s = cmds.add_parser("solve")
    s.add_argument("file", type=Path)
    s.add_argument("--scope", nargs="*", type=int, help="editable gate indices; omit for unrestricted")
    s.add_argument("--initial", type=int, default=24)
    s.add_argument("--batch", type=int, default=0)
    s.add_argument("--minimize-guard", action="store_true", help="try removing redundant locks before replay")
    j = cmds.add_parser("justify", help="extract a guard from wrong rows of a public truth table")
    j.add_argument("file", type=Path)
    j.add_argument("--scope", nargs="*", type=int, required=True)
    j.add_argument("--method", choices=["all", "trace", "joint", "combined"], default="all")
    j.add_argument("--rows", type=int, help="row budget for trace or joint methods, default 16")
    k = cmds.add_parser("check")
    k.add_argument("file", type=Path)
    k.add_argument("result", type=Path)
    args = p.parse_args()
    if args.cmd == "generate":
        c, _ = (generate_table(args.width, args.budget, args.seed, args.table_depth)
                if args.table_depth else generate(args.width, args.budget, args.seed))
        print(json.dumps(asdict(c)))
        return
    circuit = load(json.loads(args.file.read_text()))
    if args.cmd == "check":
        if not check(circuit, json.loads(args.result.read_text())):
            raise SystemExit("replay rejected")
        print("replay passed")
    elif args.cmd == "justify":
        if not isinstance(circuit, TableCircuit):
            p.error("one-row justification currently supports public truth tables")
        if any(not 0 <= i < len(circuit.gates) for i in args.scope):
            p.error("scope contains an unknown gate")
        if args.method == "all":
            if args.rows is not None:
                p.error("for a bounded trace scan, select --method trace")
            result = justify_scope(circuit, set(args.scope))
        else:
            from multirow import sampled_guard
            budget = 16 if args.rows is None else args.rows
            if budget <= 0 or (args.method == "combined" and budget != 16):
                p.error("row limits must be positive and the combined method uses 16")
            result = sampled_guard(circuit, set(args.scope), args.method, budget)
        print(json.dumps(dict(digest=circuit.digest(), scope=args.scope, **result)))
    else:
        scope = None if args.scope is None else set(args.scope)
        print(json.dumps(dict(digest=circuit.digest(), scope=args.scope, **repair(circuit, scope, initial=args.initial, batch=args.batch, minimize_guard=args.minimize_guard))))


if __name__ == "__main__":
    main()
