# 阅读页数据格式

输入是 UTF-8 JSON。一份流程可以引用一个或多个来源索引。索引保管原文，`flow.json` 描述节点、关系及可选的问答，通过 `refs` 指向证据。

## 原文索引 `sources.json`

```json
{
  "version": 1,
  "sourceLabel": "测试报告",
  "sources": [
    {"id": "s00001", "locator": "第 2 页，第 3 段", "text": "The scale showed a 2 g offset.", "zh": "秤显示 2 克偏差。"},
    {"id": "s00002", "locator": "第 2 页，第 4 段", "text": "We zeroed the scale and remeasured.", "zh": "我们将秤归零后重新测量。"},
    {"id": "s00003", "locator": "第 2 页，第 5 段", "text": "第二次读数与基准值相同。"}
  ]
}
```

`version` 固定为整数 `1`。`sourceLabel` 是文件名或来源名称。`sources` 按原文顺序包含唯一的 `id`、定位信息 `locator`、逐字保留的 `text`。双语原文可用 `zh` 保留该材料已有的中文对应段。

对于 UTF-8 文本和字幕，可以用脚本建立索引。索引 ID 依片段顺序生成，分阶段整理时使用同一个索引。有页码或结构定位的格式可采用相同结构，依据原文件建立索引。

```text
python scripts/index_source.py INPUT.txt sources.json
```

| `--mode` | 输入与定位 |
| --- | --- |
| `paragraph` | 默认按空行分隔普通文本，以行号定位。 |
| `line` | 每个非空行建立一条记录，以行号定位。 |
| `bilingual-pairs` | 每个由空行分隔的段落恰好有两行，分别保存外语和中文原句。中文默认在第二行，可用 `--zh-line first` 指定中文在第一行。 |
| `subtitle` | SRT 或 WebVTT 字幕，以字幕时间范围和行号定位。 |

索引保持片段内容、片段内换行及首尾空格。输出文件已存在时可用 `--force` 覆盖。

### 多份材料与 PDF 原页

为每份附件选一个独立的 `--source-id`，例如 `talk` 和 `slides`。同一份材料的中外文对照段可以共用一个索引。不同文件可根据内容共同支持一个节点，也可以单独引用。示例命令从 skill 根目录运行。

```text
python scripts/index_source.py transcript.txt talk.json --source-id talk
python scripts/index_source.py lecture.pdf slides.json --source-id slides
python scripts/build_reader.py flow.json reader.html --source-index talk.json --source-index slides.json --pdf-images slides lecture.pdf
```

文本 ID 形如 `talk:s00001`，PDF 第 22 个物理页为 `slides:p00022`。索引中的 `sourceId` 标识文件，`sourceName` 和 `locator` 供读者辨认，`page` 从 1 开始。需要原页图时传 `--pdf-images 来源ID PDF路径`，可以重复传入。构建器核对 PDF 与索引，只渲染并内嵌实际引用的页。图片页应查看原图核实其内容；文字抽取为空时直接引用该页，避免凭占位文字推断图意。

纯文本流程只需 Python 标准库。PDF 索引需要 `pypdfium2`，嵌图另需 `Pillow`。优先使用已有这两个包的 Python 解释器，例如 Codex 桌面版提供的工作区 Python，Claude Code 也可执行同一个解释器。独立 Python 环境可通过 `python -m pip install pypdfium2 Pillow` 添加。

命名索引记录原文件的 SHA-256。需锁定输入版本时，可将相关索引的 `sha256` 原样抄入流程的 `sourceFingerprints`，例如 `{"talk":"…","slides":"…"}`（实际填完整的 64 位十六进制值）。替换同名附件后应重建索引并复核引用。

## 流程 `flow.json`

```json
{
  "version": 1,
  "title": "样品核对记录",
  "stages": [{
    "id": "measurement",
    "title": "处理测量偏差",
    "nodes": [
      {"id": "offset", "label": "发现 2 克偏差", "kind": "issue", "refs": ["s00001"]},
      {"id": "zero", "label": "将秤归零", "refs": ["s00002"]},
      {"id": "remeasure", "label": "重新测量", "kind": "check", "refs": ["s00002"]},
      {"id": "compare", "label": "核对读数", "detail": "第二次读数与基准值相同。", "kind": "result", "refs": ["s00003"]}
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
| `sourceLabel` | 可选。省略时使用原文索引的来源名称。 |
| `sourceTranslations` | 可选。形如 `{ "s00001": "中文译文" }` 的对象。仅为已被引用且索引中没有 `zh` 的片段提供辅助译文，保留索引中的 `text`。 |
| `stages` | 非空列表。每阶段有唯一 `id`、中文 `title`、非空 `nodes` 和 `edges`。按阅读顺序排列阶段及节点。 |
| `stageLinks` | 可选。总图中的阶段间连线，使用同一连线格式，`from` 和 `to` 都填写阶段 ID。只填写原文支持的关系。省略时箭头表示数组中的阅读顺序。传空列表时省略阶段间连线。 |
| `nodes` | 每节点包含阶段内唯一的 `id`、短中文 `label` 和非空 `refs`。可选 `detail` 为中文说明，`kind` 见下表。可选 `parent` 和 `questions` 见下文。 |
| `edges` | 可为空。每条有阶段内有效节点 ID `from` 与 `to`，可选 `kind`、`label` 和非空 `refs`。引用应能解释这条线的方向或条件。阶段间 `stageLinks` 使用同一格式。 |

### 可展开的子步骤、条件与提问

- **同一个操作的子步骤**。子节点的 `parent` 填同阶段的父节点 ID，可以嵌套，不能循环。父子只表示内容包含。若子步骤之间确有执行顺序，用真实的 `edges` 另行连接。总图默认折叠子步骤，支持就地逐层展开。
- **改变执行方向的关系**。可写 `{"from":"verify","to":"repair","kind":"branch","label":"复核仍超差","refs":["log:s00008"]}`。核对“为何走这条路”的证据可能与起止节点的证据不同。
- **核对问题**。在相关节点上放 `"questions":[{"text":"修正后差值是多少？","refs":["log:s00008"]}]`。原文明确回答时增加 `"answer":"…"` 并引用支持回答的原句。原文未回答时省略 `answer`，读者可打开问题查看缺口的出处。分类、问答和原页均按需出现。

节点和阶段 ID 是稳定的非空字符串，可使用 `verify-result` 之类的短标识。证据 ID 来自索引。同一节点可引用多段，同一段也可被多个节点引用。阶段数组决定导航顺序。原文明确记载阶段之间的先后、互斥路线或重试时，用 `stageLinks` 表达。例如 `{"from":"verify","to":"repair","kind":"branch","label":"验收未通过"}`。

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

## 生成和兼容性

```text
python scripts/build_reader.py flow.json reading-page.html --source-index sources.json
```

生成过程自动验证索引和流程，并按 ID 将所引用的原句嵌入 HTML。在索引模式下，`flow.json` 省略 `sources`。仅需要验证时，可省略 HTML 路径并传入 `--check`。

原有内嵌 `sources` 的版本 1 JSON 仍可直接使用。运行 `python scripts/build_reader.py data.json reading-page.html` 即可重新生成页面。已有 HTML 文件需显式传入 `--force` 覆盖。
