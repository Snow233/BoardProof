# 单板静态电气检查

`--lint` 检查一块已经解析的工程或网表，适合在比较两个版本之前先发现新版自身的问题。

```sh
python3 -B boardproof.py examples/broken --lint --details \
  --json build/lint.json --sarif build/lint.sarif \
  --markdown build/lint.md
```

当前规则只使用网表中可靠存在的信息。

- `unassigned-pin` 报告没有网络名的引脚。它是警告，因为有些器件确实有意保留 NC 引脚。API 调用可以通过 `ignore_unconnected=[("J1", "5")]` 豁免已记录的例外。
- `singleton-net` 报告只有一个逻辑引脚的命名网络。测试点、连接器引出或器件内部节点可能是合理情况，因此它也是警告。同号同网的多个焊盘按一个逻辑引脚计算。
- `shared-nc-net` 提醒复核共用同名 NC 网络的多个逻辑引脚。单独的 `NC`、`N.C.`、`NO_CONNECT` 等标记不报单端警告。两个名为 `NC` 的端点会报警，分别名为 `NC` 和 `nc` 的端点不会合并。请在编辑器中确认是否有意让这些引脚同网，工具无法据此判断实际短路。
- `local-net` 提示一个网络的所有端点都在同一器件上，帮助复核器件内部短接或局部网络。
- 通过命令行加载时，重复位号、重复 UID、缺少引脚等无效输入会先被加载器拒绝，退出 2。用 Python 直接传入未规范化的对象时，扫描器还会报告缺少引脚声明、非法网络和重复声明等问题。

结果中的 `source` 会在加载 EasyEDA Pro PCB 时带出原始文件和记录行号。局部网络及共用 NC 网络会列出涉及的全部引脚 `endpoints` 及对应的焊盘行号。SARIF 定位首行，完整行号在 `properties.lines`。Markdown 适合贴进 CI Summary 或 Pull Request。

命令默认在完成检查后返回 0。JSON 的 `lint.ok` 表示能否通过严格检查，存在错误或警告即为 `false`。加上 `--lint-strict` 时会在写完报告后用退出码 1 表示未通过，信息提示不会阻断构建。静态检查不替代原理图 ERC、PCB DRC 或实际电气验证。
