# Spec Delta

## ADDED Requirements

### Requirement: 输出布局扁平化开关配置
系统 SHALL 支持通过环境变量 `OUTPUT_FLAT` 配置输出目录布局。未设置、空串或其他值时按日期子目录保存；仅当值为 `true`、`True`、`TRUE` 或 `1`（忽略首尾空白）时，按扁平方式保存到 `OUTPUT_DIR` 根目录。该配置 SHALL 在启动配置解析阶段转换为布尔值，其他模块 MUST NOT 自行读取该环境变量；系统 MUST NOT 为该开关提供命令行参数。

#### Scenario: 缺省按日期子目录保存
- **WHEN** 环境变量中未设置 `OUTPUT_FLAT`，应用正常启动
- **THEN** 启动配置中的扁平开关为 `False`，文件默认保存到日期子目录

#### Scenario: true 或 1 开启扁平模式
- **WHEN** `OUTPUT_FLAT` 设置为 `true`、`True`、`TRUE`、`1` 或带首尾空白的 `1`
- **THEN** 启动配置中的扁平开关为 `True`，文件保存到 `OUTPUT_DIR` 根目录

#### Scenario: 其他值保持默认布局
- **WHEN** `OUTPUT_FLAT` 设置为空串、`false`、`0`、`yes`、`on` 或其他无法识别的值
- **THEN** 启动配置中的扁平开关为 `False`，文件按日期子目录保存，不因非法值导致启动失败

#### Scenario: 布尔解析集中在启动配置
- **WHEN** 应用启动并解析配置
- **THEN** `OUTPUT_FLAT` 仅在启动配置解析阶段转换为布尔值，落盘逻辑只消费解析结果，不重复读取系统环境变量
