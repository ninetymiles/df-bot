# Proposal

## Why

当前所有文件都扁平落在 `OUTPUT_DIR` 根目录，照片和视频一多，人工浏览与归档时根目录会被大量文件淹没。同时，每条消息的存储唤醒探针会永久留下一个 `.activity` 文件，且 `.tmp` 下载目录只在首次下载时才创建，输出目录缺少启动期的必备资源检查：目录不可写或 `.tmp` 不可创建时，应用仍可能启动成功，直到第一条文件消息才失败。

## What Changes

- 恢复按日期建子目录的默认落盘方式：文件保存到 `OUTPUT_DIR/YYYY-MM-DD/`，日期目录与文件名使用同一个时间戳。
- 新增环境变量 `OUTPUT_FLAT` 作为逃生开关：缺省或非 `true`/`1` 时按日期建子目录；仅 `true`、`True`、`TRUE`、`1`（忽略首尾空白）时恢复扁平保存到 `OUTPUT_DIR` 根目录。
- `OUTPUT_FLAT` 统一在 `parse_config()` 中解析为布尔值，`file_storage` 只消费 `flat` 参数，不自行读取系统环境变量。
- **BREAKING**：默认输出布局从根目录变为日期子目录；依赖根目录直接读取文件的同步、备份或归档脚本需要适配。存量文件不迁移。
- 存储唤醒探针从永久覆写 `OUTPUT_DIR/.activity` 改为在 `OUTPUT_DIR/.tmp/` 下创建一次性临时文件，写入后 `flush` + `fsync`，关闭时自动删除；正常路径不再在输出目录留下探针文件。
- 每条消息的 3 秒唤醒探针保留；启动时额外执行一次必备资源检查：创建 `OUTPUT_DIR` 与 `OUTPUT_DIR/.tmp`、删除 `.tmp` 下应用自建的临时文件（`file_*.tmp`、`.probe-*`，其他条目不动）、执行一次真实写探测。任一创建、删除或探测步骤失败时记录 ERROR 日志并以非零状态退出，不再继续连接 SDK。存量 `.activity` 文件不在自动清理范围，由使用者手动删除。
- 保持使用 `OUTPUT_DIR/.tmp` 作为下载临时目录，不迁移到系统临时目录；正常消息结束后该目录为空，崩溃残留由下次启动清理。
- 存量文件不迁移，由使用者人工整理和归档。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `file-storage`: 恢复按日期子目录落盘，增加 `OUTPUT_FLAT` 扁平模式；新增启动时输出目录与 `.tmp` 的必备资源检查要求。
- `bot-config`: 新增 `OUTPUT_FLAT` 环境变量配置项及其最小布尔解析规则。
- `storage-warmup`: 唤醒探针从根目录 `.activity` 改为 `.tmp` 下的一次性临时文件，并明确探针不得留下残留文件。
- `file-indexing`: 将涉及「保存到 `OUTPUT_DIR` 根目录」的场景表述调整为 `OUTPUT_DIR` 下（默认日期子目录或扁平模式根目录）。

## Impact

- 代码：
  - `app/main.py`：解析 `OUTPUT_FLAT`、启动必备资源检查、注入 `output_flat` 与新的探针。
  - `app/utils/file_storage.py`：恢复日期子目录路径拼装、增加 `flat` 参数、替换探针实现、增加启动存储就绪辅助函数。
  - `app/utils/env_flags.py`：新增中立工具模块，`parse_enabled` 与真值集合从 `command_matching` 迁入；`app/services/command_matching/__init__.py` 删除该导出。
  - `app/handlers/message.py`：`MediaFileHandler` 接收并传递 `output_flat`。
  - `app/services/file_downloader.py`：保留 `.tmp` 下载与清理逻辑，`.tmp` 创建作为防御性兜底。
- 数据：`metadata.sqlite` 的 `saved_path` 继续记录绝对路径，索引一致性校验按路径存在性工作，无需 schema 变更；存量文件不迁移。
- 配置：新增环境变量 `OUTPUT_FLAT`；`.env.example` 与启动配置摘要需同步。
- 外部：依赖根目录读取文件的同步/备份脚本需要适配日期子目录；可通过设置 `OUTPUT_FLAT=true` 暂时保持旧布局。
- 运行时产物：新探针不再创建 `.activity`；存量 `.activity` 由使用者手动删除；`.tmp` 仍为隐藏临时目录，正常为空。
