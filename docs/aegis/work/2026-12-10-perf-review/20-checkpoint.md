# 最新续跑状态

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
