#!/usr/bin/env python3
"""把打包好的未签名 IPA 与单独的 libgkx.dylib 发布到 GitHub Release。

用法:
    python tools/publish_release.py --asset dist/gboard-ntr-1.1-unsigned.ipa \
        --asset out/libgkx.dylib --version 1.1
    python tools/publish_release.py --asset x.ipa --tag v1.0 --in-place   # 旧行为：就地覆盖
    python tools/publish_release.py --asset x.ipa --version 1.1 --notes-file notes.md
    python tools/publish_release.py --asset x.ipa --version 1.1 --refresh-sha

发布模型：**每个版本一条 release，旧版本原样保留。**
    默认按 --version 新建 tag（v<version>）与 release，资产名里带同一个版本号，
    例如 gboard-ntr-1.1-unsigned.ipa。旧 tag 的资产一个字节都不动，装出问题的
    人直接回退到上一条 release 重装即可。
    gh release upload 遇到同名资产会失败（不加 --clobber），这正好当作防覆盖闸门：
    想重发同一个版本号，必须显式传 --in-place。

    --in-place 是历史行为：就地覆盖已有 tag 的资产。gh release upload --clobber
    只换文件，published_at 会停在 tag 首次发布那天，所以这条路会补一步
    「置草稿 -> 立刻发布」把时间重置（约 1 秒的下载链接 404 窗口）。

    另一个坑：--clobber 会先删旧资产再传新的，网络抖一下就留下空资产列表。
    所以上传带重试，且最后一定读回校验大小与摘要。

    同时发布单独的 libgkx.dylib：已经装过本补丁的人不必重下 34 MB 的整包，
    只换 Frameworks 下那一个文件即可；换法见 README。

前置：gh 已登录且具备 repo 写权限。--in-place 要求 tag 与 release 已存在。
"""

import argparse
import hashlib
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


def versioned_name(name, version):
    """把资产名里的版本号换成 --version，例如 gboard-ntr-1.0-unsigned.ipa -> 1.1。

    只认「-<x.y>-unsigned.」这一种写法：仓库里所有产物都按它命名，改名规则
    写窄一点，宁可报错也不要悄悄发一个名字对不上的资产。
    """
    if not version:
        return name
    pattern = r"-\d+(?:\.\d+)*-unsigned\."
    if re.search(pattern, name):
        return re.sub(pattern, "-%s-unsigned." % version, name, count=1)
    if name.endswith(".dylib"):
        return name
    raise SystemExit("资产名里没有版本号，无法按 --version 改名: %s" % name)


def tag_exists(tag, repo_args):
    r = subprocess.run(["gh", "release", "view", tag, "--json", "tagName", *repo_args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0


def create_release(tag, title, notes_file, repo_args):
    """新建 tag + release；同名 tag 已存在时直接失败，绝不覆盖旧版本。"""
    if tag_exists(tag, repo_args):
        raise SystemExit("release %s 已存在；要重发同一版本号请显式传 --in-place" % tag)
    args = ["release", "create", tag, "--title", title, "--latest", *repo_args]
    args += ["--notes-file", notes_file] if notes_file else ["--notes", title]
    gh(*args)
    print("[1/4] 新建 release %s" % tag)


def upload_with_retry(tag, asset, repo_args, attempts=3, clobber=True):
    """--clobber 会先删后传；中断会留下空资产列表，重跑即可恢复。"""
    last = ""
    flags = ["--clobber"] if clobber else []
    for i in range(1, attempts + 1):
        r = subprocess.run(["gh", "release", "upload", tag, asset, *flags, *repo_args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return
        last = (r.stderr or r.stdout or "").strip()
        sys.stderr.write("[upload %d/%d 失败] %s\n" % (i, attempts, last.splitlines()[-1] if last else "?"))
        if i < attempts:
            time.sleep(3 * i)
    raise SystemExit("上传失败（已重试 %d 次）: %s" % (attempts, last))


def local_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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
            # 括号里可能是真数字（重发旧版本），也可能是模板留下的「体积待 CI 出包后回填」；
            # 两种都要换成本次产物的真实体积，否则页面上会一直写着「待回填」。
            new_line = re.sub(r"（[^）]*）", "（%s）" % _human_size(size), line, count=1)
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
    ap = argparse.ArgumentParser(description="把 IPA 与 dylib 发成一条带版本号的 Release")
    ap.add_argument("--asset", required=True, action="append",
                    help="本地产物路径，可重复。第一个是 IPA，第二个通常是 libgkx.dylib")
    ap.add_argument("--version", default=None,
                    help="新版本号（如 1.1）：新建 tag v<version>，资产名跟着改名")
    ap.add_argument("--tag", default=None,
                    help="显式指定 tag；省略时由 --version 推出 v<version>，都没给则用 %s" % DEFAULT_TAG)
    ap.add_argument("--in-place", action="store_true",
                    help="历史行为：覆盖已有 tag 的资产（会重置 published_at）")
    ap.add_argument("--name", default=None,
                    help="首个资产的资产名，默认沿用本地文件名（其余资产一律用本地文件名）")
    ap.add_argument("--repo", default=None, help="owner/repo，默认取当前仓库")
    ap.add_argument("--notes-file", default=None, help="可选：用该文件作为 release 正文")
    ap.add_argument("--refresh-sha", action="store_true",
                    help="把正文里的体积与 SHA-256 改成本次产物")
    ap.add_argument("--skip-upload", action="store_true",
                    help="跳过上传，只刷新时间与正文（用于已手工传过的情况）")
    args = ap.parse_args()

    tag = args.tag or ("v%s" % args.version if args.version else DEFAULT_TAG)
    if args.in_place and args.version and not args.tag:
        raise SystemExit("--in-place 与 --version 不能同时用：要么发新版本，要么覆盖旧版本")

    # 资产名里的版本号跟着 --version 走，旧 tag 的资产因此永远不会被同名覆盖。
    planned = []
    for index, path in enumerate(args.asset):
        if not os.path.isfile(path):
            raise SystemExit("找不到资产文件: %s" % path)
        name = (args.name if index == 0 and args.name else os.path.basename(path))
        name = versioned_name(name, args.version)
        planned.append((path, name, os.path.getsize(path)))
    repo_args = ["--repo", args.repo] if args.repo else []

    # 1. 发新版本（默认）或覆盖旧版本（--in-place）
    if args.in_place:
        if args.skip_upload:
            print("[1/4] 跳过上传（--skip-upload）")
        else:
            for path, name, _size in planned:
                upload_with_retry(tag, path, repo_args)
                print("[1/4] 已覆盖上传 %s -> release %s" % (name, tag))
    else:
        create_release(tag, "Gboard-NTR %s" % (args.version or tag.lstrip("v")),
                       args.notes_file, repo_args)
        if args.skip_upload:
            print("[1/4] 跳过上传（--skip-upload）")
        else:
            for path, name, _size in planned:
                # 新 release 里没有同名资产，不该带 --clobber：留着它等于把
                # 「绝不覆盖」这条规矩交回给调用者的记性。
                upload_with_retry(tag, path, repo_args, clobber=False)
                print("[1/4] 已上传 %s -> release %s" % (name, tag))

    # 2. 读回远端摘要，供正文刷新与最终校验使用
    info = json.loads(gh("release", "view", tag,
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
        # 老版本 gh 不返回 digest；正文回填不能因此静默跳过，退回本地算一遍。
        digest = digest or local_sha256(path)
        verified.append((name, size, digest))

    # 3. 改正文（可选）。新版本发布时正文已由 --notes-file 带进来，这里只补体积/哈希；
    #    只有 --in-place 才需要「置草稿 -> 立刻发布」把 published_at 拉到现在。
    if args.notes_file and args.in_place:
        # 新版本发布时正文已经在 create_release 里带上了，不必再写一遍。
        gh("release", "edit", tag, "--notes-file", args.notes_file, *repo_args)
        print("[2/4] 正文已用 %s 覆盖" % args.notes_file)
    # 注意这里是独立的 if：正文模板里的体积与 SHA-256 是占位符，必须先写正文、
    # 再按远端真实摘要回填，两者不能二选一。
    if args.refresh_sha and any(d for _n, _s, d in verified):
        new_body = refresh_body(tag, repo_args, verified)
        if new_body:
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
                f.write(new_body)
                tmp = f.name
            gh("release", "edit", tag, "--notes-file", tmp, *repo_args)
            os.unlink(tmp)
            print("[2/4] 正文体积/SHA-256 已刷新")
        else:
            print("[2/4] 正文无需刷新")
    else:
        print("[2/4] 正文未改动")

    if args.in_place:
        gh("release", "edit", tag, "--draft", *repo_args)
        gh("release", "edit", tag, "--draft=false", *repo_args)

    # 4. 最终读回
    info = json.loads(gh("release", "view", tag,
                         "--json", "publishedAt,isDraft,assets", *repo_args))
    remote = {a.get("name"): a for a in info.get("assets", [])}
    print("[3/4] published_at=%s draft=%s" % (info.get("publishedAt"), info.get("isDraft")))
    for name, size, digest in verified:
        hit = remote.get(name) or {}
        print("      资产 %s %d bytes" % (name, hit.get("size", size)))
        print("      sha256=%s" % (hit.get("digest") or digest))
    print("[4/4] 下载: https://github.com/%s/releases/download/%s/<资产名>"
          % (args.repo or "<owner/repo>", tag))


if __name__ == "__main__":
    main()
