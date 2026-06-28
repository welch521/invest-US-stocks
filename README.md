# 美股投研报告站 / 单用户美股投研终端

这是一个把中文《美股收盘日报》产品化的网站工作区。当前仓库同时保留：

1. 旧版静态站导出链路
2. 新版商业化终端骨架：`Next.js + FastAPI + PostgreSQL + Worker + Docker Compose`

它现在包含三层能力：

1. 日报资产层：归档 `美股收盘日报-YYYY-MM-DD.md`
2. 数据层：把报告里的市场、宏观、持仓、信号写入 SQLite
3. 展示层：导出可发布的静态站，并支持 GitHub Pages / Cloudflare Pages

## 当前入口

- 本地静态首页：
  [`site_dist/index.html`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/site_dist/index.html)
- 图表页：
  [`site_dist/charts.html`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/site_dist/charts.html)
- 部署说明：
  [`部署站点说明.md`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/部署站点说明.md)

## 商业化终端骨架

- 前端：`apps/web`
- 后端：`apps/api`
- 自动化 worker：`apps/worker`
- 容器部署：`docker-compose.yml`
- 反向代理：`deploy/nginx/nginx.conf`

启动思路：

```bash
docker compose up --build
```

### 本地启动和 Docker 启动的数据库主机不同

- 本地直接启动 `uvicorn` 时，`DATABASE_URL` 应该使用 `127.0.0.1` 或 `localhost`
- 用 `docker compose` 启动整套服务时，`DATABASE_URL` 才应该使用 `postgres`
- 本地启动 Next.js 时，前端会通过 `INTERNAL_API_BASE` 把 `/auth/*`、`/api/*`、`/health` 代理到 FastAPI；默认值是 `http://127.0.0.1:8000`

示例：

```bash
# local
DATABASE_URL=postgresql://market_user:market_password@127.0.0.1:5432/market_terminal

# docker compose
DATABASE_URL=postgresql://market_user:market_password@postgres:5432/market_terminal
```

### 本地 PostgreSQL 初始化

如果你是第一次在本机跑这个项目，先执行：

```bash
./setup_local_postgres.sh
```

这个脚本会按 [`.env`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/.env) 里的 `DATABASE_URL` 自动创建本地数据库、角色和 `public` schema 权限。完成后再执行：

```bash
./start_local.sh
```

如果 API 启动失败，脚本会直接输出最近的后端日志；完整日志文件在 [`logs/api-dev.log`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/logs/api-dev.log)。

如果你要分开排查，本地建议按两个终端启动：

```bash
./start_api.sh
```

```bash
./start_web.sh
```

这样 API 的真实报错会直接显示在第一个终端里，不会被前端登录页的泛化提示掩盖。

## 一键本地启动

如果你希望脚本自动检查并安装大部分依赖，再一键把本地前后端拉起来，直接运行：

```bash
./deploy/start_local_stack.sh
```

这个脚本会：

- 自动补 `.env`
- 自动创建 `.venv`
- 自动安装 Python 依赖
- 自动安装前端 `npm` 依赖
- 尝试启动本地 PostgreSQL（优先 Homebrew，其次 `Postgres.app`）
- 自动执行本地数据库初始化和 SQLite -> PostgreSQL 导入
- 自动后台启动 API 和 Web，并输出访问地址与日志文件路径

如果系统级依赖缺失且脚本无法自行安装，它会在对应步骤停下并给出明确提示。

## 推送到 GitHub

这个环境不能在项目根目录创建标准 `.git/`，所以本地 Git 元数据被放在 `deploy/repo-git/`。

如果你要在自己本机终端推送到 GitHub，直接运行：

```bash
./deploy/push_to_github.sh
```

默认远端是：

```bash
https://github.com/welch521/invest-US-stocks.git
```

## 一键构建

```bash
python3 ingest_reports_to_sqlite.py --db investment_agent.db
python3 report_site.py --build-static --output-dir site_dist
```

## 当前已完成

- 首页产品化 UI：仪表盘、筛选、滚动聚焦模块、章节轨道
- 单日报深读页：目录导航、持仓速览、信号侧栏
- 图表页：主要指数和持仓相对表现
- SQLite 数据层：`reports`、`market_snapshots`、`macro_snapshots`、`asset_snapshots`、`holding_snapshots`、`trading_signals`
- 发布配置：GitHub Pages 工作流、Cloudflare Pages 配置、部署 zip
- 商业化重构骨架：认证、模块导航、PostgreSQL schema、SQLite→Postgres 导入、worker 定时流水线、Docker Compose

## GitHub Pages 最短路径

1. 新建一个 GitHub 仓库。
2. 把当前目录推到 `main`。
3. 在仓库 `Settings > Pages` 里把 Source 设为 `GitHub Actions`。
4. 等待工作流执行完成，GitHub 会生成 Pages 网址。

工作流文件：

- [`.github/workflows/deploy-pages.yml`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/.github/workflows/deploy-pages.yml)

## 可直接上传的部署包

最新打包文件：

- [`deploy_bundle/site_dist-20260624-214728.zip`](/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch/deploy_bundle/site_dist-20260624-214728.zip)

它可以直接用于：

- Netlify Drop
- Cloudflare Pages
- GitHub Pages 手动上传产物检查

## 目录说明

- `report_site.py`：站点生成与本地服务
- `site_static/`：静态样式与前端交互
- `ingest_reports_to_sqlite.py`：报告入库
- `review_signals.py`：信号复盘计算
- `apps/api/`：FastAPI API、鉴权、Schema、迁移脚本
- `apps/web/`：Next.js Web 应用
- `apps/worker/`：日报流水线和推送 worker
- `docker-compose.yml`：单机云部署入口
- `deploy_bundle/`：可上传部署产物
- `site_dist/`：最新静态导出

## 已知限制

- 当前历史指数时序仍然偏稀疏，原因是早期日报中的指数表结构不一致。
- 持仓时序比指数时序更完整。
- 这个 Codex 沙箱不能直接替你联网发布，所以最后一步推送到 GitHub / Cloudflare 仍需你在外部完成。
