// Current native contents outrank the toolbar. Discovery is event-scoped; reuse reads live views.
#ifndef GXK_TOOLBAR_VISIBILITY_H
#define GXK_TOOLBAR_VISIBILITY_H
static __weak UIView *gToolbarObstacleRoot;
static __weak UIView *gToolbarObstacleLogo;
static NSHashTable<UIView *> *gToolbarObstacles;
static NSHashTable<UIView *> *gToolbarKeyboardBodies;
// 只在「谁挡着 band」真的变了时前进：文本变化、会话切换、视图增删。
// 纯几何布局回调不动它——那是每帧几十次的事件，拿它当内容信号等于每帧重建遮挡表。
static NSUInteger gToolbarContentEpoch;
static NSUInteger gToolbarObstacleEpoch;
static BOOL gToolbarObstacleComplete;
// 自家视图（诊断 HUD、标点弹层）不是原生内容。它们一旦被当成遮挡物，
// band 的右边界会被压到左边界，宽度判成 0，整条工具条静默消失。
// 用弱表按指针精确排除：tag 会和 gkx.m 里的 0x47584B5x 常量冲突。
static NSHashTable<UIView *> *gToolbarOwnViews;
static void GXKToolbarOwnViewRegister(UIView *view) {
    if (!view) return;
    if (!gToolbarOwnViews) gToolbarOwnViews = [NSHashTable weakObjectsHashTable];
    [gToolbarOwnViews addObject:view];
    // 已建好的遮挡表可能已经收录了这个视图，代次自增让下一次测量重建。
    gToolbarContentEpoch++;
}

// A successful empty rect means no visible content; NO means unproven geometry.
static BOOL GXKToolbarClippedViewRect(UIView *view, UIView *root, BOOL overflow, CGRect *outRect) {
    *outRect = CGRectZero;
    if (!view || !root.window || view.window != root.window ||
        (view != root && ![view isDescendantOfView:root])) return NO;
    CGRect visible = overflow ? root.layer.bounds : [view.layer convertRect:view.layer.bounds toLayer:root.layer];
    BOOL invisible = CGRectIsEmpty(visible);
    if (!invisible && !GXKToolbarFiniteRect(visible)) return NO;
    NSUInteger depth = 0;
    for (CALayer *ancestor = view.layer; ancestor && depth++ < 64; ancestor = ancestor.superlayer) {
        // Model bounds/opacity may already be empty while a presentation layer is still visible.
        // No empty-space success is allowed before the entire ancestry has been validated.
        if (ancestor.animationKeys.count || !CATransform3DIsIdentity(ancestor.transform) ||
            !CATransform3DIsIdentity(ancestor.sublayerTransform)) return NO;
        if (ancestor.hidden || ancestor.opacity < 0.05) invisible = YES;
        // A mask can only remove pixels, so its full bounds remain a conservative obstacle.
        if (ancestor.masksToBounds || ancestor == root.layer) {
            CGRect clip = [ancestor convertRect:ancestor.bounds toLayer:root.layer];
            if (CGRectIsEmpty(clip)) invisible = YES;
            else if (!GXKToolbarFiniteRect(clip)) return NO;
            if (!invisible) {
                visible = CGRectIntersection(visible, clip);
                invisible = CGRectIsEmpty(visible);
                if (!invisible && !GXKToolbarFiniteRect(visible)) return NO;
            }
        }
        if (ancestor == root.layer) { *outRect = invisible ? CGRectZero : visible; return YES; }
    }
    return NO;
}

static BOOL GXKToolbarContentRect(UIView *view, UIView *root, CGRect *outRect) {
    *outRect = CGRectZero;
    CGRect carrier = CGRectZero;
    // Even nil image/text/items must not bypass an active layer or ancestor animation.
    if (!GXKToolbarClippedViewRect(view, root, NO, &carrier)) return NO;
    Class keyClass = GXKClassCached(@"GKBSoftKeyView", &gCachedKeyClass);
    BOOL key = (keyClass && [view isKindOfClass:keyClass]) || [view isKindOfClass:[UIButton class]];
    if (!key && [view isKindOfClass:[UICollectionView class]]) {
        UICollectionView *collection = (UICollectionView *)view;
        BOOL populated = collection.visibleCells.count > 0;
        NSInteger sections = collection.numberOfSections;
        if (sections > 64) populated = YES;
        for (NSInteger section = 0; !populated && section < sections; section++)
            if ([collection numberOfItemsInSection:section] > 0) populated = YES;
        if (!populated) return YES; // Supplementary/custom descendants are registered separately.
    } else if (!key && [view isKindOfClass:[UILabel class]]) {
        UILabel *label = (UILabel *)view;
        if (!(label.text.length > 0 || label.attributedText.length > 0)) return YES;
    } else if (!key && [view respondsToSelector:@selector(image)]) {
        UIImage *image = [(id<GXKNativeIconContent>)view image];
        BOOL animated = [view isKindOfClass:[UIImageView class]] && [(UIImageView *)view isAnimating];
        if (![image isKindOfClass:[UIImage class]] && !animated) return YES;
        // Physical image geometry has no 8..64pt anchor-size authorization.
        if (GXKToolbarVisibleImageRect(view, root, outRect)) return YES;
        // Unsupported drawing may extend beyond an unclipped carrier. Never infer empty space.
        CALayer *layer = view.layer;
        BOOL bounded = layer.masksToBounds || [layer.contentsGravity isEqualToString:kCAGravityResize] ||
                       [layer.contentsGravity isEqualToString:kCAGravityResizeAspect];
        return GXKToolbarClippedViewRect(view, root, !bounded, outRect);
    }
    // Native keys/buttons own their complete clipped hit regions, even with empty title/image.
    *outRect = carrier;
    return YES;
}

// 便宜的几何前置筛：裁剪只会把矩形缩小，绝不会放大。所以「未裁剪的 layer 矩形」
// 都不碰 band 的视图，裁剪之后更不可能碰到，可以整段跳过昂贵的祖先链校验
// （GXKToolbarClippedViewRect 每层都要 convertRect + 两次 CATransform3DIsIdentity，深 64 层）。
//
// 只在几何可证时给结论，其余一律返回 YES 落回完整路径：
// - 有动画：presentation 位置可能已经离开模型位置；
// - 非恒等变换：同上；
// - 响应 image 且 layer 不裁剪：绘制可能溢出自身 bounds（走 overflow 分支时算的是整棵树）。
static BOOL GXKToolbarViewMayReachBand(UIView *view, UIView *root, CGRect band) {
    if (!view || !root) return YES;
    CALayer *layer = view.layer;
    if (!layer || layer.animationKeys.count) return YES;
    if (!CATransform3DIsIdentity(layer.transform) ||
        !CATransform3DIsIdentity(layer.sublayerTransform)) return YES;
    Class keyClass = GXKClassCached(@"GKBSoftKeyView", &gCachedKeyClass);
    BOOL rectOwned = (keyClass && [view isKindOfClass:keyClass]) ||
                     [view isKindOfClass:[UIButton class]] ||
                     [view isKindOfClass:[UICollectionView class]] ||
                     [view isKindOfClass:[UILabel class]];
    if (!rectOwned && [view respondsToSelector:@selector(image)]) {
        BOOL bounded = layer.masksToBounds ||
                       [layer.contentsGravity isEqualToString:kCAGravityResize] ||
                       [layer.contentsGravity isEqualToString:kCAGravityResizeAspect];
        if (!bounded) return YES; // 可能溢出自身 bounds：几何不可证。
    }
    // 祖先上还在跑的动画会让 presentation 位置离开模型位置：convertRect 只算模型值，
    // 这时不能给否定结论。这条只看 animationKeys，不做任何 convertRect，仍然便宜。
    for (CALayer *ancestor = layer.superlayer; ancestor; ancestor = ancestor.superlayer) {
        if (ancestor.animationKeys.count) return YES;
        if (ancestor == root.layer) break;
    }
    CGRect raw = [layer convertRect:layer.bounds toLayer:root.layer];
    if (!GXKToolbarFiniteRect(raw)) return YES;
    return !CGRectIsEmpty(CGRectIntersection(raw, band));
}

static BOOL GXKToolbarContentBlocks(UIView *view, UIView *root, CGRect band) {
    CGRect rect = CGRectZero;
    if (!GXKToolbarContentRect(view, root, &rect)) return YES;
    return !CGRectIsEmpty(CGRectIntersection(rect, band));
}

// 右边界测量本身就是一次完整的遮挡证明：GXKToolbarNativeRightBoundary 对每个可能
// 碰到 strip 的视图都算过真实内容矩形，碰到的把右边界推到它左边。候选 band 由 strip 收缩
// 右边得到，是 strip 的子集，因此候选内不可能有遮挡。
//
// 于是 GXKToolbarNativeSpaceClear 在同一拍里是重复劳动：它要再跑一次
// GXKToolbarPrepareNativeObstacles（每个键盘体一次可见性链）加一整轮
// GXKToolbarContentBlocks（每个遮挡项一次祖先链 convertRect）。1.7 真机日志里
// bTb 占 beat 的 65%，两轮遮挡循环就是主要成本。
//
// 只在几何上可证时给结论：row 不是测量时的那个、band 不是被证明的那一条、
// 或守卫没跑过，一律落回完整校验。band 用 row 自己的坐标传入，判定是精确相等。
static BOOL GXKToolbarBandIsProvenClear(UIView *row, CGRect band) {
    if (!row || !GXKToolbarFiniteRect(band)) return NO;
    if (!gToolbarBandProofPrepared || gToolbarBandProofRow != row) return NO;
    return CGRectContainsRect(gToolbarBandProofBand, band);
}

static BOOL GXKToolbarPrepareNativeObstacles(UIView *root, UIView *logo) {
    if (!root || !logo || ![logo isDescendantOfView:root]) return NO;
    BOOL rebuild = gToolbarObstacleRoot != root || gToolbarObstacleLogo != logo ||
                   gToolbarObstacleEpoch != gToolbarContentEpoch ||
                   !gToolbarObstacleComplete;
    if (!rebuild) {
        for (UIView *view in gToolbarObstacles) {
            if (![view isDescendantOfView:root]) { rebuild = YES; break; }
        }
    }
    if (!rebuild) {
        for (UIView *body in gToolbarKeyboardBodies) {
            if (![body isDescendantOfView:root]) { rebuild = YES; break; }
        }
    }
    if (rebuild) {
        gToolbarObstacleRoot = root;
        gToolbarObstacleLogo = logo;
        gToolbarObstacleEpoch = gToolbarContentEpoch;
        gToolbarObstacleComplete = NO;
        gToolbarObstacles = [NSHashTable weakObjectsHashTable];
        gToolbarKeyboardBodies = [NSHashTable weakObjectsHashTable];
        Class keyClass = GXKClassCached(@"GKBSoftKeyView", &gCachedKeyClass);
        Class nineClass = GXKClassCached(@"GKB9KeysSoftKeyboardView", &gCachedNineKeyClass);
        Class qwertyClass = GXKClassCached(@"GKBZhQwertySoftKeyboardView", &gCachedQwertyClass);
        if (!keyClass || !nineClass || !qwertyClass) return NO;
        NSMutableArray<UIView *> *pending = [NSMutableArray arrayWithObject:root];
        NSUInteger visited = 0;
        while (pending.count && visited++ < 800) {
            UIView *view = pending.lastObject;
            [pending removeLastObject];
            if (view == logo || view == gToolbarStack || view.tag == GXK_ACTION_TAG ||
                [gToolbarOwnViews containsObject:view]) continue; // 自家视图不是原生遮挡。
            // Hidden keyboard owners are registered too: a 9→26 switch can reuse both objects.
            if ([view isKindOfClass:nineClass] || [view isKindOfClass:qwertyClass])
                [gToolbarKeyboardBodies addObject:view];
            // Include hidden objects in the registry: they may become visible without replacement.
            BOOL key = [view isKindOfClass:keyClass];
            BOOL collection = [view isKindOfClass:[UICollectionView class]];
            BOOL leaf = key || [view isKindOfClass:[UIButton class]];
            // Register the carrier even while its image is nil; contents can appear without an epoch change.
            BOOL icon = [view respondsToSelector:@selector(image)];
            // Supplementary/reusable cells can draw without a label or image child.
            BOOL reusable = [view isKindOfClass:[UICollectionReusableView class]];
            if (leaf || collection || icon || reusable || [view isKindOfClass:[UILabel class]]) [gToolbarObstacles addObject:view];
            if (!leaf) [pending addObjectsFromArray:view.subviews];
        }
        if (pending.count) return NO; // Partial traversal cannot authorize the registry.
        gToolbarObstacleComplete = YES;
    }
    // Revalidate owners on every reuse, independently of whether their keys overlap the band.
    Class nineClass = GXKClassCached(@"GKB9KeysSoftKeyboardView", &gCachedNineKeyClass);
    Class qwertyClass = GXKClassCached(@"GKBZhQwertySoftKeyboardView", &gCachedQwertyClass);
    BOOL nineVisible = NO;
    for (UIView *body in gToolbarKeyboardBodies) {
        if (!GXKKeyIsVisible(body, root)) continue;
        if ([body isKindOfClass:nineClass]) nineVisible = YES; // Nine-key inherits the QWERTY class.
        else if ([body isKindOfClass:qwertyClass]) return NO; // Independent 26-key body keeps native.
    }
    if (!nineVisible) return NO;
    return YES;
}

// Same live content owner as the final overlap check. No sibling-frame occupancy inference.
static BOOL GXKToolbarNativeRightBoundary(UIView *root, UIView *logo, CGRect strip, CGFloat *outRight) {
    if (!GXKToolbarPrepareNativeObstacles(root, logo)) return NO;
    // 遮挡表就绪且键盘体守卫通过：这一次测量同时就是「本拍无遮挡」的证据。
    gToolbarBandProofPrepared = YES;
    CGFloat right = CGRectGetMaxX(strip);
    for (UIView *view in gToolbarObstacles) {
        if (!GXKToolbarViewMayReachBand(view, root, strip)) continue; // 便宜前置筛
        CGRect rect = CGRectZero;
        if (!GXKToolbarContentRect(view, root, &rect)) return NO;
        if (CGRectIsEmpty(CGRectIntersection(rect, strip))) continue;
        CGFloat edge = MAX(CGRectGetMinX(strip), CGRectGetMinX(rect));
        if (edge < right) right = edge;
    }
    *outRight = right;
    return YES;
}

static BOOL GXKToolbarNativeSpaceClear(UIView *root, UIView *logo, CGRect band) {
    if (!root || !logo || !CGRectContainsRect(root.bounds, band)) return NO;
    GXK_PERF_BEGIN(gxkObst); // [DIAG-perf] 原生遮挡表：重建或复用
    BOOL ready = GXKToolbarPrepareNativeObstacles(root, logo);
    GXK_PERF_END(gxkObst, GXKPerfObstacles);
    if (!ready) return NO;
    for (UIView *view in gToolbarObstacles) {
        if (!GXKToolbarViewMayReachBand(view, root, band)) continue; // 便宜前置筛
        if (GXKToolbarContentBlocks(view, root, band)) return NO;
    }
    return YES;
}
#endif
