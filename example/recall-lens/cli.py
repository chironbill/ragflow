"""Run a local evidence query or manage audited ontology links."""
import argparse,json
from engine import audit, candidates, collect, decide, index, shortlist
p=argparse.ArgumentParser()
sub=p.add_subparsers(dest="command",required=True)
ask=sub.add_parser("ask")
ask.add_argument("campaign")
ask.add_argument("--as-of",default="")
find=sub.add_parser("search")
find.add_argument("query")
sub.add_parser("candidates")
review=sub.add_parser("review")
review.add_argument("campaign")
review.add_argument("section")
review.add_argument("--reviewer",required=True)
review.add_argument("--revoke",action="store_true")
a=p.parse_args()
if a.command=="review":
    audit(a.campaign,a.section,a.reviewer,not a.revoke)
    print("OK")
else:
    result={"ask":lambda:decide(collect(a.campaign,a.as_of)),
            "search":lambda:shortlist(a.query),"candidates":lambda:candidates(index())}[a.command]()
    print(json.dumps(result,ensure_ascii=False,indent=2))
