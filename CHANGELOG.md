# Changelog

本仓库发布记录与对应的 TAKT 上游提交映射。

## 0.1.7 — 2026-12-30

- 应用包名 `appname` 改为 `com.hywel.takt`（与开发者中心注册包名一致），网关/入口路径同步改为 `/app/com.hywel.takt/`
- 作者/发布者改为 `hywel`；`maintainer_url` / `distributor_url` 均指向 https://github.com/PanHywel/TAKT
- 重新生成签名包

## 0.1.6 — 2026-12-30

- 新增 fnOS 数据同步桥：`server.py` 提供 `/app/takt/api/sync` 共享存储（落盘 `${TRIM_PKGVAR}/sync/takt-sync.json`，所有有权限访问应用的用户共用），`app/fnos-sync.js` 在不修改 TAKT 上层逻辑的前提下同步训练计划、训练历史、用户设置、界面设置与 Builder 草稿；不包含进行中训练快照
- 同步使用记录级 last-write-wins + tombstone 合并，支持离线本地优先、联网后自动同步与多设备刷新拉取
- `display_name` 更新为 `TAKT 运动间歇计时`
- 对应 TAKT 上游提交：`2713317`

## 0.1.5 — 2026-12-30

- 自定义训练编辑器：“循环组”改为“动作组”，“循环次数”改为“组数”；步骤类型明确为“动作/组内休息”；明确提示组内休息（含结尾休息）与组间休息的累计关系
- 完整时间轴预览：每个片段显示起止区间、阶段、动作名称/动作组与组信息、时长；顶部汇总热身/运动/组内休息/组间休息/休息合计/放松时长
- 热身与放松：准备时间统一称为热身时间；末尾休息片段显示为放松（运动后恢复）
- 对应 TAKT 上游提交：`2713317`

## 0.1.4 — 2026-12-29

- 播放器页面移除底部额外内边距（仅保留安全区 `safe-area-inset-bottom`），压缩底部留白并让控制按钮进一步下移
- 对应 TAKT 上游提交：`017bf45`

## 0.1.3 — 2026-12-29

- 将音频/语音修复与长按暂停键结束训练迁移到 TAKT 上游（`5241416`、`38c6eed`），`TAKT-FNOS` 只保留子路径适配补丁 `patches/0001-support-subpath-base.patch`
- TAKT submodule 更新到 `38c6eed`；重新打包 `takt-0.1.3.fpk`

## 0.1.2 — 2026-12-29

- 播放器暂停/继续按钮支持长按约 800ms、外圈危险色圆环转满一圈后直接结束训练并进入总结，移除底部“结束训练”按钮与确认弹窗，控制按钮组下移
- 支持指针/触摸长按、滑出取消、键盘空格/Enter 长按；长按完成后抑制误触 click
- 新增 `patches/0003-player-longpress-stop.patch`（基于 0001+0002），不改动 TAKT 上游
- 对应 TAKT 提交：`e27ba429e61362db25cea26b0b04f90c23ead527`

## 0.1.1 — 2026-12-29

- 修复开始训练时 AudioContext 解锁与 Runtime START 事件竞争导致初始提示音未播放的问题：开始/恢复训练前在同一用户手势中 await 解锁，并为 resume 增加超时保护
- 增强 SpeechSynthesis 语音播报：用户手势中预热语音、等待 voices 加载后再播报、增加看门狗超时避免队列被永不结束的 utterance 阻塞
- 对应 TAKT 提交：`e27ba429e61362db25cea26b0b04f90c23ead527`（通过 `patches/0002-audio-voice-unlock.patch` 适配，不改动上游）

## 0.1.0 — 2026-12-29

- 首个飞牛 fnOS 安装版（Native + 统一网关 `/app/takt`）
- 对应 TAKT 提交：`e27ba429e61362db25cea26b0b04f90c23ead527`（TAKT 0.1.0）
- 包含：fnpack 应用包、Python 静态网关服务、子路径适配补丁、构建与冒烟测试脚本