"""Local planning, recovery, and explicitly approved synthetic subscription QA."""
import argparse
import json
import sqlite3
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
    output = sub.add_parser('output', help='Record/query local, private command evidence')
    actions=output.add_subparsers(dest='output_action',required=True)
    for action in ('record','search'):
        item=actions.add_parser(action)
        for key in ('store','project','task','commit'):
            item.add_argument('--'+key,required=True)
        item.add_argument('--max-bytes',type=int,default=2048 if action=='record' else 4096)
        if action=='record':
            from output_evidence import KINDS
            item.add_argument('--log',required=True)
            item.add_argument('--exit-code',type=int,required=True)
            item.add_argument('--kind',choices=KINDS,default='generic')
        else:
            item.add_argument('--query',required=True)
            item.add_argument('--limit',type=int,default=12)
    skill = sub.add_parser("skill",help="Load one selected skill locally")
    skill.add_argument("--tag",action="append",default=[])
    skill.add_argument("--risk",required=True)
    skill.add_argument("--name",required=True)
    skill.add_argument("--max-bytes",type=int,default=8192)
    args = parser.parse_args(argv)
    try:
        if args.command == 'skill':
            from skill_router import read_selected
            print(json.dumps(read_selected(args.tag,args.risk,args.name,args.max_bytes),ensure_ascii=False,separators=(',',':')))
            return 0
        if args.command == 'output':
            from output_evidence import record, search
            common=(args.store,args.project,args.task,args.commit)
            if args.output_action=='record':
                result=record(*common,args.log,args.exit_code,args.kind,args.max_bytes)
            else:
                result=search(*common,args.query,args.max_bytes,args.limit)
            print(json.dumps(result,ensure_ascii=False,separators=(',',':')))
            return args.exit_code if args.output_action=='record' else 0
        if args.command == 'synthetic-live':
            from agent_subscription_live import dispatch
            result=dispatch(args.root,args.action)
            print(json.dumps(result,sort_keys=True))
            return int(args.action=="run" and result.get("synthetic_acceptance") is not True)
        result = (create(TaskStore(args.store), args.revision, args.output)
                  if args.command == 'recovery' else
                  plan_from_source(args.source, args.tag, args.risk, args.size))
    except sqlite3.Error:
        parser.exit(1,"EVIDENCE_DATABASE_ERROR\n")
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f'{type(exc).__name__}: {exc}\n')
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
