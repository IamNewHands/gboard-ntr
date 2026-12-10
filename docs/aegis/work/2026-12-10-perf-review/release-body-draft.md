基于 iOS Gboard 2.3.19 官方 IPA 的增强版，原生 Mozc 拼音引擎与滑行输入保持不动。

## 功能

1. **万象方案词库预置** — 精选 6 万高频词，运行时防 Jetsam 杀后台。
2. **九键动作键智能切换** — 组字时变「重输」（清空拼音）、只出候选时变「收起」、空闲时为「换行」。26 键与原生回车键保持原样。
3. **九键工具栏** — 全选 / 复制 / 粘贴 / 剪切 / 收起，复用官方 G 图标那一行，不增加键盘高度。
4. **G 图标展开页裁剪** — 去掉 YouTube、联系人、GIF、贴纸四个分页。
5. **搜索历史单条删除** — 每条历史右侧叠一个「×」，点掉即删。
6. **常用语** — 分页展示并支持钉选，键盘内与主 App 设置里都有入口。
7. **标点长按弹层** — 拼音与 123 页底部标点键长按滑选，配色跟随键盘皮肤；两页各有独立符号表与显示个数，可在主 App 里修改。
8. **齿轮键显示「中/英」** — 切语言键原生只有地球图标，改为中英两字，当前语言满不透明、另一字降透明度，配色字体跟随原生键。
9. **不再闪原生图标** — 动作键切页不再露一帧笑脸，齿轮键切中英不再露一帧地球。

## 本次更新（2026-12-10）

1. **修复别人自签后启动闪退、键盘锁 26 键**：App Group 字符串按 team 唯一分配，别人的描述文件授权不了 `group.zunbengege.top`，签名工具又只改 entitlements、改不动已注入的原生字符串。现在 `libgkx.dylib` 启动时从自己的签名读 `com.apple.security.application-groups`，取第一个容器真能解析的 group，把所有 `group.*` 查询重定向过去——**同一份未签名 IPA 换任何人的证书重签都能直接用，不必改包**。
2. **发布单独的 `libgkx.dylib`**：已经装过本补丁的人不必重下 34 MB 整包，只换 `Frameworks` 下那一个文件即可。

上一轮（2026-11-24）的两项 123 页交互修复仍在，见下。

## 安装

未签名 IPA，需自签（TrollStore / Sideloadly / AltStore / LCSign 均可）。装好后到 **设置 → 通用 → 键盘 → 键盘 → Gboard** 打开「允许完全访问」，词库与共享配置依赖 App Group 容器。

- 文件：gboard-ntr-1.0-unsigned.ipa（34.33 MB）
- SHA-256：19d58ba9ff8f4ff61d67636d1884ec34d4b34c7f14e4ca310928626e5581e9df
- 下载：https://github.com/IamNewHands/gboard-ntr/releases/latest/download/gboard-ntr-1.0-unsigned.ipa

### 只换 dylib（已装过旧版）

不想重下整包时，下载下面的 dylib 直接替换进已装好的包里再重签：

- 文件：libgkx.dylib（待 CI 出包后填）
- SHA-256：待 CI 出包后填
- 下载：https://github.com/IamNewHands/gboard-ntr/releases/latest/download/libgkx.dylib

替换位置：`Payload/Gboard.app/Frameworks/libgkx.dylib`（权限必须保持 `0755`，否则加载失败）。改完重新签名安装即可，词库、常用语等配置都在 App Group 容器里，不会丢。

> 签名工具需要给这个包授权**至少一个** App Group（免费 Apple ID 也支持该能力）。一个都没授权时只剩兜底路径，证书自签下仍会失败；TrollStore 不受此限。


