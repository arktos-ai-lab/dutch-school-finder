#!/usr/bin/env python3
"""
IndexNow from CI: submit the URLs whose sitemap entry is new or whose <lastmod> changed in this deploy.

  python indexnow_ci.py --old OLD_DIR --new NEW_DIR --host example.com --key KEY [--wait-live] [--max N] [--dry-run]

OLD_DIR and NEW_DIR each hold sitemap.xml (a urlset or a sitemap index; index entries are read from the same
directory by file name). OLD_DIR may be empty (first deploy: nothing is sent, so a CI run never floods the API;
the full first submission is done by hand with 05-websites/indexnow/submit.py in the library).
--wait-live polls https://HOST/sitemap.xml until it matches NEW_DIR/sitemap.xml (max 20 minutes), for Pages repos
whose deploy runs separately. Our own sitemaps only; no crawling, so robots.txt does not apply.
Never fails the build: exits 0 on any IndexNow error, after printing it. Copy of the library's
05-websites/indexnow/ tooling; keys are public by design (https://HOST/KEY.txt). Licence: Apache-2.0.
"""
import argparse
import json
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
UA = "Arktos AI Lab research (IndexNow submitter)"
ENDPOINT = "https://api.indexnow.org/indexnow"
BATCH = 10000
DELAY = 2.0


def read_map(d, name="sitemap.xml", host=""):
    p = Path(d) / name
    if not p.is_file():
        return {}
    root = ET.fromstring(p.read_bytes())
    out = {}
    if root.tag == NS + "sitemapindex":
        for s in root.iter(NS + "sitemap"):
            out.update(read_map(d, (s.findtext(NS + "loc") or "").strip().rsplit("/", 1)[-1], host))
        return out
    for u in root.iter(NS + "url"):
        loc = (u.findtext(NS + "loc") or "").strip()
        if loc.startswith(f"https://{host}/"):
            out[loc] = (u.findtext(NS + "lastmod") or "").strip()
    return out


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--host", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--wait-live", action="store_true")
    ap.add_argument("--max", type=int, default=0, help="smoke cap: at most this many URLs")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    old, new = read_map(a.old, host=a.host), read_map(a.new, host=a.host)
    if not old:
        print("indexnow: no old sitemap, nothing sent (first deploy)")
        return 0
    changed = [u for u, lm in new.items() if old.get(u) != lm]
    if a.max:
        changed = changed[:a.max]
    print(f"indexnow: {len(new)} URLs, {len(changed)} new or changed")
    if not changed or a.dry_run:
        return 0
    try:
        if a.wait_live:
            want = (Path(a.new) / "sitemap.xml").read_bytes().strip()
            for _ in range(40):
                if fetch(f"https://{a.host}/sitemap.xml?nocache={int(time.time())}").strip() == want:
                    break
                time.sleep(30)
            else:
                print("indexnow: new sitemap not live after 20 minutes, nothing sent")
                return 0
        if fetch(f"https://{a.host}/{a.key}.txt").decode("utf-8", "replace").strip() != a.key:
            print("indexnow: key file not live, nothing sent")
            return 0
        for i in range(0, len(changed), BATCH):
            part = changed[i:i + BATCH]
            body = json.dumps({"host": a.host, "key": a.key, "keyLocation": f"https://{a.host}/{a.key}.txt",
                               "urlList": part}).encode("utf-8")
            req = urllib.request.Request(ENDPOINT, data=body, method="POST", headers={
                "Content-Type": "application/json; charset=utf-8", "User-Agent": UA})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
            print(f"indexnow: POST {len(part)} URLs -> HTTP {code}", flush=True)
            time.sleep(DELAY)
    except Exception as e:                      # never fail the deploy over IndexNow
        print(f"indexnow: error {e!r}, nothing more sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
