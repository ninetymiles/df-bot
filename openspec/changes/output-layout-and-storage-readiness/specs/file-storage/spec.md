# Spec Delta

## MODIFIED Requirements

### Requirement: 规范化目录结构与文件命名
系统 SHALL 将未重复文件持久化在 `OUTPUT_DIR` 下：默认保存到按落盘时间生成的 `YYYY-MM-DD` 子目录；当 `OUTPUT_FLAT` 解析为真时保存到 `OUTPUT_DIR` 根目录。文件名统一为 `时间戳.扩展名` 或 `时间戳_S.扩展名`，其中 `S` 为清洗后的 `senderStaffId` 末 4 个字符；清洗后再截取，长度不足 4 时原样使用全部字符。日期目录与文件名 MUST 使用同一个落盘时间戳，时间戳精度为秒（`YYYYMMDD_HHMMSS`），不含毫秒段。

#### Scenario: 目录与文件名生成
- **WHEN** 判定文件合法且非重复，`OUTPUT_FLAT` 未启用，需要落盘保存
- **THEN** 系统将文件保存到 `OUTPUT_DIR/YYYY-MM-DD/` 子目录，日期目录按落盘时间生成，文件名为 `时间戳_末4位senderStaffId.原扩展名`

#### Scenario: 扁平模式落盘
- **WHEN** `OUTPUT_FLAT` 解析为真，判定文件合法且非重复，需要落盘保存
- **THEN** 系统将文件直接保存到 `OUTPUT_DIR` 根目录，不创建日期子目录，文件名仍为 `时间戳_末4位senderStaffId.原扩展名`

#### Scenario: 日期目录与文件名时间戳一致
- **WHEN** 系统在默认模式下保存文件
- **THEN** 日期子目录的 `YYYY-MM-DD` 与文件名中的 `YYYYMMDD` MUST 来自同一个落盘时间戳，不因跨午夜或分别取时产生错位

#### Scenario: 长 senderStaffId 截取末 4 位
- **WHEN** 消息的 `senderStaffId` 为 16 位数字（生产环境取值形态）
- **THEN** 文件名后缀仅包含该值的末尾 4 个字符，例如 `20261109_095204_x456.png`，完整 ID 仍完整写入数据库 `sender_staff_id` 列

#### Scenario: 短 senderStaffId 同样截取末 4 位
- **WHEN** 消息的 `senderStaffId` 为 `manager4521`（测试环境取值形态，11 字符）
- **THEN** 文件名后缀为 `4521`，即该值末尾 4 个字符

#### Scenario: senderStaffId 长度不超过 4 位
- **WHEN** 消息的 `senderStaffId` 清洗后不足 4 个字符（例如 `abc`）
- **THEN** 文件名后缀为该值全部字符（`abc`），不补位、不截断为空

#### Scenario: senderStaffId 缺失时降级命名
- **WHEN** 消息的原始字段中不存在 `senderStaffId`，或该值清洗后为空
- **THEN** 文件名降级为 `时间戳.原扩展名`，不写入 `unknown` 等占位符；目录规则不变

#### Scenario: 截断仅作用于文件名
- **WHEN** 系统生成文件名并入库
- **THEN** 截断后的 4 字符取值仅用于文件名；数据库 `sender_staff_id` 列、回复消息的 `atUserIds` 以及通知目标 SHALL 使用原始完整 `senderStaffId`，MUST NOT 复用截断值

#### Scenario: 同一秒内撞名
- **WHEN** 目标文件名在目标目录中已存在
- **THEN** 系统在扩展名前追加 `_1`、`_2` 等自增后缀保存，不覆盖已有文件；撞名检查在日期子目录或根目录的目标位置内进行

#### Scenario: richText 多图各自时间戳
- **WHEN** 单条 richText 消息包含多张图片
- **THEN** 每张图片按各自落盘时刻生成时间戳，文件名互不相同；默认模式下每张图片按各自落盘时刻归入对应日期子目录

## ADDED Requirements

### Requirement: 启动时输出存储就绪检查
系统 SHALL 在连接 SDK 之前把 `OUTPUT_DIR` 作为必备资源进行检查：创建 `OUTPUT_DIR` 与 `OUTPUT_DIR/.tmp`，删除 `.tmp` 下应用自建的临时文件（`file_*.tmp` 与 `.probe-*`），并执行一次真实写探测（创建唯一临时文件、写入、flush、fsync、显式删除）。除这两类文件外，`.tmp` 下的其他条目 SHALL 保持原样，系统 MUST NOT 删除或告警。任一创建、删除或探测步骤失败时——包括临时文件删除失败——系统 SHALL 记录包含路径与失败原因的 ERROR 日志，并以非零状态终止启动，MUST NOT 继续连接 SDK。该检查 MUST 仅在启动期执行一次，MUST NOT 在每条消息入口重复执行，因为此时没有本进程的在途下载。系统 MUST NOT 自动删除存量 `.activity` 文件，该文件由使用者手动清理。

#### Scenario: 正常启动创建目录并完成探测
- **WHEN** 应用启动且 `OUTPUT_DIR` 可写
- **THEN** 系统创建 `OUTPUT_DIR` 与 `OUTPUT_DIR/.tmp`，完成一次真实写探测，并继续后续启动流程

#### Scenario: 启动清理应用自建临时文件
- **WHEN** 启动时 `.tmp` 下存在上次崩溃残留的 `file_*.tmp` 或 `.probe-*`
- **THEN** 系统删除这两类文件，再执行真实写探测；正常路径下探测完成后 `.tmp` 为空

#### Scenario: 陌生条目保持原样
- **WHEN** `.tmp` 下存在应用不认识的条目，例如陌生文件、子目录或软链接
- **THEN** 系统保持这些条目原样，不删除、不告警，也不因它们存在而判定启动失败

#### Scenario: 不自动清理存量 .activity
- **WHEN** 启动时 `OUTPUT_DIR` 根目录存在历史 `.activity` 文件
- **THEN** 系统不删除该文件，也不因它存在而判定启动失败；新探针不再创建或覆写 `.activity`，该存量文件由使用者手动删除

#### Scenario: 消息到达不触发 .tmp 清理
- **WHEN** 进程已启动，多条消息并发进入处理链，其中部分消息正在向 `.tmp` 写入下载临时文件
- **THEN** 每条消息只执行一次探针，系统 MUST NOT 重新执行启动检查或删除 `.tmp` 中的文件，正在下载的 `file_*.tmp` 不被删除

#### Scenario: 清理失败时拒绝启动
- **WHEN** `.tmp` 下存在无法删除的应用自建临时文件
- **THEN** 系统记录包含路径与失败原因的 ERROR 日志，以非零状态终止启动，不连接 SDK；不降级为 WARNING 后继续运行

#### Scenario: 输出目录不可写时拒绝启动
- **WHEN** `OUTPUT_DIR` 无法创建、不是目录或没有写权限
- **THEN** 系统记录包含路径与失败原因的 ERROR 日志，以非零状态终止启动，不连接 SDK

#### Scenario: 临时目录不可创建时拒绝启动
- **WHEN** `OUTPUT_DIR` 可写，但 `OUTPUT_DIR/.tmp` 无法创建或不是目录
- **THEN** 系统记录 ERROR 日志，以非零状态终止启动，不连接 SDK
