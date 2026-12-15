#!/usr/bin/env python3
"""语言状态偏好直读 + 简体拼音默认九键的源码契约（不含真机行为）。

锁住三条：
    1. 只绕过 GKBPreferences 对三个语言状态键的进程内缓存：CurrentLanguage、
       EnabledLanguages、*_varaint（Gboard 原生拼写），其它键必须回落到原实现；
    2. 直读走 [GKBPreferences sharedInstance].userDefaults valueForKey:，不读 preferencesCache；
    3. 简体中文的 qwerty_zh_hans 变体映射成 nine_key_zh_hans，其它变体原样返回；
       两个 hook 在 gkx_init 与 viewWillAppear 各装一次（framework 晚加载也能补挂）。

Run exactly this file:
    python tests/test_pref_fresh.py
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "dylib/gkx.m"


def function_body(source, signature):
    start = source.index(signature)
    brace = source.index("{", start)
    depth = 0
    for i in range(brace, len(source)):
        ch = source[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise AssertionError("unbalanced braces for " + signature)


class PrefFreshContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding='utf-8')

    def test_only_three_language_state_keys_bypass_cache(self):
        body = function_body(self.source, "static BOOL GXKLangStateKey(NSString *key) {")
        self.assertIn("@\"CurrentLanguage\"", body)
        self.assertIn("@\"EnabledLanguages\"", body)
        self.assertIn('hasSuffix:@"_varaint"', body)
        self.assertIn("return NO", body)

    def test_other_keys_fall_back_to_original_implementation(self):
        body = function_body(self.source, "static id gxk_gkbPreferenceForKey(id self, SEL _cmd, NSString *key) {")
        self.assertIn("if (GXKLangStateKey(key))", body)
        self.assertIn("return gOrigGKBPreferenceForKey(self, _cmd, key);", body)

    def test_bypass_reads_shared_user_defaults_not_the_cache(self):
        body = function_body(self.source, "static id gxk_gkbPreferenceForKey(id self, SEL _cmd, NSString *key) {")
        self.assertIn('NSSelectorFromString(@"sharedInstance")', body)
        self.assertIn('NSSelectorFromString(@"userDefaults")', body)
        self.assertIn('NSSelectorFromString(@"valueForKey:")', body)
        self.assertNotIn("preferencesCache", body)

    def test_simplified_pinyin_qwerty_is_mapped_to_nine_key(self):
        body = function_body(self.source, "static id gxk_enabledKeyboardVariantForLanguage(id self, SEL _cmd, id language) {")
        self.assertIn('isEqualToString:@"qwerty_zh_hans"', body)
        self.assertIn('return @"nine_key_zh_hans";', body)
        self.assertIn("return variant;", body)

    def test_hook_installer_saves_original_imps_and_handles_missing_classes(self):
        body = function_body(self.source, "static void GXKInstallGboardLanguageStateHooks(void) {")
        self.assertIn("if (installed) return;", body)
        self.assertIn("if (!prefs || !langMgr) return;", body)
        self.assertIn('class_getClassMethod(prefs, NSSelectorFromString(@"preferenceForKey:"))', body)
        self.assertIn('class_getInstanceMethod(langMgr, NSSelectorFromString(@"enabledKeyboardVariantForLanguage:"))', body)
        self.assertIn("gOrigGKBPreferenceForKey = (id (*)(id, SEL, NSString *))method_getImplementation(mPref);", body)
        self.assertIn("gOrigEnabledKeyboardVariant = (id (*)(id, SEL, id))method_getImplementation(mVariant);", body)

    def test_hooks_installed_in_init_and_view_will_appear(self):
        init = self.source[self.source.index("static void gkx_init(void) {"):]
        self.assertIn("GXKInstallGboardLanguageStateHooks();", init)
        appear = function_body(self.source, "static void gkx_viewWillAppear(id self, SEL _cmd, BOOL animated) {")
        self.assertIn("GXKInstallGboardLanguageStateHooks();", appear)


if __name__ == '__main__':
    unittest.main(verbosity=2)