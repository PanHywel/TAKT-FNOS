# Changelog

本仓库发布记录与对应的 TAKT 上游提交映射。

## 0.1.1 — 2026-12-29

- 修复开始训练时 AudioContext 解锁与 Runtime START 事件竞争导致初始提示音未播放的问题：开始/恢复训练前在同一用户手势中 await 解锁，并为 resume 增加超时保护
- 增强 SpeechSynthesis 语音播报：用户手势中预热语音、等待 voices 加载后再播报、增加看门狗超时避免队列被永不结束的 utterance 阻塞
- 对应 TAKT 提交：`e27ba429e61362db25cea26b0b04f90c23ead527`（通过 `patches/0002-audio-voice-unlock.patch` 适配，不改动上游）

## 0.1.0 — 2026-12-29

- 首个飞牛 fnOS 安装版（Native + 统一网关 `/app/takt`）
- 对应 TAKT 提交：`e27ba429e61362db25cea26b0b04f90c23ead527`（TAKT 0.1.0）
- 包含：fnpack 应用包、Python 静态网关服务、子路径适配补丁、构建与冒烟测试脚本