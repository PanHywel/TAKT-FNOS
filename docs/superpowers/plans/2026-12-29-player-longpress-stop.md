# Player Long-Press Stop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将播放器底部“结束训练”按钮并入暂停/继续按钮：长按约 800ms 转满圆环后直接结束训练。

**Architecture:** 在 TAKT-FNOS 中通过新增补丁 `patches/0003-player-longpress-stop.patch` 修改 TAKT 源码（不改上游），新增纯 TS 长按控制器与单元测试，组件用 pointer/keyboard 事件接线，CSS 渲染外圈进度环。

**Tech Stack:** React 19、TypeScript、Vitest、React Router、CSS。

**Spec:** `docs/superpowers/specs/2026-12-29-player-longpress-stop-design.md`

## Global Constraints

- 不修改 `PanHywel/TAKT` 上游仓库；补丁应用在 0001 + 0002 之后。
- 长按时长固定 `LONG_PRESS_STOP_MS = 800`。
- 长按完成直接 `CANCEL`，不弹确认弹窗；取消条件：未满 800ms 松手、滑出、pointercancel、失焦。
- 暂停状态也可长按结束；单次点击仍是暂停/继续；键盘空格/Enter 行为一致。
- 版本 bump `0.1.2`，更新 manifest `changelog` 与 `CHANGELOG.md`，构建 `release/takt-0.1.2.fpk` 并冒烟测试。

## Review Focus

- 长按未满 800ms 松手不得触发结束，且随后点击必须仍能暂停/继续；长按完成后随后的 click/keyup 不得再触发暂停/继续。
- 长按期间指针滑出按钮、pointercancel、窗口失焦必须取消并复位圆环，不能留下卡住状态或错误触发结束。
- 暂停状态下长按同样结束训练并进入总结。
- 键盘按住空格/Enter 800ms 触发结束；按键自动重复不得重启计时；短按仍切换暂停/继续。
- 底部旧结束按钮、确认弹窗、相关样式和媒体查询引用必须移除干净，移动/横屏布局不残留空行。

---

### Task 1: 长按控制器、播放器接入与补丁打包

**Files:**
- Create (in TAKT source via patch 0003): `src/features/workout-player/longPressStop.ts`
- Create (via patch 0003): `src/features/workout-player/longPressStop.test.ts`
- Modify (via patch 0003): `src/features/workout-player/WorkoutPlayerPage.tsx`, `src/index.css`
- Create: `patches/0003-player-longpress-stop.patch`
- Modify: `fnos/takt/manifest`, `CHANGELOG.md`

**Interfaces:**
- Consumes: TAKT submodule + patches 0001, 0002.
- Produces: `createLongPressStop(onStop: () => void, durationMs?: number): LongPressStopController` with `start(): void; end(): boolean; cancel(): void; isHolding(): boolean`; `LONG_PRESS_STOP_MS = 800`。

- [ ] **Step 1: 写失败测试 `longPressStop.test.ts`**

用 vitest 假时钟：
- `800ms 后触发完成，799ms 未触发`：start；advance 799 → 未调用；advance 1 → 调用一次，`isHolding() === false`。
- `提前松手取消`：start；advance 400；`end()` 返回 false 且未调用；再 advance 1000 仍未调用。
- `完成后 end 返回 true 且不重复触发`：start；advance 800；`end()` 返回 true；advance 走完；onStop 只调用一次。
- `cancel 复位`：start；advance 300；cancel；advance 1000 未调用；`isHolding() === false`；随后可重新 start 成功触发。
- `重复 start 不重启计时`：advance 400；再次 start；advance 400 应已触发（总 800ms）。

- [ ] **Step 2: 运行测试确认失败**

Run: `node_modules/.bin/vitest run src/features/workout-player/longPressStop.test.ts`
Expected: 失败于模块不存在。

- [ ] **Step 3: 实现控制器并接入 `WorkoutPlayerPage.tsx` 与 `index.css`**

- 控制器按 Interfaces 实现 setTimeout 管理。
- 组件：删除 `ConfirmDialog` 导入/JSX 与 `confirmEndOpen`；移除底部 `.end-button`；增加 `holdActive` state、`suppressClickRef`、延迟创建 `LongPressStopController`；pointerdown 启动并 setPointerCapture，pointerup/cancel/lostpointercapture/pointermove 越界/blur 结束或取消；keydown/keyup 空格/Enter 忽略 repeat、短按手动切换暂停/继续、长按完成结束；click 处理 pointer 普通点击并抑制长按后的误触；长按时回调 `services.workout.dispatch({ type: 'CANCEL' })`（错误处理沿用 `setControlError`）。
- 按钮外层包 `.primary-control-wrap`，`holdActive` 时渲染 SVG 进度环并显示“继续按住”；`aria-label` 提示可长按结束，`title="长按结束训练"`。
- CSS：新增 wrap/ring/track/progress 样式与 `@keyframes player-hold-ring-fill`；移除 `.end-button` 相关主样式、移动端与横屏规则，横屏 `.player-controls` 列模板恢复 `1fr auto 1fr`。

- [ ] **Step 4: 运行测试与构建**

Run: `node_modules/.bin/vitest run src/features/workout-player/longPressStop.test.ts && npm test && TAKT_BASE_PATH=/app/takt/ npm run build`
Expected: 新测试通过，TAKT 全量测试通过，构建成功。

- [ ] **Step 5: 生成补丁、更新版本并构建**

将 0001+0002 之后源码复制为基线，生成 `patches/0003-player-longpress-stop.patch`；bump `fnos/takt/manifest` version 与 changelog 到 `0.1.2`，更新 `CHANGELOG.md`；运行 `FNPACK_BIN=/tmp/fnpack ./scripts/build.sh`；检查 `release/takt-0.1.2.fpk`；提交并推送。