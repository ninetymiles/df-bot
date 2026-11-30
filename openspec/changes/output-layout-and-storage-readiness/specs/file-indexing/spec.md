# Spec Delta

## MODIFIED Requirements

### Requirement: SQLite 元数据索引表管理
系统 SHALL 在 `OUTPUT_DIR/metadata.sqlite` 中维护唯一的元数据索引表，记录发送者、接收日期与时间、原始文件名、本地保存文件名、文件的 SHA-256 哈希值以及媒体类型。发送者信息 SHALL 分为两个独立列：`sender_id` 记录消息体的加密 `senderId`，`sender_staff_id` 记录消息体的 `senderStaffId`，两者 SHALL 与消息体原始字段名一一对应，取值互不替代、互不回退。`sender_id` 为 `NOT NULL`，仅在原始字段缺失时写入字面量 `unknown`；`sender_staff_id` 允许为空，原始字段缺失时保持 `NULL`，不写入 `unknown` 等占位符。媒体类型 SHALL 取消息的投递类型，取值为照片（`picture`）、视频（`video`）或文件（`file`）；`richText` 中的图片段 SHALL 记为照片。媒体类型列 SHALL 允许为空，以兼容旧版本服务写入的记录。

#### Scenario: 记录新文件元数据
- **WHEN** 新文件成功下载并保存到 `OUTPUT_DIR` 下（默认日期子目录或扁平模式根目录）
- **THEN** 系统在 SQLite 数据表中插入一条包含发送者、时间、原始名、本地名、SHA-256 与媒体类型的元数据记录

#### Scenario: sender_staff_id 存储原始完整值
- **WHEN** 系统保存一条携带 `senderStaffId` 的消息所对应的文件
- **THEN** `sender_staff_id` 列写入消息体该字段的原始完整值（例如生产环境为 16 位数字），不写入文件名所用的截断值，也不做任何重新格式化

#### Scenario: sender_id 仅存加密 senderId
- **WHEN** 消息同时携带 `senderId` 与 `senderStaffId`
- **THEN** `sender_id` 列写入 `senderId` 值；当 `senderId` 缺失时该列写入 `unknown`，MUST NOT 回退写入 `senderStaffId`

#### Scenario: senderStaffId 缺失时列保持为空
- **WHEN** 消息中不存在 `senderStaffId`，文件仍成功保存
- **THEN** `sender_staff_id` 列为 `NULL`，记录正常插入，不阻塞后续读取与统计

#### Scenario: richText 图片段记录为照片
- **WHEN** 系统保存 `richText` 消息中的一个图片段
- **THEN** 该记录的媒体类型为照片（`picture`）

#### Scenario: 媒体类型为空的记录
- **WHEN** 数据库中因旧版本服务写入或异常原因存在没有媒体类型的记录
- **THEN** 该记录的媒体类型列保持为空，不阻塞后续读取与插入

### Requirement: 基于哈希与磁盘文件实存的双重查重
系统 SHALL 在收到文件后首先计算 SHA-256，仅当 SQLite 索引中存在相同哈希且对应磁盘文件实际存在时，才判定为重复文件。

#### Scenario: 判定为重复文件
- **WHEN** 收到新文件计算其 SHA-256，在数据库中匹配到相同哈希值，且之前记录的磁盘文件确实存在
- **THEN** 系统放弃写入文件系统，向发送者回复“文件已存在，请勿重复发送”的提示

#### Scenario: 哈希曾存在但磁盘文件已被移走
- **WHEN** 收到新文件计算其 SHA-256，在数据库中匹配到相同哈希值，但之前记录的磁盘物理文件已不存在（已被归档移走）
- **THEN** 系统视为新文件重新写入 `OUTPUT_DIR` 下（默认日期子目录或扁平模式根目录），并更新或追加数据库索引记录
