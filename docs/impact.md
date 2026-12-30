# `--impact` 全板网络影响摘要

`--watch J1` 适合围绕一个接口逐脚检查。`--impact` 提供全板视角，把两版之间有共同物理端点的网络组成一个影响区域，帮助工程师先定位电源、总线和高扇出网络，再回到逐引脚证据。

```sh
python3 -B boardproof.py examples/base examples/broken --impact --details \
  --json build/impact.json --html build/impact.html
```

每个 `impact.rows` 项包含以下字段

- `kind` 表示 `rename`、`reroute`、`split`、`merge`、`repartition`、`modified`、`added` 或 `removed`
- `before_nets` 和 `after_nets` 是影响区域两侧的网络名数组。拆分和合并因此不会丢失上下文
- `retained` 是两版都存在的物理端点数量，`removed` 和 `added` 是端点集合的差集数量
- `before_preview` 和 `after_preview` 各最多列出 12 个端点，便于继续在 EDA 中定位
- `flags` 只提供启发式提醒。`high_fanout` 表示至少一侧有 100 个端点，`power_like` 表示网络名看起来像电源或地。它们不替代电气规则检查

网络名只作为提示。相同名字但端点全部替换时会标为 `modified`。网络完整改名且端点集合不变时会标为 `rename`，端点只计为保留，不会误报连接关系变化。算法按声明端点线性计数，不展开网络上的全部端点对。

JSON 中的 `impact` 与原有比较结果、`watch` 和 `intent` 字段并存。HTML 报告顶部会显示可展开的全板影响摘要。
