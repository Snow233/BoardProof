# 核对改版意图

用设计变更单写出允许发生的改动，再让 BoardProof 逐条比对新版。适合在换料、换脚或接口改版后检查是否漏做、多做，或改错了元件。

## 试一次传感器换脚

在项目根目录运行以下命令。

```sh
python3 boardproof.py examples/base examples/swap \
  --intent examples/swap-intent.json --json review.json
```

这两个示例工程用虚构的温度记录板模拟一次改版。[示例清单](../examples/swap-intent.json)只允许 U2 的 1、2 脚交换 SDA 和 SCL。每个引脚失去 3 个原有同网伙伴，又各获得 3 个新伙伴，故 `lost` 和 `gained` 各为 6。R1 改名为 R11 的记录属于提示，无须写入清单。

**本次应当退出 1。** 打开 `review.json` 查看 `intent`。两处引脚改动均匹配，但实际有 3 项需核对。`unexpected` 多出 U2 从 TS-06A 到 TS-06B 的换型。即使两个板的摘要都吻合，清单外的换型仍会触发告警。

先核对变更单及替换料的引脚定义。只有在换型也已获确认时，才将以下对象追加到清单副本的 `changes` 数组中，再用副本重新检查。

```json
{
  "kind": "device", "ref": "U2", "pin": "",
  "before_ref": "U2", "after_ref": "U2",
  "before": "TS-06A", "after": "TS-06B"
}
```

单用 `--intent` 时，全部符合返回 0，有差异返回 1。加上 `--strict` 后，即使清单吻合，仍有待核对的改动也会返回 1。输入或文件读写错误返回 2。

## 编写清单

文件使用 UTF-8 JSON。若只允许提示级的改名，可使用下列最小清单。

```json
{"version": 1, "lost": 0, "gained": 0, "changes": []}
```

- `version` 固定为整数 1。`lost` 和 `gained` 分别填写减少、新增的同网引脚对总数，必须为非负整数。分别核对两项，避免增减抵消。
- `changes` 逐条列出所有非提示级改动，顺序不限。只忽略 `net_rename` 和 `ref_rename`。疑似改名 `net_candidate` 仍需核对。
- 每条都写 `kind`、`ref`、`pin`、`before`、`after`。按下表补齐附加字段。位号和引脚均用字符串，分开比较，保留大小写和前导零。位号通常填新版位号，移除元件时填旧版位号。无引脚的条目填写 `"pin": ""`。
- 每个引脚最多一条改动。同一元件的每种属性最多一条。清单拒绝重复键、额外字段、漏字段、首尾空白、`*` 和 `?`。不支持通配、正则或整板放行。包含这两个字面字符的值也无法列入当前版本的清单。

| `kind` | 附加必填字段 | 填写方式 |
| --- | --- | --- |
| `swap` | `before_ref`, `after_ref`, `mate` | 两个引脚各写一条，`mate` 填对方的引脚编号。少写一条会报清单外改动 |
| `reroute`, `attach`, `detach` | `before_ref`, `after_ref`, `mate` | `mate` 写空串。前后值为网络名，空串表示引脚存在但没有网络 |
| `pin_added`, `pin_removed` | `before_ref`, `after_ref`, `mate` | `mate` 写空串。引脚不存在的一侧写 JSON 的 `null`，另一侧写网络名或空串 |
| `device`, `value`, `footprint`, `identity` | `before_ref`, `after_ref` | 分别核对型号、参数、封装、元件标识的前后值。位号没变也要填两侧 |
| `manufacturer`, `manufacturer_part`, `supplier`, `supplier_part`, `add_into_bom` | `before_ref`, `after_ref` | 逐项核对[选料字段](bom.md)，属性未填写用空串 |
| `part_added` | `after_ref` | `before` 为空串，`after` 填新增型号 |
| `part_removed` | `before_ref` | `before` 填移除型号，`after` 为空串 |
| `net_candidate` | `anchors`, `size_before`, `size_after` | `ref` 与 `pin` 均填空串。前后值为网络名，另填共同端点数和两侧各自的端点数，均为正整数 |

## 防止选错版本

在可信的比较结果中确认 `before.sha256` 和 `after.sha256`，分别写入清单顶层的 `before_sha256` 和 `after_sha256`。两项应同时提供或同时省略，各使用 64 位小写十六进制字符串。建议在已复核的工程定版时绑定两项，并把清单独立纳入版本管理。

摘要按位号排序后覆盖解析出的元件记录，包含标识、坐标、属性和引脚网络。工程名、输入格式和记录顺序不参与。即使是提示级的改名或坐标移动，也可能使摘要改变。未绑定时，其他板只要产生相同的变更条目和两项计数，也可能通过。v1 摘要不含角度与板面。若需限制结构件移动、转动或翻面，另加 [`--placement 位号`](placement.md)。由此产生的待核项一律列为计划外。摘要无法验证清单的签发人，也不覆盖未解析的走线、铜皮等内容。

已有工程如果带有新支持的选料字段，非空值会进入解析摘要。升级前绑定的摘要可能失效。请先核实两版实际选料记录，再由审批人确认新版摘要。没有这些属性的项目不因此改变摘要。

## 读取结果

Python 接口 `src.intent.check_intent(result, path)` 接收 `src.review.compare` 的结果及 JSON 清单路径，返回以下核对结果。配置无效时抛出 `ValueError`。命令行调用 `evaluate_intent(before, after, result, path)`，还会为结果补充核对证据，并支持 [CSV 审批表](csv.md)。

| 字段 | 含义 |
| --- | --- |
| `ok` | 所有条目、两项计数及已绑定的摘要全部相符 |
| `expected`, `actual`, `matched` | 计划条数、实际非提示条数、精确匹配条数 |
| `missing`, `unexpected` | 未落实的计划和清单外的实际改动。前后值不符时两边各列一条 |
| `mismatches` | 不符的计数或摘要，每项给出 `expected` 和 `actual` |
| `bound` | 清单是否启用双侧摘要校验 |

## 两版完全相同也可能不符合清单

```sh
python3 boardproof.py examples/base examples/base --intent examples/swap-plan.csv \
  --details --html build/missed.html --markdown build/missed.md --sarif build/missed.sarif
```

这个例子故意选了两次原版，退出 1。U2.1 预期从 SDA 改为 SCL，实际两侧都是 SDA。打开 HTML，点「未执行」看两侧实测记录和原始行号。图上高亮实际网络。换成 `examples/swap-intent.json` 还能看到新版摘要不符。

自动化接入时分别看 `verdict` 和 `intent.ok`。前者描述两块板之间的差异，后者表示是否满足清单。`issues[].approval` 标出 `matched` 或 `unexpected`，改名提示没有该字段。`intent.missing[].observed` 记录两版读取值，区分缺件、缺脚、空网和属性值。找不到对应器件时不会把复用位号的另一器件当作原件。对于疑似改名只列出指定网络的实际端点数，不能据此认定两个网络等价。

对比只覆盖上表列出的字段。报告中的中文标签和同网伙伴举例用于人工复核。通过检查后，仍需按设计流程核对器件兼容性、实际走线及电气规则。
