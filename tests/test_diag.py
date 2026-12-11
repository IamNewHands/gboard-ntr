#!/usr/bin/env python3
"""诊断开关的源码契约：默认不可见，开关在主 App 设置里。

两条硬约束：
1. 换行/动作键上不再挂任何诊断长按——那套探针（symbol_probe.h）整份删掉，
   但符号页识别本身是生产逻辑，必须留在 symbol_doubletap.h 里。
2. 标点诊断 HUD 只有主 App「设置 → 诊断日志」打开时才建视图、才写环形缓冲；
   关着时屏幕上完全看不见，键盘侧也不付任何成本。
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DY = ROOT / "dylib"


def function_body(source: str, signature: str) -> str:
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


class DiagSwitchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = (DY / "gkx.m").read_text(encoding="utf-8")
        cls.diag = (DY / "punct_diag.h").read_text(encoding="utf-8")
        cls.symbol = (DY / "symbol_doubletap.h").read_text(encoding="utf-8")

    def test_symbol_probe_is_gone(self) -> None:
        # 探针整份删除：文件不在，源码里也不再有调用点。
        self.assertFalse((DY / "symbol_probe.h").exists())
        for path in DY.glob("*.h"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("GXKProbe", text, path.name)
        self.assertNotIn("symbol_probe.h", self.source)
        self.assertNotIn("GXKProbe", self.source)

    def test_symbol_page_lookup_survived_the_probe(self) -> None:
        # 符号页判定是生产路径（shouldReturnToPrimeOnKey: 靠它），不能随探针一起消失。
        body = function_body(self.symbol, "static UIView *GXKSymbolFindHost(")
        self.assertIn("GXKNineKeyVisibleBodyForPage(root, GXKNineKeyPageSymbol)", body)
        self.assertNotIn("restorationIdentifier", body)
        host = function_body(self.symbol, "static UIView *GXKSymbolHost(")
        self.assertIn("GXKSymbolFindHost(", host)

    def test_hud_is_off_unless_enabled(self) -> None:
        enabled = function_body(self.diag, "static BOOL GXKPunctDiagEnabled(")
        self.assertIn("initWithSuiteName:GXKGroup", enabled)
        self.assertIn('@"GXKDiagLogEnabled"', enabled)
        # 三处入口都要先问开关：写日志、刷 HUD、挂 HUD。
        log = function_body(self.diag, "static void GXKPunctDiagLog(")
        self.assertIn("GXKPunctDiagEnabled()", log)
        self.assertLess(log.index("GXKPunctDiagEnabled()"), log.index("initWithFormat"))
        hud = function_body(self.diag, "static void GXKPunctDiagHud(")
        self.assertIn("GXKPunctDiagEnabled()", hud)
        attach = function_body(self.diag, "static void GXKPunctDiagAttachHud(")
        self.assertIn("GXKPunctDiagEnabled()", attach)
        self.assertIn("removeFromSuperview", attach)
        self.assertLess(attach.index("GXKPunctDiagEnabled()"), attach.index("UILabel alloc"))

    def test_disabling_the_switch_also_frees_the_ring(self) -> None:
        """关掉开关不只是「不再写」，还要把已经攒下的缓冲放掉。

        关着时 GXKPunctDiagLog 只是提前 return，gDiagRing 里的字符串仍被强引用，
        最长可达 GXK_DIAG_BUDGET_CHARS（2M 字符）。键盘扩展预算只有 30–50MB，
        关掉诊断后白占这份内存没有理由。
        """
        attach = function_body(self.diag, "static void GXKPunctDiagAttachHud(")
        off = attach[:attach.index("gDiagRoot = root;")]
        self.assertIn("gDiagRing = nil;", off)
        self.assertIn("gDiagChars = 0;", off)
        self.assertIn("gDiagFindLast = nil;", off)
        # 必须排在开关判定之后、建 HUD 之前：关着才清，开着不能把正在看的日志清掉。
        self.assertLess(off.index("GXKPunctDiagEnabled()"), off.index("gDiagRing = nil;"))

    def test_toggle_updates_the_row_without_reloading_the_page(self) -> None:
        """点一下就要看到新状态：不重载任何格子，直接改 descriptor 与屏幕上的文字。

        上一版用 reloadItemsAtIndexPaths: 刷这一格，真机上点完仍是旧字——reload 会拿
        一份可能陈旧的 descriptor 重新配置 cell，把刚写进去的标题盖回去。
        """
        toggle = function_body(self.source, "static void GXKToggleDiagLog(")
        self.assertNotIn("reloadData", toggle)
        self.assertNotIn("reloadItemsAtIndexPaths:", toggle)
        # 行对象和屏幕上的 cell 未必是同一个，两条路都要写标题。
        self.assertIn("GXKRetitleDiagRows(", toggle)
        self.assertIn("GXKRelabelDiagViews(", toggle)
        self.assertIn("cellForItemAtIndexPath:", toggle)
        # 点完要有即时反馈：设置行没有开关控件，只有标题变化容易被当成没反应。
        self.assertIn("GXKShowToastInView(", toggle)
        self.assertLess(toggle.index("setBool:enabled forKey:"), toggle.index("GXKRetitleDiagRows("))
        retitle = function_body(self.source, "static void GXKRetitleDiagRows(")
        self.assertIn("GXKDiagRowKey", retitle)
        self.assertIn("setTitle:", retitle)
        relabel = function_body(self.source, "static void GXKRelabelDiagViews(")
        self.assertIn('hasPrefix:@"诊断日志"', relabel)

    def test_settings_switch_writes_app_group(self) -> None:
        row = function_body(self.source, "static id GXKDiagSettingsRow(")
        self.assertIn("initWithType:settingID:title:accessibilityIdentifier:key:", row)
        self.assertIn("GKBSettingsItem", row)
        self.assertIn("GXKDiagRowTitle()", row)
        title = function_body(self.source, "static NSString *GXKDiagRowTitle(")
        self.assertIn('@"诊断日志（开）"', title)
        self.assertIn('@"诊断日志（关）"', title)
        toggle = function_body(self.source, "static void GXKToggleDiagLog(")
        self.assertIn("initWithSuiteName:GXKGroup", toggle)
        self.assertIn("GXKDiagLogKey", toggle)
        self.assertIn("synchronize", toggle)
        pick = function_body(self.source, "static void gxk_settingsPageDidSelect(")
        self.assertIn("GXKIsDiagRowSelected", pick)
        self.assertIn("GXKToggleDiagLog(", pick)
        self.assertIn("gOrigSettingsPageDidSelect", pick)
        inject = function_body(self.source, "static void GXKInjectPhrasesRow(")
        self.assertIn("GXKDiagSettingsRow(", inject)
        self.assertIn("insertObjects:ours", inject)

    def test_language_decision_prefers_gboard_language_object(self) -> None:
        # 根因：扩展 Info.plist 的 PrimaryLanguage 是 "mul"，宿主语言永远不是 zh/en，
        # 所以中英判据必须改问 Gboard 自己的 GKBLanguageID，宿主语言只作兜底。
        probe = function_body(self.source, "static NSInteger GXKLangReflectedState(")
        self.assertIn('NSClassFromString(@"GKBLanguageID")', probe)
        self.assertIn("@selector(currentLanguage)", probe)
        self.assertIn("@selector(isChinese)", probe)
        decide = function_body(self.source, "static BOOL GXKLangCurrentIsChinese(")
        self.assertLess(decide.index("GXKLangReflectedState()"),
                        decide.index("GXKLangCurrentLanguage(vc)"))
        self.assertIn('hasPrefix:@"zh"', decide)

    def test_action_binding_evidence_uses_opt_in_identity_logs_not_timer_inference(self) -> None:
        display = (DY / "action_key_display.h").read_text(encoding="utf-8")
        self.assertNotIn("GXKExpireFlashGraceIfNeeded", self.source + display)
        self.assertNotIn('@"grce exp %@"', self.source + display)
        self.assertIn("GXKPunctDiagLog(", display)
        # Pointer identities and generation distinguish old/new physical bindings.
        # Counts of punctuation attach/detach are not action-key frame evidence.
        for identity in ("key=%p", "model=%p", "icon=%p", "gen=%"):
            self.assertIn(identity, display)
        self.assertNotIn("NSLog(", display)
        log = function_body(self.diag, "static void GXKPunctDiagLog(")
        self.assertLess(log.index("GXKPunctDiagEnabled()"), log.index("initWithFormat"))
        self.assertLess(self.source.index("static void GXKPunctDiagLog(NSString *fmt, ...);"),
                        self.source.index('#import "action_key_display.h"'))

    def test_perf_timers_are_gated_and_cover_every_hot_path(self) -> None:
        """真机耗时埋点：关着零成本，开着覆盖每一条已知热路径。

        关着时 GXK_PERF_BEGIN 只做一次 0.5 秒缓存的布尔比较，连时钟都不取；
        开着时八个桶各自累计，每秒结算一行进同一个环形缓冲。
        """
        perf = function_body(self.diag, "static void GXKPunctDiagPerfAdd(")
        # 累计阶段不许碰任何 I/O：拼串只在跨过窗口那一次发生。
        self.assertLess(perf.index("gPerfMs[bucket] += ms;"), perf.index("GXKPunctDiagLog("))
        self.assertIn("GXK_PERF_WINDOW", self.diag)
        self.assertIn("gPerfWinHits", perf)

        begin = self.source[self.source.index("#define GXK_PERF_BEGIN"):]
        begin = begin[:begin.index("\n")]
        self.assertIn("GXKPunctDiagPerfOn()", begin)
        self.assertIn("CACurrentMediaTime()", begin)

        # 每个热路径都得有测点，少一个就答不了「哪一步最贵」。
        hot = (self.source + (DY / "toolbar_visibility.h").read_text(encoding="utf-8")
               + (DY / "punct_popup.h").read_text(encoding="utf-8"))
        for tag in ("gxkBeat", "gxkPoll", "gxkTbScan", "gxkObst", "gxkComp",
                    "gxkLang", "gxkPunc", "gxkUpd"):
            self.assertIn("GXK_PERF_BEGIN(" + tag + ")", hot)
            self.assertIn("GXK_PERF_END(" + tag + ",", hot)
        # 测点必须落在桶枚举覆盖的范围内。
        for bucket in ("GXKPerfBeat", "GXKPerfPoll", "GXKPerfToolbarScan", "GXKPerfObstacles",
                       "GXKPerfComposing", "GXKPerfLang", "GXKPerfPunct", "GXKPerfUpdateView"):
            self.assertIn(bucket, self.source)
        # 报告里要能读到均值/峰值，否则真机上没法判断绝对值。
        report = function_body(self.diag, "static NSString *GXKPunctDiagReport(void) {")
        self.assertIn("perf avg/max ms", report)

    def test_ring_has_no_cap_and_find_lines_are_deduped(self) -> None:
        """日志不再按行数截断，改成按内容去重。

        真机 300 行只够 1.5 秒：GXKPunctFindKey 每帧刷两行，把「点了几次、
        切了几页」全挤掉了。上限取消，刷屏的那两行改成内容变化才落盘。
        """
        self.assertNotIn("GXK_DIAG_RING", self.diag)
        # 行数不设上限，但必须有字符预算兜底：键盘扩展被 Jetsam 杀掉就抓不到任何东西。
        self.assertIn("GXK_DIAG_BUDGET_CHARS", self.diag)
        log_fn = function_body(self.diag, "static void GXKPunctDiagLog(NSString *fmt, ...) {")
        self.assertIn("gDiagChars > GXK_DIAG_BUDGET_CHARS", log_fn)
        self.assertIn("removeObjectsInRange", log_fn)

        flush = function_body(self.diag, "static void GXKPunctDiagFlushFind(")
        # 内容没变时先累加计数、不拼串；跨过 100 次才补一行心跳。
        self.assertLess(flush.index("gDiagFindSame++"), flush.index("GXKPunctDiagLog("))
        self.assertIn("% 100", flush)
        # 内容变了要带上「重复了几次」，否则看不出这一行代表多少拍。
        self.assertIn("gDiagFindSame + 1", flush)

        popup = (DY / "punct_popup.h").read_text(encoding="utf-8")
        self.assertIn("GXKPunctDiagFlushFind(", popup)
        # 旧的每帧两行必须消失，否则上限取消了也照样刷屏。
        self.assertNotIn("find keys=", popup)
        self.assertNotIn("find defs=", popup)

    def test_commit_reads_pre_text_before_hiding_panel(self) -> None:
        """长按提交的去重分支不能是死代码。

        GXKPunctHidePanel 会把 gPunctPreText 置 nil，而 GXKPunctCommit 靠它判断
        「原生是否已经先提交了一次」。曾经先 HidePanel 再 Commit，于是 gPunctPreText
        永远是 nil、去重分支永远进不去（真机日志里 pre=-1 就是铁证）。
        """
        popup = (DY / "punct_popup.h").read_text(encoding="utf-8")
        commit = function_body(popup, "static void GXKPunctCommit(NSInteger index, NSString *preText)")
        # 形参必须显式传入，不能在函数体里读已被清掉的全局。
        self.assertNotIn("gPunctPreText", commit)
        self.assertIn("nativeAlready", commit)
        self.assertLess(commit.index("if (nativeAlready) [proxy deleteBackward];"),
                        commit.index("[proxy insertText:ch];"))
        hide = function_body(popup, "static void GXKPunctHidePanel(void) {")
        self.assertIn("gPunctPreText = nil;", hide)
        # 调用点：取 preText 必须在 HidePanel 之前。
        ended = popup[popup.index("if (gr.state == UIGestureRecognizerStateEnded) {"):]
        ended = ended[:ended.index("return;")]
        self.assertLess(ended.index("NSString *preText = gPunctPreText;"),
                        ended.index("GXKPunctHidePanel();"))
        self.assertLess(ended.index("GXKPunctHidePanel();"), ended.index("GXKPunctCommit(index, preText);"))

    def test_beat_is_split_into_named_sub_buckets(self) -> None:
        # beat 占了全部埋点的 68.7%（1262 次、均值 2.13ms），但内部五步没有单独计时，
        # 于是「哪一步最贵」只能猜。拆开之后下一次日志直接给出答案。
        for bucket in ("GXKPerfBeatAction", "GXKPerfBeatLang", "GXKPerfBeatToolbar",
                       "GXKPerfBeatSymbol", "GXKPerfBeatPunct"):
            self.assertIn(bucket, self.diag)
        names = self.diag[self.diag.index("gPerfNames[] ="):]
        names = names[:names.index(";")]
        for short in ("bAct", "bLang", "bTb", "bSym", "bPun"):
            self.assertIn('"' + short + '"', names)
        # 五个子桶必须各自真的包住那一次调用，否则只是多了五个恒为 0 的数。
        for tag, call in (("gxkBAct", "GXKUpdateActionKey(vc)"),
                          ("gxkBLang", "GXKUpdateLangKey(vc)"),
                          ("gxkBTb", "GXKUpdateToolbar(vc)"),
                          ("gxkBSym", "GXKSymbolNoteLayout()"),
                          ("gxkBPun", "GXKPunctPopupUpdate(vc)")):
            self.assertIn("GXK_PERF_BEGIN(" + tag + ")", self.source)
            start = self.source.index("GXK_PERF_BEGIN(" + tag + ")")
            end = self.source.index("GXK_PERF_END(" + tag + ",", start)
            self.assertIn(call, self.source[start:end], tag)
        # 子桶名字不能和已有的 lang/punc 桶撞名，否则报告里分不清是谁。
        self.assertNotIn('"lang", "punc", "bLang"', names)

    def test_touch_rejection_is_logged_not_silent(self) -> None:
        # 1.5 日志里拼音页 att 全 vis=1 却一次 touch page=0 都没有：
        # 「触摸没到」和「到了被静默拒绝」在日志里长得一样，必须分开记。
        popup = (DY / "punct_popup.h").read_text(encoding="utf-8")
        receive = function_body(popup, "- (BOOL)gestureRecognizer:")
        guard = receive[:receive.index("[touch locationInView:key]")]
        self.assertIn("GXKPunctDiagLog(@\"touch reject", guard)
        self.assertIn("stale-gesture", receive)
        self.assertIn("not-attached", receive)
        # 拒绝分支仍然必须 return NO，不能因为加了日志就放行。
        self.assertIn("return NO;", guard)

    def test_key_probe_reports_what_receives_the_touch(self) -> None:
        # vis=1 只算裁剪交集，看不出兄弟视图遮挡；探针要回答「键中心点被谁接住」。
        popup = (DY / "punct_popup.h").read_text(encoding="utf-8")
        probe = function_body(popup, "static NSString *GXKPunctProbeKey(")
        self.assertIn("[root hitTest:center withEvent:nil]", probe)
        self.assertIn("self=%d", probe)
        self.assertIn("attached=%d", probe)
        update = function_body(popup, "static void GXKPunctPopupUpdate(UIViewController *vc) {")
        # 探针必须只在变化时落盘，否则每拍一行又把缓冲刷爆。
        self.assertIn("GXKPunctProbeKey(root)", update)
        self.assertIn("isEqualToString:lastProbe", update)

    def test_pair_counters_separate_attempts_from_completions(self) -> None:
        """pairOk 只代表「宿主追加了一个字符」，不能当「补全成功」读。

        真机日志里 pairOk=0 被误读成「补全全丢了」，其实那 11 次点的都是
        ＋－／＊！@ 这类没有配对符的符号，closer=0 是正确行为。
        """
        self.assertIn("gDiagPairTry", self.diag)
        self.assertIn("gDiagPairFilled", self.diag)
        report = function_body(self.diag, "static NSString *GXKPunctDiagReport(void) {")
        self.assertIn("pairTry=%lu", report)
        self.assertIn("pairFilled=%lu", report)
        self.assertIn("pairFilled=closer actually inserted", report)
        # 补全窗口每打开一次记一次；真正插入 closer 的两处都要记 pairFilled。
        self.assertEqual(self.symbol.count("gDiagPairTry++;"), 1)
        self.assertEqual(self.symbol.count("gDiagPairFilled++;"), 2)
        for site in ("GXKSymbolInsertPair(ch);", "GXKSymbolInsertPair(last);"):
            start = self.symbol.rindex("if (closer", 0, self.symbol.index(site))
            block = self.symbol[start:self.symbol.index(site)]
            self.assertIn("gDiagPairFilled++;", block, site)


    def test_perf_bucket_enums_stay_in_sync(self) -> None:
        """两份桶枚举必须逐项一致。

        punct_diag.h 在 gkx.m 末尾才 import，而 beat 的埋点在中段，所以 gkx.m
        必须自带一份同样的枚举，并用 GXK_PERF_BUCKETS_DEFINED 挡住重复定义。
        两份一旦错位，埋点写进越界下标——编译期报「undeclared identifier」，
        这正是 1.7 第一次 CI 的失败原因。这里把「靠人记住」换成断言。
        """
        def buckets(source: str, start_marker: str) -> list:
            body = source[source.index(start_marker):]
            body = body[body.index("enum {"):]
            body = body[:body.index("};")]
            names = []
            for raw in body.splitlines():
                line = raw.split("//")[0].strip().rstrip(",").strip()
                if not line or "=" in line:
                    continue
                names.append(line)
            return names

        in_gkx = buckets(self.source, "#define GXK_PERF_BUCKETS_DEFINED 1")
        in_diag = buckets(self.diag, "#ifndef GXK_PERF_BUCKETS_DEFINED")
        self.assertTrue(in_gkx, "gkx.m 里没找到桶枚举")
        self.assertEqual(in_gkx, in_diag)
        # 守卫宏必须真的在：两份枚举同处一个编译单元，否则重复定义。
        self.assertIn("#ifndef GXK_PERF_BUCKETS_DEFINED", self.diag)
        # 名字表要覆盖除哨兵外的每一个桶，否则报告里会出现空名字。
        self.assertEqual(in_diag[-1], "GXKPerfBuckets")
        names_table = self.diag[self.diag.index("gPerfNames[] ="):]
        names_table = names_table[:names_table.index("};")]
        self.assertEqual(names_table.count('"'), (len(in_diag) - 1) * 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

