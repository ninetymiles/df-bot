# Design

## Context

参见 `proposal.md` — Why。当前落盘链路是：`MediaFileHandler` 调用 `save_file()`，后者把文件直接放到 `OUTPUT_DIR` 根目录，文件名使用 `YYYYMMDD_HHMMSS[_末4位senderStaffId].ext`；下载器在每次下载时才创建 `OUTPUT_DIR/.tmp`；消息入口的探针永久覆写 `OUTPUT_DIR/.activity`。`metadata.sqlite` 的 `saved_path` 记录绝对路径，索引一致性校验只核验路径存在性，不感知目录结构。

本次要把默认布局恢复为日期子目录，同时保留一个最小 `OUTPUT_FLAT` 逃生开关；把探针改为 `.tmp` 下的一次性文件；并把输出目录从「隐式依赖」提升为启动期显式检查的必备资源。

## Goals / Non-Goals

**Goals:**

- 默认按日期子目录落盘，`OUTPUT_FLAT` 为真时恢复扁平落盘。
- 配置解析集中在 `parse_config()`，落盘模块只消费布尔值。
- 启动时确认输出目录与 `.tmp` 可用，失败快速终止。
- 唤醒探针仍然每条消息执行，但新探针不创建 `.activity`，也不留下其他探针文件。
- 下载临时文件继续放在 `OUTPUT_DIR/.tmp`，保持同卷原子移交。

**Non-Goals:**

- 不迁移存量扁平文件；不提供自动归档脚本。
- 不把下载临时目录切换到系统临时目录。
- 不改变文件名格式、时间戳精度、`senderStaffId` 截断规则。
- 不改变 `metadata.sqlite` schema，也不改变索引一致性校验语义。
- 不引入多实例共享同一 `OUTPUT_DIR` 的并发安全设计。

## Decisions

### 1. `OUTPUT_FLAT` 只做最小布尔解析

在 `parse_config()` 中复用 `parse_enabled()`：

```python
parser.set_defaults(
    output_flat=parse_enabled(os.getenv("OUTPUT_FLAT"))
)
```

`parse_enabled()` 的规则是 `raw.strip().lower() in {"true", "1"}`：只做一次去空白、一次小写化和一次集合成员判断。没有 `int()`、没有正则、没有 `yes/on/0` 分支。

该函数与 `SEMANTIC_COMMAND_ENABLED` 共用同一真值集合。它原先定义在 `app/services/command_matching/__init__.py`，但配置层复用它会形成「配置解析依赖命令匹配包」的错位依赖；因此本变更把它与真值集合迁到 `app/utils/env_flags.py`（无状态工具函数），`command_matching` 不再持有配置语义，也不保留 re-export。

备选：在 `file_storage` 中直接读环境变量——会让配置生产者和消费者耦合，测试时无法独立替换，否定。

备选：使用 `argparse.BooleanOptionalAction` 增加 `--output-flat/--no-output-flat`——本次只需要环境变量逃生口，不增加 CLI 面，否定。

启动摘要日志增加 `output_flat`，便于确认当前布局。

### 2. `save_file()` 只负责路径拼装

`save_file()` 增加 `flat: bool = False` 参数，内部只计算一次时间戳：

```python
ts = timestamp or datetime.now()
target_dir = output_dir if flat else os.path.join(output_dir, ts.strftime("%Y-%m-%d"))
os.makedirs(target_dir, exist_ok=True)
```

日期子目录与文件名 MUST 使用同一个 `ts`，避免跨午夜错位。撞名检查在 `target_dir` 内进行，`_1`、`_2` 逻辑不变。`MediaFileHandler` 从构造参数拿到 `output_flat`，调用时传给 `save_file()`。

备选：在 `generate_saved_filename()` 里拼日期目录——文件名函数不应关心目录，否定。

### 3. 启动期输出存储检查

新增 `ensure_output_storage(output_dir)`，在 `main()` 中于 `log_startup_summary()` 之后、`Credential` 构造之前调用（早于 `MetadataStore`）：

```text
main()
  -> parse_config
  -> setup_logger
  -> log_startup_summary                   # 先落配置摘要
  -> ensure_output_storage(output_dir)     # 必备资源，失败即停
  -> Credential / DingTalkStreamClient     # 本地构造，无网络
  -> MetadataStore(output_dir)             # DB 初始化
  -> run_startup_index_check
  -> create_pipeline / BotService
  -> BotService.run_forever                # 唯一建连位置
```

`ensure_output_storage()` 只在启动期调用一次，不在每条消息入口调用。它的职责：

1. `os.makedirs(OUTPUT_DIR, exist_ok=True)`
2. `os.makedirs(OUTPUT_DIR/.tmp, exist_ok=True)`
3. 删除 `.tmp` 下应用自建的临时文件：`file_*.tmp` 与 `.probe-*`
4. 调用 `probe_output_storage(output_dir)` 做一次真实写探测
5. 任一步失败（含删除遗留文件失败）抛 `OSError`；`main()` 捕获后记录 ERROR 并 `SystemExit(1)`

清理范围只限这两类文件。其他条目（陌生文件、子目录、软链接）不删除、不告警、不纳入契约：`.tmp` 是应用拥有的目录，但只处理自己能解释的东西。

删除遗留文件失败与探针 `unlink` 失败按同一条规则处理：能创建却删不掉文件的卷语义异常，正常落盘后的清理同样会失败，因此中止启动等待人工诊断，而不是记 WARNING 继续运行。存量 `OUTPUT_DIR/.activity` 不在清理范围。

备选：把检查放进 `BotService.startup_hook`——该 hook 的语义是失败只记日志、不阻塞启动，不适合必备资源，否定。

备选：只依赖 `MetadataStore` 初始化时的隐式失败——没有明确日志、没有 `.tmp` 检查，且失败以 traceback 退出，否定。

### 4. 探针改为 `.tmp` 下的一次性文件

`probe_output_storage(output_dir)`：

```python
tmp_dir = os.path.join(output_dir, ".tmp")
os.makedirs(tmp_dir, exist_ok=True)
fd, path = tempfile.mkstemp(dir=tmp_dir, prefix=".probe-")
with os.fdopen(fd, "wb") as f:
    f.write(b"1")
    f.flush()
    os.fsync(f.fileno())
os.unlink(path)
```

- 仍在工作线程中执行，保持 3 秒计时器不被阻塞。
- 仍然是真实写 + `fsync`，能唤醒冷盘。
- `mkstemp` 使用 `O_CREAT|O_EXCL` 与唯一随机名，并发探针不会拿到同一路径。
- 删除用显式 `os.unlink`，而不是 `NamedTemporaryFile(delete=True)` 的隐式清理：删除失败会直接抛 `OSError`，不会被 `close()` 的内部路径掩盖。删除失败即判存储不可用。
- 不再创建或覆写 `OUTPUT_DIR/.activity`。
- `makedirs(.tmp, exist_ok=True)` 是便宜的自我修复：运行期 `.tmp` 被删除时，下一条消息探针会重建它。

启动时调用同一个 `probe_output_storage()`；每条消息入口仍然调用它。启动探针只证明「启动时可用」，不能替代每条消息的唤醒探针，因为 NAS 可能在空闲后再次休眠。

探针文件名使用 `.probe-` 前缀，与下载临时文件 `file_*.tmp` 区分。`probe_output_storage()` 只创建并删除自己的 `.probe-*` 文件，MUST NOT 删除 `.tmp` 中的其他文件；批量删除只发生在启动期的 `ensure_output_storage()`，且只限 `.tmp/file_*.tmp` 与 `.tmp/.probe-*`，时间点在连接 SDK、任何消息进入处理链之前。因此同一进程内并发到达的多条消息不会互相删除正在下载的 `file_*.tmp`。

#### 并发模型与安全性

消息处理是**并发**的，不是单线程串行：

- `PipelineHandler.process()` 只做准入确认，然后对每条消息 `asyncio.create_task(self._dispatch(callback))`，多个 `_dispatch` 在同一事件循环上并发推进，并由 `_active_tasks` 跟踪。
- `FileDownloader.download_file_stream()` 是异步流式下载，多个消息可以在不同 `await` 点交错执行，`.tmp` 下可以同时存在多个 `file_<uuid>.tmp`。
- 媒体处理、照片复审、回复等也会各自 `create_task`，不存在全局消息队列或信号量。

因此探针不能做「扫描并删除 `.tmp` 下所有文件」这类操作。实现上不需要锁，也不需要引用计数，安全性来自两点：

1. 每次探针用 `tempfile.mkstemp(dir=tmp_dir, prefix=".probe-")` 创建**唯一随机名**；`O_CREAT|O_EXCL` 语义保证并发探针不会拿到同一个路径。
2. 显式 `os.unlink(path)` 只删除**本次探针自己的路径**，不遍历目录、不匹配通配符、不持有共享状态。

也就是说，并发探针之间没有需要协调的共享资源：各自写各自的文件，各自删各自的文件。启动清理应用自建临时文件是唯一的批量删除操作，它发生在连接 SDK 之前，此时本进程还没有任何在途下载。

测试上通过「预置一个 `file_existing.tmp`，并发运行多个探针，断言预置文件仍在、且探针文件全部消失」来锁定这个行为；不依赖任何内部实现细节。

### 5. `.tmp` 下载目录保持不变

`FileDownloader` 继续使用 `OUTPUT_DIR/.tmp`，`download_file_stream()` 保留 `os.makedirs(self.temp_dir, exist_ok=True)` 作为防御性兜底。这样：

- 下载临时文件与最终日期目录在同一个卷，`shutil.move` 实际是 `rename`，保持原子移交；
- 不需要把大文件复制到系统临时目录，也不引入跨文件系统 `copy + unlink` 的半文件风险；
- 测试可以直接实例化 `FileDownloader`，不依赖启动检查预先创建 `.tmp`。

### 6. 不迁移存量文件

默认布局切换后，磁盘上旧扁平文件保持原样；`metadata.sqlite.saved_path` 继续指向绝对路径，索引校验不受影响。使用者通过 `OUTPUT_FLAT=true` 可临时保持旧布局，或人工整理存量文件。

## Flows

### 启动流程

```text
main()
  |
  +-- dotenv.load_dotenv()
  +-- parse_config()
  |     output_dir, output_flat
  |
  +-- setup_logger()
  +-- log_startup_summary()                 # INFO: version + 配置摘要（含 output_dir / output_flat）
  |
  +-- ensure_output_storage(output_dir)     # 必备资源，失败即停（try 只包这一行）
  |     0. logger.info("checking output storage")
  |     1. makedirs(OUTPUT_DIR)
  |     2. makedirs(OUTPUT_DIR/.tmp)
  |     3. 删除 .tmp/file_*.tmp 与 .tmp/.probe-*
  |        （其他条目不动；存量 OUTPUT_DIR/.activity 不自动清理）
  |     4. probe_output_storage(output_dir)
  |          - .tmp/.probe-<random>（mkstemp）
  |          - write + flush + fsync
  |          - 显式 os.unlink
  |     5. 创建 / 删除 / probe 任一失败：
  |          logger.error(路径 + 原因)
  |          raise SystemExit(1)
  |
  +-- Credential(client_id, client_secret)  # 纯本地对象，无网络
  +-- DingTalkStreamClient(credential, logger)  # 构造，无网络
  |
  +-- MetadataStore(output_dir)             # DB 初始化，此时磁盘已唤醒
  +-- run_startup_index_check()
  +-- build_command_matcher()               # 语义模式在此加载模型
  +-- ReviewConfig / PhotoReviewer
  +-- create_pipeline(..., output_flat, storage_probe=probe_output_storage)
  +-- client.register_callback_handler(...) # 仅注册，无网络
  +-- LifecycleNotifier / DailyReportScheduler / BotService
  |
  +-- runner.run_forever()                  # 唯一真正连接 SDK 的位置
        +-- BotService.start()
              +-- startup_hook = probe_photo_review   # 可选资源，失败只 WARNING
              +-- notifier.send_online_notification()
              +-- client.start()                      # 建连
              +-- scheduler.start()
```

插入点选在 `log_startup_summary()` 之后、`Credential` 之前。`Credential` 与 `DingTalkStreamClient` 的构造都不发网络请求，真正的连接在 `BotService.start()` 里的 `client.start()`；因此放在 `Credential` 之前或 `client` 之后都能满足「不连接 SDK」，选前者是为了让配置摘要先落日志，并避免在检查失败时白造对象。

启动探针可能在冷盘上阻塞较久；这是可接受的，因为此时尚未连接 SDK、没有用户消息在等待。probe 前记录一条 INFO 日志说明正在检查输出存储，避免运维误以为进程卡死。

### 每条消息的唤醒流程

```text
消息到达
  |
  v
Pipeline._dispatch()
  |
  v
ensure_storage_ready(
    probe=probe_output_storage,
    on_waking=发唤醒提示 + 可选 LLM 预热,
    delay=3.0s
)
  |
  +-- 后台线程 probe：
  |     makedirs(.tmp, exist_ok=True)
  |     创建 .tmp/.probe-<random>
  |     write + flush + fsync
  |     close -> unlink
  |
  +-- 事件循环同时跑 3 秒计时器
  |
  +-- A: probe 先完成 -> 不发提示，继续处理链
  +-- B: 3 秒先到   -> 先发唤醒提示（发送后再写本地日志）
  |                    可选 LLM 预热（fire-and-forget）
  |                    然后等待 probe 完成
  +-- C: probe 异常 -> 回复存储不可用，确认消息，跳过处理链
  |
  v
handlers（命令 / 媒体文件）
```

每条消息（包括纯文本、语音、命令）仍然只 probe 一次。启动探针和 `.tmp` 创建不会取消这个流程。

### 下载与落盘流程

```text
MediaFileHandler._process_one_image()
  |
  +-- 下载阶段（可被停机取消）
  |     FileDownloader.download_file_stream()
  |       makedirs(.tmp, exist_ok=True)          # 防御性兜底
  |       temp_path = .tmp/file_<uuid>.tmp
  |       流式读取 -> 写文件 + 计算 sha256
  |       成功：返回 DownloadResult(temp_path, sha256, size)
  |       BaseException（含 CancelledError）：
  |         删除 temp_path，重新抛出
  |
  +-- 去重阶段
  |     命中重复：删除 temp_path，回复「文件已存在，请勿重复发送」
  |
  +-- 落盘阶段（不可中断）
  |     save_file(temp_path, output_dir, ..., flat=output_flat)
  |       ts = timestamp or datetime.now()
  |       target_dir = output_dir                    # flat=True
  |                   = output_dir/YYYY-MM-DD        # flat=False
  |       makedirs(target_dir, exist_ok=True)
  |       撞名则在 target_dir 内追加 _1、_2
  |       shutil.move(temp_path, target_path)        # 同卷 rename
  |
  +-- 元数据落库
  |     async_insert_record(saved_path=绝对路径)
  |
  +-- 回复
```

临时文件生命周期：

| 阶段 | 临时文件 | 清理方 |
|---|---|---|
| 启动检查 | `.tmp/.probe-*` | 探针显式 unlink |
| 每条消息探针 | `.tmp/.probe-*` | 探针显式 unlink |
| 下载成功 | `.tmp/file_*.tmp` | `save_file()` move 走 |
| 重复文件 | `.tmp/file_*.tmp` | handler 删除 |
| 下载失败/取消 | `.tmp/file_*.tmp` | `except BaseException` 删除 |
| 落库失败 | `.tmp/file_*.tmp` | handler 的 `except` 删除 |
| 进程崩溃 | `.tmp/file_*.tmp` / `.tmp/.probe-*` | 下次启动清理 |

### 失败语义

| 失败点 | 用户可见行为 | 临时文件 | 进程状态 |
|---|---|---|---|
| 启动输出存储检查 | 无钉钉消息，ERROR 日志，非零退出 | 中止启动，遗留文件保留待人工处理 | 停止 |
| 每条消息 probe 异常 | 回复存储不可用，确认消息，跳过处理链 | 探针自动清理 | 继续运行 |
| 下载 HTTP 错误 | 回复文件处理失败 | 删除下载临时文件 | 继续运行 |
| 下载被停机取消 | 回复任务已取消 | 删除下载临时文件 | 停机流程继续 |
| 重复文件 | 回复文件已存在 | 删除下载临时文件 | 继续运行 |
| 落盘/落库失败 | 回复处理失败 | 删除下载临时文件 | 继续运行 |
| 进程崩溃 | 无 | 残留到下次启动清理 | 重启 |

## Test Contracts

### 配置生产者：`parse_config()` / `parse_enabled()`

契约：

- `OUTPUT_FLAT` 缺省、空串、`false`、`0`、`yes`、`on` 或其他值 -> `config.output_flat is False`。
- `true`、`True`、`TRUE`、`1`、`" 1 "` -> `config.output_flat is True`。
- 解析只发生在启动配置阶段；落盘模块不读环境变量。

用例（`tests/test_config.py`）：

```text
test_output_flat_defaults_false
test_output_flat_accepts_true_and_one
test_output_flat_rejects_other_values
```

### 落盘消费者：`save_file(..., flat)`

契约：

- `flat=False` -> `OUTPUT_DIR/YYYY-MM-DD/时间戳[_末4位staffId].ext`，日期目录自动创建。
- `flat=True` -> `OUTPUT_DIR/时间戳[_末4位staffId].ext`，不创建日期目录。
- 日期目录和文件名使用同一个 `timestamp`。
- 撞名在目标目录内追加 `_1`、`_2`。
- `senderStaffId` 缺失时文件名降级，目录规则不变。
- 返回绝对路径。

用例（`tests/test_file_storage.py`）：

```text
test_save_file_default_uses_date_directory
test_save_file_flat_writes_output_root
test_save_file_date_directory_matches_filename_timestamp
test_save_file_collision_in_date_directory
test_save_file_collision_in_flat_mode
test_save_file_without_sender_id_uses_date_directory
```

### 探针与启动检查：`probe_output_storage()` / `ensure_output_storage()`

契约：

- probe 创建 `.tmp`（若缺失），用 `tempfile.mkstemp` 创建 `.probe-*`，写入后 `flush` + `fsync`，再显式 `os.unlink`。
- 调用后 `.tmp` 下不留下本次探针创建的文件。
- `unlink` 失败向上抛 `OSError`，视同存储不可用，不吞掉。
- `ensure_output_storage()` 只在启动期调用，创建 `OUTPUT_DIR` 与 `.tmp`，删除 `.tmp/file_*.tmp` 与 `.tmp/.probe-*`；其他条目保持原样，不删除也不告警。
- `probe_output_storage()` 不清空 `.tmp`，只创建并删除自己的 `.probe-*`；已存在的 `file_*.tmp` 必须保持不变。
- 探针测试只断言探针自身没有留下文件，不断言 `.activity` 是否存在。
- 启动检查中任一创建、删除或 probe 失败都抛 `OSError`，不降级为 WARNING。
- `main()` 捕获失败后记录 ERROR 并以非零状态退出，不连接 SDK。
- 不设 `fsync` 调用断言：它是无法黑盒观察的持久化要求，由 spec 的 MUST 与代码评审保证。

用例（新增 `tests/test_output_storage.py`）：

```text
test_probe_creates_missing_tmp_and_leaves_it_empty
test_probe_keeps_other_tmp_files
test_probe_raises_when_tmp_not_creatable
test_probe_raises_when_unlink_fails
test_concurrent_probes_only_remove_own_files
test_ensure_creates_output_and_clears_app_leftovers
test_ensure_leaves_unknown_tmp_entries
test_ensure_raises_when_output_is_a_file
test_ensure_raises_when_cleanup_fails
test_main_exits_when_output_storage_unavailable
```

### 消息唤醒：`PipelineHandler._dispatch()` / `ensure_storage_ready()`

契约：

- 每条消息执行一次探针，纯文本消息也不例外。
- 热盘 probe 在 3 秒内完成：不发唤醒提示，直接进入处理链。
- 冷盘 probe 超时：先发唤醒提示，再等待 probe 完成，最后正常回复。
- probe 异常：回复存储不可用，确认消息，不进入处理链。
- 探针结束后没有 `.probe-*` 残留；已有 `file_*.tmp` 不会被探针删除；测试只检查探针自身残留，不检查 `.activity`。

用例（`tests/test_integration.py`、`tests/test_disk_warmup.py`）：

```text
test_fast_probe_is_silent_and_leaves_no_tmp_files          # test_integration.py（改名）
test_slow_probe_sends_wake_notice_then_final_reply         # test_integration.py（现有）
test_probe_failure_replies_unavailable_and_skips_pipeline  # test_integration.py（现有）
test_every_message_type_warms_up_before_processing         # test_integration.py（现有）
test_message_probe_keeps_existing_tmp_files                # test_integration.py（新增）
```

### 下载与临时文件：`FileDownloader.download_file_stream()` / `_process_one_image()`

契约：

- 下载成功：临时文件被 `save_file()` 移走，`.tmp` 为空。
- 下载 HTTP 失败：临时文件删除。
- 下载中途取消：临时文件删除，并回复任务已取消。
- 重复文件：临时文件删除，不产生最终文件。
- 落库失败：临时文件删除，回复处理失败。
- `.tmp` 被运行期删除时，下载器能重新创建。
- 最终文件只通过同卷 `move/rename` 出现，不产生半截目标文件。

用例（`tests/test_file_downloader.py`、`tests/test_drain.py`、`tests/test_media_file_handler.py`）：

```text
test_download_file_stream                        # 成功；同时断言 file_ 前缀与 .tmp 后缀
test_download_http_error_removes_temp_file       # 新增
test_download_recreates_missing_tmp_dir          # 新增
test_download_cancel_midstream_cleans_temp_file  # test_drain.py（现有）
test_media_file_handler_duplicate_file           # 现有
test_metadata_insert_failure_removes_temp_file   # 新增
```

### 端到端布局与接线：`create_pipeline(..., output_flat=...)`

契约：

- `output_flat=False` 时，消息落盘到日期目录，`metadata.sqlite.saved_path` 指向该路径。
- `output_flat=True` 时，消息落盘到根目录。
- 消息处理结束后 `.tmp` 为空：下载成功时临时文件已被 `save_file()` 移走；重复、失败、取消路径各自由下载用例断言删除。不再新增一条总括性用例重复这些断言。

用例（`tests/test_media_file_handler.py`）：

```text
test_media_file_handler_new_file                      # 默认日期目录
test_media_file_handler_flat_saves_into_output_root   # 扁平模式
```

### 现有测试同步调整

```text
tests/test_integration.py
  test_fast_probe_is_silent_and_touches_activity_file
    -> 改名 test_fast_probe_is_silent_and_leaves_no_tmp_files，断言 .tmp 下无文件
  -> 新增 test_message_probe_keeps_existing_tmp_files

tests/test_file_storage.py
  已按 2.1 完成：默认日期目录、flat 对照、时间戳一致、两种撞名、缺失 senderStaffId

tests/test_config.py
  已按 1.1 完成 OUTPUT_FLAT 用例；1.4 迁入 test_parse_enabled_interprets_boolish_values

tests/test_command_matching.py
  移除 parse_enabled 的导入与用例（随 1.4 迁出）
```

## Risks / Trade-offs

- [默认布局变化影响外部同步/归档脚本] -> 明确标记 BREAKING；提供 `OUTPUT_FLAT=true` 暂时保持旧布局；文档同步说明。
- [存量扁平文件与新日期目录混合] -> 不迁移；`saved_path` 是绝对路径，索引与去重继续有效；由使用者人工整理。
- [每条消息 create + unlink 探针文件比覆写 `.activity` 多两次元数据操作] -> 已唤醒磁盘上开销很小；换来根目录无残留；冷盘唤醒成本仍由第一次真实写承担。
- [启动探针在冷盘上可能阻塞较久] -> 启动阶段没有用户消息等待；probe 前记录 INFO 日志说明正在检查输出存储。
- [多个应用实例共享同一 `OUTPUT_DIR` 时，一个实例启动清理 `.tmp` 中的应用自建临时文件，可能删掉另一个实例的在途下载文件] -> 明确假设单实例运行；启动清理发生在连接 SDK 之前，同一实例内的并发消息不会触发清理；多实例共享 `OUTPUT_DIR` 不在本变更范围内。
- [`.tmp` 若被改成指向其他卷的符号链接，探针可能唤醒错误卷] -> 运维约束：`.tmp` 必须位于 `OUTPUT_DIR` 所在卷；常规部署不会这样配置。
- [`OUTPUT_FLAT` 只接受 true/1，`yes/on` 不生效] -> 这是刻意的极简规则，文档与 `.env.example` 明确说明。

## Migration Plan

- 部署新版本后首次启动：`ensure_output_storage()` 删除 `.tmp` 下应用自建的临时文件并执行一次真实写探测；创建、删除或探测任一失败都会中止启动并等待人工诊断；存量 `.activity` 由使用者手动删除，系统不提供自动清理逻辑。
- 存量扁平文件保持原位，不做迁移；新收到的文件默认进入日期子目录。
- 如果外部脚本暂时无法适配日期子目录，部署时设置 `OUTPUT_FLAT=true`/`1`，保持旧布局。
- 回滚：取消 `OUTPUT_FLAT` 或回退代码即可；已写入日期子目录的文件仍由 `saved_path` 绝对路径索引，不需要数据库迁移。
