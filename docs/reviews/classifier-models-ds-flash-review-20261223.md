# Code Review

## Scope

- Mode: current changes（相对 `main` 的全部 workspace changes）
- Reviewer: `ds-flash`（独立 deepreview；未查看其他审核结论、未派发 subagent、未修改源码、未 stage/commit/push、未进行网络/API 探测）
- Branch or PR: `fix/claude-auto-mode-classifier-model`
- Base: `main` = `b5c81f1cd001915bfb90196a51f9639fe8a3eca8`；HEAD 与 base 相同，全部变更尚未提交
- Review timestamp: `20261223-174322`（本机系统时钟 `2026-12-23 17:43:22 CST`）
- Output file: `docs/reviews/classifier-models-ds-flash-review-20261223.md`
- Included scope:
  - 23 个已修改文件：`AGENTS.md`、`README.md`、`README.zh.md`、`codex-agent/catalog-sources/README.md`、`codex-agent/model-providers.toml`、`codex-agent/profiles/glm/config.toml`、`codex-agent/profiles/qwen/config.toml`、`codex-agent/shim-routes.json`、`config/endpoints.example.json`、`scripts/agent-endpoint.py`、`scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run`、`scripts/patch-codex-model-catalog.py`、`skills/sub-agents/SKILL.md`、`tests/test_agent_sandbox.py`、`tests/test_install_endpoints.py`、`tests/test_magnitude.py`、`tests/test_model_catalog_generation.py`、`tests/test_official_catalog_runtime.py`、`tests/test_provider_registry.py`、`tests/test_shim_subagent_delivery.py`、`tests/test_sub_agent_preflight.py`
  - 3 个未跟踪新 profile：`codex-agent/profiles/hy-flash/config.toml`、`minimax-flash/config.toml`、`qwen-flash/config.toml`
  - 真实链路与相邻事实源：`agent-endpoint.py`（snapshot/connection/launch_claude/initialize）、`patch-codex-model-catalog.py`（官方派生、authored 目录、guardian）、`agent-tools.zsh`（launcher/compact/title/shim port）、`claude-agent-run`/`codex-agent-run`、`codex-auto-review-shim`（route 与 model swap）、`codex-auto-review-shim-service`、`agent-sandbox`、`compose-codex-app-config.py`、`sync-codex-agent.sh`、`sync-agent-tools.sh`、`sync-codex-providers.py`、`sub-agent-preflight`、`config/endpoints.example.json` 与 `endpoints.defaults` 合并语义
- Excluded scope: 未变更文件的逐行走读；live 服务、真实网关/API 调用、真实登录与桌面 App 启动；其他分支、历史 `docs/reviews` 与 `evidence` 中的历史记录
- Parallel review coverage: 无（单人独立审核，按任务要求未派发 subagent）

## 变更意图与主链路核对

本次变更意图：所有 Claude provider 在 `--settings` 的 `env` 中设置 `CLAUDE_CODE_AUTO_MODE_MODEL`（默认等于本次 launch 模型，`magnitude` 等于发现模型），并在实际生效的 Claude `base_url` 完全相等时为 `mimo/glm/qwen/hy/minimax` 选用对应 flash sibling 的 Claude `upstream_model`；将 `glm` 升到 `glm-5.4`、`qwen` 升到 `qwen4-max`（`glm-flash` 保持 `glm-5.3-flash`），新增 `minimax-flash`（`MiniMax-M3.1-Flash`）、`qwen-flash`（`qwen3.8-flash`）、`hy-flash`（`hy4-flash`）的 profiles/endpoints/catalog/shim/registry/launchers/runners/docs/tests/skills 集成。`AGENTS.md` 的 workflow-rule 更新按任务说明属于 controller 的刻意调整，不作为 defect。

主链路逐段核对结果：

- **auto-mode 注入**：`launch_claude()` 先调用一次 `load_endpoints()`，同一个 `snapshot` 传给 `connection()`（`scripts/agent-endpoint.py:275-276`），从根上避免两次读取不一致；`auto_mode_model` 默认取 `model`（`magnitude` 为 `selected["model"]` 发现模型），sibling 命中时取 sibling 的 `claude.upstream_model`（`:278-284`）；`settings["CLAUDE_CODE_AUTO_MODE_MODEL"]` 写入 `--settings` 的 `env`（`:291`），并在构造继承环境时显式剔除继承的 `CLAUDE_CODE_AUTO_MODE_MODEL`（`:335-342`）。`--full-access` 的 `--settings` 冲突检查仍先于 snapshot 读取（`:269-275`）。
- **sibling 判定**：`AUTO_MODE_FLASH_SIBLINGS` 恰为 `mimo/glm/qwen/hy/minimax` 五个父 provider（`:56-62`），比较的是 snapshot 中已合并 default/override 后的原始 `base_url` 字符串（Claude runtime 不 rstrip），`mimo-fast`、`glm-flash`、`qwen-flash`、`hy-flash`、`minimax-flash` 不参与映射，符合“exact base_url match + fallback to launch model”的契约；sibling 的 key 不参与读取或鉴权，鉴权仍为所选 provider 的 token（`:348`）。
- **新 profile/路由/端口**：三个新 profile card、`model-providers.toml`（`minimax_flash`/`qwen_flash`/`hy_flash`）、`shim-routes.json`（端口 8798/8799/8800，`to` 与 card/catalog slug 一致，prefix 分别为 `/v1`、`/compatible-mode/v1`、`/v1`）、`agent-tools.zsh`（title/compact/port/`*_claude`/`*_codex`/`*_codex_app` 函数）与两个 runner 的 `--list-providers`/case dispatch 一致；`codex-agent/profiles`、`model-providers.toml` 与 `shim-routes.json` 的端口 8788..8800 连续且唯一。
- **catalog 生成**：`OFFICIAL` 中 `glm` 从官方 `glm-5.3` 派生 `glm-5.4`、`qwen` 从 `qwen3.8-max` 派生 `qwen4-max`，`glm-flash` 仍派生 `glm-5.3-flash`，`qwen-flash` 直接映射官方 `qwen3.8-flash`；`official_catalog()` 深拷贝 donor 后仅改 `slug/display_name/description` 并追加在该 profile 的 source models 之后、guardian 之前（`scripts/patch-codex-model-catalog.py:138-181`）。`hy_catalog()`/`minimax_catalog()` 对 `hy-flash`/`minimax-flash` 校验 card 的 model/provider/effort/context/compact/catalog path 并生成 authored entry（`:325-338,374-387`），`qwen-flash`/`qwen` 使用 983616 窗口，`glm`/`glm-flash` 使用 1048576，符合 README/catalog-sources 文档。
- **配置与文档交叉一致性**：`config/endpoints.example.json` 中 `mimo/glm/qwen/hy/minimax` 与各自 flash sibling 的 Claude `base_url` 相同，`mimo-fast` 不同；新 provider 的 model 与卡/路由/目录一致；README/README.zh、catalog-sources README、`skills/sub-agents/SKILL.md`、runner usage 列表与 14 个 profile / 13 条 managed cloud routes 的数量和名称一致。

## Findings

### 1-未修复-[中]-已有安装的私有 `endpoints.json` 在升级后会静默保留旧 `glm-5.3`/`qwen3.8-max`，与文档、模型卡和 shim 路由的新模型不一致

- **入口/函数**: `agent-endpoint.py` 的 `load_endpoints()` / `connection()` / `initialize()`（launcher、shim 与 sandbox 的共同连接入口）；shim `_handle()` 的模型改写路径
- **文件(行号)**: `scripts/agent-endpoint.py:164-192`（`result = copy.deepcopy(factory["default"])` 后用私有 `default` 的 `runtimes` 覆盖）、`scripts/agent-endpoint.py:222-231`（`--initialize` 把当时完整 `factory_document()` 写入私有文件）、`scripts/agent-endpoint.py:278-291`（Claude 直接使用 `value["upstream_model"]`）、`codex-agent/bin/codex-auto-review-shim:121-132,656-674`（`target = selected["upstream_model"]`，`source = route["to"]`）；`config/endpoints.example.json:15-25,87-97`；文档 `README.md:152,345,657`、`README.zh.md:321,611`；测试缺口 `tests/test_install_endpoints.py:147-184`
- **输入场景**: 用户在 `main` 版本上正常执行过 `install.sh`/`--initialize`，私有 `~/.config/agent-tools/endpoints.json` 已包含当时完整 factory default（`glm` 的 codex/claude `upstream_model` 为 `glm-5.3`，`qwen` 为 `qwen3.8-max`/`qwen3.8-max[1m]`，并已填入 keys），随后拉取本分支并执行文档要求的 `./scripts/sync-codex-agent.sh`（该脚本按 README `README.md:657` 和实现 `initialize()` 不修改已存在的私有文件），再启动 `glm_claude`/`glm_codex` 或 `qwen_claude`/`qwen_codex`。
- **实际分支**: `load_endpoints()` 从新 factory default 开始，但随后 `local["default"][provider].update(runtimes)` 用旧私有 `default` 的完整 tuple 覆盖了 `glm`/`qwen` 的 `upstream_model`（`scripts/agent-endpoint.py:184-191`）；`connection("glm","claude")["upstream_model"]` 和 `connection("glm","codex")["upstream_model"]` 返回 `glm-5.3`，`qwen` 返回 `qwen3.8-max`/`qwen3.8-max[1m]`。Claude 直接把旧值写入 `ANTHROPIC_MODEL`（`:278,290`）；Codex 的 card/catalog 已是 `glm-5.4`/`qwen4-max`，但 shim 以 `route["to"] = glm-5.4/qwen4-max` 为 `source`、以旧 `selected["upstream_model"]` 为 `target`，把请求模型静默改写回旧模型。
- **预期行为**: 按本次变更目标和文档 `README.md:345` / `README.zh.md:321`（“`glm` now selects `glm-5.4` and `qwen` selects `qwen4-max`”），正常升级后应使用新模型；若私有 `default` 的模型值被视为用户 pin 而不自动迁移，则升级文档必须明确告知已有安装需要修改 `default.glm.*.upstream_model` 与 `default.qwen.*.upstream_model`，或在同步/检查时给出可观察提示，不能让用户以为已切换而实际仍走旧模型。
- **实际行为**: 标准初始化过的现有安装静默继续请求 `glm-5.3`/`qwen3.8-max`（`qwen` Claude 为 `qwen3.8-max[1m]`），仅在 fresh install / 缺失该 provider 连接时才会使用新 factory 模型；`--check` 与 `sync-codex-agent.sh` 均不报错或提示。`README.md:152` 的“Existing default URLs and model choices remain the initial values”与 `README.md:345` 的升级承诺之间也没有解释性升级步骤。
- **直接证据**: 代码 `scripts/agent-endpoint.py:183-191` 的覆盖顺序与 `:227` 的完整 factory 初始化；本次实际模拟“使用 `main` 时期 `endpoints.example.json` 生成已初始化私有文件（含 keys）后，用本分支 helper 查询连接”，结果为 `glm codex/claude -> glm-5.3`、`qwen codex -> qwen3.8-max`、`qwen claude -> qwen3.8-max[1m]`；shim `codex-agent/bin/codex-auto-review-shim:656-674` 仅在 `route["to"]`/`codex-auto-review` 与请求模型相等时 `_swap`，因此会把新逻辑模型改回私有旧上游模型。新增测试 `test_flash_factory_connections_and_model_upgrades_are_installed_without_keys`（`tests/test_install_endpoints.py:147-184`）只覆盖无私有文件时的 factory 值，没有覆盖已初始化旧文件的升级路径。
- **影响**: 现有用户升级后继续调用旧模型，行为与 profile 卡、catalog、文档不一致且无告警；若厂商下线下游旧模型 ID，请求会直接失败；用户还可能误以为已经使用 `glm-5.4`/`qwen4-max`。不涉及凭据泄露或数据损坏，但属于可见的升级迁移/状态漂移缺陷。
- **建议改法和验证点**: 在 `README.md`/`README.zh.md` 的升级说明处明确写出：已有 `endpoints.json` 的 `default.glm.{codex,claude}.upstream_model` 需从 `glm-5.3` 改为 `glm-5.4`，`default.qwen.codex` 改为 `qwen4-max`、`default.qwen.claude` 改为 `qwen4-max[1m]`（保留 `base_url`/`api_key`）；或提供最小可用迁移/警告（例如 `--check`/sync 检测已安装 helper 的 known provider `default` 中与 factory 不同的旧模型并提示，而不修改用户文件）。新增回归测试：用 `main` 时期完整 default 生成私有文件（带键），断言当前 helper 的 `connection()`/`launch_claude()`/shim 映射在按文档更新后使用新模型，且未更新时有明确提示或文档记录的预期行为。
- **修复风险（低）**: 仅涉及文档/提示或测试时无运行时风险；若实现自动迁移，需保持“sync 不修改用户私有文件”的既有契约，避免覆盖用户自定义 model；修改提示逻辑不影响连接的既有校验路径。
- **严重程度（中）**

### 2-未修复-[低]-README/README.zh 的模型表中 `glm-flash` 仍标注为“patched catalog”，与本次统一的“derived identity / 派生目录”表述不一致

- **入口/函数**: 文档 profile/gateway 表（运行者据此理解各 profile 的目录来源与网关行为）
- **文件(行号)**: `README.md:615-616`（`glm` 为 `model-name rewrite + derived catalog`，紧邻的 `glm-flash` 仍为 `model-name rewrite + patched catalog`）；`README.zh.md:569-570`（`glm` 为 `改模型名 + 派生目录`，`glm-flash` 为 `改模型名 + 目录补丁`）；对照 `README.md:678`、`README.zh.md:627`（明确列出 `glm`、`glm-flash`、`qwen` 均为 user-authorized derived identities）与 `codex-agent/catalog-sources/README.md:31,40-49`（表内 `glm-flash` 标注 `(derived)`）
- **输入场景**: 用户或维护者按 profile 表判断哪些目录条目基于官方 donor 派生、哪些只是追加 guardian 的 patched catalog；或后续维护者根据表更新派生规则时误以为 `glm-flash` 不经过派生路径。
- **实际分支**: 表的 `glm`/`qwen` 行在本次变更中改为 derived catalog，但同一表相邻的 `glm-flash` 行保留旧的 `patched catalog`/`目录补丁` 文案；而 `scripts/patch-codex-model-catalog.py:48-49` 中 `glm-flash` 与 `glm` 一样走 `selected_slug != source_slug` 的派生分支（`official_catalog():142-147`）。
- **预期行为**: 同一文档中同一事实（`glm-flash` 为基于官方 `glm-5.3` 的派生身份）使用一致表述，避免与 `README.md:678` 和 catalog-sources README 冲突。
- **实际行为**: 表内文字只影响文档理解，不影响运行期；但本次变更已将相邻两行改为 `derived catalog`，该行成为表内唯一不一致项。
- **直接证据**: 上述行号；`codex-agent/catalog-sources/README.md:31` 的 `glm-flash ... (derived)` 与 `README.md:678` 的 `glm-flash ... derived identities` 直接对照。
- **影响**: 文档准确性与维护理解偏差，无运行期错误。
- **建议改法和验证点**: 将 `README.md:616` 改为类似 `model-name rewrite + derived catalog`，`README.zh.md:570` 改为 `改模型名 + 派生目录`（或同时说明“派生 + guardian catalog”）；无需代码改动。
- **修复风险（低）**: 纯文档修改。
- **严重程度（低）**

## Open Questions

- 真实 Claude Code 是否会在 `--settings` JSON 的 `env` 中被 `CLAUDE_CODE_AUTO_MODE_MODEL` 驱动分类器调用、以及各网关对 sibling flash 模型的分类器请求是否接受，属于 controller 已有 live 探测范围；本审核按指令未发起网络/API 调用，无法独立验证运行时行为。
- `README.md:183` / `README.zh.md:174` 称 sibling 查找“不要求也不使用 sibling 的 API key”；运行期查找确实不读取 key（`scripts/agent-endpoint.py:282-284` 只取 `upstream_model`），但 `validate_document()` 仍要求任何云端 `override` 连接提供非空 key（`scripts/agent-endpoint.py:138-139`）。用户若为了匹配自定义 gateway 而同时 override `glm` 与 `glm-flash`，仍需给未使用的 sibling 填 key；文档是否应补充说明这一点？
- `agent-tools.zsh:65-72` 给 `qwen`/`qwen-flash` 的 `CLAUDE_CODE_AUTO_COMPACT_WINDOW` 为 `786432`，而 card/catalog 的 `model_auto_compact_token_limit` 为 `737712`（`codex-agent/profiles/qwen-flash/config.toml:9`、`codex-agent/profiles/qwen/config.toml:9`）；这是沿袭现有 `qwen` 的历史值，还是应在本次 `qwen-flash` 新增时与目录契约统一？

## Residual Risk

- 本次实际运行的定向测试：`tests.test_provider_registry` + `tests.test_sub_agent_preflight` 共 31 passed；`tests.test_model_catalog_generation.OfficialAssemblyTests` 10 passed；`tests.test_model_catalog_generation.NativeParserTests` 2 passed（真实本机 `codex debug models` 解析通过全部 14 个组装目录）；`tests.test_install_endpoints` 53 项中仅 `test_redirect_does_not_forward_gateway_key` 因 sandbox 禁止本地 loopback bind 报 `PermissionError`，全部新增 auto-mode/flash/model-upgrade 测试通过；`tests.test_magnitude` 39 项中仅 `test_provider_catalog_help_results_and_retired_provider` 因 sandbox 下 zsh heredoc 无法创建临时文件得到空 help 输出（直接运行 `claude-agent-run --help` 正常）；`tests.test_agent_sandbox.FullAccessTests` 2 passed；`tests.test_install_endpoints.RunnerNativeBoundaryTests.test_flash_runner_providers_dispatch_to_canonical_launchers` passed；`git diff main --check` 通过；所有修改/新增 JSON/TOML 解析通过。完整 `python3 -m unittest discover -s tests` 共 452 项，失败/错误均集中在 sandbox 禁止的本地 socket bind、zsh heredoc/launchctl/lsof 测试，未发现与本次变更相关的新失败。
- 未运行 opt-in `OFFICIAL_CATALOG_RUNTIME_TESTS=1` 的真实 native runtime 工作流；未验证真实 Claude Code、真实网关 key、真实桌面 App 或 srt/Seatbelt 内核路径；controller live probes 已另行负责模型可用性。
- 新 profile `hy-flash`/`minimax-flash`/`qwen-flash` 没有独立的原生 runtime/sandbox 端到端用例；现有覆盖为目录生成、真实 native parser 校验、endpoint/route/registry/launcher 单测与 runner dispatch 测试。
- `official_catalog()` 对“派生 selected_slug 与未来官方 source snapshot 已有 slug 冲突”没有生成期显式拒绝（仅当前测试 `assertNotIn selected_slug` 与 native parser staging 兜底）；若未来快照加入同名 slug，可能在生成阶段产生重复 slug，需要维护者同步检查。
- 模型重命名（`glm-5.3 -> glm-5.4`、`qwen3.8-max -> qwen4-max`）对旧 Codex 会话 resume 的请求模型路径没有专门测试；若旧会话携带旧模型名，shim `_swap()` 只以 `route["to"]` 为 source，旧模型会原样透传到上游，是否可接受取决于上游是否仍保留旧模型。

## Re-review (2026-12-23)

- 范围：受影响面复审（`README.md`、`README.zh.md`、`scripts/agent-tools.zsh`、`tests/test_provider_registry.py`、`tests/test_install_endpoints.py` 的修复内容与相关契约）；未修改源码、未派发 subagent、未进行网络/API 调用、未 stage/commit。
- **Finding 1（中）— 已解决**：
  - `README.md:158` / `README.zh.md:149` 新增升级说明，明确 sync 不修改私有 `endpoints.json`、`default` 会遮蔽 factory 默认值，并给出 `default.glm.{codex,claude}.upstream_model`（`glm-5.3 -> glm-5.4`）、`default.qwen.codex`（`qwen4-max`）、`default.qwen.claude`（`qwen4-max[1m]`）的手工更新步骤及移除 `default.glm`/`default.qwen` 继承 factory 默认值的行为；同时说明新增 `minimax-flash`/`qwen-flash`/`hy-flash` 直接启动需非空 `api_key`、同 URL 可复用父 provider key、sibling 查找不读取 sibling key、factory 默认空 key 仍可提供分类器模型。
  - 新增 `tests/test_install_endpoints.py:185-212` `test_legacy_private_defaults_shadow_factory_model_upgrades_until_removed`，覆盖旧私有 `default` 遮蔽旧模型以及移除后回退 factory 新模型的升级路径；实测通过。
  - 非阻塞说明：删除 `default.glm`/`default.qwen` 也会删除其中可能保存的 API key，之后直接启动会按既有非空 key 校验明确报错（不会静默回退旧模型），文档“直接启动需要有效非空 key”已部分覆盖，不构成新缺陷。
- **Open question（sibling override key）— 已解决**：`README.md:185` / `README.zh.md:176` 明确严格 `override` 校验仍要求每个云端 override 提供非空 `api_key`，父 provider 与 flash sibling 同时 override 时两者都需 key，与 `scripts/agent-endpoint.py:137-139` 一致。
- **Finding 2（低）— 已解决**：`README.md:618` 改为 `model-name rewrite + derived catalog`，`README.zh.md:572` 改为 `改模型名 + 派生目录`，与同文档 derived identities 说明及 `codex-agent/catalog-sources/README.md:31` 一致。
- **已裁决 Open question（Qwen Claude compact window）— 已落实**：`scripts/agent-tools.zsh:68` 将 `qwen|qwen-flash` 统一为 `737712`；`README.md:681-682` / `README.zh.md:630` 明确两者 Claude compact window 均为 737712；`tests/test_provider_registry.py` 的 `test_flash_profiles_registry_routes_and_compact_contracts` 与 `test_claude_compact_windows_match_provider_contracts` 断言 `qwen`/`qwen-flash` 均为 `737712`，实测通过。仓库内未发现其他运行期或当前文档位置仍将 Qwen Claude compact window 写为 786432（`tests/test_install_endpoints.py:742` 的 786432 是 `launch_claude` 透传参数测试，与 launcher 映射无关）。
- **验证**：`python3 -m unittest tests.test_provider_registry` 16 passed；`tests.test_install_endpoints` 54 项中 53 passed，唯一失败 `test_redirect_does_not_forward_gateway_key` 为 sandbox 禁止本地 loopback bind 的既有 `PermissionError`；上述新增及 auto-mode/flash 相关 5 个 endpoint 测试均通过；`git diff --check` 通过。
- **结论**：两项 accepted findings 与已裁决 open question 均已解决；未发现修复引入的新缺陷。残余风险同初版（真实 Claude Code/网关运行期行为未由本审核探测）。
