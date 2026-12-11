// [DIAG-punct] 一次性诊断包：定位「，。？」键长按无反应 + 成对补全不稳定。
//
// 交付形态：常驻 HUD（左上角小胶囊，点一下展开看日志，长按复制全文到剪贴板）
//          + 不限行数的缓冲（原来 300 行，真机上只够 1.5 秒，已取消行数上限；
//            只留 2M 字符的保险丝，见下面 GXK_DIAG_BUDGET_CHARS）。之所以不用 Console.app：agent.md 红线⑥，
//          用户只走「复制 → 粘贴回聊天」这一条验收通道。
//
// 为什么默认收起：展开的 HUD 会盖住候选行，成对补全的复现需要正常打字；
//          收起后只占 62x16，不挡任何按键，需要看时点一下。
//
// 开关：主 App「设置 → Gboard → 诊断日志」。关（默认）时本文件不建视图、不写环形缓冲，
//      GXKPunctDiagLog 在展开参数之前就 return，键盘侧零成本、屏幕上完全看不见。
//      开关值存 App Group（GXKDiagLogEnabled），主 App 写、键盘扩展读，跨进程立刻生效。
//
// [DIAG-perf] 同一份开关下的耗时埋点：8 条热路径各记均值/峰值，每秒一行 perf。
//          关着时只多一次 0.5 秒缓存的布尔比较，不取时钟、不分配。
//
// 删除方式：删掉本文件，再 grep -n "DIAG-punct\|DIAG-perf\|GXK_PERF_" dylib/ 去掉所有埋点即可，
//          其余逻辑零改动。
#ifndef GXK_PUNCT_DIAG_H
#define GXK_PUNCT_DIAG_H

// 不再限制行数：300 行在真机上只够 1.5 秒，把「点了几次、切了几页」全截掉了。
// 撑爆缓冲的是每帧两行的 find 刷屏，那个已在 GXKPunctDiagFlushFind 里改成变化才记。
//
// 行数不设上限，但留一个字符预算当保险：键盘扩展被 Jetsam 杀掉就什么都抓不到了。
// 2M 字符约一万多行，正常打字十几分钟也到不了；真到了就丢掉最老的一半并留一行说明。
#define GXK_DIAG_BUDGET_CHARS (2 * 1024 * 1024)
#define GXK_DIAG_HUD_LINES  7
#define GXK_DIAG_HUD_ROW_H  9.5

static NSMutableArray<NSString *> *gDiagRing;
static UILabel *gDiagLabel;
static __weak UIView *gDiagRoot;
static NSString *gDiagLastHud;
static NSTimeInterval gDiagT0;
static NSTimeInterval gDiagFreezeUntil;
static BOOL gDiagExpanded;
// findHit/findScans 分开记：scans 是「全树扫描了几次」，hit 是「真正定位到键几次」。
// 旧版把扫描次数记在 findMiss 上、findHit 从不自增，两个数读起来都是错的。
static NSUInteger gDiagAttach, gDiagDetach, gDiagFast, gDiagFindHit, gDiagFindScans;
// pairTry=补全窗口打开次数，pairFilled=真正补上了右半边几次，pairOk 保留为「追加判定通过」。
static NSUInteger gDiagFire, gDiagPairTry, gDiagPairFilled, gDiagPairOk;
static NSUInteger gDiagPairTimeout, gDiagPairOffPage, gDiagPairGiveUp;
static NSUInteger gDiagChars;

static NSString *GXKPunctDiagReport(void);

// 诊断开关：App Group 里主 App 写入的 BOOL，默认关。
// 每帧都会被问到，所以按 0.5 秒缓存一次；设置里刚改完的那一侧最多半秒后就同步。
static BOOL GXKPunctDiagEnabled(void) {
    static BOOL cached = NO;
    static NSTimeInterval cachedAt = 0;
    static BOOL primed = NO;
    NSTimeInterval now = CACurrentMediaTime();
    if (primed && now - cachedAt < 0.5) return cached;
    NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:GXKGroup];
    if (!defaults) defaults = [NSUserDefaults standardUserDefaults];
    cached = [defaults boolForKey:@"GXKDiagLogEnabled"];
    cachedAt = now;
    primed = YES;
    return cached;
}

static void GXKPunctDiagLog(NSString *fmt, ...) {
    if (!fmt) return;
    if (!GXKPunctDiagEnabled()) return; // 关着就不分配、不拼串、不写环形缓冲。
    va_list ap;
    va_start(ap, fmt);
    NSString *body = [[NSString alloc] initWithFormat:fmt arguments:ap];
    va_end(ap);
    if (!gDiagRing) {
        gDiagRing = [NSMutableArray array];
        gDiagT0 = CACurrentMediaTime();
    }
    NSTimeInterval ms = (CACurrentMediaTime() - gDiagT0) * 1000.0;
    NSString *entry = [NSString stringWithFormat:@"%7.0f %@", ms, body];
    [gDiagRing addObject:entry];
    gDiagChars += entry.length;
    if (gDiagChars > GXK_DIAG_BUDGET_CHARS) {
        // 保险丝：只丢最老的一半，剩下的继续留着，并明确写一行「丢了多少」。
        NSUInteger drop = gDiagRing.count / 2;
        if (drop) {
            for (NSUInteger i = 0; i < drop; i++) gDiagChars -= gDiagRing[i].length;
            [gDiagRing removeObjectsInRange:NSMakeRange(0, drop)];
            NSString *note = [NSString stringWithFormat:@"%7.0f --- 超过 %lu 字符预算，丢掉最老 %lu 行 ---",
                              ms, (unsigned long)GXK_DIAG_BUDGET_CHARS, (unsigned long)drop];
            [gDiagRing insertObject:note atIndex:0];
            gDiagChars += note.length;
        }
    }
}

// ---- [DIAG-punct] find 去重 ----
// GXKPunctFindKey 每个布局拍都跑，绝大多数时候结果一模一样。原来每帧刷两行，
// 300 行环形缓冲 1.5 秒就满。现在同样的内容只在第一次出现时落一行，
// 内容变了才再落一行并带上「重复了几次」；每重复 100 次补一行心跳，长会话也看得出还活着。
static NSUInteger gDiagFindSame;
static NSString *gDiagFindLast;

static void GXKPunctDiagFlushFind(NSString *line) {
    if (!line.length) return;
    if (gDiagFindLast && [gDiagFindLast isEqualToString:line]) {
        gDiagFindSame++;
        if (gDiagFindSame % 100) return;
        GXKPunctDiagLog(@"find same x%lu %@", (unsigned long)gDiagFindSame, line);
        return;
    }
    if (gDiagFindLast) {
        GXKPunctDiagLog(@"find x%lu %@", (unsigned long)(gDiagFindSame + 1), gDiagFindLast);
    }
    gDiagFindLast = line;
    gDiagFindSame = 0;
}

// ---- [DIAG-perf] 真机耗时 ----
// 目的：回答「哪一步在真机上到底花了多少毫秒」。静态分析到这里就到头了——
// 剩下的候选优化（轮询窗口、五套全树扫描是否重叠、标题尺寸缓存）都必须先有真机数字。
//
// 与 [DIAG-punct] 共用同一个开关（主 App「设置 → 诊断日志」）：关着时每个测点只多一次
// 0.5 秒缓存的布尔比较，不取时钟、不分配、不拼串。输出进同一个环形缓冲，
// HUD 展开直接看，长按复制粘贴回聊天。
//
// 只记 8 个桶的「均值 / 峰值」：每秒结算一行，不按次刷屏。
#ifndef GXK_PERF_BUCKETS_DEFINED
#define GXK_PERF_BUCKETS_DEFINED
enum {
    GXKPerfBeat = 0,    // 布局拍合并后的整块异步刷新
    GXKPerfPoll,        // 0.2 秒轮询定时器的一次回调
    GXKPerfToolbarScan, // GXKToolbarScan 全树
    GXKPerfObstacles,   // 原生遮挡表准备（重建或复用）
    GXKPerfComposing,   // 组字全树扫描
    GXKPerfLang,        // 齿轮键全树定位
    GXKPerfPunct,       // 标点键全树定位
    GXKPerfUpdateView,  // 单个软键原生 updateView + 覆盖层对位
    // 下面五个是 beat 的拆分。1.6 的真机日志里 beat 占了全部埋点的 68.7%
    // （1262 次、均值 2.13ms），但 beat 内部五步没有任何一个被单独计时，
    // 于是「哪一步最贵」仍然只能猜。拆开之后下一次日志直接给出答案。
    GXKPerfBeatAction,  // beat 里的 GXKUpdateActionKey
    GXKPerfBeatLang,    // beat 里的 GXKUpdateLangKey
    GXKPerfBeatToolbar, // beat 里的 GXKUpdateToolbar
    GXKPerfBeatSymbol,  // beat 里的 GXKSymbolNoteLayout
    GXKPerfBeatPunct,   // beat 里的 GXKPunctPopupUpdate
    GXKPerfBuckets
};
#endif

#define GXK_PERF_WINDOW 1.0
static const char *gPerfNames[] = {"beat", "poll", "tbs", "obst", "comp", "lang", "punc", "upd",
                                   "bAct", "bLang", "bTb", "bSym", "bPun"};
static double gPerfMs[GXKPerfBuckets], gPerfMaxMs[GXKPerfBuckets];
static double gPerfWinMs[GXKPerfBuckets], gPerfWinMax[GXKPerfBuckets];
static NSUInteger gPerfHits[GXKPerfBuckets], gPerfWinHits[GXKPerfBuckets];
static CFTimeInterval gPerfWindowAt;

// 开关就是 [DIAG-punct] 那个：主 App「设置 → 诊断日志」，跨进程立刻生效。
static BOOL GXKPunctDiagPerfOn(void) {
    return GXKPunctDiagEnabled();
}

// 只累加，不做任何 I/O；每秒第一次越过窗口时结算成一行。
static void GXKPunctDiagPerfAdd(NSInteger bucket, double ms) {
    if (bucket < 0 || bucket >= GXKPerfBuckets || !(ms >= 0.0)) return;
    gPerfMs[bucket] += ms;
    if (ms > gPerfMaxMs[bucket]) gPerfMaxMs[bucket] = ms;
    gPerfWinMs[bucket] += ms;
    if (ms > gPerfWinMax[bucket]) gPerfWinMax[bucket] = ms;
    gPerfHits[bucket]++;
    gPerfWinHits[bucket]++;
    CFTimeInterval now = CACurrentMediaTime();
    if (gPerfWindowAt <= 0.0) { gPerfWindowAt = now; return; }
    CFTimeInterval span = now - gPerfWindowAt;
    if (span < GXK_PERF_WINDOW) return;
    NSMutableString *line = [NSMutableString stringWithFormat:@"perf %.1fs", span];
    for (NSInteger i = 0; i < GXKPerfBuckets; i++) {
        if (!gPerfWinHits[i]) continue;
        [line appendFormat:@" %s=%.2f/%.2f", gPerfNames[i],
         gPerfWinMs[i] / (double)gPerfWinHits[i], gPerfWinMax[i]];
    }
    GXKPunctDiagLog(@"%@", line);
    for (NSInteger i = 0; i < GXKPerfBuckets; i++) {
        gPerfWinMs[i] = 0.0;
        gPerfWinMax[i] = 0.0;
        gPerfWinHits[i] = 0;
    }
    gPerfWindowAt = now;
}

static NSString *GXKPunctDiagTail(NSUInteger n) {
    if (!gDiagRing.count || !n) return @"";
    NSUInteger take = MIN(n, gDiagRing.count);
    return [[gDiagRing subarrayWithRange:NSMakeRange(gDiagRing.count - take, take)]
            componentsJoinedByString:@"\n"];
}

static void GXKPunctDiagApplyFrame(void) {
    UIView *root = gDiagRoot;
    if (!gDiagLabel || !root) return;
    CGFloat w = root.bounds.size.width;
    if (gDiagExpanded) {
        CGFloat h = GXK_DIAG_HUD_LINES * GXK_DIAG_HUD_ROW_H + 6.0;
        gDiagLabel.frame = CGRectMake(6.0, 2.0, MAX(140.0, w - 12.0), h);
    } else {
        gDiagLabel.frame = CGRectMake(6.0, 2.0, 62.0, 16.0);
    }
}

static void GXKPunctDiagHud(void) {
    if (!gDiagLabel) return;
    if (!GXKPunctDiagEnabled()) return;
    if (CACurrentMediaTime() < gDiagFreezeUntil) return;
    NSString *text = gDiagExpanded
        ? GXKPunctDiagTail(GXK_DIAG_HUD_LINES)
        : [NSString stringWithFormat:@"diag %lu", (unsigned long)gDiagRing.count];
    if ([text isEqualToString:gDiagLastHud ?: @""]) return;
    gDiagLastHud = text;
    gDiagLabel.text = text;
}

@interface GXKPunctDiagTarget : NSObject
- (void)onDiagTap:(UITapGestureRecognizer *)gr;
- (void)onDiagHold:(UILongPressGestureRecognizer *)gr;
@end

@implementation GXKPunctDiagTarget

- (void)onDiagTap:(UITapGestureRecognizer *)gr {
    if (gr.state != UIGestureRecognizerStateEnded) return;
    gDiagExpanded = !gDiagExpanded;
    if (gDiagLabel) {
        gDiagLabel.font = gDiagExpanded ? [UIFont fontWithName:@"Courier" size:8.0]
                                        : [UIFont systemFontOfSize:10.0];
        gDiagLabel.textAlignment = gDiagExpanded ? NSTextAlignmentLeft : NSTextAlignmentCenter;
    }
    gDiagLastHud = nil;
    GXKPunctDiagApplyFrame();
    GXKPunctDiagHud();
}

- (void)onDiagHold:(UILongPressGestureRecognizer *)gr {
    if (gr.state != UIGestureRecognizerStateBegan) return;
    NSString *report = GXKPunctDiagReport();
    if (report.length) [UIPasteboard generalPasteboard].string = report;
    gDiagFreezeUntil = CACurrentMediaTime() + 2.0;
    gDiagExpanded = YES;
    gDiagLastHud = nil;
    if (gDiagLabel) {
        gDiagLabel.font = [UIFont fontWithName:@"Courier" size:8.0];
        gDiagLabel.textAlignment = NSTextAlignmentLeft;
        gDiagLabel.text = [NSString stringWithFormat:@"已复制 %lu 行 → 粘贴回聊天",
                           (unsigned long)gDiagRing.count];
    }
    GXKPunctDiagApplyFrame();
}

@end

static GXKPunctDiagTarget *gDiagTarget;

static void GXKPunctDiagAttachHud(UIView *root) {
    if (!root) return;
    // 关着：已经建过的 HUD 撤走，之后也不再建。屏幕上不留任何痕迹。
    if (!GXKPunctDiagEnabled()) {
        if (gDiagLabel) {
            [gDiagLabel removeFromSuperview];
            gDiagLabel = nil;
            gDiagLastHud = nil;
        }
        gDiagRoot = nil;
        // 缓冲也要一起释放。关掉开关只是让 GXKPunctDiagLog 提前返回，已经攒下的
        // 那些字符串仍被强引用着——最长可达 GXK_DIAG_BUDGET_CHARS（2M 字符）。
        // 键盘扩展的内存预算只有 30–50MB，关掉诊断后白占 2MB 没有理由。
        if (gDiagRing) {
            gDiagRing = nil;
            gDiagChars = 0;
            gDiagFindLast = nil;
            gDiagFindSame = 0;
        }
        return;
    }
    gDiagRoot = root;
    if (!gDiagLabel) {
        UILabel *label = [[UILabel alloc] initWithFrame:CGRectZero];
        label.numberOfLines = GXK_DIAG_HUD_LINES;
        label.lineBreakMode = NSLineBreakByClipping;
        label.font = [UIFont systemFontOfSize:10.0];
        label.textColor = [UIColor whiteColor];
        label.backgroundColor = [UIColor colorWithWhite:0.0 alpha:0.62];
        label.textAlignment = NSTextAlignmentCenter;
        label.userInteractionEnabled = YES;
        label.layer.cornerRadius = 3.0;
        label.clipsToBounds = YES;
        if (!gDiagTarget) gDiagTarget = [[GXKPunctDiagTarget alloc] init];
        UITapGestureRecognizer *tap = [[UITapGestureRecognizer alloc] initWithTarget:gDiagTarget
                                                                             action:@selector(onDiagTap:)];
        [label addGestureRecognizer:tap];
        UILongPressGestureRecognizer *hold = [[UILongPressGestureRecognizer alloc] initWithTarget:gDiagTarget
                                                                                           action:@selector(onDiagHold:)];
        hold.minimumPressDuration = 0.5;
        [label addGestureRecognizer:hold];
        gDiagLabel = label;
        GXKToolbarOwnViewRegister(label); // HUD 压在 G 行上，不能算原生遮挡。
        gDiagLastHud = nil;
    }
    if (gDiagLabel.superview != root) [root addSubview:gDiagLabel];
    GXKPunctDiagApplyFrame();
    [root bringSubviewToFront:gDiagLabel];
}

static NSString *GXKPunctDiagReport(void) {
    NSMutableString *out = [NSMutableString string];
    [out appendFormat:@"GXK punct diag v2\niOS=%@ ring=%lu\n",
     [UIDevice currentDevice].systemVersion, (unsigned long)gDiagRing.count];
    [out appendFormat:@"counters attach=%lu detach=%lu fast=%lu findHit=%lu findScans=%lu\n",
     (unsigned long)gDiagAttach, (unsigned long)gDiagDetach, (unsigned long)gDiagFast,
     (unsigned long)gDiagFindHit, (unsigned long)gDiagFindScans];
    [out appendFormat:@"counters fire=%lu pairTry=%lu pairFilled=%lu pairOk=%lu\n",
     (unsigned long)gDiagFire, (unsigned long)gDiagPairTry, (unsigned long)gDiagPairFilled,
     (unsigned long)gDiagPairOk];
    [out appendFormat:@"counters pairTimeout=%lu pairOffPage=%lu pairGiveUp=%lu\n",
     (unsigned long)gDiagPairTimeout, (unsigned long)gDiagPairOffPage,
     (unsigned long)gDiagPairGiveUp];
    [out appendString:@"perf avg/max ms"];
    for (NSInteger i = 0; i < GXKPerfBuckets; i++) {
        if (!gPerfHits[i]) continue;
        [out appendFormat:@" %s=%.2f/%.2f n=%lu", gPerfNames[i],
         gPerfMs[i] / (double)gPerfHits[i], gPerfMaxMs[i], (unsigned long)gPerfHits[i]];
    }
    [out appendString:@"\n"];
    [out appendString:@"legend: upd=layout beat find=key lookup att=gesture attach det=detach\n"
                       "lp=long-press state cmt=commit pair=pair completion retry\n"
                       "lang=language decision gd=native repaint grabbed grce=grace expired\n"
                       "perf beat=layout beat poll=0.2s tick tbs=G-icon row scan obst=obstacle table\n"
                       "comp=composing scan lang=gear-key scan punc=punct-key scan upd=one key updateView\n"
                       "find xN=key lookup, N identical beats since it last changed\n"
                       "fast=gesture still on last key (no scan) findScans=full-tree scans findHit=scan found the key\n"
                       "pairTry=completion windows opened pairFilled=closer actually inserted pairOk=host appended 1 char\n"
                       "pairOk>pairFilled is normal: non-pairing symbols (＋－／＊！@) are not supposed to be completed\n"
                       "probe=who would receive a touch at the key centre (logged only when it changes)\n"
                       "  self=1 touch reaches the key, self=0 it is covered by the listed view\n"
                       "touch reject ...=a touch did arrive but the gesture refused it (not-attached / stale-gesture)\n"
                       "bAct/bLang/bTb/bSym/bPun=the five steps inside one layout beat, same unit as beat\n"
                       "  bAct action key, bLang gear key, bTb toolbar, bSym symbol page, bPun punct popup\n"
                       "  sum of the five is beat minus untimed glue; a step far below beat means the cost is elsewhere\n"];
    [out appendString:[gDiagRing componentsJoinedByString:@"\n"]];
    return out;
}

#endif  // GXK_PUNCT_DIAG_H
