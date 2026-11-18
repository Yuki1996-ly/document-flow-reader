# 阅读页数据格式

输入是 UTF-8 JSON。示例为一条带发现、处理和复核的短流程。

```json
{
  "version": 1,
  "title": "样品核对记录",
  "sourceLabel": "测试报告",
  "sources": [
    {"id": "s1", "locator": "第 2 页，第 3 段", "text": "The scale showed a 2 g offset.", "zh": "秤显示 2 克偏差。"},
    {"id": "s2", "locator": "第 2 页，第 4 段", "text": "We zeroed the scale and remeasured.", "zh": "我们将秤归零后重新测量。"},
    {"id": "s3", "locator": "第 2 页，第 5 段", "text": "第二次读数与基准值相同。"}
  ],
  "stages": [{
    "id": "measurement",
    "title": "处理测量偏差",
    "nodes": [
      {"id": "offset", "label": "发现 2 克偏差", "kind": "issue", "refs": ["s1"]},
      {"id": "zero", "label": "将秤归零", "refs": ["s2"]},
      {"id": "remeasure", "label": "重新测量", "kind": "check", "refs": ["s2"]},
      {"id": "compare", "label": "核对读数", "detail": "第二次读数与基准值相同。", "kind": "result", "refs": ["s3"]}
    ],
    "edges": [
      {"from": "offset", "to": "zero", "kind": "next"},
      {"from": "zero", "to": "remeasure", "kind": "next"},
      {"from": "remeasure", "to": "compare", "kind": "next"}
    ]
  }]
}
```

| 字段 | 规则 |
| --- | --- |
| `version` | 整数 `1`。 |
| `title` | 中文页面标题。 |
| `sourceLabel` | 可选。原文文件名或简短来源名称。 |
| `sources` | 非空列表。每条包含唯一 `id`、定位信息 `locator`、原句 `text` 和可选的中文对应文字 `zh`。同一片段只定义一次。 |
| `stages` | 非空列表。每阶段有唯一 `id`、中文 `title`、非空 `nodes` 和 `edges`。按阅读顺序排列阶段及节点。 |
| `stageLinks` | 可选。总图中的阶段间连线，使用同一连线格式，`from` 和 `to` 都填写阶段 ID。只填写原文支持的关系。省略时箭头表示数组中的阅读顺序。传空列表时省略阶段间连线。 |
| `nodes` | 每节点包含阶段内唯一的 `id`、短中文 `label` 和非空 `refs`。可选 `detail` 为中文说明，`kind` 见下表。 |
| `edges` | 可为空。每条有阶段内有效节点 ID `from` 与 `to`，可选 `kind` 和 `label`。连线须由原文支持。 |

ID 是稳定的非空字符串，建议使用如 `s12` 或 `verify-result` 的短标识。引用按证据阅读顺序填写，避免重复。同一节点可引用多段，同一段也可被多个节点引用。阶段数组决定导航顺序。原文明确记载阶段之间的先后、互斥路线或重试时，用 `stageLinks` 表达。例如 `{"from":"verify","to":"repair","kind":"branch","label":"验收未通过"}`。

| 节点 `kind` | 含义 |
| --- | --- |
| `action` | 实际动作，也是省略时的默认值。 |
| `decision` | 明确的选择或判断点。 |
| `issue` | 错误、异常或非预期结果。 |
| `check` | 测量、读回或验证动作。 |
| `result` | 观察结果。用文字注明是作者报告还是独立核对。 |
| `gap` | 原文截断、未提供或无法确认的部分。引用最靠近的依据。 |
| `note` | 建议、说明或对照方案。 |
| `plan` | 后续计划或未执行的动作。 |

| 连线 `kind` | 含义 |
| --- | --- |
| `next` | 先后执行，省略时使用此值。 |
| `branch` | 根据条件进入的路径。用 `label` 写条件或触发事件。 |
| `return` | 返回、重试或循环。用 `label` 写重试条件或原因，可指向自己。循环中的回边用此类型。 |
| `note` | 指向说明、对照或证据缺口。 |

总图沿水平方向安排各阶段，从阶段内和阶段间的连线计算一级分支。单独展开时，将选中分支的后续节点和连线接到同一张图上。「展开全部」使用全部节点与连线。将条件写在相应的 `branch` 连线上，分支汇合时让各路径指向同一个汇合节点，回退用 `return`。总图节点可以跳到阶段详情及相应原文，原文引用由详情节点的 `refs` 提供。

运行 `python "<skill-dir>/scripts/build_reader.py" --check "<data.json>"` 只验证数据。生成时指定输出文件名。已有文件需显式传入 `--force` 覆盖。

阅读页是独立的 HTML 文件。要把已有阅读页更新为横向总图和原位展开，用本版本的生成脚本和该页面原有的流程 JSON 重新生成 HTML。原有的版本 1 数据可直接使用。
