# Closeout: minimax provider + endpoints 解析健壮化

日期：2026-12-07。分支 `feat/minimax-provider` → `main`。
Draft PR: https://github.com/noho/code-is-cheap/pull/75 （用户手动合并）

## 改动内容

A. **minimax provider（MiniMax-M4）**接入 `claude-agent-run` / `codex-agent-run`：
registry（`model-providers.toml`）、shim 路由 8797（仅 `agent_message_fix`，同 hy 最小组合）、
Codex profile 卡（`MiniMax-M4`，context 524288，effort max，仓库自编 catalog：
reasoning low/medium/high/xhigh/max、**无 none 档位**、`supports_reasoning_summaries=true`）、
launcher（`minimax_claude`/`minimax_codex`/`minimax_codex_app`，Claude compact window **524288**）、
endpoints factory（codex `https://api.minimax.cn/v1`+`MiniMax-M4`；claude
`https://api.minimax.cn/anthropic`+`MiniMax-M4[1m]`）、SKILL/README 双语、provider 契约测试。

B. **`scripts/agent-endpoint.py` 解析健壮化**：private endpoints.json 中 factory 未知的
provider/runtime 名在 `default`/`override` 两段一致**跳过**，不再一条未知条目打挂全部路由
（2026-12-07 事故根因）。tuple/值校验、文件级校验（合法 JSON、无重复字段、mode 600/属主）、
factory 根严格校验保持不变。

## 验证记录

- 最终树全量 `python3 -m pytest tests/`：**352 passed, 28 skipped, 986 subtests passed**。
- `./scripts/validate-skills.sh`：6 个 skill 全部通过。
- `zsh -n` / `py_compile` 语法检查、`--list-providers` 唯一性、`codex debug models` catalog 解析均通过。
- ds-flash 评审内做真实 codex-cli 0.174.0 + 合成上游端到端探针（MiniMax-M4 改写、canary/artifact 通过）；
  mimo-flash 评审内 18+ 边界用例实证 B 项跳过语义。

## Review 结论与 finding 状态

两路独立 `$deepreview`（mimo-flash、ds-flash，artifact 在 `docs/reviews/`）。3 项 findings
全部接受并已在本 PR 修复：README 私有连接语义段与新跳过行为矛盾（中）、catalog 来源枚举遗漏
MiniMax（低，双路独立命中）、catalog-sources Profile 表缺 hy 行（低）。代码面零缺陷。
R2 与实现者同为 ds-flash 不同实例的独立性折损，由 R1（mimo-flash）独立同结论补强。

## 剩余风险与归属

| 风险 | 归属 |
| --- | --- |
| shim 路由未对真实 MiniMax 上游做 wire 兼容验收（无凭据）；若上游协议与 hy 假设不符，需按实测补开关 | 用户/运维在首次真实调用后反馈；修复走正常 work unit |
| `default_reasoning_summary` 取 `none`（保守）、`multi_agent_version` 省略（最小能力声明）——如需默认开摘要或多智能体声明另开需求 | 用户决策 |
| opt-in native 套件无 minimax 端到端永久用例（本次仅手工探针） | 后续 work unit 可补 |
| `agent_message_fix` 对 MiniMax 原生 Agent 消息的适配在真实流量前未验证 | 首次真实调用观察 |

## 同步到 live（合并后执行，需用户授权）

在包含本 PR 的检出中按需运行：

```bash
./scripts/sync-skills.sh       # skills/sub-agents/SKILL.md
./scripts/sync-agent-tools.sh  # agent-tools.zsh / runners / agent-endpoint.py
./scripts/sync-codex-agent.sh  # registry / shim routes / profiles / catalogs / shim 服务
```

随后 `source ~/.zshrc`（或新开 shell），重开 Agent 会话。

**一次性操作（合并 + sync 之后）**：向 live `~/.config/agent-tools/endpoints.json` 的 `default`
段补回 `minimax` 条目（codex/claude 双 runtime，`api_key` 留空），再由用户填入订阅 key
（platform.minimax.cn/console/plan）。注：本 PR 后 factory 已认识 minimax，该操作不会再触发
旧故障；即便提前写入也会被跳过而非打挂其他路由。

## 下一入口

用户合并 PR #75 → 执行上述 sync → 补 live minimax 条目并填 key → 真实调用冒烟
（`minimax_claude` / `minimax_codex` 各一发）验证上游 wire 兼容。
