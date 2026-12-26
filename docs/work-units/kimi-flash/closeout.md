# Closeout: kimi 升级 k3.1-pro 与新增 kimi-flash

日期：2026-12-26。分支 `feat/kimi-3-1-pro-kimi-flash` → `main`。
Draft PR: https://github.com/noho/code-is-cheap/pull/83 （用户手动合并）

## 改动内容

A. **kimi 升级到 `k3.1-pro`**（Claude `k3.1-pro[1m]`）：
endpoints factory、profile 卡、shim 路由 8790 `to`、catalog 从官方 `k3` 快照派生身份
（快照字节不变，SHA-256 仍匹配）。

B. **新增完整 provider `kimi-flash`**（`k3.2-flash` / `k3.2-flash[1m]`）：
registry `[model_providers.kimi_flash]`（8801 `/coding/v1`）、shim 路由 8801
（与 kimi 相同的 `agent_message_fix` + `native_agent_request_flatten` +
`native_agent_response_restore` flags）、profile 卡（max effort，1048576/786432）、
catalog 从官方 `k3` 派生、launcher（Claude/Codex/app，compact 786432，端口 8801）、
两个 runner 列表与 dispatch、`skills/sub-agents/SKILL.md`、双语 README 与
catalog-sources README、全部相关测试。

C. **kimi 分类器接入 flash**：`AUTO_MODE_FLASH_SIBLINGS` 增加 `kimi → kimi-flash`
（精确 base_url 匹配、回退自身模型、不读 sibling key）。

D. **AGENTS.md 路由更新**（用户明确指示）：
plan/implement/fix 走 `gpt-6-astra`（`codex-agent-run`），不可用时以 `ds-flash`
（Codex runtime）备份；双独立 deepreview 走 `business` + `kimi-flash`
（`codex-agent-run`），单 reviewer 失败才允许 `ds-flash` 备份，双失败暂停询问用户。

E. **升级与遗留说明**：存量 `endpoints.json` 需手工更新 `default.kimi`
（`kimi-k3` → `k3.1-pro`、`kimi-k3[1m]` → `k3.1-pro[1m]`）或删除继承 factory 默认值；
旧 `k3` 会话裸 `codex resume` 继续使用 `k3`（shim 不再改写，按用户决定不加 legacy 别名，
不考虑兼容性；`k3` 官方即将下线），切换到 `k3.1-pro` 用 `kimi_codex resume <id>` 或新会话。

## 验证记录

- 聚焦测试（沙箱外复跑）：`test_install_endpoints` 54、`test_model_catalog_generation` 36、
  `test_provider_registry` 16、`test_sub_agent_preflight` 16、`test_shim_subagent_delivery` 13、
  `test_shim_native_namespace` 37、`test_sync_skills` 11 全部 OK；`validate-skills.sh` 6/6；
  `git diff --check` 通过；真实 `codex debug models` 解析全部 15 个组装 catalog 通过。
- Live probe（api.kimi.com，最小请求）：`k3.1-pro` 与 `k3.2-flash` 在 Claude `/v1/messages`
  和 Codex `/responses` 均返回 PONG；遗留 `k3`/`kimi-k3`/`k3-256k` 截至 2026-12-26 仍返回 200。
- 私有 `~/.config/agent-tools/endpoints.json` 已更新（kimi 新模型 + kimi-flash 连接复用
  kimi key），备份 `endpoints.json.bak-20261226T084954`。

## Review 结论与 finding 状态

两路独立 deepreview：`minimax` 与 `ds-flash`（`claude-agent-run`，本任务按用户指示
临时替代无额度的 `mimo`；artifact 在 `docs/reviews/kimi-flash-{minimax,ds-flash}-review-20261226.md`）。

- [中] 旧 `k3` 在路由 `to` 改为 `k3.1-pro` 后不再被 shim 改写（minimax）→ 用户决定
  不考虑兼容性、不加 legacy 别名，按 document-only 修复；两路复审确认关闭。
- [低] 生成器 docstring 只列 GLM/Qwen 派生（双方一致）→ 已改为按 `OFFICIAL` 引用；
  两路复审确认解决。
- ds-flash open question：`AGENTS.md` 双 reviewer 失败时字面允许双 `ds-flash` → 已收紧
  为仅单 reviewer 失败可备份、双失败暂停询问；复审确认解决。
- 两路复审均未发现修复引入的新缺陷。

说明：实现与修复由 `gpt-6-astra`（`codex-agent-run`）完成；review 路由中 `mimo`
无额度，本任务按用户指示使用 `minimax` 替代。

## 剩余风险与归属

| 风险 | 归属 |
| --- | --- |
| `k3` 官方即将下线：旧 `k3` 会话裸 `codex resume` 会在 k3 下线后失败（不加 shim 别名是用户决定）；切换路径已写入升级说明 | 用户按说明经 `kimi_codex resume` 或新会话迁移 |
| 未更新的存量 `endpoints.json` 中 `default.kimi` 会遮蔽新 factory 模型（shim 会把 `k3.1-pro` 改写回旧上游 `kimi-k3`） | 用户按 README 升级说明手工更新或删除 `default.kimi` |
| `kimi_codex resume -p kimi` 依赖 Codex resume 采用卡片模型的既有契约，未做端到端实测 | 首次真实 resume 时观察 |
| `kimi-flash` 的 native namespace flatten/restore 复用 kimi 的 flags，未做真实流量验证（probe 已验证模型可用性） | 首次真实 Codex 多 Agent 调用时观察 |
| `business` review 路由依赖 Business home 登录与同步部署完成 | 用户执行 sync 后生效 |

## 同步到 live（合并后执行，需用户授权）

在包含本 PR 的检出中按需运行：

```bash
./scripts/sync-skills.sh       # skills/sub-agents/SKILL.md
./scripts/sync-agent-tools.sh  # agent-tools.zsh / runners / agent-endpoint.py
./scripts/sync-codex-agent.sh  # registry / shim routes 8801 / profiles / catalogs / shim 服务
```

随后 `source ~/.zshrc`（或新开 shell），重开 Agent 会话（Antigravity 中运行
`/skills reload`）。存量 `~/.config/agent-tools/endpoints.json` 若仍是旧模型，
请按 README 升级说明更新 `default.kimi` 或删除该条目。

## 下一入口

用户合并 PR #83 → 执行上述 sync → 确认私有 `endpoints.json` → 可选：
`kimi_claude` / `kimi-flash_claude` 与 `codex-agent-run --provider kimi-flash` 冒烟。
