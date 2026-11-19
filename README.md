# document-flow-reader

一个可在 Claude Code 和 Codex 中使用的 Skill。它将中文、外语或双语的流程文档、实验记录、逐字稿和配套 PDF 课件整理为中文交互流程图。

- **全文流程**默认横向展示主线和一级分支。可就地展开分支、操作的子步骤，或一次展开全部。
- **阶段详情**支持流程节点与原文双向高亮。点击动作节点可直接定位到相关文字，窄屏会在图下展示对应原文。
- **输出**是独立的 HTML 文件，可以直接用浏览器打开。生成和查看页面均无需部署服务。
- **原文追溯**由脚本给原文编号并填入页面。短文可以一次整理，长文先把握全篇结构，再按阶段细化和核对跨阶段关系。
- **多来源**支持分别核对节点、关键连线和折叠问答的依据。附有 PDF 时，可以嵌入引用页并放大查看。

## 安装

需要 Git、Python 3、Claude Code 或 Codex，以及对此私有仓库的访问权限。按使用的客户端选择安装路径。

**Windows PowerShell**

```powershell
# Claude Code
git clone https://github.com/Yuki1996-ly/document-flow-reader.git "$env:USERPROFILE/.claude/skills/document-flow-reader"

# Codex
git clone https://github.com/Yuki1996-ly/document-flow-reader.git "$env:USERPROFILE/.agents/skills/document-flow-reader"
```

**macOS / Linux**

```bash
# Claude Code
git clone https://github.com/Yuki1996-ly/document-flow-reader.git ~/.claude/skills/document-flow-reader

# Codex
git clone https://github.com/Yuki1996-ly/document-flow-reader.git ~/.agents/skills/document-flow-reader
```

## 使用

在 Claude Code 中输入 `/document-flow-reader`，在 Codex 中输入 `$document-flow-reader`。附上源文件、给出路径或粘贴原文，再要求「生成联动流程图」。用浏览器打开生成的 HTML，先浏览总图，再点具体动作核对原文。

也可在仓库目录中用命令行生成。先给原文建立 `sources.json`，然后让模型按[流程数据格式](references/schema.md)写 `flow.json`，最后用脚本拼入原句并生成页面。

```bash
python scripts/index_source.py input.txt sources.json
python scripts/build_reader.py flow.json reading-page.html --source-index sources.json
```

原有内嵌原文的版本 1 JSON 可以照常生成。

```bash
python scripts/build_reader.py data.json reading-page.html
```

更多细节见 [Skill 说明](SKILL.md)。

课件配逐字稿时，可直接说“生成联动流程图，保留只在口述中出现的案例，节点能回查课件原页”。命令行用法及 PDF 的可选依赖见[多份材料与 PDF 原页](references/schema.md#多份材料与-pdf-原页)。
