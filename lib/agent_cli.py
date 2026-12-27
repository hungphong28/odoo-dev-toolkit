"""Local planning, recovery, and explicitly approved synthetic subscription QA."""
import argparse
import json
from agent_recovery_package import create
from task_continuity import TaskStore
from odoo_runtime_evidence import plan_from_source


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    recovery = sub.add_parser('recovery')
    recovery.add_argument('--store', required=True)
    recovery.add_argument('--revision', required=True, type=int)
    recovery.add_argument('--output', required=True)
    plan = sub.add_parser('plan')
    plan.add_argument('--source', required=True)
    plan.add_argument('--tag', action='append', required=True)
    plan.add_argument('--risk', required=True)
    plan.add_argument('--size', required=True)
    live = sub.add_parser('synthetic-live')
    live.add_argument('action', choices=('plan','offline','approve','run','status'))
    live.add_argument('--root', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'synthetic-live':
            from agent_subscription_live import dispatch
            result=dispatch(args.root,args.action)
            print(json.dumps(result,sort_keys=True))
            return int(args.action=="run" and result.get("synthetic_acceptance") is not True)
        result = (create(TaskStore(args.store), args.revision, args.output)
                  if args.command == 'recovery' else
                  plan_from_source(args.source, args.tag, args.risk, args.size))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f'{type(exc).__name__}: {exc}\n')
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
