"""Capture official Nexent conversation pages from completed real Web runs."""
import argparse
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",required=True)
    p.add_argument("--evidence",type=Path,required=True)
    a=p.parse_args()
    u=urlsplit(a.base)
    if u.scheme!="https" and not (u.scheme=="http" and u.hostname in {"127.0.0.1","localhost","::1"}):
        p.error("远程工作台必须使用HTTPS，本机可用回环HTTP。")
    report=json.loads((a.evidence/"acceptance.json").read_text(encoding="utf8"))
    if report.get("scope")!="Official Nexent Web northbound gateway" or report.get("passed")!=4:
        raise ValueError("需要已经通过的四组官方工作台记录")
    email=os.environ["RECALL_NEXENT_EMAIL"]
    password=os.environ["RECALL_NEXENT_PASSWORD"]
    base=a.base.rstrip("/")
    with sync_playwright() as api:
        browser=api.chromium.launch(channel="chrome")
        try:
            c=browser.new_context(viewport={"width":1440,"height":1050},locale="zh-CN",color_scheme="dark")
            login=c.request.post(base+"/api/user/signin",data={"email":email,"password":password},
                                 max_redirects=0)
            if not login.ok:
                raise RuntimeError(f"Nexent browser login returned HTTP {login.status}")
            user=login.json()["data"]["user"]
            c.add_init_script("localStorage.setItem('user_info', "+json.dumps(json.dumps(user)) +
                              "); localStorage.setItem('theme','dark');")
            page=c.new_page()
            for case in report["cases"]:
                cid=str(case.get("conversation_id") or "")
                if not cid.isascii() or not cid.isdigit():
                    raise RuntimeError("工作台记录未提供对话编号，请从真实会话页面截图。")
                page.goto(base+"/zh/newchat?conversation_id="+cid,wait_until="domcontentloaded")
                page.get_by_text(case["question"],exact=True).first.wait_for(timeout=45000)
                anchor=case["answer"].splitlines()[0]
                page.get_by_text(anchor,exact=False).first.wait_for(timeout=45000)
                dialog=page.get_by_role("dialog").first
                try:
                    dialog.wait_for(state="visible",timeout=2000)
                except BrowserTimeout:
                    pass
                else:
                    page.keyboard.press("Escape")
                    dialog.wait_for(state="hidden",timeout=6000)
                code=page.get_by_text("Executed code",exact=True).first
                if code.is_visible():
                    code.click()
                calls=page.get_by_text(re.compile(r"\d+ tool calls?$")).first
                if calls.is_visible():
                    calls.click()
                page.evaluate("document.fonts.ready")
                page.screenshot(path=a.evidence/(case["case"]+".png"),full_page=True,animations="disabled")
        finally:
            browser.close()


if __name__=="__main__":
    main()
