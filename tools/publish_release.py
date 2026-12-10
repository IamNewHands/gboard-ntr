#!/usr/bin/env python3
"""把打包好的未签名 IPA 与单独的 libgkx.dylib 发布到 GitHub Release，并刷新发布时间。

用法:
    python tools/publish_release.py --asset dist/gboard-ntr-1.0-unsigned.ipa
    python tools/publish_release.py --asset dist/gboard-ntr-1.0-unsigned.ipa \
        --asset out/libgkx.dylib
    python tools/publish_release.py --asset x.ipa --tag v1.0 --notes-file notes.md
    python tools/publish_release.py --asset x.ipa --refresh-sha   # 正文里的 SHA/体积跟着换

为什么单独一个脚本：
    这个项目的发布惯例是「只保留一条 release、资产名固定、下载地址固定」，
    所以每次出包都是就地覆盖同一个资产，而不是新建 tag/release。
    但 gh release upload --clobber 只换文件，published_at 会一直停在 tag
    首次发布那天，Release 页面看起来像几周没更新。因此这里补一步
    「置草稿 -> 立刻发布」把 published_at 重置成本次时间（约 1 秒的
    下载链接 404 窗口，用户已接受）。

    另一个坑：--clobber 会先删旧资产再传新的，网络抖一下就留下空资产列表。
    所以上传带重试，且最后一定读回校验大小与摘要。

    同时发布单独的 libgkx.dylib：已经装过本补丁的人不必重下 34 MB 的整包，
    只换 Frameworks 下那一个文件即可；换法见 README。

前置：gh 已登录且具备 repo 写权限；release 与 tag 必须已存在。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

DEFAULT_TAG = "v1.0"


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        sys.stderr.write(r.stdout or "")
        sys.stderr.write(r.stderr or "")
        raise SystemExit("gh %s failed (exit %d)" % (" ".join(args), r.returncode))
    return r.stdout


def upload_with_retry(tag, asset, repo_args, attempts=3):
    """--clobber 会先删后传；中断会留下空资产列表，重跑即可恢复。"""
    last = ""
    for i in range(1, attempts + 1):
        r = subprocess.run(["gh", "release", "upload", tag, asset, "--clobber", *repo_args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return
        last = (r.stderr or r.stdout or "").strip()
        sys.stderr.write("[upload %d/%d 失败] %s\n" % (i, attempts, last.splitlines()[-1] if last else "?"))
        if i < attempts:
            time.sleep(3 * i)
    raise SystemExit("上传失败（已重试 %d 次）: %s" % (attempts, last))


def _human_size(size):
    if size >= 1048576:
        return "%.2f MB" % (size / 1048576.0)
    return "%.2f KB" % (size / 1024.0)


def refresh_body(tag, repo_args, assets):
    """把正文里每个资产块的体积与 SHA-256 都改成本次产物。

    assets: [(资产名, 字节数, sha256)]。正文里一个资产对应一组相邻的行：
        - 文件：<名字>（xx MB）
        - SHA-256：<64 hex>
    只改名字对得上的那一块，别的资产块与其余正文原样保留——避免把 dylib 的
    哈希写进 IPA 那一块（那会让用户校验失败却看不出原因）。
    """
    body = json.loads(gh("release", "view", tag, "--json", "body", *repo_args)).get("body") or ""
    if not body:
        return None
    lines = body.splitlines()
    changed = False
    for name, size, digest in assets:
        if not name or not digest:
            continue
        for i, line in enumerate(lines):
            if not line.startswith("- 文件："):
                continue
            if not line.split("：", 1)[1].startswith(name + "（"):
                continue
            new_line = re.sub(r"（[\d.]+ (?:MB|KB)）", "（%s）" % _human_size(size), line, count=1)
            if new_line != line:
                lines[i] = new_line
                changed = True
            # SHA-256 必须紧跟同一块；越过下一个「- 文件：」就不再往下找。
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("- 文件："):
                    break
                if lines[j].startswith("- SHA-256："):
                    new_sha = "- SHA-256：" + digest
                    if lines[j] != new_sha:
                        lines[j] = new_sha
                        changed = True
                    break
    if not changed:
        return None
    return "\n".join(lines) + ("\n" if body.endswith("\n") else "")


def main():
    ap = argparse.ArgumentParser(description="上传 IPA 与 dylib 到既有 Release 并刷新发布时间")
    ap.add_argument("--asset", required=True, action="append",
                    help="本地产物路径，可重复。第一个是 IPA，第二个通常是 libgkx.dylib")
    ap.add_argument("--tag", default=DEFAULT_TAG, help="目标 release tag，默认 %s" % DEFAULT_TAG)
    ap.add_argument("--name", default=None,
                    help="首个资产的资产名，默认沿用本地文件名（其余资产一律用本地文件名）")
    ap.add_argument("--repo", default=None, help="owner/repo，默认取当前仓库")
    ap.add_argument("--notes-file", default=None, help="可选：用该文件覆盖 release 正文")
    ap.add_argument("--refresh-sha", action="store_true",
                    help="把正文里的体积与 SHA-256 改成本次产物")
    ap.add_argument("--skip-upload", action="store_true",
                    help="跳过上传，只刷新时间与正文（用于已手工传过的情况）")
    args = ap.parse_args()

    # 资产名固定，下载地址因此固定；首个资产允许用 --name 覆盖（保持旧用法）。
    planned = []
    for index, path in enumerate(args.asset):
        if not os.path.isfile(path):
            raise SystemExit("找不到资产文件: %s" % path)
        name = (args.name if index == 0 and args.name else os.path.basename(path))
        planned.append((path, name, os.path.getsize(path)))
    repo_args = ["--repo", args.repo] if args.repo else []

    # 1. 覆盖上传
    if args.skip_upload:
        print("[1/4] 跳过上传（--skip-upload）")
    else:
        for path, name, _size in planned:
            upload_with_retry(args.tag, path, repo_args)
            print("[1/4] 已上传 %s -> release %s" % (name, args.tag))

    # 2. 读回远端摘要，供正文刷新与最终校验使用
    info = json.loads(gh("release", "view", args.tag,
                         "--json", "publishedAt,assets,body", *repo_args))
    remote = {a.get("name"): a for a in info.get("assets", [])}
    verified = []
    for path, name, size in planned:
        hit = remote.get(name)
        if not hit:
            raise SystemExit("release 里找不到资产 %s（上传可能中断，重跑本脚本即可）" % name)
        got_size = hit.get("size")
        if got_size != size:
            raise SystemExit("资产大小不一致: %s 远端 %s / 本地 %s" % (name, got_size, size))
        digest_full = hit.get("digest") or ""
        digest = digest_full.split(":", 1)[1] if digest_full.startswith("sha256:") else ""
        verified.append((name, size, digest))

    # 3. 改正文（可选）+ 置草稿再发布，让 published_at 跟随本次出包时间
    if args.notes_file:
        gh("release", "edit", args.tag, "--notes-file", args.notes_file, *repo_args)
        print("[2/4] 正文已用 %s 覆盖" % args.notes_file)
    elif args.refresh_sha and any(d for _n, _s, d in verified):
        new_body = refresh_body(args.tag, repo_args, verified)
        if new_body:
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
                f.write(new_body)
                tmp = f.name
            gh("release", "edit", args.tag, "--notes-file", tmp, *repo_args)
            os.unlink(tmp)
            print("[2/4] 正文体积/SHA-256 已刷新")
        else:
            print("[2/4] 正文无需刷新")
    else:
        print("[2/4] 正文未改动")

    gh("release", "edit", args.tag, "--draft", *repo_args)
    gh("release", "edit", args.tag, "--draft=false", *repo_args)

    # 4. 最终读回
    info = json.loads(gh("release", "view", args.tag,
                         "--json", "publishedAt,isDraft,assets", *repo_args))
    remote = {a.get("name"): a for a in info.get("assets", [])}
    print("[3/4] published_at=%s draft=%s" % (info.get("publishedAt"), info.get("isDraft")))
    for name, size, _digest in verified:
        hit = remote.get(name) or {}
        print("      资产 %s %d bytes" % (name, hit.get("size", size)))
        print("      sha256=%s" % (hit.get("digest") or "(该 gh 版本未返回 digest)"))
    print("[4/4] 下载: https://github.com/%s/releases/latest/download/<资产名>"
          % (args.repo or "<owner/repo>"))


if __name__ == "__main__":
    main()
