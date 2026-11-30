"""Make mutated variants of the dataset. See mutation/README.md.

    python -m mutation tasks --variants variant-1 variant-2 variant-3
    python -m mutation check variant-1 education/case2
    python -m mutation build variant-1 education/case2
    python -m mutation status
"""
import argparse
import json
import logging
import sys

from . import validate
from .build import build_variant, summary
from .case import VARIANTS_DIR, WORK_DIR, case_names, load_case
from .tasks import coverage_problems, load_proposals, load_task, screen, write_task


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m mutation", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("tasks", help="Write task.json, the targets, for each case and variant")
    p.add_argument("--variants", nargs="+", required=True)
    p.add_argument("--case", action="append", help="Only this case (<domain>/<case>); repeatable")
    p.add_argument("--rate", type=float, default=0.10, help="Share of eligible cells to target (default 0.10)")
    p = sub.add_parser("check", help="Report what the mechanical checks reject in a proposals.json")
    p.add_argument("variant")
    p.add_argument("case")
    p = sub.add_parser("build", help="Validate proposals with Codex and write the variant")
    p.add_argument("variant")
    p.add_argument("cases", nargs="+")
    p.add_argument("--model", help="Codex model (default: the one in ~/.codex/config.toml)")
    sub.add_parser("status", help="Progress per variant and case")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.command == "tasks":
        for name in args.case or case_names():
            case = load_case(name)
            for variant in args.variants:
                path = write_task(case, variant, args.rate)
                print(f"{path.relative_to(WORK_DIR.parents[1])}: {len(load_task(variant, name)['targets'])} targets")
    elif args.command == "check":
        case = load_case(args.case)
        task, proposals = load_task(args.variant, args.case), load_proposals(args.variant, args.case)
        _, rejected = screen(case, proposals)
        problems = coverage_problems(task, proposals)
        for m in rejected:
            problems += [f"mutation {m['id']} (targets {', '.join(m['targets'])}): {p}" for p in m["problems"]]
        print("\n".join(problems) if problems else
              f"ok: {len(proposals['mutations'])} mutations, {len(proposals.get('declined', []))} declined")
        return 1 if problems else 0
    elif args.command == "build":
        validator = validate.Validator(args.model)
        for name in args.cases:
            build_variant(args.variant, name, validator)
    elif args.command == "status":
        built = {str(p.parent.relative_to(VARIANTS_DIR)) for p in VARIANTS_DIR.glob("*/*/case*/mutations.json")}
        for task in sorted(WORK_DIR.glob("*/*/case*/task.json")):
            key = str(task.parent.relative_to(WORK_DIR))
            state = "built" if key in built else \
                "proposed" if (task.parent / "proposals.json").exists() else "waiting"
            print(f"{key}: {state}")
        print(json.dumps(summary(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
