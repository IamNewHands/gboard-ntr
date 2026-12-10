# 最新续跑状态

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
