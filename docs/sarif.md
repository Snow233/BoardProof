# SARIF CI 报告

工程师在代码评审或持续集成中通常需要把 PCB 改版风险交给统一的告警平台。BoardProof 可以输出 SARIF 2.1.0，GitHub Code Scanning、VS Code SARIF Viewer 和其他兼容工具都能读取。

```sh
python3 -B boardproof.py old/project.eprj3 new/project.eprj3 \
  --strict --details --sarif build/boardproof.sarif
```

每条引脚变化、器件属性变化和网络改名都是一条 SARIF result。`change` 和 `review` 级别使用 `error`，纯改名信息使用 `note`。如果解析结果包含 PCB 原始行号，结果会带上对应的文件和行位置，方便从 CI 告警跳回证据。报告属性中保留位号、引脚、旧值、新值和案例标题。

使用 `--intent` 时，已匹配的改动为 `note`，计划外为 `error`，同时指定 `--strict` 时已匹配的非提示级改动也使用 `error`。未执行项以 `boardproof/intent-missing` 单独列出，计数或摘要不符使用 `boardproof/intent-mismatch`。即使两版相同，审批缺项也能在报告中看到。

SARIF 只包含 BoardProof 的解析结果，不上传工程，也不替代嘉立创 EDA 内的电气、布线和制造检查。输出文件可以和 `--json`、`--html` 同时生成，但每个选项必须使用独立路径。
