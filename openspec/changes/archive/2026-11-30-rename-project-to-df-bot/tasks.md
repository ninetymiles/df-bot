# Tasks

> 设计文档已按条件跳过：本变更只做标识与文案替换，无架构决策、无新增依赖、无数据迁移，`design.md` 的创建条件不成立。

## 1. 包身份

- [x] 1.1 将 `pyproject.toml` 的 `[project].name` 改为 `df-bot`，运行 `uv lock` 重新生成 `uv.lock`，验证 `uv lock --check` 通过且 `uv.lock` 中不再出现 `name = "file-bridge"`
- [x] 1.2 运行 `uv sync --all-groups`，验证虚拟环境安装成功
- [x] 1.3 将 `.env` 与 `.env.example` 的 `IMAGE_TAG` 由 `file-bridge` 改为 `df-bot`，验证 `grep -n "IMAGE_TAG" .env .env.example` 均指向 `df-bot`

## 2. 用户可见文案

- [x] 2.1 将 `app/services/lifecycle_notifier.py` 上线标题改为 `🤖 DF-Bot 机器人已上线`、离线标题改为 `🛑 DF-Bot 机器人已离线`，同步 `tests/test_lifecycle_notifier.py` 的标题断言，验证 `uv run pytest tests/test_lifecycle_notifier.py` 通过
- [x] 2.2 将 `app/main.py` 启动日志改为 `DF-Bot starting: version=%s`，验证 `grep -rn "File Bridge" app/` 无结果

## 3. 测试与文档样例

- [x] 3.1 将 `tests/test_integration.py`、`tests/test_command_handler.py`、`tests/test_media_file_handler.py` 中的 `@FileBridge` 样例改为 `@DF-Bot`，验证 `uv run pytest` 全量通过
- [x] 3.2 将 `docs/photo-review.md` 中 `file-bridge.review` 更正为 `df-bot.review`，验证 `grep -rn "file-bridge" docs/` 无结果

## 4. 集成验证

- [x] 4.1 运行 `uv run pytest` 确认全量测试通过（294 passed, 4 deselected）
- [x] 4.2 运行 `grep -rni "file-bridge\|file bridge" . --exclude-dir=.git --exclude-dir=archive --exclude-dir=.venv --exclude-dir=third-party --exclude="*.csv" --exclude="uv.lock"`，确认文本命中只剩本变更的 proposal/tasks 中对旧名的说明；内部标记 `_file_bridge_test_stub` 使用下划线，不在该模式命中范围内，按范围约定保留

## Workflow follow-up

- 在钉钉开发者平台确认机器人显示名不含空格（如 `DF-Bot`），否则 `richText` 的 `^@\S+$` 提及剥离规则无法匹配带空格的 @ 提及。
- 评审通过后归档本变更，将 `specs/message-pipeline/spec.md` 的 delta 同步到主规范。
