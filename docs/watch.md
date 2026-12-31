# `--watch` 观察单个器件

`--watch J1` 用于检查同一器件在两个网表版本之间的引脚变化。观察目标使用变更前的位号指定，工具会先用稳定 `uid` 对齐器件，再用位号作为回退。器件被重新编号时，`after_ref` 会给出新位号。变更前存在同一位号但 `uid` 已更换时，结果中的 `identity_changed` 为 `true`，提醒复核器件是否被替换。

每个变化行包含以下信息

- `pin` 是引脚编号
- `before` 和 `after` 是引脚的网络名
- `lost` 是观察引脚失去的同网端点数量
- `gained` 是观察引脚新增的同网端点数量
- `removed` 和 `added` 是最多 8 个可复核的端点示例

网络名和同网端点都不变时不会产生行。网络名变化而端点仍然保持同一连接关系时，会保留该行以显示网络名变化，`lost` 与 `gained` 都为零。引脚缺失用 JSON `null` 表示，引脚存在但明确未连接用空字符串表示。

端点示例使用 `endpoint_label` 生成。普通端点写作 `R1.1`。位号或引脚含有点号、方括号和引号时会使用 JSON 数组形式，以免把两个端点混成一个字符串。

共享电源网只进行分组计数，不展开全部端点对。无论网络包含多少端点，单个引脚在移除和新增两个方向各最多输出 8 个示例。

运行以下命令，观察结果位于 `build/watch.json` 的 `watch` 字段。

```sh
python3 -B boardproof.py examples/base examples/swap --watch J1 --json build/watch.json
```

结果会同时保留原有比较报告，便于继续使用整体报告中的 `lost`、`gained` 和审核明细。

## 在 Markdown 和 HTML 中复核

接口追踪也会写入 Markdown 摘要和离线 HTML 报告。下面的命令会同时生成三种报告。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --watch J1 --details \
  --json build/watch.json \
  --markdown build/watch.md \
  --html build/watch.html
```

Markdown 表会列出观察引脚、两版网名、减少和新增的同网端点，以及两版 PCB 原文行号。HTML 报告默认展开接口追踪。点击 `J1.3` 或 `J1.4` 后，板图会定位到连接器，并显示对应的旧版移除端点和新版新增端点。切换 `改版前` 与 `改版后` 可以核对两版器件位置和位号变化。再点击普通变更行会回到普通变更详情。

示例中，`J1.3` 的 `U2.1` 被移除并新增 `U2.2`，`J1.4` 的 `U2.2` 被移除并新增 `U2.1`。网名仍然相同也需要对照两版器件数据手册和原理图，工具不会推断物理导通或功能正确性。

