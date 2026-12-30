# 单板静态电气检查

`--lint` 检查一块已经解析的工程或网表，适合在比较两个版本之前先发现新版自身的问题。

```sh
python3 -B boardproof.py examples/broken --lint --details \
  --json build/lint.json --sarif build/lint.sarif \
  --markdown build/lint.md
```

当前规则只使用网表中可靠存在的信息。

- `unassigned-pin` 报告没有网络名的引脚。它是警告，因为有些器件确实有意保留 NC 引脚。API 调用可以通过 `ignore_unconnected=[("J1", "5")]` 豁免已记录的例外。
- `singleton-net` 报告只有一个物理端点的命名网络。测试点、连接器引出或器件内部节点可能是合理情况，因此它也是警告。
- `local-net` 提示一个网络的所有端点都在同一器件上，帮助复核器件内部短接或局部网络。
- `missing-pin-declaration`、`invalid-net-declaration`、重复位号、重复 UID 和重复引脚声明属于结构错误。

结果中的 `source` 会在加载 EasyEDA Pro PCB 时带出原始文件和记录行号。JSON 保留完整 finding，SARIF 可以直接交给代码扫描工具，Markdown 适合贴进 CI Summary 或 Pull Request。

`--lint-strict` 只对错误和警告返回退出码 1，信息提示不会阻断构建。静态检查不替代原理图 ERC、PCB DRC 或实际电气验证。
