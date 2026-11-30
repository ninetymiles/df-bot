# Proposal

## Why

项目主体已更名为 `df-bot`：仓库名、`docker-compose.yml` 的镜像/容器/卷名、README 命令以及 `app/` 内全部 logger 均为 `df-bot`。但包名、用户可见文案、文档与规范样例仍残留 `file-bridge` / `File Bridge`。新旧名字并存，维护者无法从包元数据与上线通知判断当前品牌，样例数据也会误导排查。

## What Changes

- 将 `pyproject.toml` 的 `project.name` 由 `file-bridge` 改为 `df-bot`，并用 `uv lock` 重新生成 `uv.lock` 中的项目条目。
- 将 `.env` 与 `.env.example` 中 `IMAGE_TAG` 的旧镜像名 `file-bridge` 改为 `df-bot`。
- 启动日志文案 `File Bridge starting: version=...` 改为 `DF-Bot starting: version=...`。
- **BREAKING**（用户可见文案）：上线通知标题改为 `🤖 DF-Bot 机器人已上线`，离线通知标题改为 `🛑 DF-Bot 机器人已离线`。
- 同步更新 `tests/test_lifecycle_notifier.py` 的标题断言，以及测试中作为平台样例的 `@FileBridge` 提及段（改为 `@DF-Bot`）。
- 更正 `docs/photo-review.md` 中过时的 logger 名 `file-bridge.review` 为 `df-bot.review`。
- 更新 `message-pipeline` 规范中 `richText` 示例的 @ 提及样例为 `@DF-Bot`（需求语义不变，仅样例数据）。
- 不改动 `openspec/changes/archive/**`（历史记录）与仓库根目录的 CSV 日志（运行数据）。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `message-pipeline`: `richText` 语义合并与命令解析场景中的 @ 提及样例由 `@FileBridge` 改为 `@DF-Bot`；合并与剥离规则本身不变。

## Impact

- 代码与配置：`pyproject.toml`、`uv.lock`、`.env`、`.env.example`、`app/main.py`、`app/services/lifecycle_notifier.py`、`tests/test_lifecycle_notifier.py`、`tests/test_integration.py`、`tests/test_command_handler.py`、`tests/test_media_file_handler.py`、`docs/photo-review.md`。
- 规范：`openspec/specs/message-pipeline/spec.md` 经本变更的 delta spec 同步。
- 运维依赖：钉钉开发者平台的机器人显示名需保持为 `DF-Bot`（不含空格），否则 `richText` 的 `^@\S+$` 提及剥离规则无法匹配带空格的 @ 提及。
- 不影响：镜像构建流程（`.github/workflows/*.yml` 取仓库名）、`docker-compose.yml`、`README.md`（已是 `df-bot`）。
