# oh-my-elagent

> 极简、高性能的终端 coding agent。输入 `ela` 即可开始。

```
  ___ _    _
 / __| |  /_\
 | (__| |_/ _ \
 \___|____/_/ \_\     oh-my-elagent  v0.1.0
                      cwd  ~/proj
                      /help  /login  /model
                      shift+tab permissions · /effort depth
──────────────────────────────────────────────────────────────────────────────
❯ refactor the parser

The parser now handles nested blocks.
  ● read src/parser.py · 3ms
    src/parser.py (lines 1-40 of 120)
  ● pwsh pytest -q · 1.4s · exit 0
  ✓ 4.2s · 1.8k↑ 240↓ · ctx 12% · 2 steps
──────────────────────────────────────────────────────────────────────────────
❯
  ready · deepseek-chat · Ask Mode · high · ctx 12%    PgUp/PgDn · ctrl+j · ctrl+d
```

`oh-my-elagent` 只做四件事：**流式对话、调用工具、保存会话、保持安静**。

- 核心提示词 + 6 工具：**900 / 1200 tokens**；ultracode + AutoReview 全量 **1007 / 1500**；
  极简预设 **488 / 600**（`ela --tokens` 可复验）
- 两套预设：`ela` 进入上次使用的预设，`ela -std` 标准，`ela -smp` 极简（200 词提示、
  仅 `pwsh`、模型自管上下文）；`ela -chat` 为 chat 模式（复用 `smp` 提示词、
  不发送任何工具、无 tool call）
- 全屏 TUI（alternate screen）：左上角 ELA ASCII logo、主界面无背景填充、可滚动
  transcript、输入、footer 状态栏；弹层固定在输入栏上方，不填充背景
- `/login` 内置常用端点（OpenAI、DeepSeek、OpenRouter、Groq、Mistral、xAI、
  Together、SiliconFlow、Moonshot、GLM、Qwen）与本地 Ollama / LM Studio / llama.cpp；
  登录后自动拉取模型，`↑/↓` 选择、`Enter` 应用
- `/goal <task>` 单次目标：先列 task 清单，再逐项完成，全部完成后才输出结果；
  普通输入不会触发规划
- 标准预设 6 个工具，输出全部有界：`read` `write` `edit` `pwsh` `search` `askuser`
- 思考深度 `/effort` + ultracode 并行子 agent；goal + ultracode 时每个 task 一个子 agent
- 默认**展开模型的思维链**（`reasoning_content`）：`ctrl+t` 或 `/cot` 折叠；思维链只显示、
  不写回会话，也不污染 `--json` 输出
- 权限模式：Auto / Ask / Readonly / AutoReview，`shift+tab` 切换
- AutoReview：在 Ask 基础上先让 JSON 安全审查子 agent 判断；安全则自动放行，不安全才询问用户
- 界面参考 [Pi](https://pi.dev/)：单行工具事件、代码块边框、状态行、slash 补全
- OpenAI Chat Completions 协议，可接任何兼容端点（OpenAI、DeepSeek、OpenRouter、本地模型）
- 会话自动保存为 JSONL

## 安装

需要 Python 3.10+ 和 **PowerShell 7**（shell 工具的唯一后端）。默认优先使用
**PowerShell 7 preview**，未安装时回退到 stable 7；`ELA_PWSH` 可以强制指定任意一个：

```powershell
winget install Microsoft.PowerShell
pwsh -v
```

macOS / Linux：

```bash
# macOS
brew install --cask powershell
# Ubuntu / Debian
snap install powershell --classic
```

查找顺序：`ELA_PWSH` → `pwsh-preview`（PATH / `7-preview` / WindowsApps）→
stable `pwsh`（PATH / `7` / WindowsApps）。找不到时 `pwsh` 工具会返回明确的
安装提示，agent 的其他工具不受影响。

```bash
cd oh-my-ELA
python -m pip install -e .
ela --version
```

如果 `ela` 不在 PATH，把 Python 的 `Scripts` 目录加入 PATH，或使用：

```bash
python -m ela
```

Windows 上本机已放置入口脚本，且两个 cmd/PowerShell 入口位于用户 PATH 中：

- `%APPDATA%\npm\ela.cmd`（cmd / PowerShell）
- `%LOCALAPPDATA%\Python\bin\ela.cmd`（备份入口）
- `~/bin/ela`（Git Bash）
- `~/bin/ela.cmd`（备用，`~/bin` 不在 Windows 用户 PATH 中）

它们调用 `.venv/Scripts/python.exe -m ela`，项目移动后需要同步修改。
如果某个已经打开的终端仍提示找不到命令，新开一个终端即可。

## 配置

环境变量优先于 `~/.ela/config.json`：

| 变量 | 说明 |
| --- | --- |
| `OPENAI_API_KEY` / `ELA_API_KEY` | API key |
| `OPENAI_BASE_URL` / `ELA_BASE_URL` | 兼容端点，例如 `https://api.deepseek.com/v1` |
| `ELA_MODEL` | 模型 id |
| `ELA_HOME` | 配置和会话目录，默认 `~/.ela` |
| `ELA_STREAM_USAGE` | 设为 `0` 可关闭 `stream_options.usage` |
| `ELA_PERMISSION` | 启动权限模式：`auto` / `ask` / `readonly` / `autoreview` |
| `ELA_PRESET` | 启动预设：`std` / `smp`（显式 `-std` / `-smp` 优先） |
| `ELA_INLINE` | 设为 `1` 强制使用滚动 REPL |
| `ELA_COT` | 设为 `0` / `false` / `off` 折叠思维链（默认展开） |
| `ELA_PWSH` | 强制指定 PowerShell 可执行文件（默认优先 7-preview，其次 stable 7） |

```bash
export OPENAI_API_KEY=sk-...
export ELA_MODEL=gpt-4.1-mini
ela
```

PowerShell 中用 `$env:OPENAI_API_KEY = "sk-..."`，其余变量同理。

接入 DeepSeek：

```bash
export OPENAI_BASE_URL=https://api.deepseek.com/v1
export ELA_MODEL=deepseek-chat
export OPENAI_API_KEY=sk-...
ela
```

生成配置模板：

```bash
ela --init
```

```json
{
  "model": "gpt-4.1-mini",
  "preset": "std",
  "context_window": 128000,
  "max_steps": 0,
  "stream_usage": true,
  "verbose": true,
  "show_reasoning": true,
  "timeout": 300.0,
  "permission": "ask"
}
```

`max_steps` 为 `0` 表示不限制单轮工具步数（默认）；设为正整数则在该轮模型调用
次数达到上限时停止并提示。旧配置里的 `max_steps: 40` 仍会生效，用 `/maxstep off`
提升清除即可。可手动加入 `base_url`、`api_key`、`temperature`、`max_tokens`。
`preset` 记录上次使用的预设（`std` / `smp`），`ela -std` / `ela -smp` 会更新它。
环境变量仍然优先于这里的所有值。

## 使用

```bash
ela                          # 全屏交互模式（上次使用的预设）
ela -std                     # 标准预设，并记住为下次默认
ela -smp                     # 极简预设，并记住为下次默认
ela -chat                    # chat 模式：smp 提示词、无 tool call（不写回配置）
ela --inline                 # 滚动 REPL（不使用 alternate screen）
ela --permission auto        # Auto Mode 启动
ela --permission autoreview  # AutoReview Mode 启动
ela "fix the failing tests"  # 一次性执行
ela -y "fix the failing tests"  # 一次性执行，Auto Mode
ela --continue               # 继续当前目录最近的会话
ela --resume                 # 选择一个历史会话
ela --json "summarize"       # 机器可读输出
ela --no-cot "..."           # 折叠思维链（默认展开）
ela --no-save "..."          # 不写会话文件
ela --tokens                 # 打印提示词预算
```

`ELA_INLINE=1` 也可以强制使用滚动 REPL；管道、重定向等非 TTY 环境会自动回退到 inline 模式。
一次性模式默认也是 `ask`，没有交互界面可以审批写/命令；需要自动化写入时请显式使用
`--permission auto`（或 `-y`，或把配置里的 `permission` 设为 `auto`）。
极简预设（`-smp`）与 chat 模式（`-chat`）例外：权限锁定为 Auto Mode（完全访问），不可更改。

### 预设

- `ela`：使用上次选择的预设，保存在 `~/.ela/config.json` 的 `preset`，默认 `std`。
- `ela -std`：标准预设，即上面的 6 工具完整模式；显式选择会写回配置。
- `ela -smp`：极简预设，参考 Microsoft [FreeHand](https://github.com/microsoft/FreeHand)：
  - 系统提示约 200 词，只给 `pwsh` 一个工具；没有 `read`/`write`/`edit`/`search`/`askuser`，
    文件和仓库操作全部通过 PowerShell 完成。
  - `pwsh` 支持 `input` 写入 stdin：新文件用
    `Set-Content -NoNewline -Value ([Console]::In.ReadToEnd())`，
    局部修改直接传 JSON `{path,old,new}` 在 PowerShell 内原地替换，避免 here-string 转义；
    大文件用 `-TotalCount` / `-Tail` / `Select-String` 读范围，不整文件倾倒。
  - 上下文不做自动裁剪或摘要，由模型自己管理；每轮 system prompt 末尾追加
    `Runtime:` 仪表（轮次、上下文占用、累计 tokens），模型可据此收尾或记笔记。
  - 不注入 `ELA.md` / `AGENTS.md`，不提供 `/goal` 和 ultracode；`/goal` 与
    `/effort ultracode on` 会直接拒绝。
  - 权限锁定为 **Auto Mode（完全访问）**：`--permission` / `-y` / `ELA_PERMISSION`、
    `/permissions`、`shift+tab` 都无法修改；界面不显示权限状态与调整入口
    （footer / toolbar 不显示，`/help` 与 slash 补全不含 `/permissions`）。
  - 提示词预算 **488 / 600 tokens**。
- `ela -chat`：chat 模式，纯对话，不提供任何工具（请求不携带 `tools`，
  模型不会产生 tool call）：
  - 系统提示词直接复用 `smp` 极简提示（含 `Runtime:` 仪表），不做上下文裁剪。
  - 只是一次运行模式，不会写回 `~/.ela/config.json` 的 `preset`；下次 `ela` 仍使用
    上次保存的 `std` / `smp`。
  - 权限同样锁定为 **Auto Mode（完全访问）**，不显示权限状态与调整入口。
  - 不提供 `/goal` 和 ultracode；`/goal` 与 `/effort ultracode on` 会拒绝。
- 两个预设共用 `/login`、`/model`、`/resume`、`/export`、`/cot`、权限切换和会话格式；
  `ELA_PRESET=std|smp` 可为脚本指定预设，但不会写回配置。

首次使用可以直接运行 `ela`，即使还没有配置模型：

```text
❯ /login
```

登录面板填写请求地址和 API key（key 输入框会遮蔽），保存到 `~/.ela/config.json`。
然后：

```text
❯ /model
```

会请求端点 `GET {base_url}/models`，列出可用模型并在 TUI 中使用方向键选择。
也可以直接 `/model <id>` 指定。

### 全屏界面

在真实终端中，`ela` 默认进入全屏 TUI：

- 左上角：ELA ASCII logo；右侧是版本、cwd 和快捷命令提示
- 中间：可滚动的 transcript，流式 Markdown、工具调用、token/上下文状态
- 底部：多行输入、spinner、当前模型、权限、effort、goal 进度、`ctx` 占用
- 主界面 header/footer/transcript 不填充背景，只使用前景色和细分割线
- 登录、模型选择、effort、权限、askuser 面板都嵌在输入栏正上方：打开时 transcript
  自动让出空间，不覆盖内容，也不填充背景，只用分割线和前景色区分
- slash 补全菜单仍贴近光标显示，使用高对比实底
- 模型标识符已从右上角移除，统一显示在 footer
- 退出后终端内容恢复；会话已保存，可用 `--continue` 恢复

| 按键 | 作用 |
| --- | --- |
| `enter` | 提交输入 |
| `ctrl+j` / `alt+enter` | 输入换行 |
| `ctrl+c` | 生成中取消；空闲时清空输入 |
| `ctrl+d` | 输入为空时退出 |
| `shift+tab` | 循环权限模式：Auto → Ask → Readonly → AutoReview → Auto |
| `PgUp` / `PgDn` | 滚动 transcript |
| `ctrl+o` | 切换工具完整输出 |
| `ctrl+t` | 展开 / 折叠模型的思维链 |

`/effort` 会打开思考深度面板：`↑/↓` 选择 low / medium / high，`tab` 切换 ultracode，
`enter` 应用，`esc` 取消。底部 footer 会显示权限、effort、ultracode 和上下文占用。

不适合 alternate screen 的终端，使用 `ela --inline`。

### 思维链

模型返回的 `reasoning_content`（DeepSeek、Moonshot、OpenRouter、部分网关的
`reasoning` / `thinking` 字段）**默认展开**显示在 transcript 中：首行以 `✻` 开头，
续行缩进对齐，灰色斜体，与最终回答区分。

- `ctrl+t` 或 `/cot` 切换展开/折叠；折叠后每个请求只显示一行 `✻ reasoning…`。
- `/cot on` / `/cot off` 直接指定；与 `/verbose` 一样只作用于当前会话。要持久化，
  修改 `~/.ela/config.json` 的 `show_reasoning`，或使用 `ELA_COT=0` / `--no-cot`。
- 思维链只用于显示：不写入会话 JSONL，也不作为 assistant 消息回传端点；
  `--json` 模式完全静默，stdout 只有最终结果；子 agent 的思维链同样静默。
- 端点不返回思维链时，这一行根本不会出现，不影响正常回答。

### 交互命令

| 命令 | 作用 |
| --- | --- |
| `/help` | 命令列表 |
| `/login` | 选择端点预设或自定义地址，填写 key 后自动选择模型 |
| `/model [id]` | 无参数时拉取端点模型并选择；带 id 时直接切换 |
| `/effort` | 思考深度面板；`/effort low\|medium\|high`、`/effort ultracode on\|off` |
| `/maxstep` | 查看单轮步数上限；`/maxstep <n>` 设置并保存，`/maxstep off` 取消限制 |
| `/permissions` | 权限模式；`/permissions auto\|ask\|readonly\|autoreview\|cycle` |
| `/goal <task>` | 仅对这一条指令执行 goal 流程：规划 → 执行 → 最终结果 |
| `/clear` / `/new` | 清空上下文并新建会话 |
| `/compact` | 让模型总结历史，释放上下文 |
| `/session` | 会话 id、文件、消息数、token |
| `/resume [id]` | 恢复本目录的历史会话；无 id 时列出 id |
| `/export [file.md]` | 导出为 Markdown |
| `/verbose` | 展开/收起工具完整输出 |
| `/cot [on\|off]` | 展开/折叠思维链；无参数时切换，默认展开 |
| `/status` | 模型、端点、上下文、提示词预算 |
| `/exit` / `/quit` | 退出 |

`/maxstep` 默认不限制：agent 会一直调用工具直到给出最终回答，或你按 `ctrl+c`
中断。需要防止单轮过长时，用 `/maxstep 80` 设一个上限；达到上限会输出
`stopped after 80 steps` 并结束该轮。设置会写入 `~/.ela/config.json`，
`/maxstep off` 恢复不限制。上限按模型调用轮次计算，一条消息里的多个并行
tool call 只算 1 步。

其他写法：

- `!cmd`：用 pwsh 执行命令，并把输出加入上下文
- `!!cmd`：用 pwsh 执行命令，但不加入上下文

### 登录与模型

- `ela` 在没有 API key / base URL 时也可以启动；footer 显示 `not logged in · /login`。
  云端点只有 `base_url` 没有 key 时同样视为未登录；本地端点（localhost / 127.0.0.1）不需要 key。
- `/login` 分两步，面板固定在输入栏上方：
  1. **选择端点**：`↑/↓` 浏览，`Enter` 下一步，`Esc` 取消。内置
     OpenAI、DeepSeek、OpenRouter、Groq、Mistral、xAI (Grok)、Together、
     SiliconFlow、Moonshot (Kimi)、Zhipu (GLM)、DashScope (Qwen)，
     以及本地 Ollama (`127.0.0.1:11434`)、LM Studio (`127.0.0.1:1234`)、
     llama.cpp (`127.0.0.1:8080`) 和自定义地址。
  2. **填写凭据**：Base URL 已按预设填好，可修改；云端点必须填 key，本地端点和
     自定义端点可以留空。`Tab` 切换字段，`Enter` 连接，`Esc` 返回端点列表。
  - 只接受 `http://` 或 `https://` 地址。
  - `Enter` 后在后台请求 `GET {base_url}/models` 验证凭据，20 秒超时；成功才写入
    `~/.ela/config.json`，失败则保留登录面板并显示原因，旧凭据自动回滚。
  - key 以明文存储，请保护该文件；POSIX 下文件权限为 `0600`。
- 验证成功后打开 `Select model`：`↑/↓` 选择，`Enter` 应用，`Esc` 取消；
  选中的模型写入配置，下次启动直接使用。之后也可用 `/model` 重新拉取。
- `/model` 无参数时同样请求 `GET {base_url}/models`：
  - TUI 弹出模型列表，`↑/↓` 选择，`Enter` 应用，`Esc` 取消。
  - inline 模式打印编号列表，输入编号选择。
  - 通过 `/model` 做的选择是会话级；也可以 `/model <id>` 直接指定。
- 模型标识符不再显示在右上角，统一显示在 footer。
- inline 模式的 `/login` 用编号选择端点，流程相同。

### 权限模式

| 模式 | 读取/搜索 | 写/编辑/pwsh | 文件范围 | 行为 |
| --- | --- | --- | --- | --- |
| Auto Mode | 允许 | 允许 | 所有文件夹 | 不询问 |
| Ask Mode（默认） | 允许 | 需要审批 | 启动目录及子目录 | 写/编辑/pwsh 询问 |
| Readonly Mode | 允许（含 askuser） | 拒绝 | 所有文件夹 | 不询问 |
| AutoReview Mode | 允许 | 安全审查后放行，不安全才询问 | 启动目录及子目录 | JSON 安全子 agent |

- 全屏主界面用 `shift+tab` 循环；inline 模式用 `/permissions`。
- Ask Mode / AutoReview Mode 会对文件工具做路径收敛：路径解析后必须位于启动时的 cwd 内，
  越界直接返回权限错误。
- AutoReview Mode 在 Ask Mode 基础上，每次写/编辑/pwsh 先调用一个安全审查子 agent：
  - 子 agent 使用同一模型、独立上下文、无工具，只返回 JSON：
    `{"safe": true|false, "reason": "..."}`
  - `safe=true` 时自动放行主 agent，并在 transcript 显示 `[auto-review] allowed`；
  - `safe=false`、JSON 非法、审查调用失败时，转为用户审批，并展示审查原因。
  - 审查器看到的是完整写入内容或完整命令；超过 12000 字符的载荷不做自动审查，
    直接转用户审批，避免"无害前缀 + 恶意尾部"绕过。
  - 待审内容是**不可信数据**：系统提示要求审查器忽略其中的任何指令或"已批准"声明；
    但审查器与执行者是同一模型，AutoReview 只是便利性启发式，不是安全边界。
  - 路径收敛在审查前生效，越界写入根本不会进入审查；审查子 agent 本身没有工具。
  - 外层 pwsh 仍不是操作系统级沙箱，因此不安全判断会回到用户审批。
- `pwsh` 无法在普通进程层面做文件系统沙箱；Ask 模式逐条审批，AutoReview 先审查再决定。
- 审批框：`y` 允许，`n` / `esc` 拒绝。审批框展示完整请求的**首尾摘要**：命令和写入内容
  过长时省略中间并标注省略量，避免只看前缀。子 agent 的请求会带 `[subagent: ...]` 标签，
  多个请求串行排队。
- Auto Mode 不弹审批、放开所有路径；请只在可信环境使用。
- 极简预设（`-smp`）与 chat 模式（`-chat`）的权限锁定为 Auto Mode（完全访问）：
  `--permission` / `-y` / `ELA_PERMISSION` 均被忽略；界面不显示权限状态与调整入口，
  `shift+tab` 无效果，`/permissions` 提示不可调整。
- 其余模式下启动权限由 `config.permission` / `--permission` 决定；`shift+tab` 的切换只作用于当前会话。
- 权限层约束的是**模型发起的工具调用**；你在输入行直接执行的 `!cmd` / `!!cmd` 视为已授权。

### Goal 命令

- Goal 是**单次命令，不是可切换模式**：只有 `/goal <task>` 这一条指令会触发规划。
- 普通输入始终直接执行，不会额外生成 plan，避免单步操作被 plan 开销拖慢。
- `/goal` 无参数只显示用法；goal 状态不会跨指令保留。
- 流程：
  1. 模型先生成 JSON task 清单（可先 read/search 检查仓库，但不修改文件）。
  2. transcript 显示 checklist；原始 plan JSON 隐藏。
  3. 按 `depends_on` 分波执行；每个 task 结束显示 `[x]` 或 `[!]`。
  4. 每个 task 必须用 `TASK STATUS: done` / `failed` 结尾；缺少该行视为未验证并判失败。
  5. 只有全部 task 成功后才生成最终结果；失败则停止并报告 `goal incomplete`。
- 与 ultracode 联动：
  - 开启 ultracode 时，每个 task 分配一个子 agent。
  - 无依赖的 task 在同一波内并行（最多 4 个），结果按 task 顺序汇总。
  - 子 agent 继承模型、effort 和权限模式；ultracode 下它同样带 `task`，
    可对更小的独立子任务继续 fan-out 一层（最大深度 2）。
- 内部 plan/task prompt 及其 read/search 工具管线不会出现在 resume 历史或导出中；
  普通 assistant 回答（task 摘要、最终结果）会保留。运行期间 footer 显示 `goal N/M`，
  结束后清除，不保留全局 goal 状态。

### Ultracode 与子 agent

- `/effort` 面板中按 `tab` 打开 ultracode；也可以 `/effort ultracode on`。
- 开启后工具列表加入 `task`。模型可以在一条消息里发出多个 `task` 调用，并行执行。
- 子 agent 使用独立上下文，继承当前模型、effort 和权限模式。
- 在 ultracode 下，子 agent 的 tool 列表也包含 `task`，因此执行阶段可以继续 fan-out；
  最大嵌套深度为 2（main → child → grandchild），grandchild 不再带 `task`，防止无限递归。
- 子 agent 的写/命令请求通过父界面审批；最多 4 个并行，结果按原始 tool call 顺序返回。
- 子 agent 单次最多 20 步；父级用 `/maxstep <n>` 设了更小的上限时取更小值，
  主 agent 不限制时子 agent 仍是 20 步。
- 每次 `task` 的结果会以 `[subagent: <description>]` 开头的文本返回给主 agent。
- effort 和 ultracode 是会话级设置；重启后回到默认的 `medium` / off。

会话保存在 `~/.ela/sessions/*.jsonl`，按项目目录隔离。会话元数据记录当前模型：
`/resume`、`--continue` 和 `--resume` 会恢复该模型，除非启动时显式指定了
`--model` 或 `ELA_MODEL`；`/model` 切换模型时也会更新会话元数据。
上下文超过窗口的约 78% 时，会自动丢弃最旧的完整轮次；`/compact` 则用模型摘要替换历史。

## 桌面端（ela desktop）

`ela desktop` 用 **Pyloid**（PySide6 WebEngine）承载 Web UI，界面参考
[Nwflower/dsh-claude-style](https://github.com/Nwflower/dsh-claude-style) 的 dsh（DeepSeek Harness）模式；
后端复用同一套 Agent、权限层与会话 JSONL，无前端构建步骤、无外部 CDN。

- **读取 CLI 记录**：侧栏按工作区列出 `~/.ela/sessions/*.jsonl`，点击即可恢复终端会话，
  JSONL 与 CLI 完全互通（桌面端追加的消息，终端 `ela --continue` / `/resume` 可继续）。
  首页「概览 / 模型」面板统计 CLI 记录：会话数、消息数、Token 估算、活跃天数、高峰时段、
  最常用模型、20 周活跃热力图；`Ctrl+K` 全局搜索会话标题、模型、工作区与消息内容。
- **Agent 预设切换（dsh 风格）**：顶栏「标准模式」徽标或输入区上方的预设芯片打开 popover，
  在 标准模式 `std` / 极简模式 `smp` / 对话模式 `chat` 之间即时切换，等价于 `-std` / `-smp` / `-chat`。
  `std` / `smp` 会写回 `~/.ela/config.json` 的 `preset`；`chat` 仅本次桌面会话有效。
  切到 `smp` / `chat` 会锁定权限为完全访问并关闭 ultracode；思考深度（low / medium / high）
  在三种预设下都可调，`smp` / `chat` 会同步写入 `reasoning_effort` 与极简提示词；
  切回 `std` 恢复 `config.permission`。
- **权限 / 思考深度 / 模型**：底部状态栏对应 dsh 的 footer——「工作区内修改」选择
  Ask / Auto / Readonly / AutoReview；High / Medium / Low 选择 effort 与 ultracode；
  模型、权限、思考深度、ultracode、思维链开关以及外观/主页偏好都**默认自动保存**到
  `~/.ela/config.json`（`chat` 预设仍仅本次桌面会话有效），重启后自动恢复；
  模型名拉取 `GET {base_url}/models` 列表；未登录时在登录面板选择端点预设、填写
  Base URL 与 API key，验证成功才落盘并弹出模型选择。
- **模型登录记录**：每次登录成功会自动保存为一条登录记录（名称、端点、加密显示的 key、该端点上次选择的模型）；
  首次启动时当前已登录配置也会自动沉淀为记录。设置 →「模型」页可查看、切换、删除登录记录，
  或点击「保存当前登录」「新增登录」；模型选择浮窗/弹窗顶部也会列出已保存的登录，点击即可切换端点并恢复其模型。
- **上下文窗口自动探测**：拉取模型列表时读取端点提供的 `context_length` / `context_window` 等元数据
  （兼容 OpenRouter 的 `top_provider.context_length`），缺失时按模型名推断常见厂商窗口；
  选中模型后自动更新并保存 `config.json` 的 `context_window`。窗口大小只在模型选择列表中标注（如 `128k`），
  不在底部状态栏显示。
- **对话**：右侧用户气泡、Markdown 回答（表格、代码块复制、任务列表、引用）、
  默认展开的「思考过程」卡片、可展开的工具调用卡片；Ask / AutoReview 弹出授权框
  （`Enter` 允许 / `Esc` 拒绝），`askuser` 渲染为选择题。回合顶部显示
  「已完成，用时 X 秒 · 步数 · tokens」。
- **上下文窗口浮窗**：右下角占用环可点击，弹出类似 Qoder 的浮窗，展示上下文总量与百分比、
  进度条、分项占用（系统提示词、系统工具、用户消息、助手回复、工具结果、其他），
  以及本次会话的**模型输出速度**（completion tokens / 生成耗时）与**缓存命中率**
  （兼容 OpenAI cached_tokens、DeepSeek prompt_cache_hit_tokens 等字段）；
  底部「压缩上下文」按钮直接执行 `/compact`（运行中或无对话时禁用）。
- **历史记录管理**：侧栏会话悬停时提供归档与删除按钮（删除需确认）；归档文件移到
  `~/.ela/archive`，CLI 会话列表不再显示。设置 →「归档记录」页可逐条恢复、单条删除、
  全选后批量删除（均需确认，永久删除不可恢复）。
- **设置分页**：外观（主题 + 6 套配色）、主页（修改显示名称与头像，自动保存到
  `~/.ela/config.json` 并同步 localStorage）、对话（思维链开关/预设/权限）、账户（端点/key/模型）、
  模型（登录记录）、归档记录、关于。所有设置项修改即保存，无需额外确认。
  首页欢迎语旁悬停可快捷打开「主页」设置。
- **右侧边栏**：顶栏右侧的按钮展开独立的右侧边栏，不影响左侧会话列表。
  「文件」页签列出当前会话中模型通过 `write` / `edit` 产出的文件（点击预览内容、可复制），
  模型写入新文件后列表会自动刷新；「终端」页签在工作区执行 PowerShell 命令，
  支持命令历史（↑ / ↓）、停止取消与清空，输出不会写入对话上下文。
- **输入区**：`/` 补全命令，`!cmd` / `!!cmd` 运行 pwsh，运行中按钮变为停止；
  支持 `/help /login /model /effort /permissions /goal /new /compact /session /
  resume /export /verbose /cot /status`。
- **外观**：dsh 风格深色配色（深海），可切换跟随系统 / 浅色 / 深色与 6 套配色预设
  （深海、Claude、羊皮纸、森林、暮色、蔷薇），配色会同步到界面强调色与热力图；
  左侧栏使用自绘 SVG logo（`ela/assets/ela.svg`，同时生成窗口/安装包图标 `ela.ico`）与 favicon；
  左侧栏可收起为窄图标栏，右侧边栏状态会记住；`ELA_DESKTOP_DEVTOOLS=1` 打开 WebEngine 开发者工具。

### 安装与运行

Pyloid 0.27 固定 PySide6 6.9.2 并要求 Python 3.10–3.13；不要装进 3.14+ 环境：

```powershell
py -3.13 -m venv .venv-desktop
.\.venv-desktop\Scripts\pip install -e ".[desktop]"
ela desktop
```

### Windows 安装包

`packaging/build.ps1` 会用 PyInstaller 分别构建 `ela.exe`（CLI，约 22 MB）与
`ela-desktop.exe`（桌面组件，one-folder），再用 Inno Setup 6 生成安装程序：
`dist\installer\ela-setup-0.1.0.exe`。

- 安装向导与组件页为简体中文，可选择 **完整安装（CLI + Desktop）** 或 **仅安装 CLI（命令行）**（也可在组件页取消勾选 desktop）。
- CLI 安装在 `%LOCALAPPDATA%\Programs\ela` 并自动加入用户 `PATH`（卸载时自动移除）；
  CLI 安装后运行 `ela desktop` 会自动转交到同目录的 `desktop\ela-desktop.exe`；
  仅安装 CLI 时会提示桌面组件未安装。
- Desktop 组件安装在 `{app}\desktop`，生成开始菜单快捷方式（“ela desktop”），可选创建桌面快捷方式。
- 自绘 SVG logo：`ela/assets/ela.svg`，`packaging/make_icon.py` 用 QtSvg 渲染多尺寸 `ela.ico`/`ela.png`，
  用于安装包图标、可执行文件图标与窗口图标。

重新构建（需要 `.venv-desktop` 中已安装 `pyinstaller`，以及 Inno Setup 6）：

```powershell
winget install JRSoftware.InnoSetup
.\.venv-desktop\Scripts\pip install pyinstaller
pwsh -File packaging\build.ps1
# 仅重编安装包（复用已有 dist\ela.exe 与 dist\ela-desktop）：
pwsh -File packaging\build.ps1 -SkipApps
```

工作目录旁存在 `.venv-desktop` 时，`ela desktop` 会自动用它重新执行自身
（`ELA_DESKTOP_PYTHON` 可显式指定解释器）；`ela-desktop` 是等价入口。

```bash
ela desktop                    # 在当前目录打开桌面端
ela desktop --continue         # 打开当前目录最近的 CLI 会话
ela desktop --resume <id>      # 打开指定 CLI 会话
ela desktop -smp               # 以极简预设启动并记住
ela desktop --no-window        # 只启动本地 HTTP/SSE 服务并打印带 token 的 URL
ela desktop --cwd D:\proj --port 8765
```

- 本地服务只监听 `127.0.0.1`，所有 `/api/*` 需要启动时生成的随机 token
  （`X-ELA-Token` 请求头或 `?token=`）；静态资源同源提供。
- 会话列表在窗口重新聚焦、回合结束或点击「刷新」时重新读取；CLI 与桌面端可交替
  使用同一会话。
- 没有 Pyloid 时 `--no-window` 仍可用普通浏览器打开（便于开发与调试）；
  普通窗口模式会提示创建 `.venv-desktop`。

## 工具

| 工具 | 参数 | 行为 |
| --- | --- | --- |
| `read` | `paths`, `start`, `end` | 带行号，单文件最多 400 行，支持批量 |
| `write` | `path`, `content` | 原子写入，保留 LF，自动创建目录 |
| `edit` | `path`, `old`, `new`, `replace_all` | 精确替换；歧义时报错并给出行号 |
| `pwsh` | `command`, `input`, `timeout` | PowerShell 7；`input` 写入 stdin；超时终止整个进程树；输出超 2 MiB 终止 |
| `search` | `pattern`, `path`, `mode` | `content` / `files` / `count`；files 为递归 glob；count 按次数降序并给汇总；跳过 node_modules 等 |
| `askuser` | `question`, `options` | 让用户在 2-4 个选项中选择，或选择 Other 自行输入 |
| `task` | `description`, `prompt` | 仅 ultracode；启动子 agent，多个调用并行；子 agent 深度允许时同样可用 |

`askuser` 在所有权限模式下可用，不触发审批；子 agent 不提供该工具。
全屏 TUI 会在输入栏上方列出选项，`↑/↓` 选择、`Enter` 确认；选中 `Other…` 后可输入
自定义答案，`Enter` 发送。inline 模式退回编号输入。

所有工具失败都会以 `Error: ...` 文本返回给模型，不会打断 agent loop。
输出上限：读取 24k 字符，命令 16k 字符，搜索内容 100 条结果、`mode=files` 200 个文件。

`pwsh` 的 `timeout` 会终止整个子进程树：Windows 使用 kill-on-close Job Object，
POSIX 使用独立进程组 + SIGKILL。默认 stdin 为 DEVNULL；传入 `input` 时写入调用方的
stdin 并关闭，用于免转义写文件和回答 stdin 提示。等待期间每 50ms 检查一次
输出文件大小，stdout+stderr 超过 2 MiB 立即终止并返回错误，避免无限输出
写满磁盘或吃光内存。交互式命令（需要 TTY）仍然不可用，请改用非交互参数。
每次调用都带 `-NoProfile -NonInteractive`，并设置 `$ErrorActionPreference='Stop'`
和 UTF-8 输出；命令结束后用 `$?` / `$LASTEXITCODE` 还原退出码。
`search mode=files` 对不含 `/` 的 pattern 按 basename 递归匹配，深层文件不会漏；
目录遍历和 ripgrep 都会剪枝 `node_modules`、`.git`、`.venv` 等目录。
指向搜索根之外的符号链接文件会被跳过，避免工作区内的链接把外部内容带进结果。
`mode=count` 先按匹配次数降序、次数相同按路径排序，最多显示 50 个文件，
最后一行给出 `total N matches in M files`，不会只吐一堆无序路径。

路径按宿主原生语义解析；PowerShell 和文件工具对 `/tmp`、`/c/...` 的解释一致
（Windows 上是当前盘符下的 `\tmp`、`\c\...`），不再做 MSYS 路径转换。

批量或多文件编辑后立即跑一次语法检查或测试。`write` / `edit` 只做文本替换，
不校验语义；重复定义、漏删旧代码这类问题只能靠 `python -m compileall`、
类型检查或测试兜住。

Auto Mode **不弹审批**、放开所有路径；Ask / AutoReview 在写、编辑和 pwsh 前审批或审查。
请只在可信仓库中使用。

## 提示词预算

```text
$ ela --tokens
  base system       291
  base tools        609
  base total        900
  base budget      1200
  base headroom     300
  max system        315
  max tools         692
  max total        1007
  max budget       1500
  max headroom      493
  smp system        346
  smp tools         142
  smp total         488
  smp budget        600
  smp headroom      112
```

`base` 是 6 工具常规模式（medium effort + Ask 权限）；`max` 是 high effort +
ultracode + AutoReview（含 `askuser` 和 `task`）；`smp` 是极简预设（约 200 词提示 +
仅 `pwsh`）。**1500 是硬上限**，base 上限设为 1200，smp 上限 600，都留余量：
预算贴着上限会逼着每次改工具描述都从别处抠字，反而写出更差的描述。

计数使用 `tiktoken` 的 `cl100k_base`，与 DeepSeek / OpenAI 实际分词器有 ±10% 偏差，
所以宁留余量也不卡死一个整数。测试会强制保证三个变体都不超过各自上限：

```bash
python -m unittest discover -s tests
```

`ELA.md` / `AGENTS.md` 会作为项目指令追加到系统提示，不计入固定预算。
两者同时存在时会合并注入，共享 6000 字符上限；超出部分以 `[context truncated]` 结尾。

## 结构

```text
ela/
  cli.py       入口、slash 命令、一次性/交互模式
  agent.py     流式调用、工具循环、压缩、导出
  prompt.py    系统提示（std/smp）与工具 schema（核心预算）
  tools.py     read/write/edit/pwsh/search
  paths.py     统一的原生路径解析（文件工具与权限共用）
  permissions.py  Auto/Ask/Readonly/AutoReview、路径收敛、审批
  review.py    AutoReview 的 JSON 安全审查子 agent
  goal.py      /goal 规划、checklist、串行/并行 task 执行
  session.py   JSONL 会话
  tokens.py    token 估算与上下文裁剪
  ui.py        inline 模式、ANSI、Markdown 流、prompt_toolkit 输入
  fullscreen.py 兼容 shim，转发到 ela/tui（保留旧 import 路径）
  tui/         全屏 TUI，按关注点拆分：
    style.py      配色表与分页常量
    transcript.py 行模型、Markdown 内联样式、lexer、transcript 写入
    layout.py     布局构建、按键绑定、header/footer、spinner
    login.py      登录流程与模型选择器
    askuser.py    askuser 弹层
    modals.py     effort 与 permission 弹层、审批请求记录
    goal.py       goal checklist 渲染
    core.py       FullScreenUI：事件队列、生命周期、UI 接口
  providers.py /login 的端点预设（云端 + 本地）
  config.py    环境变量与 ~/.ela/config.json
  desktop/     Pyloid 桌面端（无前端构建步骤）
    launch.py       `ela desktop` 参数解析、自动切换 .venv-desktop、--no-window
    pyloid_app.py   Pyloid 窗口宿主（居中显示，加载本地 URL）
    bridge.py       Agent 生命周期、预设/权限/模型/登录/工作区操作
    ui.py           DesktopUI：事件 → blocks、审批与 askuser 等待队列
    blocks.py       CLI chat 消息 ↔ 桌面 transcript block
    history.py      跨工作区 CLI 会话、用量统计、搜索与归档/删除
    server.py       本地 HTTP + SSE（127.0.0.1 + token 校验）
    web/            dsh 风格前端（index.html / tokens.css / styles.css / app.js 等）
tests/         286 个单元测试 + mock/本地模型端到端验证
```

## 设计取舍

- **不做**：重型 TUI 框架、MCP、外部审批服务。全屏界面直接用 prompt_toolkit 的
  `Application` 实现。
- **优先**：少工具、少输出、少轮次。`read` 支持批量，`search` 有结果上限，工具输出超限时保留头尾。
- **全屏不阻塞**：agent 在 worker 线程运行；UI 事件合并后投递到 prompt_toolkit 事件循环，
  流式输出和 spinner 不会卡住输入。
- **权限在工具层**：路径收敛和审批发生在每次工具执行前；子 agent 共享同一权限状态。
- **AutoReview**：安全审查子 agent 是无工具的单次 JSON 调用；只有 `safe=true` 才自动放行，
  非法 JSON、调用失败和 `safe=false` 都回到用户审批。
- **并行子 agent**：task 调用通过线程池并发执行，结果按原始 tool call 顺序回填；
  嵌套深度上限为 2，grandchild 不再带 `task`，防止无限递归。
- **Goal 模式**：plan/task/final 都是普通 agent turn，内部 prompt 用 `[ela-internal]`
  标记并从 resume/export 中隐藏；ultracode 下按依赖波次分配子 agent。
- **极简预设**：参考 Microsoft FreeHand，把工具裁到单个 `pwsh`、提示词压到约 200 词、
  关闭自动上下文裁剪，只保留运行时仪表，把策略交还给模型；默认 Auto Mode，不是沙箱。
- **登录/模型发现**：没有凭据也能启动；`/login` 提供云端与本地的 OpenAI 兼容端点预设，
  先用一次 `/models` 请求验证，成功才落盘并弹出模型选择，失败回滚；`/model` 随时可
  重新拉取，不写死模型列表。模型发现使用 20 秒超时、不重试，避免端点无响应时长时间卡住。
- **启动路径**：`tiktoken` 只在计算预算时懒加载；非 TTY 或 `--inline` 时使用滚动 REPL，
  无控制台时自动退回 `input()`。
- **可移植**：Windows 自动启用 ANSI；shell 统一走 PowerShell 7（`pwsh`），
  找不到时给出安装提示。所有文件写入使用原子替换并保留原始换行风格。

## License

MIT
