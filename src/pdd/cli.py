from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pdd.artifacts.receipts import write_receipt
from pdd.audit import audit_project
from pdd.decisions import DecisionError, execute, operations
from pdd.foundation import check_project, initialize, map_project
from pdd.generation.renderer import generate_docs
from pdd.index.sqlite_fts import build_index
from pdd.inventory.models import Inventory
from pdd.inventory.scanner import scan_repo
from pdd.resources import message
from pdd.review import coverage_receipt, grounding_receipt, regression_receipt
from pdd.rule_contract import check_instructions, check_rule, install_rule, rule_bytes, rule_contract
from pdd.safe_write import write_file


def _write_json(path: str | Path, payload: dict[str, object]) -> None:
    write_file(path, json.dumps(payload, indent=2).encode("utf-8"))


def _read_inventory(path: str | Path) -> Inventory:
    return Inventory.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def cmd_inventory(args: argparse.Namespace) -> int:
    inventory = scan_repo(args.repo)
    _write_json(args.out, inventory.to_dict())
    print(f"wrote {args.out}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    try:
        result = initialize(args.repo, plan=args.plan)
    except (OSError, ValueError) as error:
        print(f"pdd init: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return _unfinished(result) or 0


def _unfinished(result: dict[str, object]) -> int:
    if pending := result.get("to_recover"):
        print(message("error.recovery.pending", names=", ".join(pending)), file=sys.stderr)
    if "error" in result:
        print(message("error.recovery.incomplete", reason=result["error"]), file=sys.stderr)
    return 3 if pending or "error" in result else 0


def _written(command: str, inventory: Inventory, out: str, **shown: object) -> int:
    try:
        stats = generate_docs(inventory, out)
    except (OSError, ValueError) as error:
        print(f"pdd {command}: {error}", file=sys.stderr)
        return 2
    print(json.dumps({**shown, **stats}, indent=2))
    return _unfinished(stats)


def cmd_check(args: argparse.Namespace) -> int:
    result = check_project(args.repo)
    print(json.dumps(result, indent=2))
    return 0 if result["current"] else 1


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        result = audit_project(args.repo, args.branch)
    except (OSError, ValueError) as error:
        print(f"pdd audit: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


def cmd_rule(args: argparse.Namespace) -> int:
    checked = args.repo or args.file
    if (args.install and not args.repo) or (args.imports and not args.file) or (checked and args.sha256):
        args.usage_error(message("error.rule.options"))
    if checked:
        try:
            if args.file:
                result = check_instructions(args.file, imports=args.imports)
            else:
                result = install_rule(args.repo) if args.install else check_rule(args.repo)
        except (OSError, ValueError) as error:
            print(f"pdd rule: {error}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2))
        if args.install and (code := _unfinished(result)):
            return code
        return 0 if result["status"] == "regle_a_jour" else 1
    if args.sha256:
        print(rule_contract()["sha256"])
    elif args.json:
        print(json.dumps(rule_contract(), indent=2))
    else:
        sys.stdout.flush()
        sys.stdout.buffer.write(rule_bytes())
        sys.stdout.buffer.flush()
    return 0


def cmd_decision(args: argparse.Namespace) -> int:
    try:
        source = sys.stdin.buffer.read() if args.arguments == "-" else args.arguments
        try:
            arguments = json.loads(source)
        except (ValueError, RecursionError):
            raise DecisionError("invalid_json") from None
        print(json.dumps(execute(args.repo, args.operation, arguments), indent=2))
        return 0
    except DecisionError as error:
        print(json.dumps(error.payload(), indent=2))
        return 1


def cmd_map(args: argparse.Namespace) -> int:
    try:
        result = map_project(args.repo)
    except (OSError, ValueError) as error:
        print(f"pdd map: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return _unfinished(result)


def cmd_generate(args: argparse.Namespace) -> int:
    return _written("generate", _read_inventory(args.inventory), args.out)


def cmd_convert(args: argparse.Namespace) -> int:
    return _written("convert", scan_repo(args.repo), args.out, converted_from=args.docs)


def cmd_update(args: argparse.Namespace) -> int:
    return _written("update", scan_repo(args.repo), args.out, updated_from=args.docs)


def cmd_review(args: argparse.Namespace) -> int:
    inventory = _read_inventory(args.inventory)
    out = Path(args.out)
    source_map = Path(args.inventory).with_name("source-map.json")
    if not source_map.is_file():
        source_map = Path(args.docs).parent / ".pdd" / "source-map.json"
    write_receipt(out, "coverage", coverage_receipt(args.docs, inventory))
    write_receipt(out, "grounding", grounding_receipt(args.docs, source_map))
    write_receipt(out, "regression", regression_receipt(args.docs))
    print(f"wrote review receipts to {out}")
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    print(json.dumps(build_index(args.docs, args.out), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pdd")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--repo", required=True)
    init.add_argument("--plan", action="store_true")
    init.set_defaults(func=cmd_init)
    check = sub.add_parser("check")
    check.add_argument("--repo", required=True)
    check.set_defaults(func=cmd_check)
    audit = sub.add_parser("audit", help="inspect PDD navigation and rules at one branch without writes")
    audit.add_argument("--repo", required=True)
    audit.add_argument("--branch", default=".", help="repository-relative directory")
    audit.set_defaults(func=cmd_audit)
    rule = sub.add_parser("rule", help=message("help.rule"))
    output = rule.add_mutually_exclusive_group()
    output.add_argument("--sha256", action="store_true", help=message("help.rule.sha256"))
    output.add_argument("--json", action="store_true", help=message("help.rule.json"))
    target = rule.add_mutually_exclusive_group()
    target.add_argument("--repo", help=message("help.rule.repo"))
    target.add_argument("--file", help=message("help.rule.file"))
    rule.add_argument("--imports", action="store_true", help=message("help.rule.imports"))
    rule.add_argument("--install", action="store_true", help=message("help.rule.install"))
    rule.set_defaults(func=cmd_rule, usage_error=rule.error)
    decision = sub.add_parser("decision", help=message("help.decision"))
    decision.add_argument("operation", choices=list(operations()), help=message("help.decision.operation"))
    decision.add_argument("arguments", nargs="?", default="{}", help=message("help.decision.arguments"))
    decision.add_argument("--repo", required=True, help=message("help.decision.repo"))
    decision.set_defaults(func=cmd_decision)
    map_cmd = sub.add_parser("map")
    map_cmd.add_argument("--repo", required=True)
    map_cmd.set_defaults(func=cmd_map)
    inv = sub.add_parser("inventory")
    inv.add_argument("--repo", required=True)
    inv.add_argument("--out", required=True)
    inv.set_defaults(func=cmd_inventory)
    gen = sub.add_parser("generate")
    gen.add_argument("--inventory", required=True)
    gen.add_argument("--out", required=True)
    gen.set_defaults(func=cmd_generate)
    conv = sub.add_parser("convert")
    conv.add_argument("--docs", required=True)
    conv.add_argument("--repo", required=True)
    conv.add_argument("--out", required=True)
    conv.set_defaults(func=cmd_convert)
    upd = sub.add_parser("update")
    upd.add_argument("--repo", required=True)
    upd.add_argument("--docs", required=True)
    upd.add_argument("--out", required=True)
    upd.set_defaults(func=cmd_update)
    rev = sub.add_parser("review")
    rev.add_argument("--docs", required=True)
    rev.add_argument("--inventory", required=True)
    rev.add_argument("--out", required=True)
    rev.set_defaults(func=cmd_review)
    idx = sub.add_parser("index")
    idx.add_argument("--docs", required=True)
    idx.add_argument("--out", required=True)
    idx.set_defaults(func=cmd_index)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
