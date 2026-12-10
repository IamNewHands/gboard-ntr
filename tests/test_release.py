#!/usr/bin/env python3
"""发布链路契约：CI 换 dylib 后必须真的把包发出去，且正文 SHA 跟着换。"""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import publish_release  # noqa: E402
import swap_dylib  # noqa: E402

WORKFLOW = ROOT / ".github/workflows/build-dylib.yml"


def function_body(source: str, signature: str) -> str:
    lines = source.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(signature))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line[0].isspace():
            end = i
            break
    return "\n".join(lines[start:end])


class SwapContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "tools/swap_dylib.py").read_text(encoding="utf-8")

    def test_swaps_every_dylib_and_restores_exec_bit(self):
        body = function_body(self.source, "def main():")
        self.assertIn("find_dylibs(workdir)", body)
        self.assertIn("os.chmod(dst, 0o755)", body)

    def test_reuses_inject_packaging_helpers(self):
        # 两份实现漂移会让 CI 产物和本地产物权限/时间戳不一致。
        self.assertIn("from inject import", self.source)
        for name in ("repack", "strip_signatures", "unpack", "DYLIB_NAME"):
            self.assertIn(name, self.source)

    def test_refuses_when_no_dylib_inside(self):
        self.assertIn("这不是注入过的成品包", self.source)

    def test_verifies_dylib_bytes_after_repack(self):
        body = function_body(self.source, "def main():")
        self.assertLess(body.index("hashlib.sha256"), body.index("输出 %s"))
        self.assertIn("包内 dylib 哈希不符", body)


class PublishContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "tools/publish_release.py").read_text(encoding="utf-8")

    def test_refreshes_body_sha_and_size(self):
        sample = ("- 文件：x.ipa（34.31 MB）\n"
                  "- SHA-256：" + "a" * 64 + "\n")
        with mock.patch.object(publish_release, "gh",
                               return_value='{"body": %s}' % json.dumps(sample)):
            out = publish_release.refresh_body("v1.0", [], [("x.ipa", 35980398, "b" * 64)])
        self.assertIn("b" * 64, out)
        self.assertNotIn("a" * 64, out)

    def test_refreshes_each_asset_block_independently(self):
        """IPA 与 dylib 各有自己的 SHA 行，绝不能互相覆盖。"""
        sample = ("- 文件：gboard-ntr-1.0-unsigned.ipa（34.31 MB）\n"
                  "- SHA-256：" + "a" * 64 + "\n"
                  "- 文件：libgkx.dylib（0.06 MB）\n"
                  "- SHA-256：" + "c" * 64 + "\n")
        with mock.patch.object(publish_release, "gh",
                               return_value='{"body": %s}' % json.dumps(sample)):
            out = publish_release.refresh_body(
                "v1.0", [],
                [("gboard-ntr-1.0-unsigned.ipa", 35980398, "b" * 64),
                 ("libgkx.dylib", 61440, "d" * 64)])
        self.assertIn("b" * 64, out)
        self.assertIn("d" * 64, out)
        self.assertNotIn("a" * 64, out)
        self.assertNotIn("c" * 64, out)
        # 小文件走 KB，免得 dylib 显示成 0.06 MB。
        self.assertIn("（34.31 MB）", out)
        self.assertIn("（60.00 KB）", out)

    def test_placeholder_size_text_is_replaced_not_skipped(self):
        """正文模板留的是「（体积待 CI 出包后回填）」也要回填，不能因为不是数字就跳过。

        v1.3 就是这样发出去的：SHA 回填了、体积停在占位符上，页面上写着「待回填」。
        """
        sample = ("- 文件：x.ipa（体积待 CI 出包后回填）\n"
                  "- SHA-256：" + "a" * 64 + "\n"
                  "- 文件：libgkx.dylib（体积待 CI 出包后回填）\n"
                  "- SHA-256：" + "c" * 64 + "\n")
        with mock.patch.object(publish_release, "gh",
                               return_value='{"body": %s}' % json.dumps(sample)):
            out = publish_release.refresh_body(
                "v1.3", [],
                [("x.ipa", 36001959, "b" * 64), ("libgkx.dylib", 306128, "d" * 64)])
        self.assertIn("（34.33 MB）", out)
        self.assertIn("（298.95 KB）", out)
        self.assertNotIn("待回填", out)

    def test_asset_without_a_body_block_is_left_alone(self):
        """正文没写 dylib 那一块时不许凭空插入，也不许把它的哈希写进 IPA 那一块。"""
        sample = ("- 文件：x.ipa（34.31 MB）\n"
                  "- SHA-256：" + "a" * 64 + "\n")
        with mock.patch.object(publish_release, "gh",
                               return_value='{"body": %s}' % json.dumps(sample)):
            out = publish_release.refresh_body(
                "v1.0", [], [("x.ipa", 100, "b" * 64), ("libgkx.dylib", 61440, "d" * 64)])
        self.assertIn("b" * 64, out)
        self.assertNotIn("d" * 64, out)
        self.assertNotIn("libgkx.dylib", out)

    def test_upload_is_retried(self):
        # --clobber 先删后传，网络抖一下会留下空资产列表。
        self.assertIn("def upload_with_retry", self.source)
        self.assertIn("attempts", self.source)

    def test_published_at_is_reset_only_when_overwriting_in_place(self):
        # 新建版本时 published_at 天然就是这次的时间；只有 --in-place 就地覆盖旧 tag
        # 才需要「置草稿 -> 立刻发布」把时间拉回来，别让新版本白走一遍 404 窗口。
        body = function_body(self.source, "def main():")
        self.assertIn("if args.in_place:", body)
        inplace = body[body.index("if args.in_place:"):]
        self.assertLess(inplace.index('"--draft"'), inplace.index('"--draft=false"'))

    def test_size_mismatch_fails_closed(self):
        self.assertIn("资产大小不一致", self.source)

    def test_body_digest_falls_back_to_the_local_file(self):
        # 老版本 gh 不返回 digest；没有兜底就会把「待 CI 出包后填」原样留在正文里。
        body = function_body(self.source, "def main():")
        self.assertIn("local_sha256(path)", body)
        self.assertIn("def local_sha256(", self.source)


class WorkflowContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_native_action_regression_gates_build_and_release(self):
        self.assertIn("bash tests/native/run_tests.sh", self.text)
        self.assertLess(self.text.index("bash tests/native/run_tests.sh"),
                        self.text.index("- name: Build libgkx.dylib"))
        # 夹具修好后是真门禁（833c92c）：非阻断逃生门一旦回来，真实回归就会被静默放过。
        self.assertNotIn("continue-on-error: true", self.text)
        self.assertIn("needs: build", self.text)

    def test_publish_job_depends_on_build(self):
        self.assertIn("publish:", self.text)
        self.assertIn("needs: build", self.text)

    def test_publish_job_has_write_permission(self):
        publish = self.text.split("publish:", 1)[1]
        self.assertIn("contents: write", publish)

    def test_publish_job_runs_swap_and_publish(self):
        publish = self.text.split("publish:", 1)[1]
        self.assertIn("tools/swap_dylib.py", publish)
        self.assertIn("tools/publish_release.py", publish)
        self.assertIn("--refresh-sha", publish)

    def test_publish_job_ships_the_standalone_dylib_too(self):
        """装过补丁的人只换 dylib，不该被迫重下 34 MB 整包。"""
        publish = self.text.split("publish:", 1)[1]
        self.assertIn('--asset "dist/gboard-ntr-${RELEASE_VERSION}-unsigned.ipa"', publish)
        self.assertIn("--asset new/libgkx.dylib", publish)
        # dylib 必须先由 build job 上传成 artifact 才拿得到。
        self.assertIn("name: libgkx", self.text)
        self.assertIn("path: new", publish)

    def test_publish_job_swaps_nine_key_left_column_before_dylib(self):
        # 左列换序改的是 nib 字节，CI 不在原始包上重跑 inject，只能在成品包上补这一步；
        # 顺序不能反：dylib 里的中英键 ID 与 nib 里的 ID 必须同时到位。
        publish = self.text.split("publish:", 1)[1]
        self.assertIn("tools/nib_left_column.py", publish)
        self.assertLess(publish.index("tools/nib_left_column.py"),
                        publish.index("tools/swap_dylib.py"))

    def test_publish_job_downloads_the_pinned_base_release_ipa(self):
        # 底包是「换 dylib 的基底」，固定成 BASE_VERSION；本次要发的版本号是
        # RELEASE_VERSION，两者不能混——混了就会拿上一版去发下一版。
        publish = self.text.split("publish:", 1)[1]
        self.assertIn('gh release download "v${BASE_VERSION}"', publish)
        self.assertIn('--pattern "gboard-ntr-${BASE_VERSION}-unsigned.ipa"', publish)

    def test_publish_job_opens_a_new_release_instead_of_overwriting(self):
        publish = self.text.split("publish:", 1)[1]
        self.assertIn('--version "${RELEASE_VERSION}"', publish)
        self.assertNotIn("--in-place", publish)


class VersionedReleaseContracts(unittest.TestCase):
    """每个版本一条 release：旧包一个字节都不动，回退就是回到上一条重装。"""

    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "tools/publish_release.py").read_text(encoding="utf-8")
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_asset_name_carries_the_new_version(self):
        self.assertEqual(
            publish_release.versioned_name("gboard-ntr-1.0-unsigned.ipa", "1.1"),
            "gboard-ntr-1.1-unsigned.ipa")
        # dylib 不分版本：装过旧版的人换的还是同一个文件名。
        self.assertEqual(publish_release.versioned_name("libgkx.dylib", "1.1"), "libgkx.dylib")

    def test_asset_name_without_a_version_refuses_to_guess(self):
        with self.assertRaises(SystemExit):
            publish_release.versioned_name("something.ipa", "1.1")

    def test_existing_tag_is_never_overwritten_by_a_new_version(self):
        create = function_body(self.source, "def create_release(")
        self.assertIn("tag_exists(tag, repo_args)", create)
        self.assertIn("--in-place", create)
        self.assertNotIn("--clobber", create)

    def test_clobber_is_reachable_only_through_in_place(self):
        body = function_body(self.source, "def main():")
        self.assertIn("if args.in_place:", body)
        self.assertIn("upload_with_retry(tag, path, repo_args)", body)
        # 新版本那条路必须显式关掉 clobber：同名资产上传失败才是防覆盖闸门。
        self.assertIn("upload_with_retry(tag, path, repo_args, clobber=False)", body)

    def test_version_and_in_place_are_mutually_exclusive(self):
        body = function_body(self.source, "def main():")
        self.assertIn("args.in_place and args.version", body)

    def test_release_notes_for_the_version_ship_with_the_repo(self):
        version = re.search(r"RELEASE_VERSION:\s*'([\d.]+)'", self.text).group(1)
        notes = ROOT / ("docs/aegis/work/2026-12-10-perf-review/release-body-%s.md" % version)
        self.assertTrue(notes.is_file(), "CI 会读 %s，缺了 publish job 直接失败" % notes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
