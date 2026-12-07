# Code Review

## Scope

- Mode: current changes（uncommitted workspace changes + untracked files，相对 `main`）
- Branch or PR: `feat/minimax-provider`（`main..HEAD` 无提交；全部改动为未提交工作区改动）
- Base: `main`
- Output file: `docs/reviews/minimax-provider-mimo-flash-review-20261207-124533.md`
- Included scope:
  - `git diff` 全部 18 个修改文件：`README.md`、`README.zh.md`、`codex-agent/catalog-sources/README.md`、`codex-agent/model-providers.toml`、`codex-agent/shim-routes.json`、`config/endpoints.example.json`、`scripts/agent-endpoint.py`、`scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run`、`scripts/patch-codex-model-catalog.py`、`skills/sub-agents/SKILL.md`、6 个 tests 文件；
  - 未跟踪新文件：`codex-agent/profiles/minimax/config.toml`。
- Excluded scope: 未改动的历史文档（`docs/gateflow/`、`docs/work-units/` 等）仅在需要对照时读取，不在 review 范围内。
- Parallel review coverage: 无 subagent（任务明确禁止派发子 Agent）。主 reviewer 独立完成：完整 diff 逐行走读、全部 16 个 provider 枚举文件系统性扫描、`validate_document`/`load_endpoints` 边界行为实证探测、全量测试套件执行、跨文件一致性矩阵核对。

## 验证执行记录

- 全量测试（沙箱内先跑）：7 个失败均为本沙箱禁止本地端口 bind（`PermissionError: Operation not permitted`），非代码缺陷；在允许本地绑定的环境中重跑全部此前失败用例：**6 passed, 2 subtests passed**。
- 全量测试（允许本地绑定）：`python3 -m pytest tests/ -q`（排除 opt-in 的 `test_official_catalog_runtime.py`）→ **351 passed, 13 skipped, 986 subtests passed**，零失败。
- `validate_document`/`load_endpoints` 实证探测（18 个边界用例 + 文件级 6 个用例 + merge 行为）全部符合已决语义，详见下文证据。

## Findings

### 1-未修复-低-README catalog 组成枚举段落未同步 MiniMax

- **入口/函数**: 文档陈述（catalog 生成来源的权威枚举段落），无代码入口。
- **文件(行号)**: `README.md:569-579`（`model-catalogs` 组成段落，含 `README.md:579` "Hy separately uses the repository-authored compatibility entry…"）；`README.zh.md:523-530`（对应中文段落，含 `README.zh.md:530` "Hy 独立使用上文的仓库兼容条目…"）。关联观察：`codex-agent/catalog-sources/README.md:25-35` 的 Profile 表新增了 minimax 行但至今不含 hy 行，使该表范围从"official 八项"静默变为"official 八项 + minimax"，两个仓库自编 profile 在表内/表外处理不一致。
- **输入场景**: 读者（或后续维护者）仅通过 README 的 catalog 组成段落判断"哪些 profile 使用官方快照、哪些使用仓库自编条目"。
- **实际分支**: 该段落在本次改动中未被修改，仍只枚举 "Eight cloud profiles … 官方快照" 与 "Hy separately uses the repository-authored compatibility entry"。
- **预期行为**: 新增第 11 个第三方 profile、且其 catalog 同为仓库自编后，组成枚举应包含 MiniMax（与 `README.md:339` / `README.zh.md:315` 的 minimax 段落、`codex-agent/catalog-sources/README.md:74-91` 的专节保持一致）。
- **实际行为**: 组成段落完全未提及 minimax；紧随其后的 "Qwen uses context 983616 … Other cloud cards retain 1048576/786432. Their eight efforts stay **max**" 在 minimax（524288/393216）存在后对 "Other cloud cards" 的指代产生歧义（虽被前句 "Eight cloud profiles" 限定，单句扫读时易误读）。
- **直接证据**: `git diff` 中 `README.md` / `README.zh.md` 的 hunk 只覆盖 launcher 表、minimax 段落、Token Plan 段落、profile 计数、shim 路由表、managed routes 计数、provider 计数与目录树；`README.md:569-579` 与 `README.zh.md:523-530` 无任何 diff hunk。README 其余枚举点（`:330-331`、`:475`、`:514-521`、`:531`、`:868-871` 及 zh 对应行）均已更新——本段是唯一遗漏的枚举点。
- **影响**: 文档事实性缺口（低危）：权威组成描述读起来仍像"只有 Hy 是自编条目"；不导致任何运行时错误。同一事实（minimax catalog 为仓库自编）已在 `README.md:339` 声明，故不构成虚假陈述，仅构成枚举不完整与段内歧义。
- **建议改法和验证点**: 在 `README.md:579` / `README.zh.md:530` 的 Hy 句后补一句 MiniMax 对应陈述（例如 "MiniMax separately uses its repository-authored compatibility entry (524288 / 393216, max effort) …"），或改为泛化表述同时覆盖两个自编条目；顺带决定 `codex-agent/catalog-sources/README.md` Profile 表是否补 hy 行以统一两个自编 profile 的呈现。验证点：grep 两份 README 确认组成段落同时出现 Hy 与 MiniMax。
- **修复风险（低）**: 纯文档改动，无代码风险。
- **严重程度（低）**:

## Open Questions

- **`multi_agent_version` 能力门控**：仓库自编的 `minimax_session_entry()`（`scripts/patch-codex-model-catalog.py:331-361`）省略了 `multi_agent_version`（hy 自编条目显式为 `v1`，官方 ds/mimo 为 `v2`，glm/kimi/qwen 快照为缺省）。shim 仍为 minimax 启用 `agent_message_fix`（已决最小组合）。若 Codex 以该字段门控 native 多智能体/`agent_message` 产生，则 minimax 会话内 native inter-agent 路径可能不可达，fix 变为"启用但不触发"（无害但与 hy 行为不同）；仓库自身的 sub-agent 流程（独立 runner 进程）不受影响。需证据（Codex 字段语义 / MiniMax 文档是否声明多智能体）才能判定，故不作为 finding。
- **上游 wire 面接受度**：`wire_api = "responses"` + `https://api.minimax.cn/v1` + `MiniMax-M4` / claude 侧 `MiniMax-M4[1m]` 按任务已决事实采纳，未质疑方向；但与 hy（README 记载 2026-11-05 有界 native workflow 证据）不同，本改动不附带任何运行时接受度证据，README 亦未作此声称（诚实）。属证据缺口而非实现缺陷。

## Residual Risk

- **opt-in native 套件无 minimax 专项会话用例**：`tests/test_official_catalog_runtime.py` 的 `PROFILE_IDS` 已含 minimax，因此启用 `OFFICIAL_CATALOG_RUNTIME_TESTS=1` 时：staging 会用真实 `codex` parser 解析 minimax catalog（schema 无效会令全部 native 用例在 staging 失败——强传导覆盖）、每次 fixture 会重写 `[model_providers.minimax]` 并校验 registry/route/连接，但没有 `test_minimax_native_read_write` / guardian 专项用例，minimax 路由无端到端流量证据。默认（未 opt-in）测试完全不触及真实 parser。
- **launcher 函数存在性无单测**：没有测试断言 `source agent-tools.zsh` 后 `minimax_claude` / `minimax_codex` / `minimax_codex_app` 及 `_claude_agent_title`/`_codex_agent_title` 的 minimax 分支存在（hy 同样未覆盖，属既有模式）。函数名拼写错误只会以 runner 的 `launcher function not found` 在使用时暴露。代码侧已人工核对全部存在。
- **B 语义的一个未直接断言的子情形**：未知 provider 下的"字段不全/类型错误"值被跳过而非校验（已决语义的直接推论）——现有新测试断言了未知 provider 的非 dict 形态（`None`/`17`）跳过与已知 provider 的严格校验，但未显式断言"未知 provider + partial fields → 接受且惰性"。实证探测已确认行为正确（见下），建议后续可补一条断言固化。
- **部署顺序**：历史（未同步的）helper 在 private 文档引用 `minimax` 时会按旧行为整体拒绝文件（README `:341` / zh `:317` 已明确记载此迁移 hazard）；须先 `sync-agent-tools.sh` 更新 helper，再在 `endpoints.json` 写入 minimax 条目。同步脚本本身先装 factory（`sync-codex-agent.sh:162-163`）再装 routes（`:164`），顺序正确。
- **并行评审 artifact**：`docs/reviews/minimax-provider-ds-flash-review-20261207-123620.md` 为另一独立评审的产物，本次评审未读取以保持独立性。

## 核对明细（证据摘要）

### A. minimax provider 枚举完整性（16 文件系统扫描）

以 `glm-flash` 为探针枚举全部含 provider 列表的文件，逐一确认：

| 枚举点 | 状态 |
| --- | --- |
| `scripts/claude-agent-run` usage / `--list-providers` / dispatch case | ✅ 三处一致（`local hy minimax`） |
| `scripts/codex-agent-run` usage / `--list-providers` / dispatch case | ✅ 三处一致（`hy minimax local`） |
| `scripts/agent-tools.zsh` title×2、compact window、shim port、`minimax_claude`/`minimax_codex`/`minimax_codex_app` | ✅ 全部存在；compact=524288、port=8797 |
| `codex-agent/model-providers.toml`（11 个第三方网关） | ✅ `[model_providers.minimax]`，`http://127.0.0.1:8797/v1`，responses，无凭据 |
| `codex-agent/shim-routes.json`（10 条 managed route） | ✅ port 8797 / to `MiniMax-M4` / endpoint_id `minimax` / prefix `/v1` / `agent_message_fix:true` 其余 false（与 hy 同最小组合） |
| `codex-agent/profiles/minimax/config.toml` | ✅ 与 hy 卡同构；7 键精确匹配 catalog 合同 |
| `config/endpoints.example.json` | ✅ codex `https://api.minimax.cn/v1`+`MiniMax-M4`；claude `https://api.minimax.cn/anthropic`+`MiniMax-M4[1m]`；key 空 |
| `scripts/patch-codex-model-catalog.py` `DEFAULT_PROFILES`（11）+ `assemble` 分支 | ✅ |
| `skills/sub-agents/SKILL.md` 表 | ✅ 与两个 runner `--list-providers` 顺序一致 |
| `README.md` / `README.zh.md`：launcher 表、minimax 段落、profile 计数 11、路由表 8797、managed routes 计数 10、provider 计数 11、目录树 | ✅ 全部更新；**catalog 组成段落遗漏 → Finding 1** |
| tests：`test_sub_agent_preflight`（真实调用 `--list-providers` 对照）、`test_shim_subagent_delivery`（set+count=10）、`test_official_catalog_runtime`（PROFILE_IDS）、`test_model_catalog_generation`（11/2×11）、`test_provider_registry`（专项合同）、`test_install_endpoints`（工厂连接） | ✅ |
| `scripts/sub-agent-preflight`、`agent-sandbox`、`sync-codex-providers.py`、`sync-codex-agent.sh`（glob `profiles/*/config.toml`）、`compose-codex-app-config.py` | ✅ 动态/通用，无需改动 |
| `tests/test_shim_native_evidence.py:68` profiles 元组 | ✅ 非 provider 枚举（历史 evidence 目录清单），不需加 minimax |

跨文件一致性矩阵：port 8797 = registry path = launcher case = README 表 = 测试断言；`to` = card `model` = factory codex `upstream_model` = catalog slug = `MiniMax-M4`；registry path `/v1` = route `request_prefix` = upstream 拼接（`route_url` 剥前缀后 `https://api.minimax.cn/v1` + `/responses`）；compact 393216 = 524288×75% = 卡值 = catalog 合同期望值；claude compact 524288 = launcher case = 已决事实。端口 8788-8797 唯一无冲突。

### B. endpoints 跳过语义（`scripts/agent-endpoint.py:50-103, 123-155`）

实证探测结果（全部与已决语义一致）：

- **跳过只影响被跳过条目**：未知 provider（valid/partial/非 dict 值，default 与 override 两段）→ 该条目不进入 active、不进 merge；已知条目（`ds-flash.codex`）同时保留并生效；`load_endpoints` 合并后 `ghost`/未知 provider 不存在、其他 provider（`mimo`）逐字节等于 factory、minimax 已知 override 正常覆盖。merge 处 `if provider not in result: continue` 防御注释与实际不变量一致。
- **已知条目严格性未放宽**：bad URL、缺字段、`None` 值、model 含空格、override 云端空 key、local codex 带 key —— 全部仍 `ValueError`；未知 runtime 下的非法值被跳过（惰性，符合已决）。
- **文件级严格性未放宽**：mode 640、损坏 JSON、重复键、目录代替文件、symlink —— 全部仍 `ValueError`；`initialize()` 仍以 0600 写入且新私有文件含 minimax。
- **factory 根（known=None）未回归**：空 provider map、未知 runtime、多余根键仍 raise；`factory_document()` 的 override-空/凭据检查不变。已知事实：factory 根从未校验 provider 枚举（未知 provider + 合法形状的连接在 known=None 下被接受）——此为既有行为，本次改动未触碰该路径。
- **既有测试断言改动保持保护意图**：`test_hy_factory_override_mapping…` 中原 `assertRaises`（old factory 缺 `hy.codex` 的 default 条目）改为返回 `{'default': {'hy': {}}, …}` —— 保护意图从"拒绝文件"迁移到"条目惰性"，与已决语义及 README `:341` 记载一致；`test_backup_selection…` 中 `None`、partial-fields 仍在 raise 列表；factory-root strict 断言（`validate_document(doc)` 单参）原样保留；`invalid` 列表仅移除已转为合法的 `{"default": {"unknown": …}}`。新增 `test_private_unknown_entries_are_inert_and_known_entries_still_apply` 正反例齐备（未知 provider/非 dict 形态跳过 + 已知条目生效 + 其他 provider 不受影响 + 文件字节/权限不变 + `--check` 通过）。

### A. catalog 卡片事实（`scripts/patch-codex-model-catalog.py:331-373`）

对照已决 MiniMax 事实逐项：`supported_reasoning_levels` = low/medium/high/xhigh/max（**无 none**）✅；`default_reasoning_level='max'` ✅；`supports_reasoning_summaries=True` ✅；`context_window=max=524288` ✅；卡 `model_reasoning_effort="max"`、`model_auto_compact_token_limit=393216` ✅；`input_modalities=['text','image']`、`supports_parallel_tool_calls=True`、`apply_patch_tool_type='freeform'`、`shell_type='shell_command'`（官方 ds/glm/kimi 快照均用 `shell_command`，枚举有效）✅；`tool_mode='direct'`、`use_responses_lite=False`、guardian 经 `guardian_entry` 仅改 direct/non-Lite、安全元数据原样保留 ✅。`minimax_catalog` 对卡做**精确字典相等**校验（同 hy 模式），测试中 4 类篡改均触发 `MiniMax runtime contract` 失败 ✅。`official_source`/`session_entry` 被 patch 为抛错证明无官方/原生 donor 借用 ✅。`profile.startswith("mimo")` 逻辑对 `"minimax"` 均为 False（guardian direct 适配正确进入；official-only 的 note 分支不会命中）✅。compact 393216 ≤ 524288×95% 满足 effective window 约束 ✅。

### AGENTS.md / 架构检查

- 工作分支先行 ✅（`feat/minimax-provider`）；本次 review 依任务边界只写 artifact、未派子 Agent、未改产品代码、未 commit/push。
- 无新增跨层穿透或双向依赖：跳过语义单一归属 `agent-endpoint.py`（shim 经 `endpoint_module()` 复用，无第二份实现）；catalog 合同单一归属 `minimax_catalog` + 卡文件。
- 无新增过度耦合：provider 显式枚举是本仓库既有架构（hy 加入时同样触达同一组文件），本改动完整沿用且无遗漏。
- semantic ownership drift：URL/model/key 归 endpoint resolver、wire model 归 factory、逻辑 model 归卡、能力元数据归 catalog、shim 只持 `endpoint_id`——与 hy 既有分层一致，未见漂移。
