"""Bundle the Nexent agent configuration and its independent Skill ZIPs."""
import io,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
with zipfile.ZipFile(ROOT/"nexent/recall-lens-agent.zip","w",zipfile.ZIP_DEFLATED) as bundle:
    bundle.write(ROOT/"nexent/agent.json","agent.json")
    for skill in sorted((ROOT/"skills").glob("*/SKILL.md")):
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w",zipfile.ZIP_DEFLATED) as archive:
            archive.write(skill,"SKILL.md")
        bundle.writestr(f"skills/{skill.parent.name}.zip",buffer.getvalue())
