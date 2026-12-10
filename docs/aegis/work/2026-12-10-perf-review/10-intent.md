# 内存占用与运行时流畅度：静态分析清单

> 状态：**纯静态分析，未在真机上做过 profiling**。下文「影响大小」是按代码热路径出现频率与代价估的排序，不是实测数字。
> 基线：`23b85be`（App Group 运行时解析落地后）。
> 本文只做记录，不含任何代码改动。

## 分析方法与已知局限

- 通读了 `dylib/gkx.m`（3886 行）、`action_key_display.h`、`toolbar_layout.h`、`toolbar_visibility.h`、`punct_diag.h`、`punct_popup.h`、`symbol_doubletap.h`。
- **没有** Instruments / Allocations / Time Profiler 数据，也没有真机日志。
- 因此：条目「值得改」的判断基于代码结构（扫描上限、调用频率、分配点），不是基于火焰图。任何改动都必须真机验证，本机没有 clang，Python 契约测试证明不了性能。
- 键盘扩展的内存上限通常 30–50 MB（见 `agent.md` 避坑 3），超出即被 Jetsam 静默强杀且无崩溃堆栈。

---

## 一、内存

### 1. `gToolbarSelectAllText` 无超时释放（真实泄漏）

**位置**：`gkx.m:1404` 声明，`gkx.m:1682` 赋值。

`onSelectAll` 把整段文档文本强引用到 static 变量：

```objc
gToolbarSelectAllText = text;
gToolbarSelectAllAt = [NSDate timeIntervalSinceReferenceDate];
```

只在两条路径置 nil：

- `onCut` 里有选区时（`gkx.m:1726`）
- `onCut` 里走「全选→剪切」快捷路径时（`gkx.m:1740`）

`viewWillDisappear` 的清理清单（`gkx.m:1929-1946`）**没有**这一项。用户点了「全选」但没点「剪切」，这段文本就一直驻留到下次全选覆盖或进程被杀。

`GXK_SELECT_ALL_WINDOW`（15 秒）只在 `onCut` 使用时判时间，从不主动清。

**量级**：`documentContextBeforeInput` 会被系统截断（代码注释已说明），估计几 KB 到几十 KB，不是 MB 级。但键盘扩展预算紧张，白占没理由。

**修法**：`viewWillDisappear` 里加 `gToolbarSelectAllText = nil;`；`onCut` 判超时分支后同样置 nil。

---

### 2. `NSUserDefaults` 反复新建（6 处）

**位置**：`gkx.m:2162`、`gkx.m:2302`、`gkx.m:2949`、`gkx.m:3164`、`punct_diag.h:42`、`punct_popup.h:82`。

每处都是 `[[NSUserDefaults alloc] initWithSuiteName:GXKGroup]` 新建对象。

其中 `GXKPunctDiagEnabled`（`punct_diag.h:36-49`）每 0.5 秒新建一个——它缓存的是**布尔值**，不是对象本身，所以对象每半秒被丢弃重建一次。

`23b85be` 加入的 swizzle 让每次新建都要走 `gxk_initWithSuiteName` → `GXKRedirectAppGroup` → `GXKResolvedAppGroup`。解析结果有静态缓存（只算一次），但每次仍是几次消息发送 + 一次 `hasPrefix:`。

**修法**：仿照已有的 `GXKPhraseDefaults()`（`gkx.m:2297`）加一个 `GXKGroupDefaults()` 单例，6 处全部改用。`GXKPhraseDefaults` 已经是「static 缓存 + tried 标记」的正确写法，直接复用那个模式。

---

### 3. `gViewKindCache` 无上限、无清理

**位置**：`gkx.m:326` 声明，`gkx.m:328-346` 使用。

按类指针缓存视图种类（plain / composing / softkey / candidates），键是 `[NSValue valueWithPointer:]`。这个缓存**永远不清理**，`viewWillDisappear` 也不碰它。

实际风险低：类指针总数就几十个（Gboard 的视图类有限），缓存条目数有天然上界。但如果宿主在某些路径上动态生成类（KVO 会生成 `NSKVONotifying_*` 子类），条目会缓慢增长。

**修法**：低成本。可以在 `viewWillDisappear` 里清空，或改成 `NSMapTable` 带容量上限。优先级低于前两条。

---

### 4. 词库常驻内存（已优化过，不建议再压）

`agent.md` 避坑 3 已记录：全量词库 10 MB+ 会瞬间触发 Jetsam，现在压到 6 万词 / 1.61 MB，运行时增量 4–6 MB。

这是内存占用的**大头**，但已经做过三轮优化（条数上限、清空 comment、Protobuf 精简）。继续压会直接伤输入质量（词少、联想差），不建议动。

---

## 二、CPU / 流畅度

### 5. 全树扫描里的 KVC 与 Foundation 装箱（最热路径）

**位置**：`GXKComposingFullScan`，`gkx.m:379-437`，最多 1500 节点，0.25 秒一次。

两处代价：

**（a）KVC 读文字** —— `gkx.m:396-409`

```objc
if ([v respondsToSelector:@selector(text)]) {
    NSString *t = [v valueForKey:@"text"];
}
```

KVC 走 `_findKey` 的 ivar 查找链 + 方法解析，比直接发消息慢一个数量级；而且外面还套了一层 `respondsToSelector:` 双判。

**（b）类名判定装箱** —— `gkx.m:328-346`

```objc
NSValue *key = [NSValue valueWithPointer:(__bridge const void *)cls];
NSNumber *cached = gViewKindCache[key];
```

每个节点都要做一次 `NSValue` 装箱 + 一次 `NSNumber` 装箱 + 一次字典哈希查找。类指针总共就几十个，每个节点却要付这个成本。

**修法**：

- KVC 换成缓存的 `SEL`（`@selector(text)` / `@selector(attributedText)`）+ 强转 `objc_msgSend`。
- 类名判定换成 `class_getName` + `strcmp`，或把 kind 直接存进类的关联对象（`objc_getAssociatedObject`），彻底去掉 Foundation 装箱。

**风险**：这是最热的路径，改错会直接崩键盘。一次只改一处，真机验证。

---

### 6. `sizeWithAttributes` 在每键 reconcile 里重复测量

**位置**：`action_key_display.h:210`

```objc
CGSize textSize = font ? [title sizeWithAttributes:@{NSFontAttributeName:font}] : CGSizeZero;
```

每个按键、每次 reconcile 都测一次标题尺寸。但标题只有「重输 / 收起 / 换行」三种，字体在一次布局内不变。

`GXKUpdateActionKey` 被 0.2 秒轮询调用（`gkx.m:1787`），每次遍历所有已绑定键。三个键 × 每秒 5 次 = 每秒 15 次文本排版，纯属浪费。

`gkx.m:1559` 的工具条标题测量同理。

**修法**：按 `(标题, 字体指针)` 缓存 `CGSize`，字体变了才重测。三个标题 × 一两种字体 = 个位数缓存条目。

---

### 7. `NSHashTable.allObjects` 每次分配数组

**位置**：`action_key_display.h:335`、`gkx.m:829`、`gkx.m:1304`。

```objc
for (UIView *key in gActionDisplayKeys.allObjects) GXKReconcileActionDisplay(key);
```

`allObjects` 每次调用都新建一个 `NSArray`。前两处是每轮询（0.2 秒）一次，虽然元素只有几个，但完全没必要。

**修法**：改用 `objectEnumerator` 边遍历边处理。**注意**：这三处的原写法都是「先快照、后遍历中可能改表」，直接换成 `objectEnumerator` 会改变语义（遍历中修改哈希表是未定义行为）。必须逐处确认循环体里有没有 `addObject` / `removeObject`，没有才能换。

---

### 8. `GXKKeyIsVisible` 在扫描循环里的坐标转换

**位置**：`gkx.m:605-617`，被 `GXKFindNineKeyEmojiKey`、`GXKFindLangKey`、`GXKPunctFindKey`、`GXKToolbarScan` 的候选判定反复调用。

每次调用都做 `convertRect:toView:` 并沿 superview 链逐级裁剪。在 1500 节点扫描里，每个候选键都要付一次 O(深度) 的坐标转换。

**修法**：先按 `restorationIdentifier` 与类指针筛出候选，再判可见性。现有代码已部分做到（先判 `isKindOfClass` 再判 `GXKKeyIsVisible`），但 `GXKFindNineKeyEmojiKey` 对每个九键体也调了一次。

---

### 9. 三套全树扫描各自独立，可以合并

**位置**：

- `GXKComposingFullScan`（`gkx.m:379`，上限 1500）
- `GXKFindNineKeyEmojiKey`（`gkx.m:673`，上限 1500）
- `GXKFindLangKey`（`gkx.m:1076`，上限 1500）
- `GXKPunctFindKey`（`punct_popup.h:243`，上限 1500）
- `GXKToolbarScan`（`toolbar_layout.h:197`，上限 1500）

同一次布局回调里（`gkx_viewDidLayoutSubviews`，`gkx.m:1870`）可能先后触发其中好几套，每套都从 `root` 重新走一遍。

**修法**：一次遍历同时收集所有需要的东西，用结构体传出。改动面大、风险高，收益取决于实际重叠程度——**建议先 profiling 确认重叠再动手**，不要凭直觉合并。

---

### 10. 轮询窗口的参数可以再收

**位置**：`gkx.m:1765-1767`

```objc
#define GXK_POLL_BURST 5    // 约 1 秒补帧
#define GXK_POLL_SETTLE 2   // 普通打字补两帧
```

`GXK_POLL_SETTLE` 在普通打字时触发（`gkx.m:1856`），每键 2 帧 × 0.2 秒 = 400ms 的持续刷新窗口。连续打字时窗口首尾相接，等于一直在跑。

已有优化（`tests/test_perf.py::test_plain_typing_uses_short_settle_window`）把它从 5 降到了 2。继续降要看「原生刷新延迟几帧才到」——降太多会出现标题滞后。

**修法**：先加诊断，量出原生 `updateView` 到我们 reconcile 的实际延迟，再定参数。不要盲降。

---

## 三、优先级建议

| 优先级 | 条目 | 风险 | 预估耗时 | 需要真机验证 |
|---|---|---|---|---|
| P0 | 1. `gToolbarSelectAllText` 泄漏 | 无 | 5 分钟 | 否 |
| P0 | 2. `NSUserDefaults` 单例化 | 低 | 15 分钟 | 是 |
| P1 | 6. 标题尺寸缓存 | 低 | 20 分钟 | 是 |
| P1 | 7. `allObjects` 换枚举 | 中（语义） | 20 分钟 | 是 |
| P2 | 5. KVC / 装箱 | 高 | 1 小时 | 必须 |
| P2 | 8. 可见性判定提前筛 | 中 | 40 分钟 | 必须 |
| P3 | 3. `gViewKindCache` 清理 | 低 | 10 分钟 | 否 |
| P3 | 9. 扫描合并 | 高 | 半天 | 必须 |
| 不做 | 4. 词库再压缩 | — | — | 会伤输入质量 |

**改法约束**：一次只改一条，装真机确认无回归再改下一条。热路径改动（P2）必须先有真机 profiling 基线，否则改完无法判断是变快还是变慢。

---

## 四、怎么验证

本地没有 clang，能做和不能做的事：

**能做**：
- `python -B tests/<file>.py` 跑源码契约测试（15 个文件，全绿）
- 检查改动没有违反 `agent.md` 的红线（不改键盘高度、不拦截触摸、不覆写 UIKit 布局回调）

**不能做**：
- 编译（本机无 clang / Xcode）
- 任何性能测量

**真机验证步骤**（换到有 Mac + 真机的环境后）：

1. 改动前先录基线：Instruments → Time Profiler，打一段中文（组字 → 选词 → 上屏）30 秒，记录主线程热点。
2. Allocations → 反复弹收键盘 20 次，看内存曲线是否单调上升（能抓到第 1 条泄漏）。
3. 改一条 → 重编 → 重录同一段操作 → 对比。
4. 装真机跑一轮完整输入流程，确认无闪退、无标题滞后、无触摸丢失。

---

## 附：本次分析未覆盖的部分

- `tests/native/ActionDisplayTests.m`（46 KB 的 UIKit 夹具）没有逐行读。
- `tools/*.py` 属于构建期工具，不影响运行时，未纳入。
- 主 App 进程侧（常用语编辑器、设置页）未单独分析——键盘扩展的内存压力远大于主 App，优先看前者。
