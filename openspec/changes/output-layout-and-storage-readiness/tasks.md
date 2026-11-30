# Tasks

## 1. 配置解析

- [x] 1.1 在 `parse_config()` 中新增 `output_flat`，复用 `parse_enabled(os.getenv("OUTPUT_FLAT"))`；在 `tests/test_config.py` 覆盖缺省、`true`/`True`/`TRUE`/`1`、空串、`false`/`0`/`yes`/其他值，运行 `uv run pytest tests/test_config.py` 通过
- [x] 1.2 在启动配置摘要日志中输出 `output_flat`，确认启动日志能区分日期子目录与扁平模式
- [x] 1.3 在 `.env.example` 中增加 `OUTPUT_FLAT=false` 及最小说明（仅 true/1 开启扁平），确认配置示例与规范一致
- [x] 1.4 将 `parse_enabled` 与真值集合从 `app/services/command_matching/__init__.py` 迁移到 `app/utils/env_flags.py`，删除原定义与 `__all__` 条目（不留 re-export），更新 `app/main.py` 的导入，将 `test_parse_enabled_interprets_boolish_values` 迁至 `tests/test_config.py`，运行 `uv run pytest tests/test_config.py tests/test_command_matching.py` 通过

## 2. 日期子目录与扁平落盘

- [x] 2.1 修改 `save_file()` 增加 `flat: bool = False`，默认拼装 `OUTPUT_DIR/YYYY-MM-DD/`，`flat=True` 时落根目录；日期目录与文件名共用同一个 `ts`，保留目标目录内 `_1`/`_2` 撞名后缀；更新 `tests/test_file_storage.py` 覆盖默认日期目录、扁平根目录、时间戳一致、两种模式的撞名与缺失 `senderStaffId`，运行 `uv run pytest tests/test_file_storage.py` 通过
- [x] 2.2 将 `output_flat` 从 `create_pipeline()` 传入 `MediaFileHandler`，再由 `save_file()` 消费；新增/调整端到端用例验证默认落日期目录、扁平模式落根目录，运行相关 `uv run pytest tests/test_media_file_handler.py tests/test_integration.py` 通过
- [x] 2.3 更新 `docs/storage.md` 的输出目录布局说明，写明默认日期子目录、`OUTPUT_FLAT` 逃生开关与存量文件不迁移策略

## 3. 启动期输出存储检查

- [x] 3.1 在 `app/utils/file_storage.py` 实现 `probe_output_storage(output_dir)`：确保 `.tmp` 存在；用 `tempfile.mkstemp(dir=<.tmp>, prefix=".probe-")` 创建唯一文件，写入后 `flush` + `fsync`，关闭后显式 `os.unlink`；`unlink` 失败 MUST 直接抛出，不得吞掉；实现 MUST NOT 扫描、清空或删除 `.tmp` 中的其他文件。新增 `tests/test_output_storage.py`，覆盖：
  - `test_probe_creates_missing_tmp_and_leaves_it_empty`
  - `test_probe_keeps_other_tmp_files`
  - `test_probe_raises_when_tmp_not_creatable`
  - `test_probe_raises_when_unlink_fails`（monkeypatch `os.unlink` 抛 `PermissionError`）
  - `test_concurrent_probes_only_remove_own_files`

  不新增 `fsync` 调用断言：`fsync` 无法黑盒观察，由代码与评审保证。运行 `uv run pytest tests/test_output_storage.py` 通过
- [x] 3.2 实现 `ensure_output_storage(output_dir)`：创建 `OUTPUT_DIR` 与 `.tmp`；只删除 `.tmp` 下应用自建的 `file_*.tmp` 与 `.probe-*`，其他条目（陌生文件、子目录、软链接）不删除、不告警；随后执行 probe。任一创建、删除或 probe 步骤失败都抛出 `OSError`，MUST NOT 记 WARNING 后继续。新增 `test_ensure_creates_output_and_clears_app_leftovers`、`test_ensure_leaves_unknown_tmp_entries`、`test_ensure_raises_when_output_is_a_file`、`test_ensure_raises_when_cleanup_fails`，运行 `uv run pytest tests/test_output_storage.py` 通过
- [x] 3.3 在 `main()` 中于 `log_startup_summary()` 之后、`Credential(...)` 之前调用 `ensure_output_storage()`；probe 前记录一条 INFO，失败时记录 ERROR（含路径与失败原因）并 `raise SystemExit(1)`，`try` 只包住该调用。新增 `test_main_exits_when_output_storage_unavailable`，patch `BotService` 与 `MetadataStore`，断言抛出 `SystemExit(1)` 且未进入 `run_forever`，运行 `uv run pytest tests/test_output_storage.py` 通过
- [x] 3.4 删除 `write_activity_file` 与 `ACTIVITY_FILENAME`，不留死代码；把 `tests/test_integration.py` 中 `test_fast_probe_is_silent_and_touches_activity_file` 改为 `test_fast_probe_is_silent_and_leaves_no_tmp_files`，只断言 `.tmp` 下无文件，不检查 `.activity`。「已存在 `file_*.tmp` 时探针不删除它」的用例归 4.1，不在此重复。运行 `uv run pytest tests/test_integration.py` 通过

## 4. 消息唤醒探针

- [x] 4.1 将 `create_pipeline()` 的 `storage_probe` 绑定改为 `partial(probe_output_storage, output_dir)`；在 `tests/test_integration.py` 新增 `test_message_probe_keeps_existing_tmp_files`（预置 `.tmp/file_seed.tmp`，消息处理后该文件仍在、无 `.probe-*` 残留），确认每条消息仍只执行一次探针且 3 秒唤醒提示行为不变；运行 `uv run pytest tests/test_disk_warmup.py tests/test_integration.py` 通过
- [x] 4.2 更新 `docs/storage.md` 的冷盘唤醒段落，说明探针写入 `.tmp`、完成后自动删除、启动检查与每条消息探针的分工

## 5. 下载临时文件生命周期

- [x] 5.1 补齐 3 个缺失用例，已有成功、取消、重复用例不重复新增：
  - `tests/test_file_downloader.py`：`test_download_http_error_removes_temp_file`、`test_download_recreates_missing_tmp_dir`
  - `tests/test_media_file_handler.py`：`test_metadata_insert_failure_removes_temp_file`

  在 `test_download_file_stream` 增加断言：`basename(temp_path)` 以 `file_` 开头、以 `.tmp` 结尾，锁定启动清理使用的匹配前缀。运行 `uv run pytest tests/test_file_downloader.py tests/test_drain.py tests/test_media_file_handler.py` 通过

## 6. 回归验证

- [x] 6.1 运行完整测试集 `uv run pytest`，确认配置、落盘、探针、下载、索引与停机相关用例全部通过

## Workflow follow-up

- 评审通过后归档变更。
- 归档后核对 `openspec/specs/file-storage/spec.md`、`openspec/specs/bot-config/spec.md`、`openspec/specs/storage-warmup/spec.md`、`openspec/specs/file-indexing/spec.md` 已同步。
