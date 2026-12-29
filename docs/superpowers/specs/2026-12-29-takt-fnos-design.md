# TAKT-FNOS 设计文档

日期：2026-12-29
状态：待批准
关联仓库：[PanHywel/TAKT](https://github.com/PanHywel/TAKT)、[PanHywel/TAKT-FNOS](https://github.com/PanHywel/TAKT-FNOS)

## 1. 背景与目标

TAKT 是一个纯前端的 React + Vite SPA/PWA 运动间歇计时工具：无后端、数据通过 Dexie 存在浏览器 IndexedDB 中，构建产物为纯静态文件。

目标是基于 TAKT 现有项目，制作一个可在飞牛 fnOS（NAS 系统）上安装和使用的 `.fpk` 应用版本，并保持 TAKT 原仓库完全不被改动。

已确定的路线：

- 采用 **Native 应用 + 统一网关**：应用依赖 fnOS 提供的 Python 3.12 运行时，启动一个静态文件服务监听 Unix Socket，通过统一网关路径 `/app/takt` 访问。
- TAKT 源码通过 **Git submodule + 构建时补丁** 接入：`TAKT-FNOS` 仓库引用 `PanHywel/TAKT` 并固定到一个 commit，构建时把源码复制到临时目录、应用子路径适配补丁后再构建。
- 默认产出无签名 `.fpk`（`fnpack build --nosign`）用于本地/手动安装；构建脚本同时支持传入开发者证书做签名打包，但证书与私钥绝不入库。

### 为什么选这个方案

- TAKT 无后端，不需要 Docker，Native + fnOS 自带运行时最轻。
- 统一网关 `/app/takt` 复用 NAS 域名与登录态，不额外占用端口；在 HTTPS 下也能保留 Service Worker、Wake Lock 等安全上下文能力。
- 子路径访问需要在构建期改 Vite `base`、路由 `basename` 和 PWA manifest 路径；用 submodule + 补丁可以不动 TAKT 原仓库，又不必长期维护两份源码。
- 相比 Docker + nginx：少一层容器和镜像拉取依赖，故障面更小。

### 非目标（Non-goals）

- 不修改 `PanHywel/TAKT` 仓库的任何文件。
- 不新增产品功能或改变 TAKT 的视觉/交互/统计逻辑。
- 不做 NAS 服务端存储、跨设备同步、多用户数据隔离；TAKT 仍是本地优先，数据保存在访问飞牛的浏览器 IndexedDB 中。
- 不在本阶段完成开发者账号申请、证书签发、应用中心上架审核流程（只提供可选的签名打包入口）。
- 不引入 Docker 打包模板。

### 反目标（Anti-goals）

- 不把 TAKT 源码直接复制一份进 `TAKT-FNOS` 作为长期副本。
- 不在 fnOS 生命周期脚本或静态服务中硬编码应用自身安装路径（一律使用 `TRIM_APPDEST`、`TRIM_PKGVAR` 等环境变量）。
- 不通过修改 `node_modules` 或构建产物镜像文件的方式“打补丁”；适配补丁必须可审阅、可重新应用。
- 不做未在文档中声明的平台特性假设；需要官方文档未覆盖的信息时向用户确认。

注：运行时依赖路径 `/var/apps/python312/target/bin` 是 fnOS 官方文档明确给出的固定运行时位置（见官方“运行时环境”与“创建应用”示例），不属于“应用自身安装路径硬编码”；脚本中使用它属于照官方约定实现。

## 2. 约束

- fnOS 应用包（`.fpk`）要求：`manifest`、`config/privilege`、`config/resource`、`ICON.PNG`(64×64)、`ICON_256.PNG`(256×256)、`app/`、`cmd/`、`wizard/`、`app/ui/`。
- 统一网关入口使用 `app/ui/config` 中的 `gatewayPrefix=/app/takt`、`gatewaySocket=app.sock`，服务监听 `${TRIM_APPDEST}/app.sock`。
- 统一网关最低系统版本：`os_min_version=1.1.3100`（官方最小网关示例同值）。
- 运行时：`install_dep_apps=python312`，脚本中把 `/var/apps/python312/target/bin` 加入 `PATH`。
- `cmd/main` 生命周期：`start`、`stop`、`status`；退出码 `0` 成功/运行中，`3` 未运行，`1` 失败；失败前可写 `TRIM_TEMP_LOGFILE`。
- 图标：PNG/JPG、sRGB、单文件 ≤1024KB、完整正方形画布、主体圆角矩形风格而非直角满铺；64px 仍清晰可辨。
- 构建机依赖：git、Node.js 22+、npm、fnpack（需支持 `--nosign`）；签名打包额外需要 fnpack 证书配置或 key/cert 文件。
- 本机尚未确认并获准运行 fnpack 二进制，实现前需要用户提供或确认官方 `fnpack` 文件；在未确认前不得自行运行。
- 构建与验证需要真实 fnOS 设备进行最终安装/运行验收（由用户提供设备侧执行）。

## 3. 仓库设计（TAKT-FNOS）

```text
TAKT-FNOS/
├── README.md                       # 使用、构建、安装、签名、数据说明
├── .gitignore
├── .gitmodules                     # takt -> https://github.com/PanHywel/TAKT.git
├── takt/                           # Git submodule，固定在某个 TAKT commit
├── patches/
│   └── 0001-support-subpath-base.patch
├── fnos/
│   └── takt/                       # fnpack 应用包工程（fnpack build 目录）
│       ├── manifest
│       ├── ICON.PNG                # 64×64 包图标
│       ├── ICON_256.PNG            # 256×256 包图标
│       ├── app/
│       │   ├── server.py           # Unix Socket 静态服务 + SPA fallback
│       │   ├── ui/
│       │   │   ├── config          # 桌面入口（统一网关）
│       │   │   └── images/
│       │   │       ├── icon_64.png
│       │   │       └── icon_256.png
│       │   └── www/                # 构建产物，gitignored，构建时生成
│       ├── cmd/                    # fnpack create 生成的生命周期脚本 + 定制 main
│       ├── config/
│       │   ├── privilege
│       │   └── resource
│       └── wizard/                 # fnpack 模板必需目录
├── scripts/
│   ├── build.sh                    # 主构建脚本
│   └── smoke-test.sh               # Unix Socket 服务冒烟测试
└── docs/superpowers/specs/         # 设计文档
```

约定：

- submodule `takt` 固定到 TAKT 当前最新提交（初始为 `e27ba42`，实施时以 `origin/main` 最新为准并记录在提交里）。
- `fnos/takt/app/www/`、临时构建目录、`.fpk` 产物、`.build/` 不提交；图标、配置、补丁、脚本全部提交。
- 源码复用方式：构建时把 `takt/` 复制到 `.build/takt/`（排除 `.git`），在副本上应用 `patches/*.patch`，不触碰 submodule 工作区。

## 4. TAKT 子路径适配补丁

补丁放在 `patches/`，由一个或多个按序应用的 `.patch` 文件组成，内容保持最小且带注释。目标文件：

1. **`vite.config.ts`**
   - 从环境变量读取基础路径，默认 `/`：`const base = normalizeBase(process.env.TAKT_BASE_PATH ?? '/')`。
   - `defineConfig({ base, ... })`。
   - `VitePWA` 的 manifest 中 `id`、`start_url`、`scope`、icons `src`、shortcuts `url`/icons 均基于 `base` 生成（例如 `/app/takt/`、`/app/takt/icons/icon-192.png`）。
   - 其余插件配置保持不变。
2. **`src/main.tsx`**
   - `<BrowserRouter>` 增加 `basename`，取 `import.meta.env.BASE_URL.replace(/\/$/, '')`；默认 base `/` 时等价于无 basename。
3. **绝对路径链接**
   - `src/features/settings/SettingsPage.tsx` 中 `/guide.html`、`/privacy.html` 改为基于 `import.meta.env.BASE_URL`（例如 `${base}guide.html`）。
   - `public/guide.html`、`public/privacy.html` 内的 `/`、`/guide.html`、`/privacy.html` 改为相对链接，确保在 `/app/takt/` 下可用。
4. **`index.html` 中的 public 资源引用**（若构建验证发现 Vite 未自动加 `base`，则纳入补丁）
   - `/favicon.svg`、`/icons/apple-touch-icon.png` 改为使用 Vite 支持的基础路径写法（如 `%BASE_URL%` 或相对路径），保证构建后指向 `/app/takt/...`。

补丁验收要点：

- 以 `TAKT_BASE_PATH=/app/takt/` 构建后的 `dist/index.html`、`manifest.webmanifest`、`sw.js`、注册 SW 的脚本 URL 全部位于 `/app/takt/` 下。
- `sw.js` 的 scope 为 `/app/takt/`，navigateFallback 能覆盖 `/app/takt/builder` 等深链。
- 不设置 `TAKT_BASE_PATH` 时，补丁对 TAKT 原构建行为无影响。

## 5. fnOS 应用包设计

### 5.1 manifest

```ini
appname=takt
version=0.1.0
display_name=TAKT
desc=TAKT — CONTROL YOUR RHYTHM. 专业运动间歇计时工具
maintainer=PanHywel
maintainer_url=https://github.com/PanHywel/TAKT
source=thirdparty
platform=all
desktop_uidir=ui
desktop_applaunchname=takt.main
install_dep_apps=python312
os_min_version=1.1.3100
ctl_stop=true
```

- 不使用 `service_port`：只通过统一网关访问。
- 版本号初始为 `0.1.0`，由 `TAKT-FNOS` 仓库独立维护：仅修复打包脚本/补丁/图标等打包侧内容时递增包版本（`0.1.1` 等），不要求与 TAKT `package.json` 版本严格相同；每次发布在 `changelog` 中写明对应的 TAKT commit/版本。
- `platform=all`：包内无架构相关二进制；运行时由 fnOS 的 `python312` 提供（x86/ARM 由平台运行时适配）。

### 5.2 权限与资源

`config/privilege`：

```json
{
  "defaults": {
    "run-as": "package"
  },
  "username": "takt",
  "groupname": "takt"
}
```

`config/resource`：不声明 `data-share`、不声明 `docker-project`；沿用 fnpack 模板生成的最小合法 JSON（实施时以模板默认值为准，不添加无用资源）。

### 5.3 桌面入口

`app/ui/config`：

```json
{
  ".url": {
    "takt.main": {
      "title": "TAKT",
      "icon": "images/icon_{0}.png",
      "type": "iframe",
      "protocol": "",
      "gatewayPrefix": "/app/takt",
      "gatewaySocket": "app.sock",
      "url": "/app/takt/",
      "allUsers": true
    }
  }
}
```

- 入口 ID `takt.main` 与 `desktop_applaunchname` 一致。
- 入口 URL 使用带尾斜杠的 `/app/takt/`，确保 Service Worker scope `/app/takt/` 能控制首次打开的页面；服务端同时把不带尾斜杠的 `/app/takt` 以 302/308 重定向到 `/app/takt/`（同网关内相对 `Location`）。
- 统一网关按官方示例约定**原样保留** `/app/takt` 前缀转发到应用（官方“创建应用”示例中的 `server.py` 自行判断并剥离 `GATEWAY_PREFIX`），因此服务端以“请求路径必须以 `/app/takt` 开头”实现。
- 不添加未经真机验证的 `feature.app` 容器样式；如真机测试发现桌面窗口体验需要调整，再单独讨论追加。

### 5.4 静态服务 `app/server.py`

- 使用 Python 标准库：`http.server.SimpleHTTPRequestHandler` 风格的自定义 Handler + `socketserver.UnixStreamServer` + `ThreadingMixIn`。
- 环境变量：
  - `GATEWAY_PREFIX`：默认 `/app/takt`
  - `WWW_DIR`：`${TRIM_APPDEST}/www`
  - `SOCKET_PATH`：`${TRIM_APPDEST}/app.sock`
- 行为：
  - 启动时清理已存在的 socket 文件，创建 socket 后 `chmod 0o666`。
  - 请求路径先去掉 query/fragment 并 URL 解码；若不以 `GATEWAY_PREFIX` 开头，返回 404（防止越权提供网关外路径）。
  - 去掉前缀后做路径规范化，拒绝 `..` 和逃逸 `WWW_DIR` 的路径；仅从 `WWW_DIR` 提供文件。
  - 路径为空或目录 → `index.html`；访问 `/app/takt`（无尾斜杠）时先返回重定向到 `/app/takt/`，保证 SW scope 与页面路径一致。
  - 文件存在 → 按扩展名返回正确 Content-Type（补充 `.webmanifest`、`.js`、`.mjs`、`.css`、`.svg`、`.png`、`.html` 的映射）。
  - 文件不存在且路径末段不含 `.`（无扩展名，属于 SPA 路由如 `/app/takt/builder`、`/app/takt/history/xxx`）→ 返回 `index.html`，状态 200。
  - 文件不存在且带扩展名（缺失的静态资源）→ 返回 404，避免以 HTML 冒充 JS/PNG。
  - 支持 HEAD。
  - 缓存头：`assets/` 下带哈希资源 `public, max-age=31536000, immutable`；`index.html`、`sw.js`、`registerSW.js`、`manifest.webmanifest` 等使用 `no-cache`；其余静态文件可短缓存。
  - 日志写到进程标准输出/错误（由 `cmd/main` 重定向到 `${TRIM_PKGVAR}/app.log`），不记录敏感信息。

### 5.5 生命周期脚本 `cmd/`

以官方“创建应用”HelloFnos 示例的 `cmd/main` 为蓝本，结合 fnpack 模板实际生成文件：

- 路径变量：`LOG_FILE="${TRIM_PKGVAR}/app.log"`、`PID_FILE="${TRIM_PKGVAR}/app.pid"`、`WWW_DIR="${TRIM_APPDEST}/www"`、`SOCKET_PATH="${TRIM_APPDEST}/app.sock"`、`GATEWAY_PREFIX="/app/takt"`。
- `PATH=/var/apps/python312/target/bin:$PATH`（官方运行时约定；socket 文件按官方统一网关约定放在 `${TRIM_APPDEST}` 下，应用以 `package` 用户运行并拥有该目录）。
- 启停由 fnOS 应用中心/生命周期流程调用 `cmd/main`；用户需从应用中心启动后从桌面入口打开（官方示例模式）。真机验收时确认安装后/开机后应用中心是否会默认启动；若平台不会自动启动，README 说明先启动应用即可，不额外引入非官方自启动机制。
- `start`：若已在运行则直接成功；否则启动 `python3 "${TRIM_APPDEST}/server.py"`（环境变量传入上述路径）并记录 PID。
- `stop`：无 PID 时清理 socket 并成功；先 `TERM`，等待最多 10 秒后 `KILL`；清理 PID 与 socket。
- `status`：PID 存在且进程存活返回 0，否则清理 PID 并返回 3。
- 未知命令：向 `TRIM_TEMP_LOGFILE` 写错误并返回 1。
- 其他生命周期脚本（`install_init/callback`、`upgrade_*`、`uninstall_*`、`config_*`）：保留 fnpack 模板的空实现/幂等版本；不删除用户数据，不做多余操作。

### 5.6 图标

- 资源来源：TAKT 现有 `public/icons/`（以 `icon-512.png` / `icon-192.png` 为主）。
- 一次性生成并提交到 `fnos/takt/` 与 `fnos/takt/app/ui/images/`：`ICON.PNG`(64)、`ICON_256.PNG`(256)、`icon_64.png`、`icon_256.png`。
- 需满足 fnOS 图标规范：圆角主体、留有边距、sRGB、≤1MB；若原图标为满铺方块，则在暗色圆角画布内缩放放置，保留品牌识别，并在 64px 下人工确认可辨识。
- 图标生成方式（脚本或一次性工具）不引入构建时的强依赖，生成物直接入库。

## 6. 构建脚本设计 `scripts/build.sh`

流程：

1. 前置检查：git、node ≥22、npm、patch/git apply、fnpack 可用；未安装 `fnpack` 时给出明确报错与获取说明。
2. 初始化/更新 submodule：`git submodule update --init --recursive`（不自动升级 pin，由仓库中记录的 commit 决定）。
3. 清理并准备 `.build/takt`：从 `takt/` 复制源码（排除 `.git`、`node_modules`、`dist` 等）。
4. 顺序应用 `patches/*.patch`，失败立刻中止。
5. 在 `.build/takt` 执行 `npm ci`，以 `TAKT_BASE_PATH=/app/takt/` 执行 `npm run build`（即 `tsc -b && vite build`）。
6. 验证 `dist/`：
   - 存在 `index.html`、`assets/*`、`sw.js`、`manifest.webmanifest`、`guide.html`、`privacy.html`；
   - 检查构建后的 HTML、manifest、SW 注册引用均包含 `/app/takt/`。
7. 清理并复制 `dist/` → `fnos/takt/app/www/`。
8. 在 `fnos/takt/` 执行 `fnpack build --nosign`；若通过环境变量 `TAKT_FPK_KEY` / `TAKT_FPK_CERT`（或命令行参数）提供签名材料，则执行签名打包（`fnpack build --key ... --cert ...`）。
9. 将生成的 `.fpk` 复制到 `release/`（gitignored），文件名如 `takt-0.1.0.fpk`，输出摘要路径与 SHA-256。

约定：

- 脚本默认无签名模式；任何私钥、证书、密码不写入仓库，不打印到日志。
- 构建可重复执行；失败时保留必要日志，不污染 submodule。
- 构建产物不提交仓库；`.gitignore` 覆盖 `.build/`、`release/`、`fnos/takt/app/www/`、`*.fpk`。

## 7. 测试与验证

### 7.1 本地自动化验证（无 fnOS 设备）

- `scripts/build.sh` 成功产出 `.fpk`（需已确认 fnpack）。
- `scripts/smoke-test.sh`：在临时 socket 上启动 `server.py`（使用构建后的 `www/`），用 `curl --unix-socket` 验证：
  - `GET /app/takt` 与 `/app/takt/` 返回 200 和 `index.html`；
  - 首页、`/app/takt/assets/...`、`/app/takt/sw.js`、`/app/takt/manifest.webmanifest`、`guide.html`、`privacy.html` 正常；
  - SPA 深链 `/app/takt/builder`、`/app/takt/history/xxx` 返回 `index.html` 200；
  - 缺失静态资源 `/app/takt/assets/missing.js` 返回 404；
  - 路径穿越 `/app/takt/../manifest`、非前缀路径返回 404；
  - 缓存头与 Content-Type 符合设计；
  - 停止进程后 socket 与 PID 清理正常。
- 检查 `dist/index.html`、`manifest.webmanifest`、`sw.js` 的 base 路径前缀正确。
- 检查 fpk 内容结构（可用 `unzip -l` 或观察 fnpack 输出）包含 `manifest`、`config/`、`cmd/`、`app/ui/`、`app/www/`、`app/server.py`、图标等。

### 7.2 真机验收（用户在 fnOS 设备执行）

- 在应用中心手动安装 `.fpk`（或 `appcenter-cli install-fpk`），确认安装成功、应用卡片显示 TAKT 图标与名称。
- 从桌面打开：`/app/takt` 能加载 Home；控制台无 404/资源路径错误。
- 完成一次训练闭环：选择模式 → 开始 → 暂停/继续 → 跳过/上一阶段 → ±15 秒 → 结束 → 总结；确认音效/语音/屏幕常亮等按浏览器环境降级或可用。
- 刷新 `/app/takt/builder` 或历史详情深链不 404。
- 确认数据保存在当前浏览器 IndexedDB，刷新/重开仍在。
- 应用中心可启动/停止应用，状态正确；查看 `${TRIM_PKGVAR}/app.log`；卸载不报错。
- 测试环境：确认设备 CPU 架构（x86/ARM）与 fnOS 版本，记录在验收结果中。

## 8. 已知限制与待确认项

- fnOS 上 TAKT 数据是浏览器本地 IndexedDB：不随 NAS 共享目录保存，也无法在服务端备份/同步；换浏览器或清站点数据会丢失，需要用户自行使用 TAKT 自带 JSON 导出/导入。README 必须说明。
- 未在真机上验证 iframe 内 Service Worker、Wake Lock、SpeechSynthesis、音频解锁的完整表现；如有平台限制按 TAKT 自身降级逻辑处理并记录。
- 本阶段默认 `--nosign` 本地安装；正式上架所需的证书申请、签名与审核由用户后续决定。
- `app/ui/config` 的 `feature.app` 容器样式（导航栏/状态栏/背景色等）留到真机体验确认后再决定是否添加。
- 若 TAKT 后续提交与补丁冲突，需要在 TAKT-FNOS 中更新 submodule 并调整补丁；这属于正常的维护流程。

## 8.1 设计审查后补充的已决事项（构建前核对）

- **网关前缀**：以官方“最小网关静态应用”示例为准，网关保留 `/app/takt` 前缀转发；服务端剥离前缀后提供文件。
- **带尾斜杠地址**：桌面入口 URL 使用 `/app/takt/`，服务端对 `/app/takt` 重定向到 `/app/takt/`，确保 SW scope 正确。
- **python312 路径**：使用官方文档固定路径 `/var/apps/python312/target/bin` 加入 `PATH`；“不硬编码路径”约束仅针对应用自身文件目录。
- **包版本**：TAKT-FNOS 独立维护 `manifest.version` 与 `changelog`，打包修复也递增包版本。
- **fnOS 启停时机**：按官方示例由应用中心启停，真机验收时验证安装后是否默认运行；不自行增加非官方自启动脚本。
- **fnpack 二进制**：本机尚未获准运行从官方链接下载的 fnpack；实现前需用户确认二进制来源/提供可执行文件，或明确允许使用官方 `fnpack-1.3.4-darwin-amd64`。本机为 macOS x86_64。

## 9. 留给实施者的空间

- 补丁的具体实现风格（是否用统一函数生成 base 相关路径、如何组织 PWA manifest 字段）。
- `server.py` 的具体类结构、日志格式与错误处理细节。
- 构建脚本的具体参数命名与错误信息文案。
- 图标生成的具体工具与圆角/留白参数（只要符合规范并保持品牌一致）。
- fnpack 模板生成文件的具体默认内容处理方式（保留模板必要结构，删除无关示例内容时需确保不违反 fnpack 校验要求）。
- 冒烟测试脚本的具体断言实现。
