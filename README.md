# document-flow-reader

一个可在 Claude Code 和 Codex 中使用的 Skill。它将中文、外语或双语的流程文档、实验记录和视频逐字稿整理为中文交互流程图，每个阶段的动作节点都能回查对应原文。

- **全文流程**默认横向展示主线和一级分支。点击分支箭头可就地展开，也可一次展开全部子分支、汇合点和回退路线。
- **阶段详情**支持流程节点与原文双向高亮。点击动作节点可直接定位到相关文字，窄屏会在图下展示对应原文。
- **输出**是独立的 HTML 文件，可以直接用浏览器打开。生成和查看页面均无需部署服务。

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

已有流程 JSON 时，也可在仓库目录中直接运行生成脚本。用最新版脚本重新生成，即可更新已有阅读页。

```bash
python scripts/build_reader.py data.json reading-page.html
```

更多细节见 [Skill 说明](SKILL.md) 和 [流程数据格式](references/schema.md)。
