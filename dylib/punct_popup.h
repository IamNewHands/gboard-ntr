// [FEATURE-punct] 九键空格左侧「，。？」键：长按弹层 + 按住左右滑动选择。
//
// 为什么不走原生弹层：
//   该键绑定的 softkey_9keys_punctuation_candidates 定义里只有 label ",.;" 与无障碍串，
//   没有 field3 候选表、也没有 popup_selector，原生 GKBPopupHandler 对这个键根本不建视图。
//   要让它弹层就得改打包后的 KeyDefinition 二进制，跨版本不可维护，故自绘。
//
// 为什么是「给这一格加长按手势」而不是覆盖 UIButton：
//   覆盖按钮会吃掉单击，而单击是原生的标点候选行为，自己实现必然走样。
//   手势识别失败（普通点击）时触摸原样下发给键，单击行为零改动；
//   只有长按被识别时才取消这一条触摸链，范围仅限这一格。
//   滑行输入发生在字母键上，这里不碰任何全局触摸回调，红线 2 不受影响。
//
// 性能：定位键只在 gkx_viewDidLayoutSubviews 的合并拍里做一次（每帧至多一次全树扫描），
//       弹层只有 10 个 UILabel，构建一次后复用；拖动只改背景色，不重建视图树。
#ifndef GXK_PUNCT_POPUP_H
#define GXK_PUNCT_POPUP_H

#define GXK_PUNCT_KEY_IDENT    @"key_pos_9keys_4_1" // 拼音页原生固定键位
#define GXK_PUNCT_KEY_DEF      @"softkey_9keys_punctuation_candidates" // 两页共用的精确 id_p，不代表分页
#define GXK_PUNCT_HOLD_DELAY   0.32   // 长按判定阈值：低于原生 0.5s，手感更跟手
#define GXK_PUNCT_CELL_MAX     44.0   // 单格最大宽度，超出则整排按可用宽度均分
#define GXK_PUNCT_PANEL_HEIGHT 42.0
#define GXK_PUNCT_ASSOC_KEY    "gxk.punct.gesture"
#define GXK_PUNCT_TAP_ASSOC_KEY "gxk.punct.tap"   // 数字页单击识别器（与长按分开存）
#define GXK_PUNCT_DIGIT_TAP_TEXT @"."             // 数字页单击上屏：小数点
#define GXK_PUNCT_SYMBOLS_KEY  @"GXKPunctSymbols" // App Group：拼音页符号表
#define GXK_PUNCT_COUNT_KEY    @"GXKPunctCount"   // App Group：拼音页显示前几个
#define GXK_PUNCT_DIGIT_SYMBOLS_KEY @"GXKPunctDigitSymbols" // App Group：数字页符号表
#define GXK_PUNCT_DIGIT_COUNT_KEY   @"GXKPunctDigitCount"   // App Group：数字页显示前几个
#define GXK_PUNCT_MAX_SYMBOLS  10                 // 上限沿用原版 10 格：375pt 宽键盘单格仍有 37pt

// 拼音页固定键位为 key_pos_9keys_4_1；数字页的集合单元格内键没有 ident。
// 真机已确认两页共用 softkey_9keys_punctuation_candidates，所以模型 ID 只用于找键，
// 分页只认 Helper 本轮实际加载的 layout（keyboard_page_identity.h 的同一身份来源）。
// 数字页原生 cell 的 interaction=NO；它的内层 key 不接 UIKit 触摸，手势必须挂 collection。
// 两页的符号表与显示个数分开存：改数字页不影响拼音页，反之亦然。
typedef NS_ENUM(NSInteger, GXKPunctPage) {
    GXKPunctPageUnknown = -1,
    GXKPunctPagePinyin = 0,
    GXKPunctPageDigit = 1,
};

// 视图引用一律 __weak：键盘根视图与键体由原生持有，这里绝不延长它们的生命周期（Jetsam 红线）。
static __weak UIView *gPunctKey;
static __weak UIView *gPunctRoot;
static UIView *gPunctPanel;
static NSArray<UILabel *> *gPunctCells;
static CGFloat gPunctCellWidth;
static NSInteger gPunctIndex;
static GXKPunctPage gPunctPage;                 // 当前这排格子对应哪一页
static NSString *gPunctPreText;
static UILongPressGestureRecognizer *gPunctGesture;
static UITapGestureRecognizer *gPunctTapGesture;  // 数字页单击：把原生的「,」换成小数点
static NSString *gPunctTapPreText;                // 单击开始时的宿主文本，用来核掉原生先提交的那个字符
static BOOL gPunctLongPressFired;                 // 本次触摸已被长按接管：单击必须让路，不再靠两条识别器互相依赖
static NSArray<NSString *> *gPunctSymbolsInUse; // 当前这排格子对应的符号表（指针比较即可判断变没变）
static UIColor *gPunctSkinColor;                // 键盘底色，换肤后重算
static UIColor *gPunctNativeTextColor;          // 键盘原生文字色
static BOOL gPunctDark;                         // 弹层当前是深色还是浅色

// 深浅配色与皮肤采样都实现在 gkx.m 里（本文件在 gkx.m 中途引入，函数体在后面）。
// 这里只前置声明，签名必须与定义逐字一致。
static UIColor *GXKPhraseSkinColor(UIView *body);
static BOOL GXKPhrasePrefersDark(UIView *body, UIColor *skin, UITraitCollection *traits);
static UIColor *GXKPhraseBackgroundColor(UIColor *skin, BOOL dark);
static UIColor *GXKPhrasePrimaryTextColor(UIColor *native, BOOL dark);
static UIColor *GXKPhraseSeparatorColor(UIColor *native, BOOL dark);

// 默认符号表：按中文输入的实际频次排，前几位最常用，滑到即中。
// 用户没改过设置时弹层就是这张表的前 GXK_PUNCT_MAX_SYMBOLS 项，与旧版本完全一致。
static NSArray<NSString *> *GXKPunctDefaultSymbols(void) {
    static NSArray<NSString *> *list;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        list = @[@"，", @"。", @"？", @"！", @"、", @"；", @"：", @"…", @"“", @"”"];
    });
    return list;
}

// 设置存 App Group：主 App 写、键盘扩展读，跨进程立刻生效（和常用语、诊断开关同一条路）。
static NSUserDefaults *GXKPunctDefaults(void) {
    static NSUserDefaults *defaults = nil;
    static BOOL tried = NO;
    if (!tried) {
        tried = YES;
        defaults = [[NSUserDefaults alloc] initWithSuiteName:GXKGroup];
        if (!defaults) defaults = [NSUserDefaults standardUserDefaults];
    }
    return defaults;
}

// 两页各存一套：拼音页沿用原键名（老用户存过的自定义表原样保留），数字页用新键名。
static NSString *GXKPunctSymbolsKey(GXKPunctPage page) {
    return page == GXKPunctPageDigit ? GXK_PUNCT_DIGIT_SYMBOLS_KEY : GXK_PUNCT_SYMBOLS_KEY;
}

static NSString *GXKPunctCountKey(GXKPunctPage page) {
    return page == GXKPunctPageDigit ? GXK_PUNCT_DIGIT_COUNT_KEY : GXK_PUNCT_COUNT_KEY;
}

// 数字页默认表：这一格本身印的是 ASCII ",.;"，所以默认弹 ASCII 标点最不违和；
// 拼音页那张中文表在数字页上按出来是一串全角标点，和键帽对不上。
static NSArray<NSString *> *GXKPunctDigitDefaultSymbols(void) {
    static NSArray<NSString *> *list;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        list = @[@",", @".", @";", @":", @"?", @"!", @"~", @"-", @"_", @"'"];
    });
    return list;
}

static NSArray<NSString *> *GXKPunctDefaultForPage(GXKPunctPage page) {
    return page == GXKPunctPageDigit ? GXKPunctDigitDefaultSymbols() : GXKPunctDefaultSymbols();
}

// 用户符号表：只收非空字符串，超上限截断；空表退回默认表，保证弹层永远有东西可点。
static NSArray<NSString *> *GXKPunctSymbolsForPage(GXKPunctPage page) {
    id raw = [GXKPunctDefaults() objectForKey:GXKPunctSymbolsKey(page)];
    if (![raw isKindOfClass:[NSArray class]]) return GXKPunctDefaultForPage(page);
    NSMutableArray<NSString *> *list = [NSMutableArray array];
    for (id item in (NSArray *)raw) {
        if ([item isKindOfClass:[NSString class]] && ((NSString *)item).length > 0) {
            [list addObject:(NSString *)item];
        }
        if (list.count >= GXK_PUNCT_MAX_SYMBOLS) break;
    }
    return list.count ? list : GXKPunctDefaultForPage(page);
}

// 显示个数：没设过 = 全显示（旧行为）；越界一律夹回 1..上限。
static NSInteger GXKPunctSymbolCountForPage(GXKPunctPage page) {
    NSInteger n = [GXKPunctDefaults() integerForKey:GXKPunctCountKey(page)];
    if (n <= 0) n = GXK_PUNCT_MAX_SYMBOLS;
    if (n > GXK_PUNCT_MAX_SYMBOLS) n = GXK_PUNCT_MAX_SYMBOLS;
    return n;
}

static void GXKPunctSaveSettings(GXKPunctPage page, NSArray<NSString *> *symbols, NSInteger count) {
    NSUserDefaults *defaults = GXKPunctDefaults();
    if (!defaults) return;
    NSMutableArray<NSString *> *clean = [NSMutableArray array];
    for (id item in symbols) {
        if ([item isKindOfClass:[NSString class]] && ((NSString *)item).length > 0) {
            [clean addObject:(NSString *)item];
        }
        if (clean.count >= GXK_PUNCT_MAX_SYMBOLS) break;
    }
    if (count < 1) count = 1;
    if (count > (NSInteger)clean.count) count = (NSInteger)clean.count;
    if (clean.count) {
        [defaults setObject:clean forKey:GXKPunctSymbolsKey(page)];
        [defaults setInteger:count forKey:GXKPunctCountKey(page)];
    } else {
        [defaults removeObjectForKey:GXKPunctSymbolsKey(page)];
        [defaults removeObjectForKey:GXKPunctCountKey(page)];
    }
    [defaults synchronize]; // 跨进程，键盘那边要立刻看见。
}

// 恢复默认：只删这一页的两个键，另一页的自定义表不受影响。
static void GXKPunctResetSettings(GXKPunctPage page) {
    NSUserDefaults *defaults = GXKPunctDefaults();
    if (!defaults) return;
    [defaults removeObjectForKey:GXKPunctSymbolsKey(page)];
    [defaults removeObjectForKey:GXKPunctCountKey(page)];
    [defaults synchronize];
}

// 弹层真正显示的那几个：该页符号表的前 count 项。
// 两页各有一份 0.5 秒缓存，且只在内容真的变了才换新对象——调用方靠指针比较就知道要不要重建格子。
static NSArray<NSString *> *GXKPunctCandidatesForPage(GXKPunctPage page) {
    static NSArray<NSString *> *cached[2];
    static NSTimeInterval cachedAt[2];
    static BOOL primed[2];
    NSUInteger slot = (page == GXKPunctPageDigit) ? 1 : 0;
    NSTimeInterval now = CACurrentMediaTime();
    if (primed[slot] && now - cachedAt[slot] < 0.5) return cached[slot];
    NSArray<NSString *> *all = GXKPunctSymbolsForPage(page);
    NSInteger n = GXKPunctSymbolCountForPage(page);
    if (n < 1) n = 1;
    if ((NSUInteger)n > all.count) n = (NSInteger)all.count;
    NSArray<NSString *> *next = [all subarrayWithRange:NSMakeRange(0, (NSUInteger)n)];
    cachedAt[slot] = now;
    if (!primed[slot] || ![next isEqualToArray:cached[slot]]) cached[slot] = next;
    primed[slot] = YES;
    return cached[slot];
}

// GKBSoftKeyDef 的 GPB descriptor 字段 1 为 string id_p（2.3.19 原包已核实）。
// 数字集合中的 GKBSoftKeyView 没有 restorationIdentifier，文字也可能完全不在 UILabel 上。
@protocol GXKNativePunctKeyDef <NSObject>
@property(nonatomic, readonly) NSString *id_p;
@end

static NSString *GXKPunctKeyDefinitionID(UIView *key) {
    if (![key respondsToSelector:@selector(softKeyDef)]) return nil;
    id def = ((id<GXKNativeSoftKeyContent>)key).softKeyDef;
    if (![def respondsToSelector:@selector(id_p)]) return nil;
    id name = ((id<GXKNativePunctKeyDef>)def).id_p;
    return [name isKindOfClass:[NSString class]] ? name : nil;
}

// 两页共用标点模型，不能据此把拼音页误判成数字页；未知/符号布局不接管。
static GXKPunctPage GXKPunctPageForKey(UIView *key) {
    GXKNineKeyPage page = GXKNineKeyPageForView(key);
    if (page == GXKNineKeyPagePinyin) return GXKPunctPagePinyin;
    if (page == GXKNineKeyPageDigit) return GXKPunctPageDigit;
    return GXKPunctPageUnknown;
}

static BOOL GXKPunctKeyMatches(UIView *key) {
    GXKPunctPage page = GXKPunctPageForKey(key);
    if (page == GXKPunctPagePinyin)
        return [key.restorationIdentifier isEqualToString:GXK_PUNCT_KEY_IDENT];
    return page == GXKPunctPageDigit &&
        [GXKPunctKeyDefinitionID(key) isEqualToString:GXK_PUNCT_KEY_DEF];
}

static Class gPunctCollectionClass;

// 2.3.19 的 collectionView:cellForItemAtIndexPath: 对 cell 设置 interaction=NO。
// 拼音页沿用独立 key；数字页只把同一长按手势移到实际接收触摸的原生 collection，
// 不开启 cell 交互，不覆盖按钮，也不 swizzle touchesBegan/Moved/Ended/Cancelled。
static UIView *GXKPunctGestureHostForKey(UIView *key, UIView *root) {
    if (!key || !root || !GXKPunctKeyMatches(key) || !GXKKeyIsVisible(key, root)) return nil;
    if (GXKPunctPageForKey(key) == GXKPunctPagePinyin) return key.userInteractionEnabled ? key : nil;
    Class collectionClass = GXKClassCached(@"GKBSoftKeyCollectionView", &gPunctCollectionClass);
    UIView *body = GXKNineKeyBodyForKey(key, root);
    if (!collectionClass || !body) return nil;
    for (UIView *cursor = key.superview; cursor && cursor != body; cursor = cursor.superview) {
        if ([cursor isKindOfClass:collectionClass])
            return (cursor.userInteractionEnabled && GXKKeyIsVisible(cursor, root)) ? cursor : nil;
    }
    return nil;
}

// 原生复用可能移走 recognizer；key 上残留的关联对象不是“仍挂着”的证据。
static BOOL GXKPunctGestureIsAttached(UIView *key, UIView *root) {
    UIView *host = GXKPunctGestureHostForKey(key, root);
    UILongPressGestureRecognizer *gr = gPunctGesture;
    return host && key == gPunctKey && root == gPunctRoot && gr && gr.enabled &&
        gr.view == host && objc_getAssociatedObject(key, GXK_PUNCT_ASSOC_KEY) == gr &&
        [host.gestureRecognizers containsObject:gr];
}

// 为什么还要单独探一次：att 行只证明「挂上的那一刻」键可见，之后键被兄弟视图盖住、
// 被移出可见区域时，GXKKeyIsVisible 只算裁剪交集，看不出遮挡。
// 1.5 日志里拼音页 att 全是 vis=1，但 touch page=0 一次都没出现——
// 需要把「手势还挂不挂着」和「键中心点被谁接住」分开记，才能分清是断链还是被盖。
static NSString *GXKPunctProbeKey(UIView *root) {
    UIView *key = gPunctKey;
    if (!key) return @"probe no-key";
    if (!root || key.window != root.window) return @"probe key-not-in-root-window";
    if (key.isHidden || key.alpha < 0.05) return @"probe key-hidden";
    UIView *host = GXKPunctGestureHostForKey(key, root);
    UILongPressGestureRecognizer *gr = gPunctGesture;
    BOOL attached = host && gr && gr.enabled && gr.view == host &&
        objc_getAssociatedObject(key, GXK_PUNCT_ASSOC_KEY) == gr &&
        [host.gestureRecognizers containsObject:gr];
    // 键中心点做一次 hitTest：命中键自己说明触摸链通；命中别的视图说明被盖住了。
    CGPoint center = [key convertPoint:CGPointMake(CGRectGetMidX(key.bounds),
                                                   CGRectGetMidY(key.bounds)) toView:root];
    UIView *hit = CGRectContainsPoint(root.bounds, center) ? [root hitTest:center withEvent:nil] : nil;
    BOOL selfHit = hit && (hit == key || [hit isDescendantOfView:key] || [key isDescendantOfView:hit]);
    return [NSString stringWithFormat:@"probe page=%ld host=%@ attached=%d hit=%@ self=%d",
            (long)GXKPunctPageForKey(key), host ? NSStringFromClass(host.class) : @"nil",
            (int)attached, hit ? NSStringFromClass(hit.class) : @"nil", (int)selfHit];
}

// 两个可见同款则保持原生；只定位九键体中的真实目标键，不改普通点击与滑行输入。
static UIView *GXKPunctFindKey(UIView *root) {
    Class keyClass = GXKClassCached(@"GKBSoftKeyView", &gCachedKeyClass);
    Class nineClass = GXKClassCached(@"GKB9KeysSoftKeyboardView", &gCachedNineKeyClass);
    if (!root || !root.window || !keyClass || !nineClass) return nil;
    UIView *candidate = nil;
    NSMutableArray<UIView *> *stack = [NSMutableArray arrayWithObject:root];
    NSUInteger visited = 0;
    BOOL diag = GXKPunctDiagEnabled();
    NSMutableArray<NSString *> *seenIdents = diag ? [NSMutableArray array] : nil;
    NSMutableArray<NSString *> *seenDefs = diag ? [NSMutableArray array] : nil;
    NSUInteger seenKeys = 0, hiddenSkip = 0, bodyFail = 0, visibleFail = 0, dupes = 0, defHits = 0;
    while (stack.count && visited++ < 1500) {
        UIView *v = stack.lastObject;
        [stack removeLastObject];
        if (v.isHidden || v.alpha < 0.05 || v.window != root.window) { hiddenSkip++; continue; }
        if ([v isKindOfClass:keyClass]) {
            seenKeys++;
            NSString *ident = v.restorationIdentifier;
            if (diag && ident.length && ![seenIdents containsObject:ident]) [seenIdents addObject:ident];
            if (diag && ident.length == 0) {
                NSString *entry = GXKPunctKeyDefinitionID(v) ?: @"<no-def-id>";
                if (![seenDefs containsObject:entry]) [seenDefs addObject:entry];
            }
            if (GXKPunctKeyMatches(v)) {
                if (diag && ident.length == 0) defHits++;
                BOOL inBody = GXKNineKeyBodyForKey(v, root) != nil;
                BOOL visible = inBody && GXKKeyIsVisible(v, root);
                if (!inBody) bodyFail++;
                if (inBody && !visible) visibleFail++;
                if (inBody && visible) {
                    if (candidate && candidate != v) dupes++;
                    candidate = v;
                }
            }
        }
        [stack addObjectsFromArray:v.subviews];
    }
    if (diag) {
        // 计数语义：scans 是全树扫描次数（不管找没找到），hit 是真正定位到键的次数。
        // 旧版把扫描次数记成 findMiss，hit 从未自增，两个数都被误读。
        gDiagFindScans++;
        if (candidate) gDiagFindHit++;
        // 两行并一行、并且只在这个结果变化时才落盘：见 punct_diag.h 的 GXKPunctDiagFlushFind。
        GXKPunctDiagFlushFind([NSString stringWithFormat:
            @"keys=%lu visit=%lu hid=%lu bodyFail=%lu visFail=%lu dup=%lu cand=%d tail=%lu defHit=%lu ids=%@ defs=%@",
            (unsigned long)seenKeys, (unsigned long)visited, (unsigned long)hiddenSkip,
            (unsigned long)bodyFail, (unsigned long)visibleFail, (unsigned long)dupes,
            candidate != nil, (unsigned long)stack.count, (unsigned long)defHits,
            [seenIdents componentsJoinedByString:@","],
            [seenDefs componentsJoinedByString:@"|"]]);
    }
    if (dupes) return nil;
    return stack.count ? nil : candidate;
}

static void GXKPunctHidePanel(void) {
    gPunctIndex = -1;
    gPunctPreText = nil;
    if (gPunctPanel) gPunctPanel.hidden = YES;
}

// 配色：皮肤与深浅都跟键盘本体走，和常用语面板同一套采样函数，不读系统外观开关——
// Gboard 皮肤可以和系统深浅模式不一致，读系统开关会出现「深色皮肤配白底弹层」。
static void GXKPunctRefreshTheme(void) {
    UIView *body = (gToolbarNineBody && gToolbarNineBody.window) ? gToolbarNineBody : nil;
    UIColor *skin = GXKPhraseSkinColor(body);
    UIColor *native = body ? GXKToolbarTextStyle(body, NULL) : nil;
    if (![native isKindOfClass:[UIColor class]]) native = nil;
    BOOL dark = GXKPhrasePrefersDark(body, skin, nil);
    gPunctSkinColor = skin;
    gPunctNativeTextColor = native;
    gPunctDark = dark;
}

static UIColor *GXKPunctPanelColor(void) {
    return GXKPhraseBackgroundColor(gPunctSkinColor, gPunctDark);
}

static UIColor *GXKPunctTextColor(void) {
    return GXKPhrasePrimaryTextColor(gPunctNativeTextColor, gPunctDark);
}

// 高亮块：深色皮肤上用白、浅色皮肤上用黑，透明度固定，两种底色下都读得清。
static UIColor *GXKPunctHighlightColor(void) {
    return [UIColor colorWithWhite:(gPunctDark ? 1.0 : 0.0) alpha:0.14];
}

static void GXKPunctApplyTheme(void) {
    if (!gPunctPanel) return;
    gPunctPanel.backgroundColor = GXKPunctPanelColor();
    gPunctPanel.layer.borderColor = GXKPhraseSeparatorColor(gPunctNativeTextColor, gPunctDark).CGColor;
    gPunctPanel.layer.shadowOpacity = gPunctDark ? 0.45f : 0.16f;
    for (NSUInteger i = 0; i < gPunctCells.count; i++) {
        BOOL on = ((NSInteger)i == gPunctIndex);
        gPunctCells[i].textColor = GXKPunctTextColor();
        gPunctCells[i].backgroundColor = on ? GXKPunctHighlightColor() : [UIColor clearColor];
    }
}

// 符号表或个数变了才重建格子：旧格子在弹层里就地删掉，弹层本身与遮挡登记都不重建。
static void GXKPunctSyncCells(NSArray<NSString *> *items) {
    if (!gPunctPanel || items == gPunctSymbolsInUse) return;
    for (UILabel *cell in gPunctCells) [cell removeFromSuperview];
    NSMutableArray<UILabel *> *cells = [NSMutableArray arrayWithCapacity:items.count];
    for (NSString *ch in items) {
        UILabel *cell = [[UILabel alloc] initWithFrame:CGRectZero];
        cell.text = ch;
        cell.font = [UIFont systemFontOfSize:20.0];
        cell.textColor = GXKPunctTextColor();
        cell.textAlignment = NSTextAlignmentCenter;
        cell.layer.cornerRadius = 6.0;
        cell.clipsToBounds = YES;
        [gPunctPanel addSubview:cell];
        [cells addObject:cell];
    }
    gPunctCells = cells;
    gPunctSymbolsInUse = items;
    gPunctIndex = -1;
}

// 弹层只建一次：格子常驻，显示/隐藏靠 hidden，避免每次长按都重建视图树。
static void GXKPunctBuildPanelIfNeeded(void) {
    GXKPunctRefreshTheme();
    if (gPunctPanel) {
        GXKPunctSyncCells(GXKPunctCandidatesForPage(gPunctPage));
        GXKPunctApplyTheme();
        return;
    }
    UIView *panel = [[UIView alloc] initWithFrame:CGRectZero];
    panel.layer.cornerRadius = 9.0;
    panel.layer.borderWidth = 1.0 / UIScreen.mainScreen.scale;
    panel.layer.shadowColor = [UIColor blackColor].CGColor;
    panel.layer.shadowRadius = 6.0;
    panel.layer.shadowOffset = CGSizeMake(0, 2);
    panel.clipsToBounds = NO;
    panel.hidden = YES;
    gPunctPanel = panel;
    GXKToolbarOwnViewRegister(panel); // 弹层连同它的格子都不进遮挡表。
    gPunctCells = @[];
    gPunctSymbolsInUse = nil;
    gPunctIndex = -1;
    GXKPunctSyncCells(GXKPunctCandidatesForPage(gPunctPage));
    GXKPunctApplyTheme();
}

static void GXKPunctHighlight(NSInteger index) {
    if (index == gPunctIndex) return;
    gPunctIndex = index;
    for (NSUInteger i = 0; i < gPunctCells.count; i++) {
        BOOL on = ((NSInteger)i == index);
        gPunctCells[i].backgroundColor = on ? GXKPunctHighlightColor() : [UIColor clearColor];
        gPunctCells[i].textColor = GXKPunctTextColor();
    }
}

// 定位：整排贴在键正上方，越界就夹回宿主内；上方放不下改贴下方。
static void GXKPunctLayoutPanel(void) {
    if (!gPunctPanel || !gPunctKey || !gPunctRoot) return;
    NSUInteger n = gPunctCells.count;
    if (!n) return;
    CGRect keyRect = [gPunctKey convertRect:gPunctKey.bounds toView:gPunctRoot];
    CGFloat hostW = gPunctRoot.bounds.size.width;
    CGFloat cellW = MIN(GXK_PUNCT_CELL_MAX, floor(hostW / (CGFloat)n));
    if (cellW < 16.0) cellW = 16.0;
    gPunctCellWidth = cellW;
    CGFloat panelW = cellW * (CGFloat)n;
    CGFloat x = CGRectGetMidX(keyRect) - panelW / 2.0;
    x = MAX(0.0, MIN(x, MAX(0.0, hostW - panelW)));
    CGFloat y = CGRectGetMinY(keyRect) - GXK_PUNCT_PANEL_HEIGHT - 8.0;
    if (y < 0.0) y = CGRectGetMaxY(keyRect) + 8.0;
    gPunctPanel.frame = CGRectMake(x, y, panelW, GXK_PUNCT_PANEL_HEIGHT);
    for (NSUInteger i = 0; i < n; i++) {
        gPunctCells[i].frame = CGRectMake(cellW * (CGFloat)i, 0, cellW, GXK_PUNCT_PANEL_HEIGHT);
    }
}

static NSInteger GXKPunctIndexAtPoint(CGPoint point) {
    NSUInteger n = gPunctCells.count;
    if (!n || gPunctCellWidth <= 0.0) return -1;
    NSInteger idx = (NSInteger)floor(point.x / gPunctCellWidth);
    if (idx < 0) idx = 0;
    if (idx > (NSInteger)n - 1) idx = (NSInteger)n - 1;
    return idx;
}

// preText 必须由调用方在隐藏弹层之前取：GXKPunctHidePanel 会把 gPunctPreText 清掉，
// 而这里靠它判断「原生是否已经先提交过一次」。曾经先 HidePanel 再 Commit，
// 导致 gPunctPreText 永远是 nil、去重分支永远进不去（真机日志 pre=-1）。
static void GXKPunctCommit(NSInteger index, NSString *preText) {
    NSArray<NSString *> *items = GXKPunctCandidatesForPage(gPunctPage);
    if (index < 0 || index >= (NSInteger)items.count) return;
    NSString *ch = items[(NSUInteger)index];
    UIViewController *vc = gCurrentVC;
    if (!vc || ![vc isKindOfClass:[UIInputViewController class]]) return;
    id<UITextDocumentProxy> proxy = ((UIInputViewController *)vc).textDocumentProxy;
    if (!proxy) return;
    // 长按被识别时原生触摸链已取消，正常情况下宿主文本没变；
    // 但若原生仍然提交了一次标点，这里先撤掉它，避免叠字（只认「恰好追加一个字符」）。
    NSString *now = proxy.documentContextBeforeInput;
    if (![now isKindOfClass:[NSString class]]) now = @"";
    BOOL nativeAlready = preText && now.length == preText.length + 1 && [now hasPrefix:preText];
    if (nativeAlready) [proxy deleteBackward];
    [proxy insertText:ch];
    GXKImpact(UIImpactFeedbackStyleLight);
    // [DIAG-punct] 上屏结果：pre/now 长度能区分「原生先提交了一次」与「文本没动」。
    GXKPunctDiagLog(@"cmt idx=%ld ch=%@ pre=%ld now=%ld native=%d", (long)index, ch,
                    (long)(preText ? (NSInteger)preText.length : -1), (long)now.length,
                    (int)nativeAlready);
}

@interface GXKPunctGestureTarget : NSObject <UIGestureRecognizerDelegate>
- (void)onPunctLongPress:(UILongPressGestureRecognizer *)gr;
@end

// 数字页单击用独立 delegate：长按那条 shouldReceiveTouch 的「拒绝必须留痕」是回归契约，
// 多挂一个识别器不能改变它的判断区间（合在一起会让 test_diag 取不到 touch reject）。
@interface GXKPunctTapTarget : NSObject <UIGestureRecognizerDelegate>
- (void)onPunctTap:(UITapGestureRecognizer *)gr;
@end

@implementation GXKPunctGestureTarget
- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gr shouldReceiveTouch:(UITouch *)touch {
    UIView *key = gPunctKey;
    UIView *root = gPunctRoot;
    if (gr != gPunctGesture || !GXKPunctGestureIsAttached(key, root)) {
        // 这里必须留痕：原来静默 return NO，「触摸没到」与「到了被拒」在日志里一模一样。
        if (GXKPunctDiagEnabled()) {
            if (gr != gPunctGesture) GXKPunctDiagLog(@"touch reject stale-gesture page=%ld",
                                                     (long)GXKPunctPageForKey(key));
            else GXKPunctDiagLog(@"touch reject not-attached page=%ld key=%@ host=%@",
                                 (long)GXKPunctPageForKey(key),
                                 key.restorationIdentifier ?: @"nil",
                                 gr ? NSStringFromClass(gr.view.class) : @"nil");
        }
        return NO;
    }
    // collection 覆盖全部数字，但只允许从当前标点格开始；其他格直接保留原生触摸链。
    CGPoint point = [touch locationInView:key];
    BOOL accept = CGRectContainsPoint(key.bounds, point);
    if (GXKPunctDiagEnabled()) {
        GXKPunctDiagLog(@"touch page=%ld host=%@ hit=%@ accept=%d p=(%.0f,%.0f)",
                        (long)GXKPunctPageForKey(key), NSStringFromClass(gr.view.class),
                        NSStringFromClass(touch.view.class), (int)accept, point.x, point.y);
    }
    return accept;
}

- (void)onPunctLongPress:(UILongPressGestureRecognizer *)gr {
    if (gr != gPunctGesture) return; // 旧 recognizer 的取消回调不能影响新分页弹层。
    UIView *root = gPunctRoot;
    // [DIAG-punct] touch 是实际触摸入口，lp 才是识别成功；两页共用这两条诊断路径。
    GXKPunctDiagLog(@"lp state=%ld root=%d page=%ld", (long)gr.state, root != nil, (long)gPunctPage);
    if (!root || !GXKPunctGestureIsAttached(gPunctKey, root) ||
        GXKPunctPageForKey(gPunctKey) != gPunctPage) { GXKPunctHidePanel(); return; }
    // 这一格已被长按接管：记一次印记，单击那边据此让路（不再用两条识别器互相依赖）。
    gPunctLongPressFired = YES;
    if (gr.state == UIGestureRecognizerStateBegan) {
        gPunctPage = GXKPunctPageForKey(gPunctKey); // 先认页，再按这一页的表建格子
        GXKPunctBuildPanelIfNeeded();
        if (gPunctPanel.superview != root) [root addSubview:gPunctPanel];
        GXKPunctLayoutPanel();
        gPunctPanel.hidden = NO;
        [root bringSubviewToFront:gPunctPanel];
        UIViewController *vc = gCurrentVC;
        if (vc && [vc isKindOfClass:[UIInputViewController class]]) {
            NSString *pre = ((UIInputViewController *)vc).textDocumentProxy.documentContextBeforeInput;
            gPunctPreText = [pre isKindOfClass:[NSString class]] ? pre : @"";
        } else {
            gPunctPreText = nil;
        }
        GXKPunctHighlight(GXKPunctIndexAtPoint([gr locationInView:gPunctPanel]));
        GXKImpact(UIImpactFeedbackStyleMedium);
        return;
    }
    if (gr.state == UIGestureRecognizerStateChanged) {
        if (gPunctPanel.hidden) return;
        GXKPunctHighlight(GXKPunctIndexAtPoint([gr locationInView:gPunctPanel]));
        return;
    }
    if (gr.state == UIGestureRecognizerStateEnded) {
        NSInteger index = gPunctIndex;
        NSString *preText = gPunctPreText; // 必须在 HidePanel 之前取：它会清掉 gPunctPreText。
        GXKPunctHidePanel();
        GXKPunctCommit(index, preText);
        return;
    }
    GXKPunctHidePanel(); // Cancelled / Failed：什么也不上屏
}
@end

@implementation GXKPunctTapTarget
- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gr shouldReceiveTouch:(UITouch *)touch {
    // 只认数字页这一格；按下瞬间把宿主文本记下来，供 onPunctTap: 核对原生是否抢先提交。
    // 每条拒绝路径都要留痕：真机上「单击出的是原生逗号」到底是没收到触摸、被拒，
    // 还是收到了又走了退让分支，光看代码分不出来——这一条路径此前一行日志都没有。
    if (gr != gPunctTapGesture) return NO;
    BOOL diag = GXKPunctDiagEnabled();
    UIView *key = gPunctKey;
    UIView *root = gPunctRoot;
    UIView *host = (key && root) ? GXKPunctGestureHostForKey(key, root) : nil;
    if (!key || !root || gr.view != host) {
        if (diag) GXKPunctDiagLog(@"tap reject host gr=%@ host=%@ key=%d root=%d",
                                  gr.view ? NSStringFromClass(gr.view.class) : @"nil",
                                  host ? NSStringFromClass(host.class) : @"nil",
                                  (int)(key != nil), (int)(root != nil));
        return NO;
    }
    if (!GXKPunctGestureIsAttached(key, root)) {
        if (diag) GXKPunctDiagLog(@"tap reject not-attached");
        return NO;
    }
    CGPoint point = [touch locationInView:key];
    if (!CGRectContainsPoint(key.bounds, point)) {
        if (diag) GXKPunctDiagLog(@"tap reject outside p=(%.0f,%.0f) bounds=(%.0f,%.0f)",
                                  point.x, point.y, key.bounds.size.width, key.bounds.size.height);
        return NO;
    }
    GXKPunctPage page = GXKPunctPageForKey(key);
    if (page != GXKPunctPageDigit) {
        if (diag) GXKPunctDiagLog(@"tap reject page=%ld", (long)page);
        return NO;
    }
    UIViewController *vc = gCurrentVC;
    if (!vc || ![vc isKindOfClass:[UIInputViewController class]]) {
        if (diag) GXKPunctDiagLog(@"tap reject no-proxy");
        return NO;
    }
    // 空输入框里 documentContextBeforeInput 返回 nil——这不是「判断不了」，就是「前面没有字」。
    // 1.6 真机日志：空框里第一次点 123 页标点键，被拒的那一次走的就是这条分支，
    // 这次触摸被拒就等于放原生上屏了「,」；从第二下起 pre 有值，单击才上屏小数点。
    NSString *pre = ((UIInputViewController *)vc).textDocumentProxy.documentContextBeforeInput;
    if (![pre isKindOfClass:[NSString class]]) pre = @"";
    gPunctTapPreText = pre;
    gPunctLongPressFired = NO; // 新的一次触摸：上一次长按的印记不能带到这一击上。
    if (diag) GXKPunctDiagLog(@"tap accept p=(%.0f,%.0f) pre=%ld", point.x, point.y, (long)pre.length);
    return YES;
}

// 数字页单击：这一格原生提交的是「,」，这里把它换成小数点。
// 单击识别成功就取消原生触摸链，正常情况下原生不会再提交；
// 万一它抢先交了一次，下面按「按下时的文本」长度核对并撤掉那个字符。
- (void)onPunctTap:(UITapGestureRecognizer *)gr {
    if (gr != gPunctTapGesture) return;
    BOOL diag = GXKPunctDiagEnabled();
    if (diag) GXKPunctDiagLog(@"tap fire state=%ld lp=%d pre=%ld", (long)gr.state,
                              (int)gPunctLongPressFired,
                              (long)(gPunctTapPreText ? (NSInteger)gPunctTapPreText.length : -1));
    // 长按弹层已经接管这一格：单击必须让路，否则滑选结束后还会再上屏一个字符。
    // 这条让路原先靠 requireGestureRecognizerToFail:，那会把两条识别器的生命周期绑在一起。
    if (gPunctLongPressFired) { gPunctLongPressFired = NO; return; }
    NSString *pre = gPunctTapPreText;
    gPunctTapPreText = nil;
    UIView *key = gPunctKey;
    if (!key || ![pre isKindOfClass:[NSString class]]) {
        if (diag) GXKPunctDiagLog(@"tap skip no-pre");
        return;
    }
    if (GXKPunctPageForKey(key) != GXKPunctPageDigit) { // 拼音页单击保持原生「，」
        if (diag) GXKPunctDiagLog(@"tap skip page=%ld", (long)GXKPunctPageForKey(key));
        return;
    }
    dispatch_async(dispatch_get_main_queue(), ^{
        UIViewController *vc = gCurrentVC;
        if (!vc || ![vc isKindOfClass:[UIInputViewController class]]) return;
        id<UITextDocumentProxy> proxy = ((UIInputViewController *)vc).textDocumentProxy;
        if (!proxy) return;
        NSString *now = proxy.documentContextBeforeInput;
        if (![now isKindOfClass:[NSString class]]) now = @"";
        BOOL nativeOnly = now.length == pre.length + 1 && [now hasPrefix:pre];
        if (!nativeOnly && now.length != pre.length) {
            GXKPunctDiagLog(@"tap bail pre=%ld now=%ld", (long)pre.length, (long)now.length);
            return; // 文本被别的东西改过：不猜，保持原样
        }
        if (nativeOnly) [proxy deleteBackward];
        [proxy insertText:GXK_PUNCT_DIGIT_TAP_TEXT];
        GXKImpact(UIImpactFeedbackStyleLight);
        GXKPunctDiagLog(@"tap digit pre=%ld now=%ld native=%d", (long)pre.length, (long)now.length,
                        (int)nativeOnly);
    });
}
@end

static GXKPunctGestureTarget *gPunctTarget;
static GXKPunctTapTarget *gPunctTapTargetObj;

// 拆掉数字页的单击识别器。1.5 起两条识别器互不依赖：1.4 用 requireGestureRecognizerToFail:
// 把单击和长按绑成一条生命周期链，而拆卸时又是先放掉长按（见 GXKPunctDetach）——真机刚装上
// 1.4 就报「点中英键键盘闪退」，今天唯一的手势层改动就是这条链。所以这里既不建依赖，
// 也统一先拆单击再拆长按，不留「还活着的识别器等已经释放的那条」。
static void GXKPunctDetachTap(void) {
    if (gPunctTapGesture) {
        GXKPunctDiagLog(@"tap detach view=%@",
                        gPunctTapGesture.view ? NSStringFromClass(gPunctTapGesture.view.class) : @"nil");
        [gPunctTapGesture.view removeGestureRecognizer:gPunctTapGesture];
        gPunctTapGesture = nil;
    }
    if (gPunctKey) objc_setAssociatedObject(gPunctKey, GXK_PUNCT_TAP_ASSOC_KEY, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    gPunctLongPressFired = NO;
}

// 数字页单击识别器单独挂：原生复用可能把它摘掉，布局快路径里能就地补回。
// 单击识别成功就取消原生那条触摸链（cancelsTouchesInView = YES），原生不再提交「,」，
// 只由 onPunctTap: 写一个小数点；万一原生抢先提交了一次，那边还会按文本长度核掉。
// 与长按之间只留「先到者接管」的印记（gPunctLongPressFired），不建跨识别器依赖。
static void GXKPunctAttachTap(UIView *key, UIView *host) {
    if (!key || !host || !gPunctGesture) return;
    GXKPunctDetachTap();
    if (!gPunctTapTargetObj) gPunctTapTargetObj = [[GXKPunctTapTarget alloc] init];
    UITapGestureRecognizer *tap =
        [[UITapGestureRecognizer alloc] initWithTarget:gPunctTapTargetObj action:@selector(onPunctTap:)];
    tap.cancelsTouchesInView = YES;
    tap.delaysTouchesBegan = NO;
    tap.delaysTouchesEnded = NO;
    tap.delegate = gPunctTapTargetObj;
    objc_setAssociatedObject(key, GXK_PUNCT_TAP_ASSOC_KEY, tap, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    gPunctTapGesture = tap;
    [host addGestureRecognizer:tap];
    GXKPunctDiagLog(@"tap attach host=%@ ges=%lu", NSStringFromClass(host.class),
                    (unsigned long)host.gestureRecognizers.count);
}

// 布局拍/重挂后的校正：数字页该有且只有一条单击识别器；拼音页（中英键所在那一页）
// 一条都不要，那里保持 1.3 的手势集合，只有长按。
static void GXKPunctSyncTap(UIView *key, UIView *root) {
    UIView *host = GXKPunctGestureHostForKey(key, root);
    if (!key || !host || !gPunctGesture || GXKPunctPageForKey(key) != GXKPunctPageDigit) {
        GXKPunctDetachTap();
        return;
    }
    if (gPunctTapGesture && gPunctTapGesture.view == host) return;
    GXKPunctAttachTap(key, host);
}

static void GXKPunctDetach(void) {
    if (gPunctKey) { gDiagDetach++; } // [DIAG-punct]
    GXKPunctHidePanel();
    GXKPunctDetachTap(); // 先拆单击，再拆长按：两条识别器之间没有依赖，谁也不等谁。
    if (gPunctGesture) {
        [gPunctGesture.view removeGestureRecognizer:gPunctGesture];
        gPunctGesture = nil;
    }
    if (gPunctKey) objc_setAssociatedObject(gPunctKey, GXK_PUNCT_ASSOC_KEY, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    gPunctTapPreText = nil;
    if (gPunctPanel.superview) [gPunctPanel removeFromSuperview];
    gPunctKey = nil;
    gPunctRoot = nil;
}

static void GXKPunctAttach(UIView *key, UIView *root) {
    UIView *host = GXKPunctGestureHostForKey(key, root);
    if (!host) return;
    if (!gPunctTarget) gPunctTarget = [[GXKPunctGestureTarget alloc] init];
    UILongPressGestureRecognizer *gr =
        [[UILongPressGestureRecognizer alloc] initWithTarget:gPunctTarget
                                                      action:@selector(onPunctLongPress:)];
    gr.minimumPressDuration = GXK_PUNCT_HOLD_DELAY;
    gr.allowableMovement = 24.0;
    // 只有长按被识别才取消这一格的触摸链；普通点击时识别失败，触摸原样下发给键。
    gr.cancelsTouchesInView = YES;
    gr.delaysTouchesBegan = NO;
    gr.delaysTouchesEnded = NO;
    gr.delegate = gPunctTarget;
    objc_setAssociatedObject(key, GXK_PUNCT_ASSOC_KEY, gr, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    gPunctGesture = gr;
    gPunctKey = key;
    gPunctRoot = root;
    gPunctPage = GXKPunctPageForKey(key);
    [host addGestureRecognizer:gr];
    GXKPunctSyncTap(key, root); // 数字页单击：上屏小数点；拼音页不挂
    // [DIAG-punct] 同时记录视觉键与真实触摸宿主，不能只靠内部 key 的 uie=1 判断。
    gDiagAttach++;
    if (GXKPunctDiagEnabled()) {
        CGRect r = [key convertRect:key.bounds toView:root];
        GXKPunctDiagLog(@"att ident=%@ def=%@ page=%ld cls=%@ host=%@ f=(%.0f,%.0f,%.0f,%.0f) uie=%d ges=%lu inBody=%d vis=%d",
                        key.restorationIdentifier ?: @"nil", GXKPunctKeyDefinitionID(key) ?: @"nil",
                        (long)gPunctPage, NSStringFromClass(key.class), NSStringFromClass(host.class),
                        r.origin.x, r.origin.y, r.size.width, r.size.height,
                        (int)host.userInteractionEnabled, (unsigned long)host.gestureRecognizers.count,
                        GXKNineKeyBodyForKey(key, root) != nil, (int)GXKKeyIsVisible(key, root));
    }
}

// 布局拍里调用：至多一次全树定位，键没变时只做一次指针比较。
static void GXKPunctPopupUpdate(UIViewController *vc) {
    if (!vc || vc != gCurrentVC || !vc.isViewLoaded) return;
    UIView *root = vc.view;
    GXKPunctDiagAttachHud(root); // [DIAG-punct] HUD 常驻，每拍校准一次
    GXKPunctDiagHud();
    // 常数级快路径：上一帧的键仍然在同一次布局里、仍然可见、手势还在，就不扫全树。
    UIView *key = gPunctKey;
    // 探针只在结果变化时落盘：每拍都记会重新把缓冲刷爆。
    if (GXKPunctDiagEnabled()) {
        // 探针每次都要对键中心做一次全树 hitTest，是这一拍里最贵的一项。
        // 它只服务「触摸被谁接住」的排查；功能正常时没必要每拍都问，限到 1 秒一次。
        static NSString *lastProbe;
        static CFTimeInterval lastProbeAt;
        CFTimeInterval probeNow = CACurrentMediaTime();
        if (probeNow - lastProbeAt >= 1.0) {
            lastProbeAt = probeNow;
            NSString *probe = GXKPunctProbeKey(root);
            if (![probe isEqualToString:lastProbe]) {
                GXKPunctDiagLog(@"%@", probe);
                lastProbe = probe;
            }
        }
    }
    if (GXKPunctGestureIsAttached(key, root)) {
        // 原生复用可能只摘掉单击识别器：补挂一次，否则单击会悄悄退回原来的「,」。
        // 反过来，非数字页必须一条都不留。
        GXKPunctSyncTap(key, root);
        if (gPunctPanel && gPunctPanel.superview != root) [root addSubview:gPunctPanel];
        // 原生复用键体时按当前加载的分页重算符号表，不按共用模型猜页。
        GXKPunctPage page = GXKPunctPageForKey(key);
        if (page != gPunctPage) {
            gPunctPage = page;
            if (gPunctPanel) GXKPunctSyncCells(GXKPunctCandidatesForPage(page));
        }
        // 弹层正显示时键盘可能因旋转/高度变化重排，跟着键走一次；隐藏时零成本。
        if (gPunctPanel && !gPunctPanel.hidden) {
            GXKPunctLayoutPanel();
            [root bringSubviewToFront:gPunctPanel];
        }
        gDiagFast++; // [DIAG-punct] 快路径仍指向同一个键：手势应当仍在
        return;
    }
    GXK_PERF_BEGIN(gxkPunc); // [DIAG-perf] 标点键全树定位
    UIView *found = GXKPunctFindKey(root);
    GXK_PERF_END(gxkPunc, GXKPerfPunct);
    if (!found) {
        // [DIAG-punct] 只记状态变化，避免每帧刷屏。
        if (gPunctKey) GXKPunctDiagLog(@"det no-key (was %@ def=%@)",
                                      gPunctKey.restorationIdentifier ?: @"nil",
                                      GXKPunctKeyDefinitionID(gPunctKey) ?: @"nil");
        GXKPunctDetach();
        return;
    }
    GXKPunctDiagLog(@"hit new key %@ def=%@", found.restorationIdentifier ?: @"nil",
                    GXKPunctKeyDefinitionID(found) ?: @"nil");
    GXKPunctDetach();
    GXKPunctAttach(found, root);
    if (gPunctPanel && gPunctPanel.superview != root) [root addSubview:gPunctPanel];
}

static void GXKPunctPopupTeardown(void) {
    GXKPunctDetach();
}

#endif  // GXK_PUNCT_POPUP_H
