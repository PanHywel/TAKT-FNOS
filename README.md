# TAKT-FNOS

TAKT（CONTROL YOUR RHYTHM.）的飞牛 fnOS 安装版。

本仓库基于 [PanHywel/TAKT](https://github.com/PanHywel/TAKT) 制作，通过 **Native 应用 + 统一网关** 的方式把 TAKT 打包为飞牛 fnOS 可安装的 `.fpk`：

- 访问路径：`/app/com-hywel-takt/`（复用 NAS 域名与登录态，不额外占用端口）
- TAKT 源码以 **Git submodule** 固定在 `takt/`，本仓库不改动上游仓库
- 子路径适配通过 `patches/*.patch` 在构建时临时应用
- 应用服务：`fnos/takt/app/server.py`（Python 3 标准库 Unix Socket 静态服务，支持 SPA fallback）

> TAKT 是纯前端应用；本仓库在其上增加 fnOS 服务端数据同步桥，使同一飞牛应用下的多台设备/浏览器可以共享训练计划、历史与设置（详见下文“数据说明”）。

## 环境要求

**构建机：**

- Node.js 22+（开发环境实测 v22.x）与 npm
- git、patch
- `fnpack` 1.3.4+（需支持 `--nosign`）
  - 官方下载：<https://developer.fnnas.com/docs/cli/fnpack/>
  - 例如 macOS x86_64：`fnpack-1.3.4-darwin-amd64`（下载后 `chmod +x`）
- Python 3（仅用于本地跑单元测试和静态服务验证；fnOS 运行时使用系统提供的 `python312`）
- 签名打包（可选）：OpenSSL、开发者证书与私钥

**安装设备：**

- 已初始化并可访问的飞牛 fnOS 设备（x86 或 ARM 均可，应用包为 `platform=all`）
- 管理员权限、至少一个可用存储空间
- 需要 `os_min_version >= 1.1.3100`

## 构建

首次克隆后初始化 submodule：

```bash
git submodule update --init --recursive
```

执行构建（默认生成无签名 `.fpk`）：

```bash
./scripts/build.sh
```

如果 `fnpack` 不在 `PATH` 中，可通过 `FNPACK_BIN` 指定：

```bash
FNPACK_BIN=/path/to/fnpack ./scripts/build.sh
```

构建脚本会：

1. 把 `takt/` 复制到 `.build/takt`，按序应用 `patches/*.patch`
2. `npm ci` 并以 `TAKT_BASE_PATH=/app/com-hywel-takt/` 构建 TAKT
3. 复制 `dist/` 到 `fnos/takt/app/www/`
4. 使用 `fnpack build --nosign` 打包，生成 `release/takt-<version>.fpk`
5. 输出 SHA-256 并执行 `scripts/smoke-test.sh` 冒烟测试

### 签名打包

签名材料**不要**放在仓库中。通过环境变量提供私钥和证书：

```bash
TAKT_FPK_KEY=/path/to/developer.key \
TAKT_FPK_CERT=/path/to/developer.crt \
./scripts/build.sh
```

也可以先按官方步骤 `fnpack cert import` 导入证书，再运行脚本（脚本在未设置上述环境变量时仍会使用 `--nosign`；要使用已导入证书签名，可设置环境变量或直接在 `fnos/takt/` 目录执行 `fnpack build`）。

> `--nosign` 生成的包仅用于本地调试/手动安装，不可用于开发者中心上架；正式发布需使用当前开发者的有效证书签名。

## 安装与使用

### 安装

**方式一：应用中心手动安装**

打开飞牛应用中心 → 手动安装入口 → 选择 `release/takt-<version>.fpk`（例如 `release/takt-0.0.1.fpk`，版本号取自 `fnos/takt/manifest`），按系统提示完成安装。

**方式二：`appcenter-cli`（在飞牛设备上执行）**

```bash
appcenter-cli install-fpk takt-<version>.fpk
```

### 启动与访问

- 应用带有运行控制（`ctl_stop=true`）：在应用中心启动/停止应用并查看运行状态
- 启动后，从飞牛桌面点击 **TAKT** 图标，打开 `/app/com-hywel-takt/`
- 若桌面入口提示无法连接/打不开：确认应用中心中应用处于“运行中”状态
- 日志位置：应用运行时目录 `${TRIM_PKGVAR}/app.log`（对应应用数据目录，可在应用设置或存储空间中查看）

### 数据说明

- 训练数据仍首先保存在访问飞牛所用的浏览器 IndexedDB 中（TAKT 原生的本地优先架构）。
- fnOS 版在服务端增加了同步桥：
  - 同步内容：训练计划、已完成/取消的训练历史、用户设置、界面设置、Builder 草稿；
  - 不同步：正在进行的训练快照（保留在发起设备，避免其他设备出现“恢复训练”）；
  - 存储位置：应用数据目录 `${TRIM_PKGVAR}/sync/`，按飞牛登录用户分别保存；
  - 隔离范围：通过统一网关转发的 `X-Trim-Userid` 校验用户身份，不同 NAS 用户的数据彼此隔离；
  - 合并策略：记录级 last-write-wins + 删除 tombstone；离线时继续使用本地数据，联网后自动合并。
- 换浏览器/新设备访问时会从服务端拉取同步数据；清站点数据后再次打开也会重新拉取。需要额外手工备份时仍可使用 TAKT Settings 中的 JSON 导出/导入。

## 测试

本地单元测试（静态服务路径、重定向、SPA fallback、路径穿越、MIME/缓存头等）：

```bash
python3 -m unittest tests/test_server.py -v
```

构建后的快速检查（需要先完成构建以生成 `fnos/takt/app/www/`）：

```bash
./scripts/smoke-test.sh
```

真机验收清单：

- 应用中心手动安装 `.fpk` 成功，应用卡片显示 TAKT 图标与名称
- 桌面入口可打开 `/app/com-hywel-takt/`，页面资源无 404
- 完成一次训练闭环：选择模式 → 开始 → 暂停/继续 → 跳过/上一阶段 → ±15 秒 → 结束 → 总结
- 刷新 `/app/com-hywel-takt/builder` 等深链不 404
- 刷新/重开后训练数据仍在；音效/语音/屏幕常亮按浏览器能力正常或降级
- 应用中心启动/停止与状态正确；日志可查看；卸载正常

## 维护

### 更新 TAKT 版本

1. 更新 submodule 到目标提交：

   ```bash
   git -C takt fetch origin
   git -C takt checkout <target-commit>
   ```

2. 重新应用并验证补丁：

   ```bash
   ./scripts/build.sh
   ```

   若 `patches/*.patch` 与新 TAKT 版本冲突，根据冲突提示调整对应源文件后重新生成补丁，并保留补丁可审阅、可重放。

3. 如发布新包，更新 `fnos/takt/manifest` 中的 `version` 与 `changelog`（写明对应的 TAKT commit/版本），并在仓库根目录 `CHANGELOG.md` 同步记录，再重新构建并提交新版本。

### 排障

- **桌面入口打不开 / 网关连接失败**：先确认应用中心中应用已启动；查看 `${TRIM_PKGVAR}/app.log`。
- **页面仍显示旧版本样式**：Service Worker 旧缓存可能导致；使用页面内的更新提示，或清理该站点的 Service Worker/站点数据后重新打开。
- **构建失败**：检查 submodule 是否初始化、`fnpack` 是否可用（`FNPACK_BIN`）、补丁是否与当前 TAKT 提交冲突。
- **安装后打开地址异常**：确认入口配置 `gatewayPrefix=/app/com-hywel-takt`、`url=/app/com-hywel-takt/` 与 `cmd/main` 中 `GATEWAY_PREFIX="/app/com-hywel-takt"` 一致。

## 目录结构

```text
TAKT-FNOS/
├── takt/                    # TAKT submodule（固定 commit）
├── patches/                 # TAKT 子路径适配补丁
├── fnos/takt/               # fnpack 应用包工程
│   ├── manifest             # 应用元数据
│   ├── ICON.PNG / ICON_256.PNG
│   ├── app/server.py        # 统一网关静态服务
│   ├── app/ui/              # 桌面入口与入口图标
│   ├── app/www/             # 构建时生成（gitignored）
│   ├── cmd/                 # 生命周期脚本
│   ├── config/              # privilege / resource
│   └── wizard/
├── scripts/                 # build.sh / smoke-test.sh
├── tests/                   # server.py 单元测试
├── assets/icon/             # 图标源文件
├── release/                 # 构建产物（gitignored）
└── docs/superpowers/        # 设计文档与实现计划
```

## 相关文档

- 上游项目：[PanHywel/TAKT](https://github.com/PanHywel/TAKT)
- 飞牛应用开发文档：<https://developer.fnnas.com/docs/quick-started/prerequisites/>
- 设计文档：`docs/superpowers/specs/2026-12-29-takt-fnos-design.md`
- 实现计划：`docs/superpowers/plans/2026-12-29-takt-fnos.md`