"""Restore verified build inputs or point a generated site at Backblaze photos."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import time
from urllib.parse import urlsplit, unquote, quote
from urllib.request import urlopen, Request

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = Path(__file__).with_name("photo-assets.json")
HOST = "earth-history-uvic.s3.us-west-004.backblazeb2.com"

def sha(b):
    return hashlib.sha256(b).hexdigest()

def safe(base, name):
    path = base/name
    if not name or Path(name).is_absolute() or ".." in Path(name).parts or path.resolve() != path:
        raise ValueError("Unexpected image path "+name)
    return path

def copy_bytes(path, url, digest, size):
    if path.is_file() and path.stat().st_size == size and sha(path.read_bytes()) == digest:
        return
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != HOST or not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("Invalid photographic release entry")
    for attempt in range(4):
        try:
            with urlopen(Request(url,headers={"User-Agent":"Static-Photo-Build/1"}), timeout=65) as response:
                if response.status != 200 or response.geturl() != url:
                    raise ValueError("Unexpected response for "+url)
                data = response.read(size+1)
            if len(data) != size or sha(data) != digest:
                raise ValueError("Unexpected photograph for "+url)
            if path.is_symlink():
                raise ValueError(path)
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_name("."+path.name+".b2-new")
            with tmp.open("xb") as fh:
                fh.write(data)
            os.replace(tmp,path)
            return
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2**attempt)

def hydrate(registry):
    def install(row):
        p=safe(ROOT,row["source"])
        if p.exists() and sha(p.read_bytes()) != row["sha256"]:
            raise ValueError("Preserving an edited local image at "+str(p))
        copy_bytes(p,row["url"],row["sha256"],row["bytes"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(install,registry["photos"]))
    print("Verified local photo inputs",len(registry["photos"]))

def publish(registry, root):
    root=root.resolve()
    if root == ROOT:
        raise ValueError("Publish into a staging directory outside the source checkout")
    if not root.is_dir():
        raise ValueError(root)
    base=registry["base"].rstrip("/")+"/"
    basepath=urlsplit(base).path.strip("/")
    routes={row["route"]:row for row in registry["photos"]}
    aliases={alias:key for key in routes for alias in {key,quote(key,safe="/"),base+key,base+quote(key,safe="/")}}
    escaped=sorted((re.escape(i) for i in aliases),key=len,reverse=True)
    matcher=re.compile(r'(?<![a-zA-Z0-9_./%:-])(?P<prefix>(?:\.\./)+|\./|/'+re.escape(basepath)+r'/|/)?(?P<asset>'+"|".join(escaped)+r')(?=$|[^a-zA-Z0-9_.%/-])')
    # Match bare filenames in nested articles only when their relative
    # resolution points to a registered photograph.
    attr=re.compile(r'''(\b(?:href|src|poster|content|data-src|data-full|data-thumb)\s*=\s*["'])([^"'?#<>]+)(?=["'?#])''',re.I)
    suffixes={".html",".htm",".css",".js",".json",".xml",".webmanifest",".shtml"}
    count=0
    def route(m):
        return routes[aliases[m["asset"]]]["url"]
    for parent,subdirs,names in os.walk(root):
        subdirs[:]=[s for s in subdirs if not s.startswith(".") and s not in ("node_modules","__pycache__","tools","scripts","tests")]
        for n in names:
            p=Path(parent)/n
            if p.suffix.lower() not in suffixes or p.is_symlink() or p==REGISTRY or p.name=="photo-assets.json":continue
            raw=p.read_bytes()
            if not any(k in raw.lower()for k in (b".jpg",b".jpeg",b".png",b".webp",b".avif")):continue
            try:s=raw.decode("utf-8")
            except UnicodeDecodeError:continue
            def relative(m):
                candidate=m[2]
                if candidate.startswith(("http:","https:","//","data:","#","/")):return m[0]
                target=posixpath.normpath(posixpath.join(p.parent.relative_to(root).as_posix(),unquote(candidate)))
                return m[1]+routes[target]["url"] if target in routes else m[0]
            out=matcher.sub(route,attr.sub(relative,s))
            if out!=s:p.write_bytes(out.encode());count+=1
    # Keep previously public URLs usable as web-size views. Full resolution
    # stays in Backblaze. Never overwrite an unrelated generated asset.
    def install(pair):
        relative,row=pair;p=safe(root,relative)
        if p.exists() and sha(p.read_bytes()) not in {row["sha256"],row["web_sha256"]}:
            raise ValueError("Different generated asset at "+str(p))
        copy_bytes(p,row["web_url"],row["web_sha256"],row["web_bytes"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=8)as ex:list(ex.map(install,routes.items()))
    print("Routed photographic references in",count,"files and verified",len(routes),"legacy URLs")

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("mode",choices=("hydrate","publish"));ap.add_argument("output",nargs="?",type=Path)
    args=ap.parse_args();reg=json.loads(REGISTRY.read_bytes())
    if args.mode=="hydrate":hydrate(reg)
    elif args.output:publish(reg,args.output)
    else:ap.error("publish needs the generated site directory")
