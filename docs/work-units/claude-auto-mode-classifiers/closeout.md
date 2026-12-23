# Closeout: Claude auto-mode flash classifiers and flash provider variants

日期：2026-12-23。分支 `fix/claude-auto-mode-classifier-model` → `main`。
Draft PR: https://github.com/noho/code-is-cheap/pull/82 （用户手动合并）

## 改动内容

A. **Claude auto-mode 分类器显式接入**：
- `scripts/agent-endpoint.py` `launch_claude()` 对每个 Claude provider 在 `--settings` 的 `env` 中显式设置 `CLAUDE_CODE_AUTO_MODE_MODEL`，并清除继承环境中的同变量。
- 默认使用本次启动模型（`magnitude` 使用 discovery 选中模型）；当实际生效的 Claude `base_url` 完全相同时，使用对应 flash sibling 的 Claude `upstream_model`：`mimo→mimo-flash`、`glm→glm-flash`、`qwen→qwen-flash`、`hy→hy-flash`、`minimax→minimax-flash`。`mimo-fast`、`ds-flash` 等无 flash sibling 的 provider 使用自身模型。
- 分类器 sibling 查找只读取 `upstream_model`/`base_url`，不读取 sibling key；鉴权始终使用选中 provider 的 key。

B. **新增 flash provider（Claude + Codex 完整接入）**：
- `minimax-flash`：Codex `MiniMax-M3.1-Flash` / Claude `MiniMax-M3.1-Flash[1m]`，shim 端口 8798，仓库编写兼容 catalog（524288/393216，low/medium/high/xhigh/max，默认 max，无 none）。
- `qwen-flash`：Codex `qwen3.8-flash` / Claude `qwen3.8-flash[1m]`，shim 端口 8799，catalog 直接映射受跟踪官方 `qwen3.8-flash` 快照条目（983616/737712）。
- `hy-flash`：Codex/Claude 均为 `hy4-flash`，shim 端口 8800，仓库编写兼容 catalog（1048576/786432，high effort）。
- 同步更新 endpoints factory、profiles、`model-providers.toml`、`shim-routes.json`、`patch-codex-model-catalog.py`、`agent-tools.zsh`、`claude-agent-run`、`codex-agent-run`、`skills/sub-agents/SKILL.md` 与双语文档。

C. **模型升级与 compact window 修正**：
- `glm` 改为 `glm-5.4`（`glm-flash` 保持 `glm-5.3-flash`）；`qwen` 改为 `qwen4-max`（Claude 为 `qwen4-max[1m]`）。catalog 分别从受跟踪官方 `glm-5.3`、`qwen3.8-max` 快照派生身份，不声明存在官方 5.4/4-max 快照。
- `qwen` / `qwen-flash` Claude `CLAUDE_CODE_AUTO_COMPACT_WINDOW` 按官方文档（上下文 1,000,000，thinking 最大输入 983,616）和仓库 983616/737712 约定修正为 `737712`（原为 `786432`）。

D. **文档与流程**：
- README 增加存量安装升级说明（`default.glm`/`default.qwen` 需手动更新或删除后继承 factory 默认值，新增 flash provider 直接启动需 `api_key`，同 endpoint URL 可复用父 provider key）及 sibling/override key 规则。
- `AGENTS.md` review 路由更新为 `mimo` + `ds-flash`，并明确 plan/implement/fix 子 Agent 不得派发嵌套子 Agent/review，不得 commit/push/建 PR。

## 验证记录

- 聚焦测试（沙箱外复跑）：`test_install_endpoints` 54 OK、`test_provider_registry` 16 OK、`test_sub_agent_preflight` 16 OK、`test_model_catalog_generation` 36 OK、`test_magnitude` 39 OK、`test_agent_sandbox` 89 OK（10 skipped）、`test_shim_subagent_delivery` 13 OK、`test_sync_skills` 11 OK；`git diff --check` 通过；`validate-skills.sh` 6/6 通过；`zsh -n` / `bash -n` / `py_compile` 通过。
- Live probe（授权 provider `ds-flash`/`mimo`/`glm`/`qwen`/`hy`）：`glm-5.4`、`glm-5.3-flash`、`qwen4-max`、`qwen3.8-flash`、`mimo-v2.6-flash`、`deepseek-flash`、`hy4`、`hy4-flash` 在对应 Claude/Codex 端点均返回 HTTP 200。`minimax` 未做真实请求，仅本地契约验证。
- 实际生效配置核对：所有 Claude provider 的 `CLAUDE_CODE_AUTO_MODE_MODEL` 映射均符合预期。

## Review 结论与 finding 状态

两路独立 `$deepreview`：`mimo` 和 `ds-flash`（`claude-agent-run`，artifact 在 `docs/reviews/classifier-models-{mimo,ds-flash}-review-20261223.md`）。

- [中] 存量私有 `endpoints.json` 覆盖新 factory `glm-5.4`/`qwen4-max`，需升级说明 → 已在双语文档补充升级步骤和回归测试；两路 re-review 确认解决。
- [低] README 表中 `glm-flash` 仍写 patched catalog → 已统一为 derived catalog；两路 re-review 确认解决。
- Open question：`qwen`/`qwen-flash` Claude compact window 不一致 → 已核对官方文档并修正为 `737712`；两路 re-review 确认解决。
- 两路 re-review 均未发现修复引入的新缺陷。

说明：本轮实现与修复因 `gpt-6-astra` 临时额度耗尽，按用户明确指示改用 `ds-flash`（`codex-agent-run --provider ds-flash`）。

## 剩余风险与归属

| 风险 | 归属 |
| --- | --- |
| `minimax` / `minimax-flash` 未做 live probe；网关对该模型的实际可用性/权限未实测 | 用户/运维在首次真实调用后确认；如不可用需重新评估 |
| 存量私有 `endpoints.json` 仍需手动更新 `default.glm`/`default.qwen` 与新增 flash provider 的 `api_key`；sync 不修改用户文件 | 用户按 README 升级说明执行（本机已完成更新并有备份） |
| `glm-5.4` / `qwen4-max` catalog 元数据由官方 `glm-5.3` / `qwen3.8-max` 快照派生身份，非官方新快照；能力字段可能滞后 | 后续取得官方新快照后另开 work unit 更新 |
| 真实 Claude Code 交互式 auto mode 分类器链路未在部署后做端到端计时验证（模型可用性已 live probe） | sync 后可用 `--permission-mode auto --debug-file` 核实 `classifier_request_started` 的 model |

## 同步到 live（合并后执行，需用户授权）

在包含本 PR 的检出中按需运行：

```bash
./scripts/sync-skills.sh       # skills/sub-agents/SKILL.md
./scripts/sync-agent-tools.sh  # agent-tools.zsh / runners / agent-endpoint.py
./scripts/sync-codex-agent.sh  # registry / shim routes / profiles / catalogs / shim 服务
```

随后 `source ~/.zshrc`（或新开 shell），重开 Agent 会话（Antigravity 中运行 `/skills reload`）。

**一次性操作（合并 + sync 之后）**：存量 `~/.config/agent-tools/endpoints.json` 如仍保存旧模型，请按 README 升级说明更新 `default.glm.{codex,claude}.upstream_model` 为 `glm-5.4`、`default.qwen.codex` 为 `qwen4-max`、`default.qwen.claude` 为 `qwen4-max[1m]`（或删除对应 `default` 条目以继承 factory 默认值），并为直接启动 `minimax-flash`/`qwen-flash`/`hy-flash` 补填 `api_key`（同 endpoint URL 可复用父 provider key）。

## 下一入口

用户合并 PR #82 → 执行上述 sync → 确认私有 `endpoints.json` 升级项 → 使用 `mimo_claude`/`qwen_claude`/`glm_claude` 等做一次 auto mode 冒烟并检查分类器模型（或 `minimax` 首次真实调用）。
