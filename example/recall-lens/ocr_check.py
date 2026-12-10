"""Cross-check population fields from actual PDF pixels using OCR."""
from pathlib import Path
import re
from rapidocr import EngineType, LangRec, RapidOCR
from engine import index, ROOT
import json

if __name__=="__main__":
    reader=RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads":2,
                            "Rec.lang_type":LangRec.EN,"Rec.engine_type":EngineType.ONNXRUNTIME})
    outputs=[]
    for report in index()["versions"]:
        path=ROOT/"knowledge"/report["image"]
        result=reader(str(path))
        for text,box,score in zip(result.txts,result.boxes,result.scores):
            digits=re.findall(r"\b\d[\d,]*\b",text)
            x=(report["bbox"][0]+report["bbox"][2])*1.55/2
            y=(report["bbox"][1]+report["bbox"][3])*1.55/2
            covers=min(box[:,0])-3<=x<=max(box[:,0])+3 and min(box[:,1])-3<=y<=max(box[:,1])+3
            if covers and str(report["population"]) in [d.replace(",","") for d in digits] and score>=.75:
                outputs.append(dict(file=report["source"],image=report["image"],population=report["population"],
                                    text=text,box=box.tolist(),confidence=float(score)))
                break
    evidence=ROOT/"evidence"
    evidence.mkdir(exist_ok=True)
    (evidence/"ocr.json").write_text(json.dumps(outputs,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"OCR corroborated {len(outputs)} of {len(index()['versions'])} source pages")
    raise SystemExit(len(outputs) != len(index()["versions"]))
