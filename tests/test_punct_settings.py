#!/usr/bin/env python3
"""「标点长按弹层」符号表与配色的静态契约。

本机没有 clang，真机行为靠 GitHub Actions 编译后再验；这里锁住几条硬约束：
默认表与旧版一致、个数越界有界、跨进程只走 App Group、符号表没变不重建格子、
配色跟键盘皮肤而不是系统外观、编辑器走全屏 modal、设置行按 key 认不被常用语行吞掉。
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "dylib" / "gkx.m"
POPUP = ROOT / "dylib" / "punct_popup.h"

DEFAULT_SYMBOLS = ["，", "。", "？", "！", "、", "；", "：", "…", "“", "”"]


def function_body(source: str, signature: str) -> str:
    """Locate a definition, skipping earlier forward declarations of the same name."""
    search = 0
    while True:
        start = source.index(signature, search)
        brace = source.index("{", start)
        semi = source.find(";", start, brace)
        if semi == -1:
            break  # 找到了函数定义，不是前置声明。
        search = semi + 1
    depth = 0
    for index in range(brace, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[brace:index + 1]
    raise AssertionError("unbalanced braces after " + signature)


class PunctSettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.popup = POPUP.read_text(encoding="utf-8")

    def test_default_table_matches_the_old_build(self) -> None:
        # 没改过设置时弹层必须和旧版逐字一致，否则等于偷偷改了用户的手感。
        body = function_body(self.popup, "static NSArray<NSString *> *GXKPunctDefaultSymbols(void)")
        listed = body[body.index("@["):body.index("];")]
        for symbol in DEFAULT_SYMBOLS:
            self.assertIn('@"' + symbol + '"', listed)
        self.assertEqual(listed.count('@"'), len(DEFAULT_SYMBOLS))
        self.assertIn("GXK_PUNCT_MAX_SYMBOLS  10", self.popup)

    def test_count_is_clamped(self) -> None:
        body = function_body(self.popup,
                             "static NSInteger GXKPunctSymbolCountForPage(GXKPunctPage page)")
        self.assertIn("integerForKey:GXKPunctCountKey(page)", body)
        # 没设过或写了非正数：回退全显示（旧行为）；超过上限：截到上限。
        self.assertIn("n = GXK_PUNCT_MAX_SYMBOLS", body)
        self.assertIn("if (n > GXK_PUNCT_MAX_SYMBOLS)", body)

    def test_page_is_told_apart_by_the_actual_native_layout(self) -> None:
        # 两页真机日志中的 id_p 相同；它只定位键，实际 layout 才决定独立配置。
        reader = function_body(self.popup, "static NSString *GXKPunctKeyDefinitionID(UIView *key)")
        self.assertIn("softKeyDef", reader)
        self.assertIn("@selector(id_p)", reader)
        self.assertIn(".id_p", reader)
        self.assertNotIn("description", reader)
        body = function_body(self.popup, "static GXKPunctPage GXKPunctPageForKey(UIView *key)")
        self.assertIn("GXKNineKeyPageForView(key)", body)
        self.assertIn("GXKNineKeyPagePinyin", body)
        self.assertIn("GXKNineKeyPageDigit", body)
        self.assertIn("return GXKPunctPageUnknown", body)
        self.assertNotIn("GXKPunctKeyDefinitionID", body)
        self.assertNotIn("restorationIdentifier", body)
        self.assertNotIn("return gPunctPage", body)

    def test_digit_key_is_recognised_without_a_caption_or_identifier(self) -> None:
        body = function_body(self.popup, "static BOOL GXKPunctKeyMatches(UIView *key)")
        self.assertIn("GXKPunctKeyDefinitionID(key)", body)
        self.assertIn("GXK_PUNCT_KEY_DEF", body)
        self.assertIn("key.restorationIdentifier isEqualToString:GXK_PUNCT_KEY_IDENT", body)
        self.assertIn('@"softkey_9keys_punctuation_candidates"', self.popup)
        self.assertNotIn("GXKPunctKeyLabelText", self.popup)
        self.assertNotIn('rangeOfString:@"punctuation"', self.popup)
        find = function_body(self.popup, "static UIView *GXKPunctFindKey(UIView *root) {")
        self.assertIn("if (GXKPunctKeyMatches(v)) {", find)
        self.assertIn("GXKNineKeyBodyForKey(v, root)", find)
        self.assertIn("GXKKeyIsVisible(v, root)", find)
        update = function_body(self.popup, "static void GXKPunctPopupUpdate(UIViewController *vc) {")
        self.assertIn("GXKPunctGestureIsAttached(key, root)", update)

    def test_digit_gesture_uses_the_touch_receiving_collection_only_for_punctuation(self) -> None:
        # 数字 cell 不接触摸，不能只给内层 key 挂手势；也不能开启 cell 或吞掉普通数字。
        host = function_body(self.popup, "static UIView *GXKPunctGestureHostForKey(")
        self.assertIn("GXKPunctPagePinyin", host)
        self.assertIn("return key.userInteractionEnabled ? key : nil", host)
        self.assertIn("GKBSoftKeyCollectionView", host)
        self.assertIn("key.superview", host)
        self.assertIn("cursor != body", host)
        attach = function_body(self.popup, "static void GXKPunctAttach(")
        self.assertIn("[host addGestureRecognizer:gr]", attach)
        self.assertNotIn("[key addGestureRecognizer:gr]", attach)
        self.assertIn("gr.delegate = gPunctTarget", attach)
        self.assertIn("gr.delaysTouchesBegan = NO", attach)
        receive = function_body(self.popup, "- (BOOL)gestureRecognizer:")
        self.assertIn("[touch locationInView:key]", receive)
        self.assertIn("CGRectContainsPoint(key.bounds, point)", receive)
        self.assertIn("return accept", receive)
        live = function_body(self.popup, "static BOOL GXKPunctGestureIsAttached(")
        self.assertIn("gr.view == host", live)
        self.assertIn("[host.gestureRecognizers containsObject:gr]", live)
        self.assertIn("objc_getAssociatedObject(key, GXK_PUNCT_ASSOC_KEY) == gr", live)
        self.assertNotIn("userInteractionEnabled = YES", host + attach)

    def test_digit_page_does_not_share_symbol_page_identity_or_return(self) -> None:
        pages = (ROOT / "dylib" / "keyboard_page_identity.h").read_text(encoding="utf-8")
        symbol = (ROOT / "dylib" / "symbol_doubletap.h").read_text(encoding="utf-8")
        classifier = function_body(pages, "static GXKNineKeyPage GXKNineKeyPageForLayoutName(")
        self.assertIn('@"keyboard_body_pinyin_9key_digit"', classifier)
        self.assertIn('@"keyboard_body_pinyin_9key_symbol"', classifier)
        self.assertNotIn("containsString", classifier)
        create = function_body(pages, "static void GXKKeyboardHelperCreateView(")
        self.assertLess(create.index("gOrigKeyboardHelperCreateView(self, _cmd)"),
                        create.index('GXKKeyboardHelperObject(self, "_currentLayoutName")'))
        self.assertIn("NSHashTable weakObjectsHashTable", create)
        discard = function_body(pages, "static void GXKKeyboardHelperDiscardView(")
        self.assertLess(discard.index('GXKKeyboardHelperObject(self, "_view")'),
                        discard.index("gOrigKeyboardHelperDiscardView(self, _cmd)"))
        view_page = function_body(symbol, "static BOOL GXKSymbolViewIsOnSymbolPage(")
        self.assertIn("GXKNineKeyPageForView(view) == GXKNineKeyPageSymbol", view_page)
        self.assertNotIn("restorationIdentifier", view_page)
        for signature in ("static BOOL GXKSymbolShouldReturnToPrime(",
                          "static BOOL GXKZhSymbolShouldReturnToPrime("):
            gate = function_body(symbol, signature)
            self.assertIn("if (GXKNineKeyDigitPageActive() || GXKSymbolPageActive()) return NO;", gate)
        self.assertIn("gOrigZhSymbolShouldReturnToPrime(self, _cmd, key)", symbol)
        schedule = function_body(symbol, "static void GXKSymbolScheduleReturn(")
        self.assertIn("originBody == GXKSymbolHost()", schedule)
        self.assertIn("generation != gSymbolReturnGeneration", schedule)
        self.assertNotIn("gSymbolPairToken", schedule)
        self.assertIn("GXKSymbolInvalidatePageCache()", create)

    def test_digit_page_has_its_own_ascii_table(self) -> None:
        # 数字页那一格键帽印的是 ASCII ",.;"，弹全角中文标点会和键帽对不上，
        # 所以两页默认表必须不同：拼音页中文、数字页纯 ASCII。
        body = function_body(self.popup,
                             "static NSArray<NSString *> *GXKPunctDigitDefaultSymbols(void)")
        listed = body[body.index("@["):body.index("];")]
        self.assertEqual(listed.count('@"'), 10)
        for symbol in [",", ".", ";", ":", "?", "!", "~", "-", "_", "'"]:
            self.assertIn('@"' + symbol + '"', listed)
        for symbol in DEFAULT_SYMBOLS:
            self.assertNotIn('@"' + symbol + '"', listed)
        picker = function_body(self.popup,
                               "static NSArray<NSString *> *GXKPunctDefaultForPage(GXKPunctPage page)")
        self.assertIn("GXKPunctPageDigit ? GXKPunctDigitDefaultSymbols()", picker)

    def test_digit_page_single_tap_inserts_the_decimal_point(self) -> None:
        # 数字页那一格的单击必须上屏「.」而不是原生「,」；长按弹层是另一条路，两边互不影响。
        self.assertIn('#define GXK_PUNCT_DIGIT_TAP_TEXT @"."', self.popup)
        tap = function_body(self.popup, "- (void)onPunctTap:")
        # 拼音页单击保持原生「，」：这一条要先返回，不能走到上屏。
        self.assertLess(tap.index("GXKPunctPageForKey(key) != GXKPunctPageDigit"),
                        tap.index("insertText:GXK_PUNCT_DIGIT_TAP_TEXT"))
        self.assertIn("gPunctTapPreText", tap)
        self.assertIn("deleteBackward", tap)  # 原生抢先提交的那一个字符要先撤掉
        self.assertIn("GXK_PUNCT_DIGIT_TAP_TEXT", tap)
        install = function_body(self.popup, "static void GXKPunctAttachTap(UIView *key, UIView *host)")
        # 识别成功就取消原生触摸链，否则会变成「,」+「.」两个字符。
        self.assertIn("tap.cancelsTouchesInView = YES", install)
        self.assertIn("[host addGestureRecognizer:tap]", install)
        self.assertNotIn("[key addGestureRecognizer:tap]", install)
        self.assertIn("objc_setAssociatedObject(key, GXK_PUNCT_TAP_ASSOC_KEY", install)
        # 1.4 的闪退：单击与长按被 requireGestureRecognizerToFail: 绑成一条生命周期链。
        # 1.5 起两条识别器互不依赖，长按让路改由它自己记的印记承担。这条是硬约束，不再回来。
        self.assertNotIn("requireGestureRecognizerToFail:gPunctGesture", self.popup)
        self.assertNotIn("requireGestureRecognizerToFail:gPunct", self.popup)
        long_press = function_body(self.popup, "- (void)onPunctLongPress:")
        self.assertIn("gPunctLongPressFired = YES", long_press)
        self.assertLess(tap.index("if (gPunctLongPressFired)"),
                        tap.index("insertText:GXK_PUNCT_DIGIT_TAP_TEXT"))
        # 印记只在数字页这一格的按下瞬间复位，不能把上一次长按的印记带到下一击。
        impl = self.popup.index("@implementation GXKPunctTapTarget")
        tap_target = self.popup[impl:self.popup.index("- (void)onPunctTap:(UITapGestureRecognizer *)gr {",
                                                      impl)]
        self.assertIn("gPunctLongPressFired = NO", tap_target)
        detach_tap = function_body(self.popup, "static void GXKPunctDetachTap(void)")
        self.assertIn("removeGestureRecognizer:gPunctTapGesture", detach_tap)
        self.assertIn("gPunctTapGesture = nil", detach_tap)
        self.assertIn("objc_setAssociatedObject(gPunctKey, GXK_PUNCT_TAP_ASSOC_KEY, nil", detach_tap)
        detach = function_body(self.popup, "static void GXKPunctDetach(")
        # 先拆单击再拆长按：顺序本身也不能留「活着的识别器等已释放的那条」。
        self.assertLess(detach.index("GXKPunctDetachTap()"),
                        detach.index("removeGestureRecognizer:gPunctGesture"))
        # 只有数字页挂单击识别器；拼音页（中英键那一页）保持 1.3 的手势集合，只有长按。
        sync = function_body(self.popup, "static void GXKPunctSyncTap(UIView *key, UIView *root)")
        self.assertIn("GXKPunctDetachTap()", sync)
        self.assertIn("GXKPunctAttachTap(key, host)", sync)
        self.assertLess(sync.index("GXKPunctPageForKey(key) != GXKPunctPageDigit"),
                        sync.index("GXKPunctAttachTap(key, host)"))
        # 布局快路径要把被原生摘掉的单击识别器补回来，否则会悄悄退回原来的「,」。
        update = function_body(self.popup, "static void GXKPunctPopupUpdate(UIViewController *vc) {")
        self.assertIn("GXKPunctSyncTap(key, root)", update)

    def test_the_two_pages_never_share_settings_keys(self) -> None:
        # 改数字页不能动到拼音页，反之亦然：两页的键名必须完全不相交。
        symbols_key = function_body(self.popup,
                                    "static NSString *GXKPunctSymbolsKey(GXKPunctPage page)")
        count_key = function_body(self.popup,
                                  "static NSString *GXKPunctCountKey(GXKPunctPage page)")
        self.assertIn("GXKPunctPageDigit ? GXK_PUNCT_DIGIT_SYMBOLS_KEY : GXK_PUNCT_SYMBOLS_KEY",
                      symbols_key)
        self.assertIn("GXKPunctPageDigit ? GXK_PUNCT_DIGIT_COUNT_KEY : GXK_PUNCT_COUNT_KEY", count_key)
        self.assertIn('@"GXKPunctDigitSymbols"', self.popup)
        self.assertIn('@"GXKPunctDigitCount"', self.popup)
        # 复位只删本页两个键，不能顺手把另一页也清掉。
        reset = function_body(self.popup, "static void GXKPunctResetSettings(GXKPunctPage page)")
        self.assertIn("removeObjectForKey:GXKPunctSymbolsKey(page)", reset)
        self.assertIn("removeObjectForKey:GXKPunctCountKey(page)", reset)

    def test_settings_live_in_app_group(self) -> None:
        defaults = function_body(self.popup, "static NSUserDefaults *GXKPunctDefaults(void)")
        self.assertIn("initWithSuiteName:GXKGroup", defaults)
        save = function_body(self.popup, "static void GXKPunctSaveSettings(")
        self.assertIn("forKey:GXKPunctSymbolsKey(page)", save)
        self.assertIn("forKey:GXKPunctCountKey(page)", save)
        self.assertIn("synchronize", save)  # 主 App 写、键盘读，必须立刻可见。
        reset = function_body(self.popup, "static void GXKPunctResetSettings(")
        self.assertIn("removeObjectForKey:GXKPunctSymbolsKey(page)", reset)
        self.assertIn("removeObjectForKey:GXKPunctCountKey(page)", reset)

    def test_candidates_reuse_identity_until_content_changes(self) -> None:
        # 调用方靠指针比较决定要不要重建格子，所以内容没变就不能换对象。
        body = function_body(self.popup,
                             "static NSArray<NSString *> *GXKPunctCandidatesForPage(GXKPunctPage page)")
        self.assertIn("CACurrentMediaTime", body)
        self.assertIn("0.5", body)
        self.assertIn("isEqualToArray", body)

    def test_cells_are_rebuilt_only_when_the_table_changes(self) -> None:
        body = function_body(self.popup, "static void GXKPunctSyncCells(")
        self.assertIn("items == gPunctSymbolsInUse", body)
        self.assertIn("removeFromSuperview", body)
        build = function_body(self.popup, "static void GXKPunctBuildPanelIfNeeded(void)")
        self.assertLess(build.index("GXKPunctRefreshTheme()"), build.index("GXKPunctSyncCells("))
        self.assertIn("GXKPunctApplyTheme()", build)
        # 弹层是自家视图，不能被工具条当成原生遮挡物。
        self.assertIn("GXKToolbarOwnViewRegister(panel)", build)

    def test_colors_follow_the_keyboard_skin_not_the_system(self) -> None:
        theme = function_body(self.popup, "static void GXKPunctRefreshTheme(void)")
        self.assertIn("GXKPhraseSkinColor(", theme)
        self.assertIn("GXKPhrasePrefersDark(", theme)
        self.assertIn("GXKToolbarTextStyle(", theme)
        apply = function_body(self.popup, "static void GXKPunctApplyTheme(void)")
        self.assertIn("GXKPunctPanelColor()", apply)
        self.assertIn("GXKPunctTextColor()", apply)
        highlight = function_body(self.popup, "static UIColor *GXKPunctHighlightColor(void)")
        self.assertIn("gPunctDark ? 1.0 : 0.0", highlight)
        self.assertIn("0.14", highlight)
        # 皮肤可以和系统深浅模式不一致，弹层不许读系统外观。
        self.assertNotIn("userInterfaceStyle", self.popup)
        self.assertNotIn("UIUserInterfaceStyle", self.popup)

    def test_editor_is_presented_not_pushed(self) -> None:
        body = function_body(self.source, "static void GXKPresentPunctEditor(")
        self.assertIn("UIModalPresentationFullScreen", body)
        self.assertNotIn("pushViewController", body)
        # 行标题带格数，改完就地刷新（按页取标题，两行各刷各的）。
        self.assertIn("GXKPunctRowTitle(page)", body)

    def test_row_is_recognised_by_key_only(self) -> None:
        ours = function_body(self.source, "static BOOL GXKKeyIsOurs(NSString *key)")
        self.assertIn("GXKPunctRowKey", ours)
        punct = function_body(self.source, "static BOOL GXKIsPunctRowSelected(")
        # 判定函数按 key 参数比对，两页各传自己的 key；不能靠标题文字。
        self.assertIn("isEqualToString:rowKey", punct)
        self.assertIn("GXKPunctDigitRowKey", ours)
        phrases = function_body(self.source, "static BOOL GXKIsPhrasesRowSelected(")
        # 常用语行不能把标点弹层行一起吞掉。
        self.assertIn("[key isEqualToString:GXKPhrasesRowKey]", phrases)
        self.assertIn("if (key) return NO;", phrases)
        inject = function_body(self.source, "static void GXKInjectPhrasesRow(")
        self.assertIn("GXKPunctSettingsRow(", inject)
        self.assertIn("hasPunct", inject)
        self.assertIn("rows.count + 4", inject)  # 常用语 + 拼音页弹层 + 数字页弹层 + 诊断日志
        pick = function_body(self.source, "static void gxk_settingsPageDidSelect(")
        self.assertIn("GXKIsPunctRowSelected", pick)
        self.assertIn("GXKPresentPunctEditor(", pick)

    def test_editor_writes_back_on_every_change(self) -> None:
        editor = self.source[self.source.index("@implementation GXKPunctEditorController"):
                              self.source.index("@end", self.source.index("@implementation GXKPunctEditorController"))]
        self.assertIn("GXKPunctSaveSettings(self.page, self.symbols, self.count)", editor)
        self.assertIn("GXKPunctResetSettings(self.page)", editor)
        self.assertIn("canEditRowAtIndexPath", editor)
        self.assertIn("GXK_PUNCT_MAX_SYMBOLS", editor)


    def test_digit_tap_path_is_instrumented(self) -> None:
        # 1.6 诊断版：这条路径以前一行日志都没有，真机上「单击只出原生逗号」分不出
        # 是没收到触摸、被拒，还是收到了又走了退让分支。每条出口都要有各自的印记。
        impl = self.popup[self.popup.index("@implementation GXKPunctTapTarget"):]
        for reason in ('@"tap reject host', '@"tap reject not-attached"',
                       '@"tap reject outside', '@"tap reject page=', '@"tap accept'):
            self.assertIn(reason, impl)
        tap = function_body(self.popup, "- (void)onPunctTap:")
        self.assertIn('@"tap fire', tap)
        self.assertIn('@"tap skip page=', tap)
        self.assertIn('@"tap bail', tap)
        self.assertIn('@"tap digit', tap)
        install = function_body(self.popup, "static void GXKPunctAttachTap(UIView *key, UIView *host)")
        self.assertIn('@"tap attach', install)
        detach = function_body(self.popup, "static void GXKPunctDetachTap(void)")
        self.assertIn('@"tap detach', detach)


    def test_empty_document_context_does_not_reject_the_tap(self) -> None:
        """空输入框里 documentContextBeforeInput 返回 nil，这不是「判断不了」。

        1.6 真机日志（tap reject no-text）：空框里第一次点 123 页标点键被这条判据拒掉，
        原生的「,」照旧上屏；第二下起 pre 才有值、单击才上屏小数点——
        这正是用户报的「第一下出逗号，再点才出小数点」。nil 只能当空串，不能当拒绝。
        """
        impl = self.popup[self.popup.index("@implementation GXKPunctTapTarget"):]
        tap_target = impl[:impl.index("- (void)onPunctTap:")]
        self.assertIn('pre = @""', tap_target)
        self.assertNotIn('tap reject no-text', self.popup)
        # 长按那条路一直是这么归一化的，别只修一半。
        long_press = function_body(self.popup, "- (void)onPunctLongPress:")
        self.assertIn(': @""', long_press)


if __name__ == "__main__":
    unittest.main()
