# 播放器长按暂停键结束训练 设计

日期：2026-12-29
状态：已确认

## 目标

将播放器底部“结束训练”按钮与暂停/继续按钮合并：长按暂停/继续按钮约 800ms、按钮外圈危险色圆环转满一圈后直接结束训练并进入总结；移除底部结束按钮，释放底部空间并让控制按钮下移。

## 行为

- 移除底部“结束训练”按钮与结束确认弹窗（长按本身就是防误触确认）。
- 单击暂停/继续按钮仍是暂停/继续。
- 按住约 800ms（`LONG_PRESS_STOP_MS = 800`）：
  - 按钮外圈显示危险色圆形进度环，800ms 内从 0 顺时针填满；
  - 填满即派发 `CANCEL` 结束训练，直接进入总结；
  - 按住期间计时继续；
  - 未满 800ms 松手、滑出按钮、pointercancel 或失焦：取消长按，不结束训练，恢复普通点击行为；
  - 暂停状态下同样可长按结束；
  - 键盘：聚焦按钮按住空格/Enter 与指针行为一致（短按切换暂停/继续，长按结束）；按键重复忽略。
- 长按完成后抑制随后的 click/keyup 默认切换，避免结束后误触发暂停/继续。
- 按钮文字在长按进行中显示“继续按住”，其余时间显示“暂停”/“继续”；`aria-label` 提示可长按结束，`title` 提供桌面提示。
- 布局：`.player-controls` 移除 `.end-button` 行，保持原有 3 列布局；移动端和横屏媒体查询同步移除 `.end-button` 规则，控制组自然下移。

## 实现结构

- 新增 `src/features/workout-player/longPressStop.ts`：纯 TS 控制器 `createLongPressStop(onStop, durationMs = LONG_PRESS_STOP_MS)`，接口 `start()/end(): boolean/cancel()/isHolding()`；便于单元测试。
- 修改 `WorkoutPlayerPage.tsx`：使用控制器与 ref/state 集成 pointer/keyboard/click；删除 `ConfirmDialog` 与结束按钮。
- 修改 `src/index.css`：新增 `.primary-control-wrap` 与 SVG 长按进度环样式及 keyframes；移除 `.end-button` 样式。
- 新增 `src/features/workout-player/longPressStop.test.ts`：假时钟验证 800ms 触发、提前松手取消、完成后不重复触发、cancel、重复 start 不重启。
- 新增 TAKT-FNOS 补丁 `patches/0003-player-longpress-stop.patch`（基于 0001+0002 之上），不改 TAKT 上游。
- 版本 bump 到 `0.1.2`，更新 manifest `changelog`、`CHANGELOG.md`，重新构建 fpk 并冒烟测试。