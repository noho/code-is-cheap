# Code Review

## Scope

- Mode: current changes（全部未提交工作区改动 + 未跟踪新文件，相对 `main`）
- Reviewer: minimax（独立审核员；未查看 `docs/reviews/` 下其他并行/历史 review artifact，未派发 subagent，未修改源码，未 stage/commit/push，未做任何网络/API 调用，未操作 live）
- Branch or PR: `feat/kimi-3-1-pro-kimi-flash`（`main..HEAD` 无提交，HEAD 即 base）
- Base: `main` = `835b45faf4ea95d7c1ee0b1cfd2efc4e97df97e1`（merged PR #82）
- HEAD: `835b45faf4ea95d7c1ee0b1cfd2efc4e97df97e1`
- Review time: 2026-12-26 09:16:12 本机时钟（`date +%Y%m%d-%H%M%S`）
- Output file: `docs/reviews/kimi-flash-minimax-review-20261226.md`（路径由用户指定，覆盖 skill 的 timestamp 命名）
- Included scope:
  - `git status --short` 的 21 个修改文件：`AGENTS.md`、`README.md`、`README.zh.md`、`codex-agent/catalog-sources/README.md`、`codex-agent/model-providers.toml`、`codex-agent/profiles/kimi/config.toml`、`codex-agent/shim-routes.json`、`config/endpoints.example.json`、`scripts/agent-endpoint.py`、`scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run`、`scripts/patch-codex-model-catalog.py`、`skills/sub-agents/SKILL.md`、`tests/test_install_endpoints.py`、`tests/test_model_catalog_generation.py`、`tests/test_official_catalog_runtime.py`、`tests/test_provider_registry.py`、`tests/test_shim_native_namespace.py`、`tests/test_shim_subagent_delivery.py`、`tests/test_sub_agent_preflight.py`；
  - 1 个未跟踪新文件：`codex-agent/profiles/kimi-flash/config.toml`；
  - 沿真实调用链走读的未改动文件：`codex-agent/bin/codex-auto-review-shim`、`codex-agent/bin/codex-auto-review-shim-service`、`codex-agent/catalog-sources/kimi-model-catalogs.json`、`scripts/sync-codex-agent.sh`、`scripts/sync-codex-providers.py`、`scripts/sync-codex-model-defaults.py`、`scripts/sync-agent-tools.sh`、`scripts/compose-codex-app-config.py`、`scripts/sub-agent-preflight`、`scripts/repair-codex-reasoning-history.py`、`install.sh`、`skills/*/SKILL.md`（provider 名扫描）。
- Excluded scope: 其他 review artifact（为保持独立性未读取）；live 环境与任何上游 API 探测；未改动文件的全量走读（`tests/test_agent_sandbox.py`、`tests/test_magnitude.py`、`scripts/agent-sandbox` 等与本次 provider 变更无交叉的面）。
- Parallel review coverage: 无（按指令未派发 subagent；本审核员独立完成 diff 逐行走读、跨文件一致性核对、无 socket 的 in-process 链路实测，以及分支与 `main` 副本的测试套件对照运行）。
- 变更意图（对照实现）：`kimi` 升级为 `k3.1-pro`（Claude `k3.1-pro[1m]`），新增完整 `kimi-flash` provider（`k3.2-flash` / `k3.2-flash[1m]`），两者 catalog 身份均从官方 `k3` 快照派生；`kimi` 加入 auto-mode flash sibling；`AGENTS.md` 调整 workflow 路由。实现与意图逐项对应（见"验证记录"）；唯一的行为性偏差是 Finding 1。

## Findings

### 1-未修复-中-kimi 路由 `to` 从 `k3` 改为 `k3.1-pro` 后，存量 `k3` 请求不再被 shim 改写，升级说明未覆盖

- **入口/函数**: `codex-auto-review-shim` 的 `Handler._handle()` → `_swap()`（kimi 路由 `127.0.0.1:8790`）。触发者：不带 `-p` 的 `codex resume <session-id>`（README 记录其会恢复会话上次选中的模型），或仍保留在 kimi catalog 中的 `k3` 条目被选中。
- **文件(行号)**: `codex-agent/shim-routes.json:31`（`"to": "k3.1-pro"`，base 为 `"k3"`）；`codex-agent/bin/codex-auto-review-shim:656-657`（`target = selected["upstream_model"]`、`source = route["to"]`）、`:674`（`_swap(transformed, source, target)`）、`:121-132`（`_swap` 仅当 `doc["model"] == src` 才改写）；`config/endpoints.example.json:42`（工厂 wire `k3.1-pro`，base 为 `kimi-k3`）；`scripts/patch-codex-model-catalog.py:50`（`("kimi", "k3", "k3.1-pro")`，donor `k3` 仍保留在输出中）；`codex-agent/catalog-sources/kimi-model-catalogs.json:4,14`（`k3`，`visibility: list`）；`README.md:158`（升级说明只覆盖私有 `default.kimi` 的 `upstream_model`）。
- **输入场景**: 升级前记录的 Kimi 会话（`turn_context.model = "k3"`，provider `kimi`）在升级后以不带 `-p` 的 `codex resume` 恢复。README.md:559-561 明确记录 plain resume "can restore the session's last selected model"，README.md:673 记录会话会携带其 provider ID（否则保留退役 provider ID 的路由没有意义）。请求到达 8790，`body.model == "k3"`。
- **实际分支**: `guardian = (request_model == "codex-auto-review")` 为 false → `source = route["to"] = "k3.1-pro"` → `_swap(body, "k3.1-pro", <upstream>)` 中 `doc.get("model") != src`（`:127`）→ 返回 `(body, "none")`，body 原样转发。
- **预期行为**: 存量逻辑 id 要么继续映射到用户配置的上游模型（升级前行为），要么在升级说明中明确写出 `k3` 不再被改写以及旧会话如何恢复。
- **实际行为**: `model: "k3"` 原样发往 `https://api.kimi.com/coding/v1`。升级前同一请求被改写为 `selected["upstream_model"]`（工厂 `kimi-k3`，或用户私有值）。
- **直接证据**:
  - in-process 实测（私有 `default.kimi.codex.upstream_model = "kimi-k3"`，仓库 routes）：`sent='k3.1-pro' -> how=json wire='kimi-k3'`、`sent='codex-auto-review' -> how=json wire='kimi-k3'`、`sent='k3' -> how=none wire='k3'`。
  - base 行为：`git show main:codex-agent/shim-routes.json` 中 8790 路由 `"to": "k3"`；`git show main:config/endpoints.example.json` 中 `kimi.codex.upstream_model = "kimi-k3"`。
  - 派生后 kimi catalog 的 slugs 为 `[k3, k3-256k, k3.1-pro, codex-auto-review]`，`k3` 原样保留且 `visibility: list`。
- **影响**: 条件性用户可见失败。若网关不接受 `k3`（本仓库此前唯一已知的工厂 wire id 是 `kimi-k3`，与逻辑 slug 不同），恢复的旧会话以上游模型错误失败；若网关接受 `k3`，旧会话静默继续使用旧模型而不是用户配置的上游模型。GLM/Qwen 的同类升级没有这个分歧：它们的旧 wire id 就等于 donor slug（`glm-5.3`、`qwen3.8-max`），透传的是官方上游模型；Kimi 的 `k3` 从未作为 wire id 被本仓库使用过。影响面限于存量会话的 plain resume 与对 `k3` 条目的主动选择；经 `kimi_codex resume`（`-p kimi`）的新会话使用卡上的 `k3.1-pro`，不受影响。升级说明（README.md:158、README.zh.md:149）只提到私有 `default.kimi` 的 `upstream_model`，未提到这一逻辑 id 变化。
- **建议改法和验证点**:
  1. 用一次极小的 status 调用确认 `api.kimi.com/coding/v1` 是否接受 `k3`（同时确认 `k3.1-pro` / `k3.2-flash`）。
  2. 若不接受：为 kimi 路由在 shim 保留 legacy 别名（`k3` → `selected["upstream_model"]`），或在 README / README.zh 升级说明写明旧 `k3` 会话必须经 `kimi_codex resume` 或 `--model k3.1-pro` 恢复、`k3` 不再被改写。
  3. 若接受：在升级说明写明旧会话将继续使用 `k3`。
  4. 为所选行为补一条不依赖网络的测试（`_swap` / `load_routes` 级）。
- **修复风险（低/中/高）**: 低（文档）；中（shim 别名，需保持 guardian 判定与 native 两阶段不受影响）
- **严重程度（低/中/高/严重）**: 中

### 2-未修复-低-`patch-codex-model-catalog.py` 模块 docstring 仍只声明 GLM/Qwen 派生授权

- **入口/函数**: `scripts/patch-codex-model-catalog.py` 模块 docstring（策略声明，无执行路径）。
- **文件(行号)**: `scripts/patch-codex-model-catalog.py:5`（"Only the user-authorized GLM and Qwen identity derivations ..."）；对照 `:50-51`（新增 `kimi` / `kimi-flash` 两个派生）与 `codex-agent/catalog-sources/README.md:44`（"GLM, Kimi and Qwen use user-authorized derived identities"）。
- **输入场景**: 后续维护者或子 Agent 依据 docstring 判断哪些身份派生是用户授权的。
- **实际分支**: 无执行分支；docstring 与 `OFFICIAL` 表不一致。
- **预期行为**: docstring 列出全部授权派生（GLM、Kimi、Qwen）。
- **实际行为**: docstring 只列 GLM 和 Qwen。
- **直接证据**: `:5` 与 `:50-51`。
- **影响**: 仅文档/可维护性，无运行时影响；README 与 `catalog-sources/README.md` 已同步更新，不一致只存在于脚本内。
- **建议改法和验证点**: 将 docstring 改为 "GLM, Kimi and Qwen"；无需测试。
- **修复风险（低/中/高）**: 低
- **严重程度（低/中/高/严重）**: 低

## AGENTS.md 规则核对

- 规则 2/3 中的 provider 名全部是 `codex-agent-run` 的有效 `--provider` 值：`gpt-6-astra`（`scripts/codex-agent-run:325-327`）、`ds-flash`（`:267-269`）、`business`（`:337-339`，别名 `biz`）、`kimi-flash`（`:293-295`，本次新增）。`gpt-6-business` 不是 provider 名，`AGENTS.md` 也未引用它。
- `--list-providers`（`scripts/codex-agent-run:241-243`）包含 `kimi-flash`、`business`、`ds-flash`、`gpt-6-astra`。规则 3 的两个 reviewer 都走 Codex runtime，与 runner 能力一致。
- 结论：规则文本与实际 runner provider 列表一致、内部自洽（coherent）。本次未改动 `AGENTS.md` 之外的 workflow 文档；`skills/` 下没有硬编码 reviewer provider 的其他位置。
- 观察（非 finding）：
  - 规则 3 的 `kimi-flash` reviewer 依赖本次变更先同步到 live、私有 `endpoints.json` 中 `kimi-flash.codex.api_key` 非空（`scripts/agent-tools.zsh:292` 的 `--require-key`）、shim 在 8801 监听（`:214`、`:295`）。在此之前属于规则 3 的 "unavailable" 情形，可按规则改用 `ds-flash` 备份。
  - 若两个 reviewer 同时不可用，两者都会落到 `ds-flash`，"preserving independent parallel review" 无法满足；规则未覆盖该边界（旧规则同样未覆盖）。

## 验证记录

跨文件一致性（kimi-flash）：slug `k3.2-flash` 在卡（`codex-agent/profiles/kimi-flash/config.toml:5`）、shim route `to`（`shim-routes.json:163`）、`OFFICIAL` selected slug（`patch-codex-model-catalog.py:51`）、工厂 Codex `upstream_model`（`endpoints.example.json:54`）四处一致；provider ID `kimi_flash` 在卡与 registry（`model-providers.toml:31-35`）一致；端口 8801 在 registry、route（`:162`）、launcher（`agent-tools.zsh:214`）一致；前缀 `/coding/v1` 在 registry 与 route 一致；route flags 与 kimi 逐键相同（in-process 比较 `keys equal: True`、`flags equal: True`）；Claude `k3.2-flash[1m]`（`endpoints.example.json:59`）；compact 786432 在卡与 launcher（`agent-tools.zsh:68`）一致；标题与三个 launcher 函数齐全（`:46,147,181,532,559`）。`kimi` 侧 `k3.1-pro` / `k3.1-pro[1m]` 同样四处一致。

- 端口唯一性：in-process `load_routes()` 得到 14 个端口 `8788..8801`，无重复；`tests/test_provider_registry.py:47-61` 断言 registry（除 magnitude）与 routes 均为该连续区间。
- 派生语义：快照字节未变（`git status` 中 `catalog-sources/` 仅 README 修改；SHA-256 与 `SOURCE_HASHES["kimi"]` 一致）。in-process `assemble`：`kimi` → `[k3, k3-256k, k3.1-pro, codex-auto-review]`，`kimi-flash` → `[k3, k3-256k, k3.2-flash, codex-auto-review]`；源条目完整保留；派生条目仅 `slug` / `display_name` / `description` 与 donor 不同；guardian 为 direct / 非 Lite；修改一个 profile 的派生条目不影响 donor 与另一个 profile。
- shim 路由与变换（in-process，无 socket）：`kimi-flash` 解析为 `127.0.0.1:8801 → https://api.kimi.com/coding/v1`，`route_url('/coding/v1/responses')` → `https://api.kimi.com/coding/v1/responses`；`multi_agent_v1` namespace 被 flatten，mapping `{spawn_agent: multi_agent_v1}`；guardian `codex-auto-review` 被改写为目标上游模型。
- classifier sibling（in-process，`exec_native` 打桩）：`kimi` → `ANTHROPIC_MODEL=k3.1-pro[1m]`、`CLAUDE_CODE_AUTO_MODE_MODEL=k3.2-flash[1m]`；`kimi-flash` → 两者均为 `k3.2-flash[1m]`。sibling 查找只读 `upstream_model`（`scripts/agent-endpoint.py:281-285`），不读 key。
- 测试套件（沙箱内，branch 与 `git archive main` 干净副本对照）：
  - branch：`125 failed, 324 passed, 28 skipped, 816 subtests passed`；
  - main 副本：`126 failed, 323 passed, 28 skipped, 785 subtests passed`；
  - 失败 ID 集合相同，唯一差异是同一 subtest 的端口标签（branch `TEST_MISSING_PORT: 8801`，main `8800`），以及 `tests/test_agent_run_results.py::RunnerResults::test_detail_is_raw_and_bypasses_checks` 只在 main 的整轮运行中失败（该文件未被本次 diff 触及，branch 上单独运行通过）；
  - 失败原因均为沙箱限制：需要本地端口监听的测试报 `PermissionError: [Errno 1] Operation not permitted`（`socketserver.py`），launchd restart 相关测试报 zsh here-document 临时文件 `operation not permitted`。两类失败在 main 副本上同样出现。
  - 结论：本次改动在可运行范围内没有引入新的测试失败；需要 socket 的测试（`test_shim_native_namespace`、`test_shim_subagent_delivery`、`test_official_catalog_runtime`、`test_install_endpoints` 的 HTTP 部分、`test_shim_service`）在本环境无法实测，等价逻辑已用 in-process 方式验证。

## Open Questions

- 上游模型 id：`k3.1-pro`、`k3.2-flash` 及其 `[1m]` 变体是否被 `api.kimi.com` 接受？wire id 形态从 `kimi-k3` 变为不带 `kimi-` 前缀，离线无法验证（README 自身原则："Mock forwarding is not vendor acceptance"）。
- `api.kimi.com/coding/v1` 是否接受 `k3`（决定 Finding 1 的失败分支是否成立）。
- Codex 在 `codex resume -p kimi <session-id>` 时是否也恢复记录的模型？若是，Finding 1 的影响面也包含 launcher 路径。
- 现有 Kimi key 是否覆盖 `k3.2-flash`：sync 后 `kimi` 的 auto-mode classifier 会立即切到 `k3.2-flash[1m]`（只要私有 `default.kimi.claude.base_url` 与工厂值完全一致），即使主模型仍是 `kimi-k3[1m]`。

## Residual Risk

- 未做任何网络/API 调用：上游接受性、`k3.2-flash` 的真实 native namespace 行为均未验证。`kimi-flash` 的 namespace flags 与 `kimi` 完全相同且共用代码路径，但没有 `kimi-flash` 的实测证据（`tests/test_shim_native_evidence.py` 仍只覆盖历史证据目录）。
- 需要本地端口监听的测试在本沙箱无法执行（见验证记录），其在正常环境下的结果未由本审核员实测。
- 负向 card 不变量测试只覆盖 `kimi`（`tests/test_model_catalog_generation.py:275-286`），未扩展到 `kimi-flash`；两者共用 `official_catalog` 的校验代码。
- 8801 是新增监听端口；若宿主已占用，多路由 shim 会整体拒绝启动（`codex-auto-review-shim:867`）。`install` 预检端口空闲，`restart` 不预检。
- 存量安装：私有 `default.kimi` 条目在手动更新前继续遮蔽工厂模型（README 已说明，`tests/test_install_endpoints.py:194-226` 覆盖）；`kimi-flash` 直接启动需要非空 key（README 已说明）。
- `AGENTS.md` 规则 3 的默认 reviewer 依赖本次变更先上线（见该节观察）。

## Re-review (2026-12-26)

- 范围：修复后的工作区（`git diff main`），核对本次修复及受影响面。独立核对；未修改源码，未 stage/commit/push，未做网络/API 调用，未派发 subagent，未读取并行 review artifact，未操作 live。
- 修复范围（文件 mtime 佐证）：原 artifact 写入（09:17:08）之后仅 `README.md`、`README.zh.md`、`AGENTS.md`（09:19:59）与 `scripts/patch-codex-model-catalog.py`（09:20:26）被改动；其余 17 个改动文件与 `codex-agent/profiles/kimi-flash/` 仍为 08:41–08:43 的修复前时间戳；`git status` 文件集合与修复前相同。

### 结论

| 项 | 状态 | 依据 |
| --- | --- | --- |
| Finding 1（中，存量 `k3` 不再被改写） | 已按裁决解决（仅文档，不加 shim 别名） | `README.md:158`、`README.zh.md:149` 写明 `k3` 不再被改写、旧会话保持 `k3`、如何切到 `k3.1-pro`；`codex-agent/shim-routes.json:31` 仍只有 `to: k3.1-pro`，无 legacy 别名 |
| Finding 2（低，docstring） | 已解决 | `scripts/patch-codex-model-catalog.py:4-7` 改为 "defined in OFFICIAL"，与 `OFFICIAL` 的 5 个派生条目（glm、glm-flash、kimi、kimi-flash、qwen）一致；qwen-flash 直连表述仍准确 |
| `AGENTS.md` 规则 3 备份边界 | 与裁决一致 | `AGENTS.md:7`：单 reviewer 不可用才用 `ds-flash` 备份；两个 primary 都不可用则暂停并询问用户；禁止两审都派 `ds-flash`。闭合本审核原先"两者同时不可用"的观察 |
| 修复引入的新缺陷 | 未发现 | 见下 |

### 文档准确性（doc-only 处理）

- 升级说明中的私有值与 `main` 工厂值逐项一致：`default.kimi.codex.upstream_model` `kimi-k3` → `k3.1-pro`，`default.kimi.claude.upstream_model` `kimi-k3[1m]` → `k3.1-pro[1m]`（`git show main:config/endpoints.example.json` 对照工作区）；中英文一致。
- shim 行为与说明一致（in-process，无 socket，按 `_handle` 的 source/target 选择）：8790 路由 `to=k3.1-pro`、`from=codex-auto-review`、无其它别名键。`k3` → `how=none wire=k3`；`k3-256k` → `how=none wire=k3-256k`；`k3.1-pro` 与 `codex-auto-review` → 改写为上游模型（工厂 `k3.1-pro`；私有 `default.kimi` 未更新时为 `kimi-k3`）。
- README 计数复核无误：第三方 profile 15（registry 15 条）、managed cloud 路由 14、官方快照 profile 10（`OFFICIAL` 10 条）、派生 5、10 张卡均 `max`。README 中已无"当前 Kimi `k3`"的表述。

### 验证

- `python3 -m py_compile scripts/patch-codex-model-catalog.py` 通过。
- `tests/test_provider_registry.py`：16/16 通过（干净 `main` 副本同样 16/16）。
- `tests/test_model_catalog_generation.py`：36 个用例，5 个失败，全部是 `ConversionSyncTests` 的 launchd restart 用例（根因是 zsh here-doc `operation not permitted`）；干净 `main` 副本上同样 4 个用例 ID 失败 → 沙箱限制，非回归。
- `tests/test_install_endpoints.py`（54）、`test_shim_subagent_delivery.py`（13）、`test_shim_native_namespace.py`（37）、`test_official_catalog_runtime.py`（16）：用例数与 controller 报告一致；失败均为沙箱 `PermissionError: [Errno 1]`（本地端口监听 / `/private/tmp` 写入），本环境无法实测其通过。

### 残留（非阻断，不改变裁决）

1. `README.md:158` / `README.zh.md:149` 只写了 `k3`；catalog 中同样不再被改写的 `k3-256k`（in-process 已确认透传）未提及。
2. "the gateway still accepts it"（"网关仍接受该模型名"）是时点事实：本审核未做网络调用，无法独立验证，以 controller 的 `api.kimi.com` 探测（`k3`/`kimi-k3`/`k3-256k` 均 200）为准。按用户说明 Kimi 将弃用 `k3`，弃用后该句会失效，可加日期限定（如 "as of 2026-12-26"）。
3. "run `kimi_codex resume <session-id>`" 切换到 `k3.1-pro` 依赖 Codex 在 `resume -p kimi` 时采用卡片模型（launcher 实际执行 `codex resume -p kimi <id>`）；与 `README.md:558-562` 既有表述一致，但本审核无法实测（原 Open Question 3 未关闭）。若 Codex 仍恢复会话记录的模型，该路径会继续停在 `k3`。
