# 最新续跑状态

## 2026-12-10：1.3 —— 屏上耗时埋点（只测不改）

### 本次改了什么

不加功能，只把「时间花在哪一步」变成可读数字。埋点复用原有诊断开关（主 App「设置 → 诊断日志」），
关着时每个测点只多一次 0.5 秒缓存的布尔比较：不取时钟、不分配、不拼串。

```
M dylib/punct_diag.h          新增 [DIAG-perf]：8 桶均值/峰值累计 + 每秒一行 perf + 报告汇总
M dylib/gkx.m                 桶枚举/宏（早于各头文件）；beat / poll / tbs / comp / lang / upd 六处测点
M dylib/toolbar_visibility.h  obst 测点（GXKToolbarNativeSpaceClear 内）
M dylib/punct_popup.h         punc 测点（GXKPunctPopupUpdate 内）
M tests/test_diag.py          test_perf_timers_are_gated_and_cover_every_hot_path
M .github/workflows/...       RELEASE_VERSION 1.2→1.3，BASE_VERSION 1.1→1.2
M README.md / README.en.md / agent.md   版本示例 1.2→1.3
?? docs/.../release-body-1.3.md          1.3 发布正文（体积/SHA 由 --refresh-sha 回填）
```

本地 `python -m unittest discover -s tests`：**233 项 OK**（原 232 + 新增 1）。

### 八条热路径与桶名

| 桶 | 覆盖 | 位置 |
|---|---|---|
| `beat` | 布局拍合并后的整块异步刷新（组字+动作键+齿轮+工具条+符号+标点） | gkx.m 布局回调的 dispatch_async 块 |
| `poll` | 0.2 秒轮询一次回调（三件刷新） | gkx.m GXKBumpPolling 的 timer block |
| `tbs` | G 图标行全树定位 | gkx.m GXKUpdateToolbar 内 GXKToolbarScan 调用 |
| `obst` | 原生遮挡表准备（重建或复用） | toolbar_visibility.h GXKToolbarNativeSpaceClear |
| `comp` | 组字全树扫描 | gkx.m GXKRefreshComposingState 的扫描分支 |
| `lang` | 齿轮键全树定位 | gkx.m GXKUpdateLangKey 内 GXKFindLangKey 调用 |
| `punc` | 标点键全树定位 | punct_popup.h GXKPunctPopupUpdate 内 GXKPunctFindKey 调用 |
| `upd` | 单键刷新（原生 updateView + 两套覆盖层对位） | gkx.m gxk_key_updateView |

`beat` 包含其余多数桶，读数字时要减去被包含的项，不能直接相加。

### 怎么用

1. 主 App 打开「诊断日志」，键盘左上角出现 `diag N` 小胶囊。
2. 正常打字 30 秒以上，点胶囊展开看 `perf 1.0s beat=...` 逐行。
3. 长按胶囊复制全文，粘贴回聊天——报告尾部有 `perf avg/max ms` 全局汇总（含次数）。

### 还没验证的

**本机无 clang，这段代码没编译过。** 只经过源码契约测试。CI 的 build job 是第一次真正编译。
推送后先看 build 绿，再谈真机数字。

### 下一步

1. 推送，等 CI build 编译通过。
2. 出包后装真机，按上面「怎么用」抓一份数字。
3. 拿数字决定下一个优化点（候选：轮询窗口、五套全树扫描是否重叠、标题尺寸缓存）。

### CI 与发布结果（已核验）

run `48538032288`（`0a4d59a`）：build ✅ / publish ✅。**这是这段代码第一次被 clang 编译，编译通过。**

`v1.3` 已发布（publishedAt 2026-12-10T11:55:06Z）：

| 检查 | 结果 |
|---|---|
| 新 tag 存在 | `refs/tags/v1.3` → `0a4d59a` ✅ |
| IPA | 36001959 字节，sha256 `dfd45e47…` ✅ |
| dylib | 306128 字节，sha256 `997dd599…` ✅ |
| 正文体积/SHA 与资产一致 | `（34.33 MB）` / `（298.95 KB）`，两段 SHA 同值 ✅ |
| v1.2 未被动过 | IPA `e55c0eba…` / dylib `a64d40fe…`，publishedAt 仍是 11:04:37Z ✅ |
| 下载链接可用 | v1.3 IPA / v1.3 dylib / v1.2 IPA 均 HTTP 200 ✅ |

### 顺带修掉的发布缺陷

1.3 第一次出包时正文里两处体积停在「（体积待 CI 出包后回填）」——`tools/publish_release.py` 的
`refresh_body` 用正则 `（[\d.]+ (?:MB|KB)）` 只认数字，模板占位符不是数字就被跳过，SHA 却回填了。
现在改成 `（[^）]*）`：括号里是数字还是占位符都换成本次真实体积。
`tests/test_release.py` 新增 `test_placeholder_size_text_is_replaced_not_skipped` 守着。
v1.3 线上正文已用修好的逻辑重刷一遍，体积与 SHA 都对上了。

---

## 2026-12-10：1.2 已就绪——遮挡表不再每帧重建

### 本次改了什么

`10-intent.md` 第 11 条（清单里最贵的一条）已修，代码 + 契约测试 + 发布正文都在工作区：

```
M .github/workflows/build-dylib.yml   RELEASE_VERSION 1.1→1.2，BASE_VERSION 1.0→1.1
M dylib/gkx.m                         删掉布局回调里的 gToolbarContentEpoch++；
                                      新增 didAddSubview/willRemoveSubview 结构钩子
M dylib/toolbar_visibility.h          代次语义注释（重建条件不变）
M tests/test_perf.py                  新增 test_content_epoch_is_owned_by_structure_not_geometry，
                                      原 epoch 契约改成「布局回调不得推进」
?? docs/.../release-body-1.2.md       1.2 发布正文（体积/SHA 由 --refresh-sha 回填）
```

本地 `python -B -m unittest discover -s tests`：**232 项 OK**。

### 为什么这么改（判据）

登记表只回答「哪些视图可能挡着 band」，可见性与遮挡判定每次现读活视图，所以内容变化不需要重建；
只有「新增了没登记过的遮挡物」和「登记过的对象离开这棵树」需要。前者由 `didAddSubview:` 覆盖，
后者由复用前的 `isDescendantOfView:root` 复核兜住。

钩子挂在 `UIView` 上，但每次只做一次祖先判定，`gCurrentVC` 为空时立刻返回；
安装复用 `GXKInstallKeyDisplayMethod` 的签名校验，不符就整组不挂，退回每帧重建。

### CI 与发布结果（已核验）

run `48530289463`（`e4aeca1`）：build ✅ / publish ✅，用时约 7 分 50 秒。

`v1.2` 已出包（published 2026-12-10T11:04:37Z），tag 指向 `e4aeca1`：

| 检查 | 结果 |
|---|---|
| 新 tag 存在 | `refs/tags/v1.2` → `e4aeca1` ✅ |
| 正文 SHA 与资产一致 | IPA `e55c0eba…` / dylib `a64d40fe…`，正文已回填同值 ✅ |
| v1.1 未被动过 | IPA `faa874f1…` / dylib `f29da022…`，与发布前记录一致 ✅ |
| 下载链接可用 | v1.2 IPA / v1.2 dylib / v1.1 IPA 均 HTTP 200 ✅ |
| 回退路径 | v1.0、v1.1 两条 release 都还在，可直接重装 ✅ |

### 还没验证的

**没有真机、没有编译**。本机无 clang，这段代码只经过源码契约测试，没经过 clang 编译，
也没在真机上跑过。CI 的 build job 会是第一次真正编译它——所以这次推送后要先看 build 绿，
再决定要不要发 1.2。

### 下一步

1. 推送，等 CI build job 编译通过（这一步才是真正的语法/ABI 验证）。
2. build 绿了再看 publish 是否出 `v1.2`；出包后装真机确认工具条仍在、不压原生内容。
3. 真机确认前不要把这个版本当成"已验证"。

## 2026-12-10：性能静态分析完成，代码待修

### 当前位置

- 基线提交 `23b85be`（App Group 运行时解析）。
- 分析文档在 `docs/aegis/work/2026-12-10-perf-review/10-intent.md`。
- **本次没有改任何 `dylib/` 代码**，只是把结论落盘。

### 同期未完成的两件事

**1. 单独发布 dylib 的改动未推送**

工作区有 3 个已修改未提交的文件（已完成、本地测试 17/17 通过）：

```
M .github/workflows/build-dylib.yml   publish job 增加 --asset new/libgkx.dylib
M tools/publish_release.py            --asset 可重复；refresh_body 按资产名分块
M tests/test_release.py               17 项（原 14 + 新增 3）
```

改完后 `publish` job 会同时上传 IPA 与 `libgkx.dylib`，下载地址：

```
https://github.com/IamNewHands/gboard-ntr/releases/latest/download/libgkx.dylib
```

**2. Release 正文草稿未应用**

草稿在 `_scratch/body.md`（未纳入版本控制）。内容：

- 把「本次更新」整节换成 2026-12-10（App Group 修复 + 单独发布 dylib）
- 新增「只换 dylib（已装过旧版）」小节
- dylib 的体积与 SHA 留了占位符，由 `publish_release.py --refresh-sha` 自动填

应用方式（等 CI 出包后再执行，否则 SHA 是错的）：

```bash
gh release edit v1.0 --notes-file _scratch/body.md
```

### CI 状态

run `48509680538` 在 `build` job 第 7 步 `Sign with ldid`——说明 `gkx.m`（含 `23b85be` 的 App Group 改动）**编译通过**。这是 `dlsym` / `dlfcn` / `ns_returns_retained` 那几处第一次真正被 clang 验证。

`publish` job 尚未开始。等它绿了之后：

1. 确认 Release 上出现 `libgkx.dylib` 资产
2. 再推上面 3 个文件 + 应用正文草稿

### 下一步

按 `10-intent.md` 的优先级表，从 P0 开始：

1. **`gToolbarSelectAllText` 泄漏**（`gkx.m:1404` / `1682` / 1929-1946）——`viewWillDisappear` 里加一行置 nil。零风险，5 分钟。
2. **`NSUserDefaults` 单例化**（6 处）——仿 `GXKPhraseDefaults()`（`gkx.m:2297`）。

热路径改动（KVC、装箱、扫描合并）必须先有真机 profiling 基线，本机做不到。

---

## 2026-12-10（后续）：泄漏已修，发布模型改为按版本发新包

### 已完成并推送

提交 `e33eced`（main），10 个文件：

1. **修掉第 1 条泄漏**：`gkx_viewWillDisappear` 里清空 `gToolbarSelectAllText`/`At`；
   `onCut` 判定 15 秒窗口过期时当场释放。`tests/test_perf.py` 新增两条契约守着。
2. **发布模型改为每版一条 release**（用户要求：新增版本号、不覆盖旧包、可回退）：
   - `tools/publish_release.py`：新增 `--version`（新建 tag `v<版本>`、资产名带版本号、
     上传不带 `--clobber`）、`--in-place`（历史覆盖行为，保留 published_at 重置）；
     `versioned_name` / `tag_exists` / `create_release` / `local_sha256`。
   - `.github/workflows/build-dylib.yml`：顶部 `RELEASE_VERSION=1.1`、`BASE_VERSION=1.0`；
     底包固定从 `v1.0` 取，产物按 `RELEASE_VERSION` 命名，发布走 `--version`。
   - `docs/aegis/work/2026-12-10-perf-review/release-body-1.1.md`：1.1 的正文模板，
     体积/SHA 由 `--refresh-sha` 回填。
3. **`10-intent.md` 补逐条裁决**：第 2/3/5/7/8 条判定不做并写明前提为何失效，
   第 6 条降 P3，第 9/10 条留待 profiling；补上原文漏掉的
   `gToolbarContentEpoch` 每帧自增（遮挡表每帧重建），标为下一个该改的 P0。
4. README.md / README.en.md / agent.md 的发布章节同步改写。

验证：15 个 Python 测试文件全绿（含 `test_release.py` 25 项、`test_perf.py` 45 项）；
`publish_release.main()` 用假 gh 离线跑通新版本流程（create → 两次不带 clobber 的上传 →
回填正文 → 读回）。

### 下一步

- 等 `e33eced` 的 CI `publish` job 出 `v1.1`，核验：新 tag 存在、`v1.0` 资产未变、
  正文 SHA 与包一致。
- 之后处理 `10-intent.md` 新增的第 11 条（遮挡表每帧重建），它比原清单任何一条都贵。

## 2026-12-10（后续）：诊断日志取消行数上限（1.4）

真机日志（`tests/f04fe49e-2a69-4bbe-a9a1-af145cd05d41.txt`）只有 **2.5 秒**：
310 行里 135 组是「定位键没找到」的双行记录，每帧都写，把真正想看的「点了几次、
切了几页、弹层出没出来」全挤掉了。用户要求取消这个限制。

### 改动

1. **取消 300 行上限**：删掉 `GXK_DIAG_RING` 与 `GXKPunctDiagLog` 里的
   `removeObjectAtIndex:0` 裁剪。HUD 只显示最后 7 行（`GXK_DIAG_HUD_LINES`），
   与缓冲长度无关，不受影响。
2. **刷屏的两行改成变化才记**：`punct_diag.h` 新增 `GXKPunctDiagFlushFind`——
   内容和上一拍完全一样时只累加 `gDiagFindSame`、不拼串不落行；变了才写一行并带
   `find x37 ...`；每重复 100 次补一行心跳，长会话也看得出还在跑。
   `punct_popup.h` 的 `GXKPunctFindKey` 把原来 `keys=...` 与 `defs=...` 两行并成一行。
3. `tests/test_diag.py` 新增 `test_ring_has_no_cap_and_find_lines_are_deduped`：
   断言没有 `GXK_DIAG_RING` / `removeObjectAtIndex:0`、去重先累加后拼串、带重复次数、
   旧的 `find keys=` / `find defs=` 已消失。

### 结果

全套 235 个 Python 测试通过（原 234 + 新增 1）。`RELEASE_VERSION` 1.3→1.4、
`BASE_VERSION` 1.2→1.3，正文模板 `release-body-1.4.md` 已就位，推送即出包。

### 还没验证的

- 本机无 clang，代码未经编译；真机上是否仍有别的刷屏源要看 1.4 的日志。
- `findHit` 仍是死值（`gDiagFindHit` 从未自增），`findMiss` 现在只统计去重后的行数。
## 2026-12-10（后续）：修长按叠字 + 诊断计数改名（1.5）

1.4 出包后的真机日志（`D:/GitHub_Clone/1a07455a-a395-4d32-9495-2b390984764f.txt`，
248 行覆盖 50.8 秒）证明去重生效（1.3 的 270 行只够 2.5 秒），同时暴露一个真缺陷和三个错名字。

### 真缺陷：长按提交的去重分支是死代码

`punct_popup.h` 原来在 `UIGestureRecognizerStateEnded` 里先 `GXKPunctHidePanel()`
再 `GXKPunctCommit(index)`；`GXKPunctHidePanel` 会把 `gPunctPreText` 置 nil，
而 Commit 正是靠它判断「原生是否已经先提交过一次标点」。于是判断永远落空。
真机证据：两次长按提交都记着 `cmt ... pre=-1`。

改法：`GXKPunctCommit(NSInteger index, NSString *preText)` 改成显式传参，
调用点先取 `NSString *preText = gPunctPreText;` 再 HidePanel；函数内不再读全局。
日志加 `native=0/1`，下次真机能直接看出这个分支走没走。

### 三个错名字

| 旧 | 问题 | 新 |
|---|---|---|
| `findHit` | 从未自增，恒为 0 | 统计扫描真正定位到键的次数 |
| `findMiss` | 装的是「全树扫描次数」 | 改名 `findScans` |
| `pairOk` | 只代表「宿主追加了一个字符」 | 保留，另加 `pairTry` / `pairFilled` |

`pairTry` 在 fire 里每开一次补全窗口加一次；`pairFilled` 只在真正
`GXKSymbolInsertPair` 的两处加。这样 `pairOk > pairFilled` 就是正常现象
（无配对符的 ＋－／＊！@ 本来就不该补），不会再被读成「补全全丢了」。

legend 末尾补三行写清这些语义。

### 结果

全套 237 个 Python 测试通过（原 235 + 新增 2）：
`test_commit_reads_pre_text_before_hiding_panel`、
`test_pair_counters_separate_attempts_from_completions`；
`test_perf.py` 的 `gDiagFindMiss++` 断言同步改为 `gDiagFindScans++`。
`RELEASE_VERSION` 1.4→1.5、`BASE_VERSION` 1.3→1.4，正文模板 `release-body-1.5.md` 就位。

### 还没验证的

- 本机无 clang，代码未经编译。
- 「成对补全」路径本身仍未被真机验证过：1.4 的 11 次点击全是无配对符符号，
  日志里一次 `closer=1` 都没有。要验证得在符号页点 `（`、`「`、`【`。

## 2026-12-10（后续）：给「触摸到没到」加证据（1.6）

1.5 出包后的真机日志（`D:/GitHub_Clone/85fbd724-39f7-4279-adc8-bfc41101b39f.txt`，
303 行覆盖 42.5 秒）把上一节的两个「还没验证的」都答了，同时把病灶挪到了另一处。

### 已被真机证实的

| 断言 | 证据 |
|---|---|
| 成对补全工作 | `pairTry=7 pairFilled=4 pairOk=4`；`（`(25157) `［`(26857) `《`(29762) `【`(32620) 各补一次 |
| 右括号不补是对的 | `］`(28245) `，`(18101) `&`(22231) 均 `closer=0` |
| 长按去重分支活了 | `cmt idx=3 ch=_ pre=5 now=5 native=0`(15622)、`cmt idx=1 ch=. pre=15 now=15 native=0`(38188) |
| 新计数语义生效 | `findHit=8 findScans=1174`，hit 与 6 次拼音页 + 2 次数字页命中吻合 |

### 新病灶：拼音页的触摸根本没到手势

整份日志 `touch page=0` **0 次**、`lp page=0` **0 次**；同一时刻数字页
`touch page=1` 6 次、`lp state=2 page=1` 102 次。两页走的是同一段代码，
差异只在宿主：拼音页 `host=GKBSoftKeyView`（键自己），数字页
`host=GKBSoftKeyCollectionView`（接收触摸的大 collection）。

拼音页 6 次 `att` 全是 `uie=1 ges=1 inBody=1 vis=1`——挂上的那一刻一切正常。

### 为什么现有日志分不出原因

`shouldReceiveTouch` 第一行是
`if (gr != gPunctGesture || !GXKPunctGestureIsAttached(key, root)) return NO;`，
在打任何日志之前就返回。于是「触摸没送到」和「送到了被这一句拦下」在日志里
完全同形。另一条线索是 `GXKKeyIsVisible`（`gkx.m:629`）只算裁剪交集，
不算兄弟视图遮挡，所以 `vis=1` 并不能排除被盖住。

### 改动（只加诊断，不改输入行为）

1. `punct_popup.h` 新增 `GXKPunctProbeKey(UIView *root)`：对键中心点做一次
   `[root hitTest:center withEvent:nil]`，输出
   `probe page=… host=… attached=0/1 hit=类名 self=0/1`。
   `self=1` 表示触摸能到键；`self=0` 表示被 `hit` 那个视图盖住。
2. `shouldReceiveTouch` 的两条拒绝分支各记一行：
   `touch reject not-attached page=…` 与 `touch reject stale-gesture page=…`。
   仍然 `return NO`，行为不变。
3. 探针只在结果变化时落盘（`static NSString *lastProbe`），复用 `find` 那套去重思路。
4. `punct_diag.h` legend 补三行说明 `probe` 与 `touch reject` 怎么读。

### 结果

全套 239 个 Python 测试通过（原 237 + 新增 2）：
`test_touch_rejection_is_logged_not_silent`、
`test_key_probe_reports_what_receives_the_touch`。
`RELEASE_VERSION` 1.5→1.6、`BASE_VERSION` 1.4→1.5，正文模板 `release-body-1.6.md` 就位。

### 还没验证的

- 本机无 clang，代码未经编译。
- 探针要等 1.6 真机日志才能回答「拼音页是被盖住，还是附件判定失败」。


## 2026-12-10（后续）：按 1.6 真机日志做性能优化（1.7）

### 依据

1.6 日志 `D:\GitHub_Clone\4d11d4b1-e0ae-429f-a23f-bf86bf66af95.txt` 第 6 行：

```
perf avg/max ms beat=2.13/5.74 n=1262 poll=1.74/3.50 n=11 tbs=0.19/1.41 n=58 obst=0.05/1.43 n=907
comp=0.15/0.69 n=119 lang=0.12/0.36 n=1278 punc=0.25/0.49 n=403 upd=0.23/1.95 n=3806
```

beat 独占 1262×2.13 ≈ 2687ms 中的绝大部分（68.7%），但内部五步没有单独计时——
这是唯一一个「知道很贵、但不知道贵在哪」的位置。upd 桶 3806 次是最高频的一项。

### 改动

1. `punct_diag.h`：桶枚举新增 `GXKPerfBeatAction/Lang/Toolbar/Symbol/Punct`，
   `gPerfNames` 追加 `bAct/bLang/bTb/bSym/bPun`；legend 补三行说明「五个子桶之和 = beat 减去未计时的胶水」。
2. `gkx.m` 的 `gkx_viewDidLayoutSubviews`：五步各自 `GXK_PERF_BEGIN/END` 包住。
3. `toolbar_visibility.h`：新增 `GXKToolbarViewMayReachBand`，
   在 `GXKToolbarNativeRightBoundary` 与 `GXKToolbarNativeSpaceClear` 的逐项循环前做一次便宜几何筛。
   安全前提：裁剪只缩小矩形；有动画/非恒等变换/未裁剪图像视图一律返回 YES 落回完整路径。
   祖先动画也要查——presentation 位置会离开模型位置，所以沿 superlayer 只看 `animationKeys`。
4. `action_key_display.h`：新增 `GXKActionTitleSize` 单条目缓存（标题+字体）。
5. `gkx.m`：新增 `GXKToolbarTitleSize` 八条目小表，`GXKSyncToolbarGeometry` 改用它。
6. `action_key_display.h` 的 `GXKReconcileActionDisplay`：写入前加 `upToDate` 早退，
   覆盖字体/颜色/标题/外框/隐藏/两层父视图与层序/可访问性，外加 `iconDirty` 例外。
7. `punct_popup.h`：键中心探针限到 1 秒一次（原本每拍一次全树 hitTest）。

### 结果

全套 244 个 Python 测试通过（1.6 的 239 + 新增 5）：
`test_beat_is_split_into_named_sub_buckets`、`test_obstacle_scan_prefilters_on_cheap_geometry`、
`test_action_and_toolbar_title_sizes_are_cached`、`test_reconcile_skips_writes_when_the_key_already_matches`、
`test_perf_bucket_enums_stay_in_sync`。
`RELEASE_VERSION` 1.6→1.7、`BASE_VERSION` 1.5→1.6，正文模板 `release-body-1.7.md` 就位。

### 第一次 CI 失败：两份桶枚举错位

`1c5bd41` 的 CI run 48572920352 在模拟器编译阶段就红了，五条同源报错：

```
dylib/gkx.m:1997:31: error: use of undeclared identifier 'GXKPerfBeatAction'
dylib/gkx.m:2000:32: error: use of undeclared identifier 'GXKPerfBeatLang'
dylib/gkx.m:2003:30: error: use of undeclared identifier 'GXKPerfBeatToolbar'
dylib/gkx.m:2008:31: error: use of undeclared identifier 'GXKPerfBeatSymbol'
dylib/gkx.m:2012:31: error: use of undeclared identifier 'GXKPerfBeatPunct'
```

原因：桶枚举有两份副本。`punct_diag.h`(:127) 那份是权威定义，但它在 `gkx.m:2207`
才被 import；`gkx.m:195` 为了给中段代码埋点，自带一份同样的枚举并用
`GXK_PERF_BUCKETS_DEFINED` 挡住重复定义。1.7 只往 `punct_diag.h` 那份加了五个子桶，
忘了 `gkx.m` 那份——编译单元里生效的是 `gkx.m` 的旧副本，于是五个新名字全部未声明。

修法：把五个子桶补进 `gkx.m:195` 的枚举副本（`1a22544`），并新增
`tests/test_diag.py::test_perf_bucket_enums_stay_in_sync` 把两份枚举逐项比对，
顺带断言 `gPerfNames[]` 覆盖除哨兵外的每一个桶。这类「两份副本必须一致」的契约
靠人记住是不可靠的，只有断言能挡住下一次。

### 结果（v1.7 已发布）

`1a22544` 的 CI run 48575588717 全绿，`v1.7` 于 2026-12-10T15:13:37Z 发布：

- `gboard-ntr-1.7-unsigned.ipa` 36005701 字节
  （sha256 `ae5a13a8af748c82665bd7e17cedc5b8d51ece8928f5db0295f49aa4f879d0a8`）
- `libgkx.dylib` 307008 字节
  （sha256 `bff05d2e30aaafaa790d61b9c91d692a23144498e5cd81cfbe9d9f0003a721ed`）

### 还没验证的

- 五处改动都是「减少重复劳动」，没有一处改变判定语义；但早退与前置筛都依赖
  「状态没变就不写」这个假设，需要 1.7 真机日志确认 `beat` 与 `upd` 的均值确实下降、
  且没有出现界面不刷新的回归。
- 五个子桶之和应当略小于 beat；若某个子桶远小于 beat，说明剩余成本在未计时的胶水里，
  下一轮再往里拆。

---

## 2026-12-10（再后续）：按 1.7 真机日志做 1.8

### 1.7 日志给出的答案

`D:\GitHub_Clone\be7734b2-d597-4f81-bcad-79471303ce65.txt`（386 行，1772 拍）：

```
beat=1.76/4.81 n=1772  poll=0.71/0.96 n=9   tbs=0.17/1.41 n=74  obst=0.06/0.23 n=1464
comp=0.19/0.52 n=177   lang=0.13/0.37 n=1785 punc=0.25/0.79 n=785 upd=0.23/2.57 n=3870
bAct=0.22/2.86  bLang=0.22/2.84  bTb=1.15/4.04  bSym=0.00/0.06  bPun=0.15/0.81
```

- `beat` 2.13 → 1.76（−17%），1.7 的三处减少重复劳动确实生效。
- `upd` 1.6 是 0.23/1.95，1.7 是 0.23/2.57——**均值一点没降**。1.7 的「状态一致就不写」
  早退没有降低单次成本：成本不在写，而在每次调用本身（`GXKKeyIsVisible` 沿 superview 链
  做 convertRect 求交）。这条判断当时是错的，记录在此。
- 五子桶 0.22+0.22+1.15+0.00+0.15 = 1.74，beat 1.76，未计时胶水只有 0.02ms（1.1%）。
  说明成本几乎全在这五步里，`bTb` 是唯一值得动的地方。

### 1.8 的改动

`bTb` 占 beat 65%，但同一次日志里 `tbs`（全树扫描）只有 0.17、`obst`（遮挡表准备）
只有 0.06——成本既不在找视图也不在重建表，而在**每拍跑两遍遮挡校验**：
`GXKToolbarBand` 内一次 `GXKToolbarNativeRightBoundary`，`GXKUpdateToolbar` 里又一次
`GXKToolbarNativeSpaceClear`。两遍输入相同，结论必然相同。

改动只有一处核心：让第一次测量直接充当证据。

1. `toolbar_layout.h`：`GXKToolbarBand` 入口清零 `gToolbarBandProofRow/Band/Prepared`；
   右边界测量之后，在 `candidate` 落入 root 时把它记为证据（`gToolbarBandProofBand = candidate`）。
2. `toolbar_visibility.h`：新增 `GXKToolbarBandIsProvenClear(UIView *row, CGRect band)`，
   逐条验证 row 是测量时那个、band 被证据包含、守卫跑过。`GXKToolbarNativeRightBoundary`
   在 `GXKToolbarPrepareNativeObstacles` 成功后置 `gToolbarBandProofPrepared = YES`。
3. `gkx.m`：`GXKUpdateToolbar` 两处（复用路径与扫描路径）改成
   `proven || GXKToolbarNativeSpaceClear(...)`，原路径保留为不可证时的唯一出口。

**坐标选择是这一版的关键**：证据最初用 root 坐标存，band 在 row 坐标构造、转 root 再
转回来差约 1e-10pt，而 `CGRectContainsRect` 是精确比较——那点误差足以让包含判定随机失败，
优化会时灵时不灵。改成 row 坐标后 `candidate.maxX` 与 `right` 是同一组数值，包含判定
退化成精确相等。`tests/test_perf.py::test_band_measurement_replaces_the_second_obstacle_pass`
把这条钉住（断言证据用 `gToolbarBandProofRow = row` 而非 root 坐标）。

键盘体守卫没有跳过：独立 26 键体可见时工具条仍然让位，这与遮挡无关，
`GXKToolbarPrepareNativeObstacles` 照跑。

### 结果

全套 245 个 Python 测试通过（1.7 的 244 + 新增 1）。`RELEASE_VERSION` 1.7→1.8、
`BASE_VERSION` 1.6→1.7，正文模板 `release-body-1.8.md` 就位。

### 发布

CI run 48583509291（`build` + `publish` 两个 job）全绿，v1.8 已发布（2026-12-10T15:51:57Z）：

- `gboard-ntr-1.8-unsigned.ipa` 36,006,161 字节，sha256 `4a35490a72756553d650ad89848642a263423f3fb4e1e5c937c5570c735eda41`
- `libgkx.dylib` 307,184 字节，sha256 `3bc86a4846dacde28ac16d03b27fb35c478bb54d711706cb7e0ffe9e39a5005d`

dylib 比 1.7 大了 176 字节，与新增的证明函数和两个静态变量量级相符。

### 还没验证的

- 本机无 clang，代码未经编译；编译期正确性由 CI 的 `build` job 兜住。
- 预期 `bTb` 从 1.15 降到 0.3–0.5、`beat` 从 1.76 降到 1.0 附近，这是估算，取决于遮挡项
  数量，只有 1.8 真机日志能证实。
- 若 `bTb` 没降，说明成本不在第二遍校验，而在 `GXKToolbarBand` 内部（`GXKToolbarGlyphRect`
  的 128 节点子树遍历或 `GXKToolbarContentRect` 的祖先链），下一轮往那里拆。
- 行为回归要盯一条：工具条该让位时没让位。证明不成立时会落回完整校验，所以理论上不会；
  但真机上若出现工具条压住候选词，先看 `bTb` 是否异常低。

