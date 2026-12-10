"""Re-fetch the catalog for provenance checks without modifying archived evidence."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent


def check(item):
    name, url = item
    local = (ROOT / "data/raw" / name).read_bytes()
    result = {"file": name, "url": url, "archived_sha256": hashlib.sha256(local).hexdigest()}
    try:
        with urlopen(Request(url, headers={"User-Agent": "RecallLens/1.0 public-data-verification"}),
                     timeout=50) as response:
            data = response.read()
        result["remote_sha256"] = hashlib.sha256(data).hexdigest()
        result["status"] = "identical" if data == local else "changed"
        if name.endswith(".json") and json.loads(data) == json.loads(local):
            result["status"] = "equivalent_json" if data != local else "identical"
    except (OSError, ValueError) as error:
        result.update(status="unavailable", error=str(error))
    return result


if __name__ == "__main__":
    catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf8"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(check, catalog.items()))
    report = {"checked_utc": datetime.now(timezone.utc).isoformat(), "assets": results}
    (ROOT / "evidence/source-check.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    for result in results:
        print(result["status"],result["file"])
    raise SystemExit(any(row["status"] not in {"identical","equivalent_json"} for row in results))
