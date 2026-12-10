#!/usr/bin/env python3
"""App Group 运行时解析契约。

背景：App Group 字符串按 team 唯一分配，别人的描述文件不会授权 group.zunbengege.top。
签名工具只改 entitlements，改不动 inject.py 已注入的原生字符串，于是容器返回 nil、
Gboard 原生代码抛异常、启动即闪退。所以 dylib 必须在运行时从自己的签名里读出实际授权的
group，并把所有 group.* 查询重定向过去。

Run: python -B tests/test_app_group.py
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DY = ROOT / "dylib"
SOURCE = (DY / "gkx.m").read_text(encoding="utf-8")


def function_body(source: str, signature: str) -> str:
    """按缩进截取函数体（从签名行到下一个顶格行）。"""
    lines = source.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(signature))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line[0].isspace():
            end = i
            break
    return "\n".join(lines[start:end])


def definition_body(source: str, signature: str) -> str:
    """只取定义（带 `{` 的那行），跳过前面的前置声明。"""
    body = function_body(source, signature + " {")
    return body


class RuntimeResolutionTest(unittest.TestCase):
    def test_group_is_resolved_from_the_process_entitlement(self):
        body = function_body(SOURCE, "static NSArray<NSString *> *GXKEntitledAppGroups(")
        self.assertIn("SecTaskCreateFromSelf", body)
        self.assertIn("SecTaskCopyValueForEntitlement", body)
        self.assertIn("com.apple.security.application-groups", body)
        # 必须在运行时取值，不能只信编译期常量。
        self.assertNotIn("group.zunbengege.top", body)

    def test_security_framework_is_loaded_without_a_linker_flag(self):
        """CI 与 tests/native 都没有 -framework Security，符号只能 dlsym 取。"""
        body = function_body(SOURCE, "static NSArray<NSString *> *GXKEntitledAppGroups(")
        self.assertIn("dlsym(RTLD_DEFAULT", body)
        self.assertIn("dlopen(", body)
        self.assertIn("Security.framework", body)
        self.assertIn("#import <dlfcn.h>", SOURCE)

    def test_resolution_requires_a_group_whose_container_actually_resolves(self):
        """只看 entitlement 不够：拿得到名字但容器为 nil 的 group 一样会闪退。"""
        body = function_body(SOURCE, "static NSString *GXKResolvedAppGroup(")
        self.assertIn("GXKContainerURLForGroup(", body)
        self.assertIn("GXKEntitledAppGroups()", body)
        self.assertIn("GXKBundledAppGroup", body)
        # 遍历候选，不能只试第一个。
        self.assertIn("for (NSString *group in candidates)", body)

    def test_bundled_value_is_only_a_fallback(self):
        self.assertIn('static NSString *const GXKBundledAppGroup = @"group.zunbengege.top";', SOURCE)
        body = function_body(SOURCE, "static NSString *GXKResolvedAppGroup(")
        self.assertIn("if (!gResolvedAppGroup) gResolvedAppGroup = GXKBundledAppGroup;", body)
        # 兜底值必须排在签名授权之后才轮到。
        self.assertLess(body.index("GXKEntitledAppGroups()"),
                        body.index("addObject:GXKBundledAppGroup"))

    def test_resolution_installs_the_redirect_first(self):
        """没装重定向就拿不到原实现，会把「探不到容器」误判成「没有可用 group」并永久缓存。"""
        body = function_body(SOURCE, "static NSString *GXKResolvedAppGroup(")
        self.assertLess(body.index("GXKInstallAppGroupRedirect();"),
                        body.index("GXKContainerURLForGroup("))

    def test_result_is_cached_once(self):
        body = function_body(SOURCE, "static NSString *GXKResolvedAppGroup(")
        self.assertIn("static BOOL tried = NO;", body)
        self.assertIn("if (tried) return gResolvedAppGroup;", body)
        # 置位必须在安装之前：安装流程若回头问 group，不能二次进入解析。
        self.assertLess(body.index("tried = YES;"),
                        body.index("GXKInstallAppGroupRedirect();"))


class RedirectTest(unittest.TestCase):
    def test_every_group_read_goes_through_the_macro(self):
        self.assertIn("#define GXKGroup GXKResolvedAppGroup()", SOURCE)
        # 编译期常量不允许再直接充当 group 名。
        self.assertNotIn('static NSString *const GXKGroup =', SOURCE)
        for name in ("gkx.m", "punct_diag.h", "punct_popup.h"):
            text = (DY / name).read_text(encoding="utf-8")
            for match in re.finditer(r"initWithSuiteName:(\w+)", text):
                self.assertEqual(match.group(1), "GXKGroup", f"{name}: {match.group(0)}")

    def test_redirect_only_touches_group_identifiers(self):
        body = function_body(SOURCE, "static NSString *GXKRedirectAppGroup(")
        self.assertIn('hasPrefix:@"group."', body)
        # 普通 suite 名必须原样放行，不能把别的域也拽进同一个容器。
        self.assertIn("return ident;", body)

    def test_container_lookup_is_swizzled_to_the_resolved_group(self):
        body = function_body(SOURCE, "static NSURL *gxk_containerURL(")
        self.assertIn("gOrigContainerURL(self, _cmd, GXKRedirectAppGroup(group))", body)
        install = definition_body(SOURCE, "static void GXKInstallAppGroupRedirect(void)")
        self.assertIn("containerURLForSecurityApplicationGroupIdentifier:", install)
        self.assertIn("method_getImplementation", install)
        self.assertIn("method_setImplementation", install)

    def test_user_defaults_suites_are_swizzled(self):
        install = definition_body(SOURCE, "static void GXKInstallAppGroupRedirect(void)")
        for selector in ("initWithSuiteName:", "addSuiteNamed:"):
            self.assertIn(f"@selector({selector})", install)
        # init 家族返回 +1：原实现与替换实现必须按同一约定声明，否则 ARC 会过释放。
        self.assertIn("__attribute__((ns_returns_retained))", SOURCE)
        self.assertIn("ns_returns_retained))", SOURCE)

    def test_install_is_idempotent_and_never_re_enters(self):
        install = definition_body(SOURCE, "static void GXKInstallAppGroupRedirect(void)")
        self.assertIn("static BOOL installed = NO;", install)
        self.assertIn("if (installed) return;", install)
        self.assertIn("installed = YES;", install)
        # 解析阶段必须走原实现，否则会自己调自己。
        probe = function_body(SOURCE, "static NSURL *GXKContainerURLForGroup(")
        self.assertIn("gOrigContainerURL(", probe)
        self.assertNotIn("containerURLForSecurityApplicationGroupIdentifier:group", probe)


class InitOrderTest(unittest.TestCase):
    def test_redirect_is_installed_before_any_group_read(self):
        """词库部署、常用语、标点配置、诊断开关都走 GXKGroup，必须先装重定向。"""
        init = function_body(SOURCE, "static void gkx_init(void) {")
        self.assertIn("GXKInstallAppGroupRedirect();", init)
        self.assertLess(init.index("GXKInstallAppGroupRedirect();"),
                        init.index("GXK_LOG("))

    def test_constructor_still_runs_under_the_native_fixture_guard(self):
        self.assertIn("#ifndef GXK_ACTION_DISPLAY_TESTING", SOURCE)
        self.assertIn("__attribute__((constructor))", SOURCE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
