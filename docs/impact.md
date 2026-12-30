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
- `moved` 是两侧都有非空网络、所属网络发生变化的脚数。改版比较与逐脚审查共用改名逻辑，完整改名和疑似改名中的对应脚单独核查。`--sync` 按网名逐字检查，不合并改名。`moves` 展示最多 12 个改接脚的两侧位号、脚号与网名
- `lost` 和 `gained` 分别统计该区域减少与新增的同网引脚对。`lost_examples` 和 `gained_examples` 各列出最多 3 个网络的真实引脚对，使用各自版本的位号
- `before_preview` 和 `after_preview` 各最多列出 12 个端点，便于继续在 EDA 中定位
- `flags` 只提供启发式提醒。`high_fanout` 表示至少一侧有 100 个端点，`power_like` 表示网络名看起来像电源或地。它们不替代电气规则检查

网络名只作为提示。相同名字但端点全部替换时会标为 `modified`。网络完整改名且端点集合不变时会标为 `rename`，端点只计为保留，不会误报连接关系变化。算法按声明端点线性计数，不展开网络上的全部端点对。

JSON 中的 `impact` 与原有比较结果、`watch` 和 `intent` 字段并存。HTML 报告顶部会显示可展开的全板影响摘要。

## 引脚总数没变，接口还是接错了

```sh
python3 boardproof.py examples/base examples/swap --impact --watch J1 --details \
  --html build/swap-impact.html --markdown build/swap-impact.md
```

SDA 和 SCL 所在区域两版都有 8 脚，其中 U2.1、U2.2 改接。同网关系减少 6 对并新增 6 对。旧版 J1.4 与 U2.2 同属 SCL，新版与 U2.1 同属 SCL。展开 HTML 的「全板网络影响」，点 U2.2 可以回到该脚的两版原始记录。端点对指网表中声明的同网关系，无法由此判断走线是否导通。
