# code-is-cheap

[English](README.md) | 中文

面向 Codex / Claude Code 的多模型 Agent 工具与自动化 AI Coding 工程控制框架。

## 功能介绍

### 常见模型的 Claude Code / Codex 运行入口

为各 runtime 支持的常见模型提供统一的启动入口，例如 `mimo_claude`、`ds-flash_codex` 和 `gpt_codex`。
可以按任务选择模型，在熟悉的 Claude Code / Codex CLI 中交互，也可以通过 runner 托管非交互任务。
第三方模型的上游 URL、模型 ID 和 API key 由本机私有连接配置管理，便于切换支持相应 API 的云商。
GPT/business profiles 保持使用 Codex 账号登录与模型卡；各 runtime 的可用入口见后文表格。

### sub-agents SKILL 代替内置子 Agent

不同模型擅长不同的任务，内置子 Agent 的选择范围与路由方式受所在 runtime 限制。
`sub-agents` 通过 `claude-agent-run` / `codex-agent-run` / `agy-agent-run` 启动外部子 Agent，让 Orchestrator 按任务选择 provider 和 runtime，
替代工作流中的内置子 Agent 派发方式。

更重要的是，大规模 AI workflow 会消耗大量 token，没有必要让所有步骤都使用昂贵模型。
可以把需要强推理的任务交给高能力模型，把检索、整理、例行检查等任务分配给更经济的模型；
总控负责检查结果、裁决分歧和验收产物。

### 更严格的子 Agent 隔离运行

大型 AI workflow 经常要求角色之间独立判断，不能让其他角色的结论污染上下文。
例如 Agent A 生成题目与答案，Agent B 独立作答时可以读取题目，但必须禁止读取 A 的答案、分析和历史记录。

Codex / Claude Code 的默认沙箱、工作目录或 prompt 中的禁读约定，并不等同于这种任务级读取边界。
在 **macOS** 上，code-is-cheap 提供可选的 `agent-sandbox` 封装：调用方用 `--deny-list` 声明禁止读取的文件或目录，
在文件系统访问层阻止读取，并在内核禁读验证通过后才启动 runner；保留原有写入限制的保守子集。
需要先安装固定版本 srt；普通 runner 调用不会自动启用此能力。调用方还须列出已知副本，未列出的副本仍可读取。
详见后文「可选任务禁读边界（macOS）」。

### Agent 之间通讯功能

通过 `tmux-agents` 和 `tmux-cli`，已运行的 CLI Agent 可以互发 prompt、等待响应并读取反馈。
一个典型场景是：A 项目使用 B 项目的功能，A 的 Agent 发现 bug 后，把复现证据与修复请求发给 B 的 Agent；
收到修复结果后，A 的 Agent 再验证依赖并继续原 workflow。修复、合并与后续执行仍遵循各项目流程及用户授权。
这是已有 CLI 会话之间的通信，不是向正在执行的一次性 runner 任务注入新指令。

### 大型 feature 开发的自动化 AI Coding 工程控制框架

先准备架构设计和实施总控计划，完成 preflight，再由 `phaseflow` 推进 phase / work unit，按 `gateflow` 的固定 gate 顺序执行。
目标确认后，简单计划由总控核对，重要决策执行 Planreview。默认一个 slice 实施与验证，对最终组合版本做一轮完整代码审核，
必要修复及受影响面复审后按需提交、创建 draft PR，由总控核对交付并完成 final closeout。

每一步留下可追踪的 artifact、审核裁决、剩余风险及下一步入口，让长流程在明确边界内推进。
PR 合并由用户手工完成；跨会话继续时，可依据总控文档与已验收成果恢复进度。
merge、approve、mark ready for review、request reviewers、delete branch、对外 comment、创建或修改外部 issue 仍需用户明确授权。

本仓库是 `skills/` 下所有 skill、`scripts/agent-tools.zsh` 中 Agent 启动函数，以及 `scripts/*-agent-run` 子 Agent
调用入口的真源。本地运行时文件只是安装目标，不应作为编辑源；应先修改并验证仓库真源，再同步到本地运行环境。

## 包含的 Skills

| Skill | 职责 |
| --- | --- |
| `gateflow` | 定义单个 work unit 的 gated workflow：preflight、goal confirmation、最小必要计划与适用计划审核、实现/验证、一轮完整代码审核、必要修复、draft PR 交付核对和 final closeout。它不定义项目级总控文档，也不定义多 Agent 路由。 |
| `phaseflow` | 项目分步总控。读取 `design_doc` 和 `control_doc`，识别当前 `phase = work unit`，完成 preflight / goal confirmation、简单计划及 PR 交付核对，派发 Agent 做 plan / implementation / fix 和适用独立 review，裁决结果，更新 `control_doc`，并 reconcile residual risks。 |
| `planreview` | 对重要契约、架构、迁移或状态机决策，以及显式指定的 plan 做 adversarial review。 |
| `deepreview` | 需要严格 review 当前 workspace 改动、GitHub PR 或整个仓库。 |
| `tmux-agents` | 只定义 tmux 通信：Agent CLI 类型、`/skill` vs `$skill`、pane discovery、clear/session 规则、`tmux-cli send/wait_idle/capture` 和发送安全规则。它不分配角色。 |
| `sub-agents` | 通过 runner 子进程启动外部 Claude Code、Codex 或 Antigravity (`agy`) 子 Agent，校验结构化结果，并支持隔离的并行派发；它不分配角色。 |

## 使用演示

```text
按照 $phaseflow 推进，设计真源在 docs/host/design.md，总控文档是 docs/host/issues-implementation-control.md。
严格遵循 AGENTS.md 的约束。
```

等价的显式参数写法：

```text
$phaseflow design_doc=docs/host/design.md control_doc=docs/host/issues-implementation-control.md
```

## 核心工作流

典型使用方式是：

1. 先写好设计真源文档，例如 `docs/design.md` 或 `docs/host/design.md`。
2. 再写好实施总控文档，例如 `docs/implementation-control.md`，记录 phases/work units、状态、验证要求、artifacts、residual risks 和 next entry point。
3. 使用 `phaseflow` 读取这两个文档，识别当前 `phase = work unit`，并和用户完成 preflight 与 goal confirmation。
4. `phaseflow` 读取 Gateflow 的 `Gate Order`，派发 plan，亲自核对简单计划；重要契约、架构、迁移或状态机决策，以及显式审核要求，派发 Planreview。
5. 每个 Agent 返回后，`phaseflow` 读取 artifact、裁决 findings、更新 `control_doc`，再进入下一个 gate。
6. 派发实现/验证，默认一个 slice。所有必要 slices 完成后，对最终组合版本做一轮完整 Deepreview，包含整体目标覆盖和 slice 交互；accepted findings 实际修复并做受影响面复审，通过后记录 readiness 和 residual-risk owner。
7. 按需提交、push 并创建 draft PR；总控核对实际 PR 身份、head/base 版本、完整 diff 与已审版本对应关系、title/body、必要 CI 和最终 push，再进入 `draft-PR-pass`。内容或 base/diff 变化须补受影响面审核/验证，相同内容不重复完整审核。
8. final closeout 随后记录变更内容、验证结果、文档更新、finding 状态、剩余风险和 owner、draft PR URL，以及 next entry point。
9. 如果 work unit 是 issue，draft PR body 应关联 issue；final closeout 应确认 issue closeout comment 和 merge 后关闭预期。
10. final closeout 通过后，用户手工 merge PR，拉取最新目标 base branch，按需 `/clear`，再从 `control_doc` 的 next entry point 恢复 `phaseflow`。

计划达到足以指导正确实现即可，Agent 在已确认范围内决定局部实现。记录可同文件维护或引用已有证据，不要求每个 gate
独立 artifact 或 commit。

## 环境要求

- Codex CLI、Claude Code，或其它支持本地 skill-style instruction files 的 Agent runtime。
- 如果要运行本仓库自带的 skill 校验脚本，需要 Python 3.11+。
- 如果使用 `tmux-agents` 做多 Agent handoff，需要安装 `tmux` 和 `tmux-cli`。

如果要使用后文几个启动 Agent 的 zsh 函数中的 `tmux select-pane -T` 自动设置 pane title，需要先在 `~/.tmux.conf` 中固定 pane 标题，避免运行中的程序覆盖：

```tmux
# 固定 pane 标题，不让运行的程序覆盖
set -gw allow-set-title off
```

`tmux-cli` 属于 `claude-code-tools` 包。安装或更新到固定的官方发行版：

```bash
uv tool install --force 'claude-code-tools==1.29.1'
```

此命令会更新整个 `claude-code-tools` 包，不只更新 `tmux-cli`。[v1.29.1](https://github.com/pchalasani/claude-code-tools/releases/tag/v1.29.1) 已通过合入上游的 [PR #213](https://github.com/pchalasani/claude-code-tools/pull/213) 包含我们的 [PR #212](https://github.com/pchalasani/claude-code-tools/pull/212)：remote status/preflight 不再创建托管 session，缓存的 window target 会在复用前重新验证。无需再依赖 fork。本项目的 skills 另用已有的 `./scripts/sync-skills.sh` 同步。

官方文档：

- `tmux-cli`: https://pchalasani.github.io/claude-code-tools/tools/tmux-cli/
- `claude-code-tools` 安装说明: https://pchalasani.github.io/claude-code-tools/getting-started/

## 安装

macOS 上需已有 Git、Codex CLI、Claude Code、Python 3.11+、jq、uv、tmux、rsync、zsh 和 curl。下载并运行安装入口：

```bash
curl -fsSL https://raw.githubusercontent.com/noho/code-is-cheap/main/install.sh -o install-code-is-cheap.sh
bash install-code-is-cheap.sh
```

下载成功后再执行第二条命令。已有 checkout 可直接运行 `bash ./install.sh`。
下载的安装脚本将仓库克隆到 `~/.local/share/code-is-cheap`；重复运行时对干净的 `main` checkout 执行 fast-forward 更新。可通过 `AGENT_INSTALL_DIR` 指定其它目录。

脚本创建含 PyYAML 的独立校验环境（以后手动 sync 也会自动复用），安装 `claude-code-tools==1.29.1`，将 skills 同步到 `~/.codex/skills`、`~/.claude/skills`，并在检测到 Antigravity 时同步到 `~/.gemini/config/skills`，部署启动函数、runner、模型卡，向 `~/.zshrc` 添加 PATH 和 launcher 加载入口，并安装 launchd shim 服务。`bash install.sh --no-service` 可跳过服务安装。脚本不安装 Codex/Claude/Antigravity CLI、不登录账号、不创建可选 business 账号 home，也不启动本地模型服务。

已有私有连接 JSON、Codex 登录和其它本机 Codex 设置会保留。安装后重新打开 Agent 会话（或在 Antigravity CLI 中运行 `/skills reload`）以加载 skills，并运行 `source ~/.zshrc` 在当前 shell 加载启动函数。

### 私有连接配置：default 和 override

`override` 的优先级高于 `default`。这两个配置层级均不代表计费方式。

[Magpie](#magpie-交互启动) 的三个入口共用一组私有地址和密钥，没有工厂连接。下列按 runtime 配置的规则适用于其他 provider。

`~/.config/agent-tools/endpoints.json` 统一保存每个 provider/runtime 的上游 URL、模型 ID 和 API key，权限必须为 `600`。安装器仅在文件不存在时创建；sync 不创建或修改用户文件。`config/endpoints.example.json` 是单独部署的程序默认资源，不含云端凭据。初始 URL 和模型选择保持当前值；以下示例不会自动选择新云商。

- `default`：你的基线连接，已有文件必须包含此对象。与 `override` 一致，未识别的 provider/runtime 名称会被忽略（跳过）；每个被识别的 runtime 必须恰好包含 `base_url`、`upstream_model`、`api_key`，并严格校验。
- `override`：可选的覆盖连接，沿用 provider/runtime 层级。覆盖必须**同时填写这三个字段**，避免新云商沿用旧云商的 key。其他 runtime/provider 保持默认连接；删除该 runtime 的 override 即可恢复。
- 缺少文件或某个 runtime 连接时使用程序默认资源。云端启动仍需要有效连接中的非空 key，不能从备份节点或继承的环境变量补充。空字符串不表示继承。

**已有安装升级说明：** sync 永远不会修改用户私有的 `~/.config/agent-tools/endpoints.json`，其中的 `default` 条目会覆盖工厂默认值。请手动将 `default.glm.{codex,claude}.upstream_model` 从 `glm-5.3` 更新为 `glm-5.4`（或删除 `default.glm` 以继承工厂默认值），将 `default.qwen.codex.upstream_model` 更新为 `qwen4-max`、`default.qwen.claude.upstream_model` 更新为 `qwen4-max[1m]`（或删除 `default.qwen`）。对于 Kimi，请将 `default.kimi.codex.upstream_model` 从 `kimi-k3` 更新为 `k3.1-pro`，将 `default.kimi.claude.upstream_model` 从 `kimi-k3[1m]` 更新为 `k3.1-pro[1m]`。删除 `default.kimi` 也可恢复工厂默认模型，同时会恢复默认 URL 和空 key。

`mimo-fast` 的 Codex 和 Claude 工厂默认地址需要具备 UltraSpeed 模型访问权限的 Token Plan 密钥。若要使用 `api.xiaomimimo.com`，可保留私有配置中已有的完整 `default` 条目，或为相应的运行时填写完整的 `override` 条目。sync 不会改写已有的私有条目。

直接启动 Flash provider 需要非空 `api_key`。若只用于 Codex 自动审批或 Claude 自动模式分类，Flash 工厂默认条目即使 key 为空也能提供模型。每个云端 `override` 仍须填写非空 key，包括 Flash 的覆盖项。

临时停用单个 runtime 的覆盖时，可将 `override.ds-flash.codex` 改名为 `override.ds-flash.codex-bak` 或任意其他未识别的 runtime 名称，例如 `override.ds-flash.saved`。同级 `claude` 和其他 provider 的覆盖保持激活。停用某个 provider 的覆盖时，可将 `override.ds-flash` 改名为未识别的名称，例如 `override.ds-flash-bak` 或 `override.overrideds-flash-bak`。停用全部覆盖时，将根节点 `override` 改名为 `overridexxx`，保留 `default`。空的 override-provider 对象（`"ds-flash": {}`）或所有 runtime 名称均未识别的对象都不提供任何覆盖。受影响的连接回退到你完整的 default 连接三元组，缺少的连接再使用程序默认资源。恢复精确的受识别名称后，会重新校验并启用保存的覆盖；helper 不修改私有文件。

只有精确命名的根节点 `override` 及其下被已安装 factory 识别的精确 provider/runtime 名称会激活，不使用特殊备份后缀或名称归一化。未知私有根字段，以及 `default`、`override` 两段中未识别的 provider/runtime 名称，都会在检查其值之前被忽略（跳过）；受识别 provider 下没有受识别 runtime（包括空 provider 对象）时不提供任何连接，但整个文件仍须是有效 JSON，包括备份内部在内的重复字段也会被拒绝。两段中受识别的 provider 都必须是对象，不能是 null、标量或列表。所有被识别的连接仍严格校验连接字段：字段缺失或多余、无效 URL/模型/key、空白云端 override key，即使查询无关连接也会报错。修改激活连接三元组内的字段名称仍会校验失败。文件必须是当前用户拥有、权限为 `600` 的普通文件，不能是符号链接。程序默认资源仍严格校验结构，且不得包含云端凭据。

例如在 `override` 中添加以下连接，仅切换 `ds-flash_codex`（填入网关实际 URL/模型/key）：

```json
{
  "default": {},
  "override": {
    "ds-flash": {
      "codex": {
        "base_url": "https://gateway.example/custom/v1",
        "upstream_model": "gateway/model-id",
        "api_key": "YOUR_GATEWAY_KEY"
      }
    }
  }
}
```

编辑初始化文件时保留已有的 `default`，只添加 override；上面的空块仅为缩短示例。Codex 的 `base_url` 是完整 Responses API base URL，不含 `/responses`；Claude 使用 Anthropic API base URL，不含 `/v1/messages`，准确传递 `upstream_model`，不额外追加 `[1m]`。两者沿用现有 Bearer 鉴权方式。不转换 API 协议，网关必须支持对应 API/模型以及流式响应、工具调用。保留现有 profile 的上下文限制和 catalog 元数据，切换前需确认网关支持这些能力。

对于云端 provider，Claude 启动时读取一份连接快照，只将选定 token 交给 Claude 进程，不放进 argv/settings JSON。Codex shim 每次请求都从工厂默认值和私有配置读取一份新快照，App 会话也适用。普通请求使用所选 provider 配置的模型，保持流式转发。shim 自行添加所选 provider 必需的 Bearer token，并拒绝上游重定向。连接修改后下一次请求直接生效，无需 sync 或重启服务。

**Codex 自动审批。** Codex 保留原生 `codex-auto-review` 身份、模型目录和审批策略。对于 shim 托管的 `mimo`、`glm`、`qwen`、`hy`、`minimax` 和 `kimi` 路由，仅当双方实际生效的 Codex `base_url` 字符串完全相同时，guardian 才使用对应 `-flash` provider 的 **Codex** `upstream_model`。shim 在去除末尾斜杠前比较 URL，即使只多一个斜杠也会沿用主模型。缺少对应的 Flash 条目或映射时也沿用所选模型。Flash 路由、`mimo-fast`、`ds-flash` 和非托管路由的行为不变。

guardian 沿用所选路由的 URL、密钥及传输设置，不要求也不使用 Flash 条目的密钥。shim 仍会缓冲审批响应，重试时使用同一个模型。若网关拒绝 Flash 模型或所选密钥无权访问，shim 会转发错误，不会换模型重试。

Claude 启动器清除继承的 `CLAUDE_CODE_AUTO_MODE_MODEL`，并在 `--settings` 的 `env` 中设置该变量。自动模式分类器默认使用本次启动的模型，`magnitude` 使用动态发现的模型。仅当双方实际生效的 Claude `base_url` 字符串完全相同时，`mimo`、`glm`、`kimi`、`qwen`、`hy`、`minimax` 才分别使用 `mimo-flash`、`glm-flash`、`kimi-flash`、`qwen-flash`、`hy-flash`、`minimax-flash` 的 Claude `upstream_model`（默认为 `mimo-v2.6-flash[1m]`、`glm-5.3-flash`、`k3.2-flash[1m]`、`qwen3.8-flash[1m]`、`hy4-flash`、`MiniMax-M3.1-Flash[1m]`）。`mimo-fast` 及其他没有 flash sibling 的 provider 保留自身模型。sibling 查找仅使用 sibling 实际生效的 `upstream_model` 和精确的 `base_url` 匹配；查找本身既不要求也不使用 sibling 的 API key，鉴权仍使用所选 provider 的令牌。严格的 `override` 校验仍要求每个云端 override 提供非空 `api_key`，因此当父 provider 与其 flash sibling 都通过 `override` 配置时，两项都必须填写 key。

`magnitude.codex` 仍直接连接且不鉴权，`api_key` 必须为空；修改 URL 后需运行 `sync-codex-agent.sh`，模型在 CLI/App 启动时应用。`magnitude.claude` 使用配置中的 URL 和 token，并按[Magnitude 设置](#magnitude-设置)选择模型，初始 token 为 `local`。GPT/business 继续使用原有账号登录和模型卡。网关 API key 不写入 provider registry、catalog、App 配置或服务 plist；账号登录仍使用 Codex 的 auth 文件。仍清理继承的凭据环境变量；`600` 权限不隔离同用户运行的其他进程对文件的访问。

## 可选任务禁读边界（macOS）

**平台限制：`agent-sandbox --deny-list` 当前仅支持 macOS**，通过 srt 使用 Seatbelt。
本项目尚未实现和验证 Linux 封装，Windows 不支持。非 macOS 系统会明确报错，不会退回无沙箱运行。
`--full-access` 使用 runtime 原生参数，不依赖 Seatbelt。

默认 runner/launcher 行为不变。显式 `--full-access`：Codex 关闭内层沙箱和审批；Claude 使用
`bypassPermissions` 并关闭内层沙箱。单独使用该参数没有读取隔离。

普通安装之后，需要禁读边界时再安装可选依赖（Node >=22.12、npm）：

```bash
install-agent-sandbox.sh
```

安装固定版本 Anthropic 的 Apache-2.0 `@anthropic-ai/sandbox-runtime` 0.0.79。普通安装/sync 不要求或安装 srt。
封装要求安装的 **Node 包 CLI**，不接受独立编译版 srt；sync 同时部署相邻的 `agent-sandbox-launch.mjs`。
适配器将同一禁令中同父目录的字面路径/子树条件合并为有长度上限的精确正则并集，避免 Seatbelt 字面量数据表超限；
保留所有路径、子树范围、规则顺序和操作。压缩时原策略保存在 `seatbelt.source.sb`，实际策略保存为
`seatbelt.sb` 并通过 `sandbox-exec -f` 加载，避免大策略嵌入启动参数导致 `spawn E2BIG`。
原路径禁止写入/移动，但运行期硬链接别名仍能改写留存文件，不会改变已加载的内核策略。
适配器在启动子进程前把 `profile_sha256` / `source_sha256` 打到封装 stderr；调用方须通过可信父进程 pipe 收集该流，
审计时先比对留存文件哈希。仅凭 Agent 可修改的日志或留存文件不能证明完整性。
只认封装 stderr 中 runner 启动前的第一条 `seatbelt_profile=` 适配器记录；后续重复行可能由子进程伪造，
不得覆盖首条记录或采用 last-wins 解析。未压缩时只留存 `seatbelt.sb`，两项哈希相同。
预检和启动共用不派生子进程的安装结构/模块检查，预检先验证结构再执行 `srt --version`；不支持的 CLI 启动结构明确失败。macOS 原生策略编译器
仍有容量限制；编译失败时在验证及 runner 启动前停止，不删减禁读项或扩大权限。
两个封装命令由 `scripts/sync-agent-tools.sh` 部署。已测试 macOS、Codex 0.161.0、Claude Code 2.1.294。

`denied.json` 为非空 JSON 数组，每项是**绝对且已存在**的禁读文件/目录，字面路径，不是 glob；目录递归禁止。
调用方自行列出业务报告、历史日志及已知副本；未列出的副本仍可读。

```bash
agent-sandbox --cwd /path/to/workspace --deny-list /path/to/denied.json -- \
  codex-agent-run --provider mimo --prompt-file /path/to/task.md \
  --output /path/to/new-events.jsonl --stderr /path/to/new-stderr
# claude-agent-run 使用相同封装。
```

有效软链接目标保留 stdlib strict canonicalization。扫描禁读目录发现失效链接时，仅确证 ENOENT 后使用
`os.path.realpath(strict=os.path.ALLOW_MISSING)`；该分支缺少此能力会带定位 setup failure，不安装或 fallback，
Python 3.11+ 下限不变。missing-aware canonicalization 可在 `..` 后重入已存在目标，setup 逐条报告并保守禁读该目标，
不证明原始链接当前可达；后续非 ENOENT 错误带声明、链接及原始 target 上下文失败，不承诺 stdlib 与 kernel open 的错误优先级相同。

最终缺失目标仍保留为禁读/禁写路径，同时递归禁止其最近已存在目录祖先的全部读写。祖先进入相同软链接扩展扫描；
其中的二级失效链接可级联添加其它子树的祖先，每条扩展报告来源和发现目录。这可能连带禁止 sibling、扩大扫描或与必需输入冲突；
root 祖先、不可读/不支持目标、扫描失败及输入冲突均停止 setup，不放宽策略。验证先对每个已存在边界 query 并实际确认拒读，
仅有已实测祖先覆盖的登记缺失目标才可容忍 ENOENT；ENOENT 或 query=1 单独均不是隔离证明。允许 probe 的实际读写仍须成功才启动固定 runner。

封装隐含 `--full-access --no-persist`，启动前固定策略，在 Seatbelt 内确认禁读路径确实被拒绝，再启动 runner。
不支持的参数、直接声明的缺失路径、版本不匹配、已有硬链接、无法保留原写边界的配置均明确失败，不退回无隔离运行。
写入保留原 runtime 的保守子集：Codex read-only 不开放 cwd 写入；workspace-write 保留 cwd 并保护
`.git/.codex/.agents/.aws`，不携带额外 writable roots。Claude 保留 cwd 和各设置层中绝对路径或 `~/` 开头的字面 sandbox `denyWrite`。
仅另加调用方指定的输出**文件**与独立运行状态目录，不开放输出文件的整个父目录。Codex permission profiles、
项目层配置，以及 Claude 自定义读、glob/相对写路径或工具 deny 规则暂不支持。原 Codex `.rules` 复制到独立 home 并禁止修改。禁读路径同时不可写。
运行时必需的凭据/配置文件（包括 endpoints JSON、所选 Codex auth）必须可读；列入禁读时 setup 停止。封装不隔离 Agent 与工具对凭据的访问。

隔离 Codex HTTPS 在 `--check` 与启动时共用显式 CA 准备。非空 `CODEX_CA_CERTIFICATE` 优先于非空
`SSL_CERT_FILE`；恰好空字符串会继续回退，空白字符仍是字面路径（此 CA 行为已在 Codex 0.162.1 验证）。
两者都无效时选择 `/etc/ssl/cert.pem`。只检查所选输入；显式输入有误时带 source/path 定位失败，
不会改用低优先级 bundle。相对路径基于 `--cwd`，导出的字面 `~` 不展开；子进程接收 canonical 路径，父环境不变。

输入必须是获准可读的普通 PEM 文件，含至少一个 `CERTIFICATE` 和/或 `TRUSTED CERTIFICATE`。
每个识别到的证书都检查语法，畸形伴随证书会失败；trusted 标签仅在内存中规范化用于验证，
原生 Codex 仍读取原文件及 AUX 数据。忽略 `X509 CRL`，不做吊销验证。
忽略证书块之外的注释和非证书条目（包括 CSR），这些内容不计为证书。
setup 不证明 endpoint trust、内核隔离或全部原生 parser/算法兼容性，也不增加文件权限或网络访问。

公共系统 PEM 可能不含仅安装在 macOS keychain 的企业根；调用方须提供包含所需根的获准显式 PEM。
封装不导出 keychain 根、不授予 trustd、不关闭 TLS 验证。可在上述封装命令前导出绝对路径：

```bash
export CODEX_CA_CERTIFICATE=/absolute/path/to/permitted-ca.pem
```

原任务恢复及大禁读名单验证由调用方在部署后负责；本次工作不 merge 或 sync 到在线安装。

隔离运行使用全新 runtime 状态，关闭宿主 MCP/hooks/plugins/浏览器集成，禁止 Apple Events/Unix sockets，
网络限于所选模型路由；Claude 只启用 Bash/Read/Write/Edit/Glob/Grep，Codex 保留本地原生工具。
可用 `--allow-domain host[:port]` 额外开放调用方授权的网络目的地。权限不足应报告缺项，不自动放宽。
每次策略/状态路径打印在 stderr 并保留在临时目录。运行期间不能由未隔离进程替换禁读路径或另造可读副本。
路径禁令不识别其它位置的相同内容，也不隔离 prompt 已提供的信息；runtime 升级后应重测读取通道。

preflight 可加 `--deny-list /absolute/denied.json` 生成完整封装命令；`--check` 仅预检，不证明内核隔离。
封装必须从**总控**沙箱外派发：Codex 用 `exec_command(require_escalated)`；Claude 在自己的
`sandbox.excludedCommands` 加入 `agent-sandbox`，以独立裸命令调用。保留生命周期及调用方显式选择的结果检查。
一次隔离调用不支持 resume、动态投递或原生参数透传。必须恰好一个非空 `--prompt` 或普通 `--prompt-file`；
关闭 stdin，并将准备好的 prompt 复制到受写保护的运行状态。验证同时查询 Seatbelt 权限和实际文件读取；普通 Unix 权限错误不足以证明隔离。

## 准备 Agent 环境

如果已成功运行 `install.sh`，可跳过本节的手动部署步骤：安装器已部署 launcher/runner、模型卡并配置 shell 加载入口。仍需按上一节填写 API key 和可选的自定义 URL，并执行 `source ~/.zshrc`（或打开新 shell）以加载启动函数；另需重新打开 Agent 会话以加载 skills。使用可选的 `business` 或 Magnitude 时，仍需自行准备对应账号 home 或推理服务。下面的步骤用于手动安装或后续更新。

受版本控制的真源是 `scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run` 和 `scripts/agy-agent-run`，安装副本位于
`~/.config/zsh` 和 `~/.local/bin`。应修改仓库真源并重新同步，不要直接编辑安装副本。
`sync-agent-tools.sh` 还会把 URL helper、Magnitude 模型发现模块 `magnitude_discovery.py` 和默认 URL 资源安装到 `~/.local/bin`。

前置要求：

- `zsh`、`claude`、`codex`、`jq` 和 `curl` 已在 `PATH` 中（`agy` 为可选依赖，仅在调用 `*_agy` 启动函数或 `agy-agent-run` 时需要，并复用本机已登录的 Antigravity CLI 账号）。
- URL 读取和连接 helper/runner 需要 `python3` 3.11 或更新版本；`agent-endpoint.py` 应与其它 runner 一起在 `PATH` 中。
- `~/.local/bin` 已在 `PATH` 中，可以直接调用子 Agent runner。
- 私有连接 JSON 中选定云端 runtime 的 `api_key` 已填入非空值。
- 每个 Codex profile 的模型卡已部署为可读的 `~/.codex/<agent-id>.config.toml`（Business 三档位于 `~/.codex-agent/business/<agent-id>.config.toml`）。
- 使用 `magnitude` 前，完成[Magnitude 设置](#magnitude-设置)。

凭据只保存在私有连接 JSON 中，不入仓库。

安装或更新启动函数和子 Agent runner：

```bash
./scripts/sync-agent-tools.sh
```

在 `~/.zshrc` 中加载：

```zsh
[[ -r "$HOME/.config/zsh/agent-tools.zsh" ]] && source "$HOME/.config/zsh/agent-tools.zsh"
```

同步后重新加载当前 shell：

```bash
source ~/.zshrc
```

可用启动命令：

| Runtime | 启动器前缀 | 命令 |
| --- | --- | --- |
| Claude Code | `ds-flash`、`mimo`、`mimo-fast`、`mimo-flash`、`qwen`、`qwen-flash`、`kimi`、`kimi-flash`、`glm`、`glm-flash`、`magpie`、`magnitude`、`hy`、`hy-flash`、`minimax`、`minimax-flash` | `<prefix>_claude [args...]` |
| Codex CLI | `ds-flash`、`mimo`、`mimo-fast`、`mimo-flash`、`qwen`、`qwen-flash`、`kimi`、`kimi-flash`、`glm`、`glm-flash`、`hy`、`hy-flash`、`minimax`、`minimax-flash`、`magpie`、`magnitude`、`gpt-6-astra`、`gpt-6-astra-x`、`gpt-6-astra-max`、`gpt-6-sol`、`gpt-6-sol-x`、`gpt-6-sol-max`、`gpt-6-luna`、`business`、`business-x`、`business-max` | `<prefix>_codex [args...]` |
| Codex app | 所有 Codex CLI 前缀 | `<prefix>_codex_app [workspace]` 或 `<prefix>_codex app [workspace]` |
| Antigravity (`agy`) | `neon`、`neon-x`、`carbon`、`hydrogen`、`hydrogen-x` | `<prefix>_agy [args...]` |

两个 runner 均使用 `--provider magnitude`，Codex profile 和私有连接键均为 `magnitude`。

CLI 启动命令可传入 `--title`，设置 `ClaudeAgent-DS-Flash`、`CodexAgent-GPT-6-Astra`、`AgyAgent-Neon` 这类稳定的 tmux pane title。
Antigravity (`agy`) 启动函数和 `agy-agent-run` 复用本机 `agy` CLI 登录态（如 Google AI Ultra / Pro 订阅），不需要在 `endpoints.json` 填 API key，也不走 shim：`neon` / `neon-x` 对应 `gemini-4-neon-high` / `gemini-4-neon-xhigh`，`carbon` 对应 `gemini-4-carbon-high`，`hydrogen` / `hydrogen-x` 对应 `gemini-4-hydrogen-high` / `gemini-4-hydrogen-xhigh`。`agy-agent-run` 默认保留斜杠命令与 skill 展开；若需发送以 `/` 开头的纯字面正文，可透传 `-- --disable-slash-commands`。
`kimi` 的 Codex 与 Claude 分别使用 `k3.1-pro` 和 `k3.1-pro[1m]`，`kimi-flash` 则分别使用 `k3.2-flash` 和 `k3.2-flash[1m]`。两者的工厂默认地址均为 `https://api.kimi.com/coding/v1`（Codex）和 `https://api.kimi.com/coding/`（Claude），Codex shim 端口分别为 8790 和 8801。

`hy` 的 Claude 与 Codex 均选择 `hy4`；提供 `hy_codex`、`hy_codex_app` 与 runner 别名 `hunyuan`。`hy` 的 shim 端口为 8796。Hy 使用仓库独立编写的纯文本兼容元数据、`high` effort 和常规 1048576 / 786432 上下文及压缩配置，未实测这些容量。独立 bundled guardian 保留 native 安全元数据，沿用 direct/non-Lite 传输。`hy-flash` 的两个 runtime 均使用 `hy4-flash`（Claude 不带 `[1m]` 后缀），沿用相同的兼容元数据与上下文/压缩配置，shim 端口为 8800。

`minimax` 的两个 runtime 均使用 MiniMax-M4，订阅 key 由 `endpoints.json` 中的私有 `minimax` 连接提供；工厂默认地址为 `https://api.minimax.cn/v1`（Codex，shim 端口 8797）和 `https://api.minimax.cn/anthropic`（Claude），Claude 上游模型为 `MiniMax-M4[1m]`。目录依据 MiniMax 官方文档由仓库独立编写，不是受跟踪的官方快照。它声明 low/medium/high/xhigh/max 推理档位、默认 `max`，并有意省略 `none` 档位（M4 始终推理）；同时声明 reasoning summaries、图片输入、并行工具调用、freeform apply-patch 和 `shell_command`。上下文/压缩为 524288 / 393216：官方日常推荐的 512K 窗口，并沿用其他云 profile 的 75% 压缩比例。`minimax-flash` 的 Codex 与 Claude 分别使用 `MiniMax-M3.1-Flash` 和 `MiniMax-M3.1-Flash[1m]`，沿用相同网关地址和仓库编写的兼容元数据，shim 端口为 8798。

`qwen-flash` 的 Codex 与 Claude 分别使用 `qwen3.8-flash` 和 `qwen3.8-flash[1m]`，沿用 `qwen` 的 DashScope 地址，shim 端口为 8799；其 catalog 直接映射受跟踪的官方 `qwen3.8-flash` 快照条目。`glm` 现在选择 `glm-5.4`，`qwen` 选择 `qwen4-max`（Claude 为 `qwen4-max[1m]`）。它们的 catalog 分别基于受跟踪的官方 `glm-5.3` 与 `qwen3.8-max` 快照派生；仓库不声明存在官方 `glm-5.4` 或 `qwen4-max` 快照。

`hy` 和 `hy-flash` 的工厂默认地址均为腾讯 Token Plan 的 `https://tokenhub.tencentmaas.com/plan/v3`（Codex）和 `https://tokenhub.tencentmaas.com/plan/anthropic`（Claude）。使用套餐需填写有相应权限的 Token Plan 密钥。实际可用性取决于账号权限和服务状态。

**已有安装升级时请注意**，同步会保留私有配置中 `default.hy` 和 `default.hy-flash` 原有的普通 API 地址。只更换密钥会把 Token Plan 密钥发往错误的端点。要切换到 Token Plan，请从 `config/endpoints.example.json` 的 `default.hy` 或 `default.hy-flash` 中，将所需 runtime 的完整条目复制到私有 `default` 下的对应位置，并填入匹配的套餐密钥。若对应的普通 API `override` 仍处于启用状态，请将其 provider 或 runtime 改为无法识别的名称以停用。

如需使用腾讯普通 API，请将下列所需条目合并到私有 `override` 中，并将占位符替换为普通 API 密钥。同步不会改写已有私有配置。每个 runtime 按私有 `override`、私有 `default`、工厂默认值的顺序选择完整的 URL、模型和密钥，密钥不会从其他条目或环境变量补齐。

```json
{
  "hy": {
    "codex":  {"base_url":"https://tokenhub.tencentmaas.com/v1","upstream_model":"hy4","api_key":"YOUR_TENCENT_API_KEY"},
    "claude": {"base_url":"https://tokenhub.tencentmaas.com","upstream_model":"hy4","api_key":"YOUR_TENCENT_API_KEY"}
  },
  "hy-flash": {
    "codex":  {"base_url":"https://tokenhub.tencentmaas.com/v1","upstream_model":"hy4-flash","api_key":"YOUR_TENCENT_API_KEY"},
    "claude": {"base_url":"https://tokenhub.tencentmaas.com","upstream_model":"hy4-flash","api_key":"YOUR_TENCENT_API_KEY"}
  }
}
```

如需备用的 Moonshot 中国区普通 API 连接，可将下列条目合并到私有 `override` 中。`override.kimi-api` 和 `override.kimi-flash-api` 仅用于保存未启用的配置，不会新增 provider ID。启用前，先为所选条目中的每个 runtime 填入独立于 Kimi Coding 的 Moonshot API 密钥，再去掉 `-api`，将条目准确改名为 `kimi` 或 `kimi-flash`。

```json
{
  "kimi-api": {
    "codex":  {"base_url":"https://api.moonshot.cn/v1","upstream_model":"kimi-k3.1-pro","api_key":""},
    "claude": {"base_url":"https://api.moonshot.cn/anthropic","upstream_model":"kimi-k3.1-pro[1m]","api_key":""}
  },
  "kimi-flash-api": {
    "codex":  {"base_url":"https://api.moonshot.cn/v1","upstream_model":"kimi-k3.2-flash","api_key":""},
    "claude": {"base_url":"https://api.moonshot.cn/anthropic","upstream_model":"kimi-k3.2-flash[1m]","api_key":""}
  }
}
```

app 启动命令会使用所选 profile 和可选 workspace 打开一个新的 Codex app 实例。桌面 app 只读 `$CODEX_HOME/config.toml`
全文（没有 `-p` 叠加），所以共享账号的每个 app 实例在自己的 user-data 目录里拿一份**合成 home**（共享 base ＋ 所选模型卡，
`compose-codex-app-config.py` 每次启动幂等合成）——启动即所选模型；各 app home 的会话记录彼此隔离。

```bash
mimo_claude --title
gpt-6-astra_codex --title
gpt-6-astra-x_codex --title
gpt-6-astra-x_codex app /path/to/workspace
gpt-6-astra-x_codex_app /path/to/workspace
business-x_codex resume <session-id>
business_codex_app /path/to/workspace
business-x_codex app /path/to/workspace
business-max_codex_app /path/to/workspace
```

`tmux-agents` 会发现这些 pane title，但不会分配角色。请在当前用户 prompt 中写清期望分工。

总控非交互调用子 Agent 时，使用已安装的 runner 命令：

```bash
claude-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md
codex-agent-run --provider gpt-6-astra --cwd /path/to/workspace --prompt-file task.md
codex-agent-run --provider gpt-6-astra-x --cwd /path/to/workspace --prompt-file task.md
agy-agent-run --provider neon-x --cwd /path/to/workspace --prompt-file task.md
```

runner 可通过 `--prompt`、`--prompt-file`、位置参数或 stdin 接收 prompt，并支持输出文件、临时或持久 session，
以及 provider-specific passthrough arguments。完整接口使用 `--help` 查看。总控必须显式传入 `--cwd`，避免子 Agent
意外继承总控的 workspace。

普通任务直接调用 runner。它自动生成私有日志和 Claude instance；不要求单独预检、label、固定 prompt 标题、
子 Agent 自报 runtime/provider/model、canary 或额外报告。任务须交接必要上下文：子 Agent 不继承总控对话。
要求交付文件时，让最终答复给出路径，按任务需要使用/核对文件；修改既有源码无需另写一份描述修改的报告。

`sub-agent-preflight` 是可选的提前 setup 检查和命令生成器：

```bash
sub-agent-preflight --runtime codex --provider gpt-6-sol --cwd /path/to/workspace --task-file task.md
```

只检查所选 runner/provider/launcher/profile，生成私有目录及自动 label，复制任务并追加简短的最终答复要求。
`--task` / `--task-file` / `--prompt-file` 必须且只能给一种非空白任务，不要求固定小节。成功输出 `key=value` 和
已 quoting 的命令，失败不输出命令。`--label` 可选；仅需要文件读取证明时加 `--canary`，默认不创建 proof 文件或参数。
token 不打印，也不写入 prompt。

### Magpie 交互启动

在本机或另一台设备上启动 Magpie。将下例合并到客户端的 `~/.config/agent-tools/endpoints.json`
（当前用户拥有、权限为 `600`），保留其他 provider。局域网连接需在服务端开启网关访问，
并为此客户端单独签发 Gateway Key。请替换示例地址和密钥。HTTP 会在网络上明文传输 Bearer 令牌，建议优先使用 HTTPS。

```json
{
  "default": {
    "magpie": {
      "base_url": "http://192.168.1.20:3425",
      "api_key": "REPLACE_WITH_CLIENT_GATEWAY_KEY"
    }
  }
}
```

`magpie_claude`、`magpie_codex` 和 `magpie_codex_app` 只共用这两个字段。
`base_url` 填 HTTP(S) 根地址，不能带凭据、路径、查询参数或片段。
`api_key` 填 Gateway Key 原文（可见 ASCII 字符，不含空格），不要添加 `Bearer` 前缀或填入上游供应商密钥。
若本机网关允许免认证，请显式配置
`"magpie": {"base_url": "http://127.0.0.1:3425", "api_key": ""}`。
仅回环地址和 `localhost` 可用空密钥。完整的 `override.magpie` 会为三个入口整组替换地址和密钥，
删除该对象即可恢复 `default.magpie`。配置缺失或无效时，启动器在模型发现前报错退出，
不会从环境变量或工厂配置补齐，也不会自动连接本机。

Codex 需支持 provider 的
`model_catalog_url`（0.180.0 或兼容版本）。已有安装请在仓库依次运行
`./scripts/sync-agent-tools.sh`、`./scripts/sync-codex-agent.sh`，再执行 `source ~/.zshrc`。
首次安装已包含两项同步。Magpie 无需 shim 或 App 登录。
仅提供交互启动命令，runner 的 provider 列表和技能保持不变。

```zsh
magpie_claude
magpie_claude --model 'provider/model'
magpie_codex
magpie_codex -m 'provider/model'
magpie_codex resume "$SESSION_ID"
magpie_codex resume "$SESSION_ID" -m 'provider/another/model'
magpie_codex_app --model 'provider/model' "$PWD"
```

将 `SESSION_ID` 设为已保存的会话 ID。显式传入 `-m` 或 `--model` 的值（包括别名）由 Codex CLI 原生校验。
设置 `MAGPIE_MODEL` 或为 Claude、App 显式指定模型时，请使用网关返回的完整模型 ID，保留所有斜杠。
可指定 API 支持的隐藏模型。
新建和恢复会话均优先使用显式指定的模型，其次使用 `MAGPIE_MODEL`。Claude 启动器会在所选 ID 无效时报错退出。
两者都未指定时，Codex CLI 和 App 按网关优先级选择可见模型，同级按返回顺序。
Codex 恢复会话时若未指定模型，会使用上述启动器默认值。若需使用特定模型，请传入 `-m`。
Codex 可能将 TUI 偏好、上次选择的模型和推理强度写入 `~/.codex/magpie.config.toml`。
启动器保留该文件，按需用 `--model` 传入默认模型。App 首次启动时不继承 CLI 的默认推理强度。
再次启动时更新 provider 和启动模型，保留 App 自己保存的推理强度和其他偏好，并清除过时的模型目录覆盖设置。
替换 App 配置前，启动器会根据共享模板和本次路由核对完整的 Magpie provider。
如果仍有旧路由或目录覆盖设置残留，启动器会报错退出，原文件保持不变。

模型发现请求使用 Gateway Key 进行 Bearer 认证。如果任一模型 ID 或 slug 包含已配置的完整非空密钥，
三个启动器都会拒绝该列表，错误信息不会显示模型名或密钥。Claude 使用网关根地址和自己的 `/v1/models` 列表。
启动器仅通过子进程的 `ANTHROPIC_AUTH_TOKEN` 传入令牌（无密钥回环连接使用公开标记 `magpie-claude`）。
请使用支持 `CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST` 的 Claude Code，避免已保存的凭据覆盖该令牌。
启动器保留 `--settings` 参数，仅在本次启动中禁用 `apiKeyHelper`、自定义请求头和其他云服务开关，
保留用户和项目设置。

`magpie_claude` 使用 Claude Code 的 User-Agent 请求 `/v1/models`，让启动时的模型 ID 与
`/model` 菜单一致（例如 `anthropic/magpie-27`）。对 `group/cheap` 等旧版原始 ID，启动器按需查询
普通网关目录，按完整 ID 校验，不根据显示名或顺序推断映射。
若校验原始 ID 时无法获取或解析普通目录，启动器会中止启动，避免静默切换模型产生意外费用。
对已保存的选择、`--model` 和 `MAGPIE_MODEL`，启动器优先按完整 ID 校验 Claude 目录，即使该条目已禁用。
仅当完整 ID 不在目录中时，形如 `anthropic/magpie-27[1m]` 的数字别名才可按 API 支持的基础 ID 校验。
启动器保留用户指定的单个 `[1m]` 或 `[1M]` 后缀，不会自动追加。
`/model` 将选择保存在 `~/.claude/settings.json`（或 `$CLAUDE_CONFIG_DIR/settings.json`）的顶层 `model` 字段。
未指定 `--model` 和 `MAGPIE_MODEL` 且已启用用户设置时，启动器会根据当前网关目录校验保存的模型。
校验通过后，启动器通过 `--model` 原样传入保存值，使其优先于项目设置中的 `model`。
若未保存模型、网关不支持该模型或 `--setting-sources` 排除了用户设置，
启动器则通过 `--model` 传入 Claude 目录中优先级最高的可见模型，
同级按返回顺序。两种情况下启动器均不设置 `ANTHROPIC_MODEL`，也不改写设置文件。
上下文窗口和自动压缩仍由 Claude Code 管理，客户端仍可能提示模型或上下文窗口未知。

仅 `magpie_claude` 默认将 `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY` 设为 `1`，启用原生 `/model` 菜单。
Claude Code 客户端决定是否显示搜索框。实测 2.1.358 中，短列表可用方向键选择，长列表可搜索。
只有进程环境变量的值恰好为 `0` 时才会关闭 Claude 的原生模型发现。
运行 `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=0 magpie_claude` 可仅对本次启动关闭该功能，
启动时的模型选择规则保持不变。
三个 Magpie 启动器都只在本次启动中将配置的主机加入 `NO_PROXY` 和 `no_proxy`，保留已有的代理例外和代理设置。
Codex 通过 `/v1` 调用 Responses，原生加载 `/v1/codex/models`，可用 `/model` 切换模型。
图像工具保留 actor 请求头。需要认证时，CLI 读取 `MAGPIE_API_KEY`。
App 的 `env_key` 为 `MAGPIE_API_KEY_<sha256>`，摘要仅由去掉末尾斜杠的公开网关根地址计算。
每次启动只传入当前网关的凭据变量，即使进程稍后读到另一网关的配置，也不会把自己的密钥发给对方。
在 macOS 上，ChatGPT 从 `open` 的进程环境继承该变量。给 `--env` 只传变量名会清空该变量。
密钥不会写入启动参数、日志、TOML 或父 shell。
切换网关或密钥前，请先退出由 `magpie_codex_app` 启动的 ChatGPT 桌面实例，更新 `endpoints.json` 后再重新启动该实例。Magpie 网关保持运行即可。
所有 Magpie 模型共用 Codex 内部 provider ID `mpgate`。
CLI 共用 `~/.codex`。所有 Magpie App 模型共用 `~/.codex-agent/app-data/magpie/home`，
与 CLI 和 Business 各自独立。

**从旧版升级。** Magpie 0.1.8185 启动时可能将标记为 `magpie` 的会话改回 `openai`。
在 Codex 0.180.0 上，`/resume` 可能因此连到错误的 ChatGPT 服务，显式指定会话 ID 时也可能报错
（[上游问题 #12190](https://github.com/yetone/magpie/issues/12190)）。
请运行上文的两个同步脚本并重新加载 shell。`-p magpie`、`magpie.config.toml`、私有连接名 `magpie`、
模型 ID 和 actor 请求头均保持不变，Claude 不受影响。同步只更新有效旧卡中的 provider ID，保留已保存的偏好。
专用 App 下次启动时会替换可确认由启动器生成的旧路由。若路由归属不明或模型卡存在冲突，升级会中止并保留原配置供检查。

安装和同步均不修改历史记录，也不提供受管的 `magpie` 别名。受影响的旧会话需另行离线修复，
先备份，再逐条核实会话确实来自 Magpie。`mpgate`、`magpie` 和 `openai` 均为六个 ASCII 字节，
便于定向修复时保持字节偏移。切勿批量改写所有 `openai` 会话。

网关不可用时请手动启动并重试。静态 `model_catalog_json` 应放在对应的 profile 中，
共享配置中的静态目录会阻止 Magpie CLI 启动。Codex CLI 和 App 启动器在获取模型列表前会核对 Magpie provider 是否与受管注册表一致。
同步保留用户自定义的 `model_providers.magpie`。受管块外已有 `model_providers.mpgate` 时，同步会报错退出。

升级时，`sync-agent-tools.sh` 仅在旧版历史修复工具为独立普通文件且 SHA-256 校验值与仓库旧版完全一致时删除它。
已修改的文件、软链接、硬链接、会话记录和已有备份均保留。
恢复旧备份时会跳过已停用的 `~/.local/bin/repair-codex-reasoning-history.py`，保留目标机器上的已有文件。

### Magnitude 设置

**从旧版升级。** 请统一使用 `magnitude`，包括私有文件中的 `default.magnitude` 或 `override.magnitude`。客户端忽略原有 `local` 条目，不会自动迁移。局域网使用时请显式配置两个运行时，否则使用出厂回环地址。重新加载会移除旧启动函数。Codex 同步会将托管的 `local_llama` 注册项替换为 `model_providers.magnitude`，把识别出的旧模型卡归档到 `~/.codex/.retired-local.*/`。其他 profile 和历史会话文件保留原位。由于 provider ID 和桌面应用目录已更换，请新建 Magnitude 会话。

**手动启动服务。** 在负责推理的 Mac Studio 上安装 Magnitude 和 Nano。可打开 Magnitude Desktop，使用自己已定义的 `start_magnitude` 函数，或在终端前台运行 `~/.magnitude/bin/magnitude serve`。使用完毕后自行停止服务。启动器、runner、沙箱、预检和同步命令均不会启动或停止 Magnitude，也不会改动服务端网络设置或个人的 `start_magnitude` 和 `stop_magnitude` 函数。

同机使用时，Claude 默认连接 `http://127.0.0.1:10100/inference/anthropic`，Codex 默认连接 `http://127.0.0.1:10100/inference/v1`。**第二台电脑只需客户端工具**，无需安装 Magnitude、它的 CLI 或模型文件。

**双机示例。** 假设 Mac Studio 已在可信局域网的 `192.168.1.20:10100` 提供 Nano 推理服务，现有设置为 `network.enabled=true`、`requireApiKey=false`。在客户端将下例中的 `override.magnitude` 合并到当前用户拥有的 `~/.config/agent-tools/endpoints.json`（权限 `600`），保留其他条目。优先级从高到低为私有 `override`、私有 `default`、项目默认值。请分别填入两个运行时的完整 URL，地址换为实际服务器地址，也可使用带 HTTPS 和自定义端口的主机名，例如 `https://studio.lan:9443/inference/v1`。

```json
{
  "default": {},
  "override": {
    "magnitude": {
      "claude": {
        "base_url": "http://192.168.1.20:10100/inference/anthropic",
        "upstream_model": "",
        "api_key": "local"
      },
      "codex": {
        "base_url": "http://192.168.1.20:10100/inference/v1",
        "upstream_model": "",
        "api_key": ""
      }
    }
  }
}
```

若使用局域网主机名时返回 HTTP 421（Host 请求头无效），请改用服务器 IP，或检查 Magnitude 的 `network.allowedHosts` 是否包含该可信主机名。

**在客户端同步。** 在更新后的仓库中执行以下命令。同步时服务器可以离线。可新开一个终端，也可按下例重新加载启动器。重新打开 Agent 会话以加载更新后的技能。

```bash
./scripts/sync-skills.sh
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
source ~/.zshrc
```

修改 Codex URL 后需重新执行 `./scripts/sync-codex-agent.sh`，并重启已打开的对应桌面实例。Claude 每次启动时读取 URL。下列命令任选其一，两种桌面端写法使用同一 profile。

```bash
magnitude_claude
magnitude_codex
magnitude_codex_app "$PWD"
magnitude_codex app "$PWD"
claude-agent-run --provider magnitude --prompt 'Reply with PONG'
codex-agent-run --provider magnitude --sandbox read-only --prompt 'Reply with PONG'
```

**Claude 工具搜索。** Magnitude 0.3.48 会拒绝 Anthropic 的 `tool_reference` 内容块，因此 `magnitude_claude` 和 `claude-agent-run --provider magnitude` 默认使用 `ENABLE_TOOL_SEARCH=false`。预加载工具定义可能占用更多上下文。如需启用工具搜索，可在任一命令前加上 `ENABLE_TOOL_SEARCH=true` 或 `ENABLE_TOOL_SEARCH=auto:5`。

**模型发现。** 两个运行时分别使用各自 URL 的协议、主机和端口请求 `/inference/v1/models`，要求返回 HTTP 200 和有效的模型列表。发现请求不跟随重定向，Magnitude 路径无需访问 `/health`。无法连接时请检查服务、地址和防火墙。初始化和模型评估的重试总时限为 30 秒，首次推理可能仍需等待加载模型。

- 仅使用 API 时，若只返回一个模型，就选用该模型。若有多个，请将 Nano 对应的完整 `data[].id` 填入各运行时的 `upstream_model`。显示名称可能与 ID 不同。无法唯一确定时启动器会报错退出。
- 仅在默认回环地址且位于 `agent-sandbox` 外时，才会使用可执行的 `~/.magnitude/bin/magnitude`，通过 `models list --json` 补充加载状态。优先选择唯一活跃的模型（`Ready`、`Requested` 或 `Loading`），否则选择唯一可用模型或与默认 ID 完全匹配的模型。多个模型同时活跃、列表无效或模型正在停止时，请先检查服务端状态。

**安全。** 任何能连接到免密服务的设备都能使用它。请限制为可信客户端访问，切勿向公网开放。明文 HTTP 可能泄露提示词、代码和令牌。请使用证书验证通过的 HTTPS 或可信 SSH 隧道。例如，若服务端回环地址允许免密推理，可在客户端运行 `ssh -N -L 127.0.0.1:10101:127.0.0.1:10100 user@studio.lan`，将上述两个运行时的地址改为 `http://127.0.0.1:10101`，保留各自路径。SSH 隧道无法绕过服务端鉴权。

Codex 直连要求 `api_key` 为空且推理端点允许免密访问。Claude 的 `local` 是占位值。若服务端要求鉴权，只在对应可信 URL 的私有 `magnitude.claude.api_key` 中填写实际 Bearer 令牌。更换服务器时请替换或清空原令牌。模型发现通过标准输入将令牌传给 curl，启动器通过环境变量传给 Claude。请勿将凭据写入 URL、命令或 Git。

**切换模型。** 修改 `upstream_model`，或在可读取本机加载状态时加载目标模型，然后再次调用启动器。已有会话沿用原设置。启动器读取 `context_length`，在原生上限内按 7/8 设置自动压缩阈值（256K → 224K），优先选择 `max`，其次选择支持的最高兼容档位。输出上限交由客户端决定。

没有兼容的推理档位时，Claude 使用 `CLAUDE_CODE_EFFORT_LEVEL=auto` 和 `MAX_THINKING_TOKENS=0`，避免发送 effort 和自适应思考参数。若模型声明的兼容档位只有 `none`，或需要覆盖继承的推理设置，Codex 会设置 `model_reasoning_effort="none"`。其他不支持推理的情况则省略该设置。

Codex 按所选 ID 和元数据从同步的模板生成模型目录。桌面端在 `~/.codex-agent/app-data/magnitude/` 下为不同配置使用独立的应用目录。迁移用户主目录后，相同配置仍使用原来的历史记录目录。对于私有 HTTPS 端点，元数据检查会沿用 `CURL_CA_BUNDLE`、`SSL_CERT_FILE` 和 `SSL_CERT_DIR`。

**直接运行 Codex。** 直接运行 `codex -p magnitude` 会跳过模型发现和上下文、推理档位的动态调整。离线同步时，`sync-codex-agent.sh` 将明确配置且安全的 `magnitude.codex.upstream_model` 写入静态模型卡及模型目录。**未同步明确的模型 ID 时，直接运行 `codex -p magnitude` 没有可用目标。** 若 ID 为空、不安全或占用保留名称（包括与原生模型目录冲突），则保留 `magnitude` 占位符。修改静态目标后需重新同步。即使已同步的 ID 过期，启动器、runner 和桌面端仍会发现活跃模型或唯一可用模型。

通过启动器、runner 或桌面端切换模型无需同步。两个运行时均直连服务，只接受上面对应的路径，可带一个末尾斜杠。即使指定了模型 ID 也不能使用自定义路径。Codex 模型卡默认使用 `danger-full-access`。如需只读访问，可向 Codex runner 传入 `--sandbox read-only`。

### Runner 结果

实际 runtime 退出后，runner stdout 返回一个 schema-v2 JSON 汇总：`final_answer`、诊断、完整日志路径和统计。
`--output` / `--stderr` 保存原始日志，即使 stdout 返回汇总也保留；未指定时创建私有文件。显式 `-` 目标（`--output` / `--stderr` / Codex `--last-message`）
需要 `--detail`，汇总模式明确拒绝，不静默替换。Claude 与 Antigravity (`agy`) 内部用 stream-json。
等待托管进程句柄返回退出码，再使用最终答复和任务产物；没有增加中途指令通道或自动完成通知。

```bash
codex-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md
claude-agent-run --provider ds-flash --cwd /path/to/workspace --prompt-file task.md
agy-agent-run --provider neon --cwd /path/to/workspace --prompt-file task.md
# 原始输出和原有重定向行为：
codex-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md --detail
```

外层退出码就是实际原生 CLI 退出码，包括非零 1/2/126/127。说明缺少输入、环境阻碍或未能完成工作的 final 是正常答复。
缺失产物、canary 不匹配、工具错误、日志损坏或协议诊断都不改写已知原生退出码。调用方按自己的用户/项目授权与路由
决定任务验收和后续交互；没有自动重试或换 provider。保留各次尝试/日志、测量样本归属与指定并发度，不能用重试替换失败样本。

汇总 schema version **2**：

| 字段 | 含义 |
| --- | --- |
| `schema_version`, `source`, `runtime`, `provider` | `2`、`subagent_report` 和所选 runtime/provider。 |
| `runtime_exit_code`, `final_answer` | 实际原生退出码和**完整、不截断**的原生 final，保留 Unicode 与所有空白。 |
| `session_id`, `terminal` | 原生身份与终态 type/subtype/status，缺失或冲突时为 null。 |
| `wall_clock_seconds`, `usage`, `runtime_metrics` | 启动到调用收集器的实测时间、单一终态原始用量、Claude 时长/费用/modelUsage 及 `agy` 的 `duration_seconds`/`num_turns`；缺失为 null/空对象，真实零值保留，不累加流式片段。 |
| `logs` | 绝对 `output`、`stderr`、可选 `last_message` 路径；部分文本仍在原始日志中。 |
| `diagnostics` | 单一 `{message, path, line}` 事实列表。warning 原文带来源保留，不判断措辞、严重性或是否恢复。 |
| `checks` | `artifacts: [{path, exists, regular_file}]`；未请求 canary 时为 null，否则为 `{proof_observed, proof_matches_expected, read_candidate_observed}`，无可比较证明时匹配为 null。 |

v1 迁移：移除对 `agent_status`、`validation_status`、`result_status`、`runner_exit_code`、`final_answer_chars`、
`final_answer_truncated`、三类诊断及其计数/截断字段、工具/事件汇总的依赖；使用原生退出、完整 final、来源诊断与 `checks`。
检查缺项不再产生拒收退出，也没有替代 wrapper verdict。收集器成功序列化观察结果时退出 0，即使日志缺失/损坏；
收集器进程退出码不是业务验收。

Codex 最后一条 completed agent message 拥有 final；Claude 仅由唯一根 `result` 字符串提供 final；Antigravity (`agy`) 仅由唯一 `result` 事件的 `result.response` 字符串提供 final，中间 assistant、`text_delta` 或嵌套
result 不回填。缺失、非文本、歧义 final 为 null；实测空字符串保持空字符串。无关损坏帧或原生负面元数据不会抹去
可归属 final。缺失/冲突身份、终态只产生诊断；统计仅来自无歧义终态。只有显式持久化会话才能 resume，ID 不代表会话已保存（`agy` CLI 每次新调用默认开启新会话且无 `--no-session-persistence` 选项，`--no-persist` 仅作接口兼容）。

原生 exec 前的参数、输入、路径、依赖或 launcher 错误退出 2，stderr 给出原因及已分配日志路径，不伪造原生 report。
原生退出后若封装无法运行收集器、序列化或写出主结果，stderr 记录实际交付错误、已知原生退出码与日志路径；
原生 0 时外层退出 1，原生非零时保留原码。Codex 附加 `--last-message` 缺失、复制/竞争/清理失败均保留原生退出码，
保留可用临时源并报告位置，不覆盖既有目标。`--detail` 返回原始输出，跳过收集及可选收尾检查，原生退出语义相同。

`AGENT_TOOLS_FILE` 继续支持自定义 launcher，但必须显式实现 **pre-exec-error-v1**：source 后
`_agent_tools_runner_contract` 仅在终端 helper 支持契约时输出恰好 `pre-exec-error-v1` 并退出 0。
runner 的 `AGENT_RUN_ERROR_FD` 指向仅报告 exec 前错误的内部 pipe；exec 前返回/失败必须写入，成功 exec 时以 CLOEXEC
关闭，并从原生环境移除此变量。没有成功握手或退出后协议。仓库 launcher 使用 `agent-endpoint.py` 做终端 exec；
能力检查在启动前发现 helper 版本偏差。不支持/过时 launcher 在启动前按 setup 失败处理；普通无内部描述符的交互调用保持原行为。
请一起同步 runner、launcher、helper；不从缺失事件、特殊数字或 warning 措辞推测原生归属。

可选重复 `--artifact /path/to/new-file` 在派发前要求新路径；收尾存在性、类型、硬链接/日志别名及读取错误仅为观察，
不证明来源或内容。未声明时不自动从 final 提取路径。成对 `--canary-file` / `--canary-expected` 启动前检查可读非空普通输入
和有效 token；preflight `--canary` 会设置它们。证明为不缩进、不在代码块内的独立 `CANARY=<token>` 行；
匹配与候选读取轨迹不证明整项任务正确，诊断消息保留二级 proof 行号。`agent-sandbox` 下仍遵守既有边界。
`--detail` 可用 text 或 Claude/`agy` json。`agent-sandbox --deny-list` 仅支持 Codex 与 Claude，不支持 `agy`。参阅[高级调用参考](skills/sub-agents/references/advanced.md)。

## Codex Agent 配置（xx_codex）

除 Business 三档外，受管 profile 共享一个 Codex home（`~/.codex`，Codex 默认 home，**必须是真目录**——桌面 app 沙箱拒绝路径中的 symlink 成分）：base `config.toml` 承载政策与
机器本地运行时状态，每个 profile 是一张模型卡 `~/.codex/<agent-id>.config.toml`，launcher 用
`codex -p <agent-id>` 叠加加载，共享会话池。用原生 `resume` 恢复会话，例如
`gpt-6-sol_codex resume <session-id>` 或 `codex resume -p gpt-6-sol <session-id>`。
十六个第三方 profile（`ds-flash`、`glm`、`glm-flash`、`kimi`、`kimi-flash`、
`mimo`、`mimo-fast`、`mimo-flash`、`minimax`、`minimax-flash`、`qwen`、`qwen-flash`、`hy`、`hy-flash`、`magnitude`、`magpie`）与七个订阅制 OpenAI profile（`gpt-6-astra`、`gpt-6-astra-x`、`gpt-6-astra-max`、`gpt-6-sol`、`gpt-6-sol-x`、`gpt-6-sol-max`、`gpt-6-luna`）已在仓库
`codex-agent/profiles/` 下维护；Business 三档的 CLI 和 runner 共用独立的 CODEX_HOME（`~/.codex-agent/business`，另一账号）。
共享 base 配置仍归本机管理，只有带标记的 provider 注册块由本仓库管理。

启动器将原生 `resume` 参数交给 Codex，包括会话名称、选择器选项、`--help`、`--last` 和 prompt。
会话历史与 provider 兼容性由 Codex 处理。

`gpt-6-astra` 留给重要、低频的任务；`gpt-6-sol` 用于日常消耗量大的任务，`gpt-6-luna` 负责低成本的批量任务。
Astra 和 Sol 均提供三档 provider：默认名称使用 high，`-x` 使用 xhigh，`-max` 使用 max。
Astra 三档上游均为 `gpt-6.3-astra`，Sol 三档上游均为 `gpt-6.1-sol`；Luna 保持 max。
这些订阅制 provider 使用账号登录，不需要 API key 或 shim。

**Business** 通过独立账号使用 `gpt-6.3-astra`。先准备独立的 `~/.codex-agent/business/config.toml`，
再运行 `./scripts/sync-codex-agent.sh`。脚本在该目录生成 Astra 三档模型卡，只将基础配置的模型和推理等级
更新为 Astra / high。缺少基础配置时跳过 Business 同步。首次没有 `auth.json` 时，运行 `business_codex login`
登录 Business 账号。常规启动、runner 和 sandbox 都要求 Business 登录文件，缺失时不会回落到个人账号。

CLI 和 runner 每次调用（包括 resume）单独选卡。例如 `codex-agent-run --provider business-max --prompt-file task.md`
使用 max，保留默认档。runner 别名 `biz` 对应 `business`（high），preflight 使用正式名称。

三档均支持上面的两种 App 命令。high 沿用原 Business home 和历史记录，基础配置中的模型或推理等级与 high 卡
不一致时会停止并提示重新同步。`business-x` 和 `business-max` 由 `compose-codex-app-config.py` 仅使用
Business 的基础配置和对应模型卡合成，各自在 `~/.codex-agent/app-data/<provider>/home/` 保存配置和会话。

新档的 App home 缺少 `auth.json` 时，启动器从 Business home 创建权限为 `0600` 的独立副本。
遇到不安全的链接或复制失败时停止启动。此后各档 App 独立维护副本，CLI 刷新、更换或删除登录均不会更新或删除已有副本。
如需重新复制，先退出对应 App，确认 Business 登录有效，仅移除该档的 `home/auth.json`，再重新启动。

`gpt_codex` 仍选择 `gpt-6-sol`，
runner 的 `sol` 和 `astra` 别名仍选择各自默认 high provider。

`gpt-6-astra-x` 替代 `gpt-6-astra-xhigh`，旧名称不再是受支持的 runner provider 或受管 launcher。
同步保留额外的已安装模型卡，因此 native Codex 仍可能直接选用旧卡；旧卡存在不代表 runner 支持旧 provider。
已有 App data、session 和个人设置均保留。已加载的旧函数需打开新 shell 清除，或先显式执行
`unfunction gpt-6-astra-xhigh_codex gpt-6-astra-xhigh_codex_app`，再 `source ~/.zshrc` 加载新函数；
仅 source 不会删除旧函数。重新打开 Agent 会话以加载更新后的 skills。

| Profile | 会话模型 | 网关 | shim 端口 | 网关修复 |
| --- | --- | --- | --- | --- |
| `ds-flash` | `deepseek-flash` | api.deepseek.com | 8788 | 改模型名 + 原生 Agent 消息适配 + 目录补丁 |
| `glm` | `glm-5.4` | open.bigmodel.cn | 8789 | 改模型名 + 派生目录 |
| `glm-flash` | `glm-5.3-flash` | open.bigmodel.cn | 8795 | 改模型名 + 派生目录 |
| `kimi` | `k3.1-pro` | api.kimi.com | 8790 | + 派生目录 |
| `kimi-flash` | `k3.2-flash` | api.kimi.com | 8801 | + 派生目录 |
| `mimo` | `mimo-v2.6-pro` | token-plan-cn.xiaomimimo.com | 8791 | + 目录补丁 + `json_object` 降级 |
| `mimo-fast` | `mimo-v2.6-pro-ultraspeed` | token-plan-cn.xiaomimimo.com | 8794 | + 目录补丁 + `json_object` 降级 |
| `mimo-flash` | `mimo-v2.6-flash` | token-plan-cn.xiaomimimo.com | 8793 | + 目录补丁 + `json_object` 降级 |
| `qwen` | `qwen4-max` | dashscope.aliyuncs.com | 8792 | + 派生目录 + message-id 前缀修正 |
| `hy` | `hy4` | tokenhub.tencentmaas.com | 8796 | 仓库编写的兼容目录 |
| `minimax` | `MiniMax-M4` | api.minimax.cn | 8797 | 仓库编写的兼容目录 |
| `minimax-flash` | `MiniMax-M3.1-Flash` | api.minimax.cn | 8798 | 仓库编写的兼容目录 |
| `qwen-flash` | `qwen3.8-flash` | dashscope.aliyuncs.com | 8799 | + 官方目录补丁 + message-id 前缀修正 |
| `hy-flash` | `hy4-flash` | tokenhub.tencentmaas.com | 8800 | 仓库编写的兼容目录 |
| `magpie` | 启动时选择 | 私有 Magpie 网关 | 无 | 仅交互启动，原生模型目录，不走 shim |
| `magnitude` | 启动时动态选择 | Magnitude（默认 127.0.0.1:10100） | 无 | 目录补丁、不走沙箱或 shim |
| `gpt-6-astra` | `gpt-6.3-astra` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，high 推理 |
| `gpt-6-astra-x` | `gpt-6.3-astra` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，xhigh 推理 |
| `gpt-6-astra-max` | `gpt-6.3-astra` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，max 推理 |
| `gpt-6-sol` | `gpt-6.1-sol` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，high 推理 |
| `gpt-6-sol-x` | `gpt-6.1-sol` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，xhigh 推理 |
| `gpt-6-sol-max` | `gpt-6.1-sol` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，max 推理 |
| `gpt-6-luna` | `gpt-6-luna` | OpenAI（ChatGPT 登录） | 无 | 不走 shim，订阅制，max 推理 |
| `business` | `gpt-6.3-astra` | OpenAI（Business 登录） | 无 | high 推理，App 默认档 |
| `business-x` | `gpt-6.3-astra` | OpenAI（Business 登录） | 无 | xhigh 推理，CLI、runner 和 App |
| `business-max` | `gpt-6.3-astra` | OpenAI（Business 登录） | 无 | max 推理，CLI、runner 和 App |

十四条 managed cloud 路由（`ds-flash`、`glm`、`glm-flash`、`kimi`、`kimi-flash`、`mimo`、`mimo-fast`、`mimo-flash`、`minimax`、`minimax-flash`、`qwen`、`qwen-flash`、`hy`、`hy-flash`）均显式启用 `agent_message_fix`；其他、新增及环境变量单路由默认关闭。`magpie`、`magnitude` 和 OpenAI 订阅 profiles 不走此 shim。该适配将 Codex 0.167.0 原生 Agent 间消息适配为标准 user 消息，保留内容顺序，以文本携带来源、接收者与元数据；原生 rollout 不变。适配假设实测 `agent_message` 的 `encrypted_content` 槽内是明文，无法解密真正的不透明密文；reasoning、工具参数和其他原生顶层 item 类型保持原样。实际 `agent_message` 中的未知或非法内容返回不含正文的 HTTP 400，避免转发残缺任务。仅在获授权后通过 `./scripts/sync-codex-agent.sh` 部署代码与路由，安装服务需要加载更新后的代码和路由。

兼容开关 `agent_message_fix`、`native_agent_request_flatten` 与 `native_agent_response_restore` 仅在 route 级生效且默认关闭，必须在各路由中显式启用，不继承文件顶层默认值；已有 legacy flags 保持历史继承惯例。Kimi 和 Kimi Flash 均启用两个 namespace 开关，仅针对实际广告的 `multi_agent_v1` / `collaboration`；MiMo Flash 仅启用响应恢复。映射限于当前请求，只给已广告原生函数调用补回缺失或 null 的 namespace，保留参数和 ID；其他 MCP/Code Mode 组与历史保持原样。存在有效映射的 Responses 成功响应要求 identity 编码及 SSE/JSON；SSE 逐事件转发，单事件与非流式 JSON 均限 8 MiB。Guardian 明确绕过两阶段。两条 Kimi 路由的请求 flatten 与映射仅使用顶层 `tools` 原生描述符。MiMo Flash 的 response-only 映射可读取当前请求顶层 `tools` 及直接位于 `input[type=additional_tools].tools` 容器中的原生描述符，完整请求字节保持不变。

云端凭据来自私有连接 JSON，由 shim 添加；Magpie 非回环连接使用客户端独立的 Gateway Key，Magnitude 的 Codex 连接无需 key。七个 OpenAI profile 对应三个上游模型，共享 home 的 `auth.json`，Business 使用 `~/.codex-agent/business/` 下的独立登录，xhigh 和 max 的 App 各自维护登录副本。

安装或更新：

```bash
# 安装 profiles、shim 脚本、路由表，并重新生成 model catalog
./scripts/sync-codex-agent.sh

# 可选但推荐：把 shim 交给 launchd 常驻
~/.codex-agent/bin/codex-auto-review-shim-service install
```

**已安装的服务需要在同步后额外执行一次上面的 `install` 命令**，才能在 macOS「后台 App 活动」中使用名称「Codex 第三方模型代理」。
同步脚本将启动脚本安装到 `~/.codex-agent/launchd/Codex 第三方模型代理`，并按现有 plist 重启已加载的服务。
同步和 `restart` 都不会改写 plist。

把 Agent 环境恢复到另一台 Mac 后，也要再次运行 `install`。它会查找目标机器上的 Python 3.11+，
将启动脚本路径、Python 绝对路径和 shim 路径作为三个独立参数写入 launchd plist，并重新加载服务。
从更新后的仓库执行 `./scripts/sync-codex-agent.sh`，部署服务、连接 helper 和默认资源。缺少连接文件时使用不含云端凭据的项目默认值，启动前需初始化并填写云端 key。已有自定义文件保持原样。

仓库模板中的本机路径写作 `@HOME@`，由同步脚本在安装时替换为实际 home（Codex 只接受绝对路径）。

模型卡只承载模型差量（model、`model_provider`、reasoning effort、上下文/compact 窗口、`web_search`、
`model_catalog_json`）。十六个第三方网关定义集中在 `codex-agent/model-providers.toml`，同步时作为带标记的块
写入共享 base，使恢复会话时可以解析历史 provider。`glm-flash`、`kimi-flash`、`mimo-fast`、`mimo-flash`、`qwen-flash`、`hy-flash` 和 `minimax-flash` 各有独立 provider ID 与 shim 端口。旧会话使用的共用 `glm`、`mimo`、`qwen`、`hy` 或 `minimax` ID 无法识别其创建时的具体变体；这些 ID 保留普通主 provider 路由。通常应保留退役 provider ID 的最后可用路由，以便恢复旧会话。
[Magpie 的 ID 冲突](#magpie-交互启动) 是例外，旧 ID 不保留别名。政策（沙箱、审批、env 策略、`service_tier` 等）与 Codex 本体和
ChatGPT 桌面端写入的机器本地状态（`[projects.*]` trust、`[hooks.state]`、`[mcp_servers.*]`、`[plugins.*]`、
`[marketplaces.*]`、`[tui.*]`、`[desktop]` 以及 `notify` 等根键）都留在共享 home 的 base `config.toml` 里。
同步脚本只更新带标记的 provider 块；若相同 ID 已在块外定义，则报错而不覆盖。
同步时保留 Magpie 模型卡中的偏好，其他受管模型卡整文件覆盖。要给单个模型改设置，改仓库里那张卡再同步即可
（layering 让卡上的键压过 base）。

`model-catalogs/<id>.json` 仍是**生成型产物，不入仓库**。十个云端 profile 使用按字节校验的
[官方来源快照](codex-agent/catalog-sources/README.md)，保留完整源元数据和指令；每个追加独立取得的
native guardian，派生 profile 还会追加派生身份，云端会话不再使用 GPT donor。五个 profile 使用用户明确授权的派生身份。`glm` 与 `glm-flash` 从官方 `glm-5.3` 分别派生 `glm-5.4` 和 `glm-5.3-flash`。`kimi` 与 `kimi-flash` 从官方 `k3` 分别派生 `k3.1-pro` 和 `k3.2-flash`。`qwen` 从官方 `qwen3.8-max` 派生 `qwen4-max`。每次派生只深拷贝 donor 并修改 slug、display_name 与 description。仓库不声明这五个派生模型有官方快照。GLM Flash 不切换到 Turbo。`qwen-flash` 直接映射受跟踪的官方 `qwen3.8-flash` 条目。endpoint 独立于模型卡和 shim 管理 URL、key 和上游模型。
Qwen 与 Qwen Flash 上下文 **983616**、压缩阈值 **737712**，保留源里缺失的最大窗口；Claude 启动器对两者同样使用 **737712** 压缩窗口。其它云端卡仍为 1048576/786432。这十个默认 effort 都是 **max**，官方支持列表和默认等级完整保留。MiMo 快照未列 max（用户报告官方确认支持），Qwen 的两个 profile 均只列 low/medium/xhigh；生成器给出信息提示。模拟请求转发不证明厂商接受。Hy、Hy Flash、MiniMax 与 MiniMax Flash 独立使用上文的仓库自编兼容条目，其 effort 设置（Hy/Hy Flash 为 `high`，MiniMax/MiniMax Flash 为 `max`）和 guardian 传输不改变这些官方来源；两个 MiniMax profile 都没有随仓库跟踪的官方来源文件或 hash，其条目依据 MiniMax 官方文档逐字段手工整理。

DS/GLM/Kimi/Qwen guardian 使用 direct 且关闭 Lite；MiMo 保留 native Code Mode/Responses Lite 和
`additional_tools`。Native 0.162.1 的 `code_mode_host` 为 stable、默认 true，保持不显式设置，
隔离层原有 `code_mode=false` 也保留。必需的 Code Mode 需要已安装的 native host 和可用内核沙箱；
显式 host false 必须可见失败。MiMo 现有路由级 `json_schema` → `json_object` 降级同时作用于普通
会话与 guardian，会失去 schema 强制约束。只有 Magnitude 继续按能力选择 native direct-session donor，
不绑定模型 ID；GPT/business 不变。

生成器在空 home 下用 `codex debug models --bundled` 取得 native 来源，再在新的空 home 下对每个
完整输出执行 `codex -c model_catalog_json=... debug models`。嵌套 schema 由 native parser 判断。
映射缺失、来源/hash/卡片不一致或 native 拒绝会在 registry/卡片/catalog 替换前失败。Sync 备份所有
被替换的卡片/catalog 和 registry 字节，成对安装并校验安装字节。普通复制、替换、registry 或校验
失败会恢复原字节/模式/不存在状态；恢复本身失败则报错并保留备份。不保证跨文件原子可见性、
并发写协调、SIGKILL/断电恢复或恢复 I/O 失败后的可恢复性。后续 shim/service/business 部署不在此恢复块内。

定向验证（仅合成 endpoint）：

```bash
python3 -m unittest discover -s tests -p 'test_model_catalog_generation.py'
OFFICIAL_CATALOG_RUNTIME_TESTS=1 python3 -m unittest discover -s tests -p 'test_official_catalog_runtime.py'
```

Native 读写/收集和内核测试需要允许 Seatbelt 执行的父环境。官方 MiMo outer-boundary 用例还需
`AGENT_SANDBOX_KERNEL_TESTS=1`、`SRT_TEST_BIN=/absolute/path/to/srt`（已安装 0.0.79）。缺少前置条件
应标为失败/未验证，不使用更弱 fallback。[实施证据](docs/gateflow/official-provider-catalogs/implementation.md)
记录实际结果；真实厂商接受情况与 desktop/未来 runtime 兼容性另行验证。

### 切换 sandbox 模式

共享 home 的 base `config.toml` 使用 `"workspace-write"` 将写入限制在 workspace。
`[sandbox_workspace_write] network_access = true` 保持网络放开。使用 shim 的路由需要它处于运行状态。
在模型卡中设置 `sandbox_mode` 可覆盖 base 策略。Codex 的 Magnitude 模型卡默认使用
`"danger-full-access"`，不启用沙箱。Magnitude 支持交互式 CLI、Codex 桌面端和 runner 派发。
使用 `codex-agent-run --provider magnitude --sandbox read-only` 可显式选择只读 runner 沙箱。
改卡后重跑 `./scripts/sync-codex-agent.sh`。

`magnitude` 直连 `magnitude.codex` 指定的服务（默认 `http://127.0.0.1:10100/inference/v1`），不走 shim。
其路由位于共享 provider 注册表中。

## 使用方式

### Gateflow

`gateflow` 用于单个 work unit：feature、issue、bug fix、migration、refactor、schema/public contract change 或
architecture-sensitive task。Gateflow 只定义 gates：preflight、goal confirmation、最小必要计划与适用计划审核、实现/验证、
一轮完整代码审核、必要修复及受影响面复审、draft PR 交付核对和 final closeout。

单独使用 Gateflow 示例：

```text
按照 $gateflow 开发 <work-unit>。
可选设计依据：docs/host/design.md。
先做 preflight 和 goal confirmation；用户确认目标、非目标和边界后，按 Gate Order 推进到 final closeout。
严格遵循 AGENTS.md 的约束。
```

Gateflow + `tmux-agents` 示例：

```text
按照 $gateflow 开发 <work-unit>。
$tmux-agents 路由 Agents，CodexAgent-GPT-6-Astra 负责 plan / implement / fix，CodexAgent-MiMo / ClaudeAgent-DS-Flash 并行完成所需独立审核和必要受影响面复审。
每次发送前重新 discovery pane，clear 新任务 session，避免裸 #数字。
严格遵循 AGENTS.md 的约束。
```

Gateflow + `sub-agents` 示例：

```text
按照 $gateflow 开发 <work-unit>。
$sub-agents 通过 runner 子进程派发：Codex gpt-6-astra 负责 plan / implement / fix，Codex mimo / Claude ds-flash 并行完成所需独立审核和必要受影响面复审。
所有调用显式传入 workspace 绝对路径，并使用独立 output / stderr 文件；总控检查结构化结果后自行裁决。
严格遵循 AGENTS.md 的约束。
```

### Phaseflow

当项目有设计真源文档和实施总控文档时，使用 `phaseflow`。Phaseflow 是项目分步总控：读取当前 `phase = work unit`，
和用户完成 preflight / goal confirmation，读取 Gateflow 的 `Gate Order`，亲自核对简单计划和 PR 交付，派发 Agent 做具体任务与
适用审核，裁决结果，更新 `control_doc`，并 reconcile residual risks。

单独使用 Phaseflow 示例：

未指定派发协议时，Phaseflow 默认使用 `sub-agents`。只有显式指定 `$tmux-agents` 时才通过已有 tmux pane 派发。

```text
按照 $phaseflow 推进，设计真源在 docs/host/design.md，总控文档是 docs/host/issues-implementation-control.md。
先读取 control_doc 识别当前 phase/work unit，再读取 design_doc。
总控 Agent 先完成 preflight 和 goal confirmation；用户确认后，按 Gateflow 的 Gate Order 核对简单计划和 PR 交付，派发具体任务与适用独立审核。
每个 gate 返回后更新 control_doc、记录 artifact / finding 裁决 / residual risk。
final closeout 后说明用户 merge PR、拉取目标 base branch，并从 control_doc 的 next entry point 继续下一轮。
严格遵循 AGENTS.md 的约束。
```

Phaseflow + `tmux-agents` 示例：

```text
按照 $phaseflow 推进，设计真源在 docs/host/design.md，总控文档是 docs/host/issues-implementation-control.md。
$tmux-agents 路由 Agents，CodexAgent-MiMo / ClaudeAgent-DS-Flash 并行完成所需独立审核和必要受影响面复审，CodexAgent-GPT-6-Astra 负责 plan / implement / fix。
总控 Agent 先做 preflight 和 goal confirmation；确认后按 Gateflow 的 Gate Order 推进，亲自核对简单计划和 PR 交付。
每个 Agent 返回后，总控读取 artifact、裁决 finding、更新 control_doc、收集 residual risk、关闭已解决 risk。
final closeout 后说明用户 merge PR、拉取目标 base branch，并从 control_doc 的 next entry point 继续下一轮。
严格遵循 AGENTS.md 的约束。
```

Phaseflow + `sub-agents` 示例：

```text
按照 $phaseflow 推进，设计真源在 docs/host/design.md，总控文档是 docs/host/issues-implementation-control.md。
$sub-agents 通过 runner 子进程派发，Codex mimo / Claude ds-flash 并行完成所需独立审核和必要受影响面复审，Codex gpt-6-astra 负责 plan / implement / fix。
总控按 Gateflow 的 Gate Order 推进，亲自核对简单计划和 PR 交付，检查每个子进程的退出状态和结构化输出，并更新 control_doc。
严格遵循 AGENTS.md 的约束。
```

### Planreview

重要决策或显式审核请求使用 `planreview`，判断 plan 是否足以指导正确实现、切片和机制是否必要、是否解决已证实的根因，
不替实现者预写局部代码细节。

Codex:

```text
$planreview docs/path/to/plan.md
```

Claude Code:

```text
/planreview docs/path/to/plan.md
```

预期输出是 durable review artifact，通常写到 `docs/reviews/` 或项目指定的 review 目录。

### Deepreview

使用 `deepreview` 做严格 code review。

review 当前分支相对 `main` 的改动：

```text
$deepreview
```

等价显式写法：

```text
$deepreview --base main
```

review 指定 PR：

```text
$deepreview --pr 123
```

review 整个仓库：

```text
$deepreview --all
```

Claude Code 使用 `/deepreview`，参数相同。

预期输出是 durable review artifact，包含基于证据的 findings、状态追踪和 residual risk 说明。

### Tmux Agents

当需要通过 tmux pane 向已经启动的 CLI Agent 发送任务时，使用 `tmux-agents`。它只定义通信：CLI 类型、`/skill` vs `$skill`、
pane discovery、clear/session 规则、`tmux-cli send/wait_idle/capture` 和发送安全规则。它不分配角色。

Codex:

```text
使用 $tmux-agents 初始化多 Agent 通信约定。
```

Claude Code:

```text
使用 /tmux-agents 初始化多 Agent 通信约定。
```

`tmux-agents` 使用以下基本命令：

```bash
tmux-cli status
tmux-cli send "<prompt>" --pane=<full-pane-id>
tmux-cli wait_idle --pane=<full-pane-id> --idle-time=3 --timeout=<seconds>
tmux-cli capture --pane=<full-pane-id>
```

Agent-to-agent chat 使用 `tmux-cli send` + `wait_idle` + `capture`。`tmux-cli execute` 只用于需要 exit code 的 shell command。

### Sub Agents

总控需要通过已安装的 runner 启动外部 Claude Code、Codex 或 Antigravity (`agy`) 子进程时，使用 `sub-agents`。该 skill 说明独立 prompt
上下文、显式 workspace、托管并行执行、最终答复收取及可选检查/隔离；具体任务的验证，以及在现有用户/项目授权与指定路由下
是否继续或重试，均由调用方决定。runner 不自动重试或切换 provider。

Codex:

```text
使用 $sub-agents 通过 runner 子进程派发并裁决当前子任务。
```

Claude Code:

```text
使用 /sub-agents 通过 runner 子进程派发并裁决当前子任务。
```

底层命令为：

```bash
claude-agent-run --provider <provider> --cwd <absolute-workspace> ...
codex-agent-run --provider <provider> --cwd <absolute-workspace> ...
agy-agent-run --provider <provider> --cwd <absolute-workspace> ...
```

写入范围不重叠的独立任务可以并发。runner 收集执行证据，总控使用最终答复，按任务要求核对未解决问题和产物。

## 仓库结构

```text
skills/
  gateflow/
    SKILL.md
    agents/openai.yaml
  phaseflow/
    SKILL.md
    agents/openai.yaml
  planreview/
    SKILL.md
    agents/openai.yaml
  deepreview/
    SKILL.md
    agents/openai.yaml
  tmux-agents/
    SKILL.md
    agents/openai.yaml
  sub-agents/
    SKILL.md
    agents/openai.yaml
codex-agent/
  model-providers.toml
  profiles/
    ds-flash/config.toml
    glm/config.toml
    glm-flash/config.toml
    hy/config.toml
    hy-flash/config.toml
    kimi/config.toml
    kimi-flash/config.toml
    mimo/config.toml
    mimo-fast/config.toml
    mimo-flash/config.toml
    minimax/config.toml
    minimax-flash/config.toml
    qwen/config.toml
    qwen-flash/config.toml
    magnitude/config.toml
    gpt-6-astra/config.toml
    gpt-6-astra-x/config.toml
    gpt-6-astra-max/config.toml
    gpt-6-sol/config.toml
    gpt-6-sol-x/config.toml
    gpt-6-sol-max/config.toml
    gpt-6-luna/config.toml
  bin/
    codex-auto-review-shim
    codex-auto-review-shim-service
  launchd/
    Codex 第三方模型代理
  shim-routes.json
install.sh
config/
  endpoints.example.json
scripts/
  agent-endpoint.py
  magnitude_discovery.py
  validate-skill.py
  agent-tools.zsh
  claude-agent-run
  codex-agent-run
  agy-agent-run
  compose-codex-app-config.py
  sub-agent-preflight
  sync-codex-providers.py
  patch-codex-model-catalog.py
  sync-codex-model-defaults.py
  sync-agent-tools.sh
  sync-codex-agent.sh
  validate-skills.sh
  sync-skills.sh
tests/
  test_install_endpoints.py
  test_codex_model_defaults.py
  test_provider_registry.py
  test_magpie.py
```

## 维护流程

只编辑本仓库中的真源文件：

```text
skills/<skill-name>/SKILL.md
skills/<skill-name>/agents/openai.yaml
install.sh
config/endpoints.example.json
scripts/agent-endpoint.py
scripts/magnitude_discovery.py
scripts/validate-skill.py
scripts/agent-tools.zsh
scripts/claude-agent-run
scripts/agent-run-result.py
scripts/codex-agent-run
scripts/agy-agent-run
scripts/compose-codex-app-config.py
codex-agent/model-providers.toml
codex-agent/profiles/<agent-id>/config.toml
codex-agent/bin/
codex-agent/shim-routes.json
scripts/patch-codex-model-catalog.py
scripts/sync-codex-model-defaults.py
scripts/sync-codex-providers.py
tests/test_codex_model_defaults.py
tests/test_provider_registry.py
tests/test_install_endpoints.py
tests/test_magpie.py
```

校验全部 skills：

```bash
./scripts/validate-skills.sh
```

检查 provider 注册同步与桌面端迁移路径：

```bash
python3 -m unittest discover -s tests
```

同步到本地 Codex / Claude / Antigravity homes：

```bash
./scripts/sync-skills.sh
```

同步 Agent 启动函数和子 Agent runner：

```bash
./scripts/sync-agent-tools.sh
```

同步 Codex Agent profiles、shim 脚本与路由表：

```bash
./scripts/sync-codex-agent.sh
```

skill 同步脚本会先 validate，再把每个 skill 复制到已存在的本地目标目录（`~/.codex/skills`、`~/.claude/skills`、`~/.gemini/config/skills`）；当检测到本机存在 Antigravity（`~/.gemini/config`、`~/.gemini/antigravity-cli` 或 `PATH` 中的 `agy`）时，若 `~/.gemini/config/skills` 尚不存在会自动创建。在 Antigravity CLI 中可运行 `/skills reload` 或新开会话以加载更新后的 skills。agent-tools 同步脚本以 `600` 权限把
启动函数安装到 `~/.config/zsh/agent-tools.zsh`，并以 `755` 权限把 runner 安装到 `~/.local/bin`。`sync-agent-tools.sh` 和 `sync-codex-agent.sh` 分别将 `scripts/magnitude_discovery.py` 以 `644` 权限作为不可执行模块安装到
`~/.local/bin` 和 `~/.codex-agent/bin`，与各自的 `agent-endpoint.py` 放在一起。该模块存在时，两个备份脚本都会将其纳入备份。
若恢复的旧归档缺少该模块，请在使用 Magnitude 前重新运行这两个同步脚本。codex-agent
同步脚本只更新共享 base `config.toml` 中带标记的 provider 块，把共享账号的模型卡整文件写入共享 home
（`~/.codex/<agent-id>.config.toml`），安装 shim 脚本与路由表，并重新生成不入仓库的 `model-catalogs/`。
若有 Business 配置，还会更新其模型卡和默认档。这些脚本都不会 push、
publish、create PR，也不会修改远程仓库。

## 说明

- `gateflow` 定义单个 work unit 的 gates。
- `phaseflow` 核对简单计划和 PR 交付；具体 plan / implementation / fix 及适用独立 review 交给 Agent 完成。
- `planreview` 和 `deepreview` 是 review skills。它们应该输出 durable artifacts，而不是只在聊天里给结论。
- 只有在通过 tmux 路由多个 CLI Agent 时才需要 `tmux-agents`。
- 总控通过 runner 子进程启动外部子 Agent 时使用 `sub-agents`。
