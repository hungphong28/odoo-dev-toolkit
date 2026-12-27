"""QA aggregation without release or execution authority."""
import re
from qa_governance import evaluate

def build(acceptance, regression, delta_count, browser, candidate_manifest_sha256):
    gov = evaluate(acceptance)
    rows = regression.get("results")
    if (regression.get("status") != "PASS"
        or regression.get("missing") != []
        or not isinstance(rows, list)
        or type(regression.get("expected")) is not int
        or regression["expected"] != len(rows)
        or len(rows) != gov["regression_groups"]):
        raise ValueError("INVALID_REGRESSION_REPORT")
    names=set()
    count=0
    for row in rows:
        name=row.get("file")
        n=row.get("tests")
        if (not isinstance(name,str)
            or not name
            or name in names
            or row.get("status")!="PASS"
            or type(row.get("returncode")) is not int
            or row["returncode"]!=0
            or not re.fullmatch("[0-9a-f]{64}",row.get("log_sha256",""))
            or (n is not None and (type(n) is not int or n<=0))):
            raise ValueError("INVALID_REGRESSION_ROW")
        names.add(name)
        count+=n or 0
    if count!=gov["reported_regression_tests"]:
        raise ValueError("REGRESSION_COUNT_MISMATCH")
    if type(delta_count) is not int or delta_count<=0:
        raise ValueError("INVALID_DELTA_COUNT")
    if browser not in ("PASS","FAIL","BLOCKED"):
        raise ValueError("INVALID_BROWSER_STATUS")
    if not re.fullmatch("[0-9a-f]{64}",candidate_manifest_sha256):
        raise ValueError("INVALID_CANDIDATE_HASH")
    blockers=dict(gov["blockers"])
    if browser!="PASS":
        blockers["browser_synthetic"]=browser
    blockers["candidate_full_regression"]="PENDING"
    return dict(
        decision="BLOCKED",
        blockers=blockers,
        historical_regression=dict(groups=len(rows),reported_tests=count),
        historical_adapter_tests=gov["additional_adapter_tests"],
        targeted_delta_tests=delta_count,
        browser_synthetic=browser,
        candidate_manifest_sha256=candidate_manifest_sha256,
        release_authorized=False,
        execution_authorized=False,
        approval_inherited=False,
    )
