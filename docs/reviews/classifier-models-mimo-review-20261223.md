# Code Review

## Scope

- Mode: current changes（全部未提交工作区改动 + 未跟踪新目录，相对 `main`）
- Branch or PR: `fix/claude-auto-mode-classifier-model`（`main..HEAD` 无提交，HEAD 为 `b5c81f1cd001915bfb90196a51f9639fe8a3eca8`）
- Base: `main` @ `b5c81f1cd001915bfb90196a51f9639fe8a3eca8`
- Output file: `docs/reviews/classifier-models-mimo-review-20261223.md`
- Included scope:
  - `git status --short` 与 `git diff main` 涉及的全部 23 个修改文件：`AGENTS.md`、`README.md`、`README.zh.md`、`codex-agent/catalog-sources/README.md`、`codex-agent/model-providers.toml`、`codex-agent/profiles/glm/config.toml`、`codex-agent/profiles/qwen/config.toml`、`codex-agent/shim-routes.json`、`config/endpoints.example.json`、`scripts/agent-endpoint.py`、`scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run`、`scripts/patch-codex-model-catalog.py`、`skills/sub-agents/SKILL.md`，以及 8 个测试文件（`test_agent_sandbox.py`、`test_install_endpoints.py`、`test_magnitude.py`、`test_model_catalog_generation.py`、`test_official_catalog_runtime.py`、`test_provider_registry.py`、`test_shim_subagent_delivery.py`、`test_sub_agent_preflight.py`）；
  - 3 个未跟踪新 profile 目录：`codex-agent/profiles/hy-flash/config.toml`、`codex-agent/profiles/minimax-flash/config.toml`、`codex-agent/profiles/qwen-flash/config.toml`；
  - 沿真实调用链走读关联未改动文件：`install.sh`、`codex-agent/bin/codex-auto-review-shim`、`codex-agent/bin/codex-auto-review-shim-service`、`scripts/agent-sandbox`、`scripts/sub-agent-preflight`、`scripts/compose-codex-app-config.py`、`scripts/sync-agent-tools.sh`、`scripts/sync-codex-agent.sh`、`scripts/sync-codex-providers.py`、`scripts/sync-codex-model-defaults.py`、`scripts/magnitude_discovery.py`、`scripts/agent-run-result.py`、`scripts/backup/*`、`skills/*/SKILL.md` 及 `skills/sub-agents/references/advanced.md`。
- Excluded scope: 未读取 `docs/reviews/` 下其他并行/历史 review artifact 以保持独立评审；未执行真实网络/API 调用（live 探测由总控负责并已确认模型可用）；未修改任何源码文件，未执行 live 同步或 git commit/push。
- Parallel review coverage: 无 subagent（任务明确禁止派发子 Agent）。主 reviewer 独立完成全部 diff 逐行走读、跨文件一致性矩阵核对、对抗边界探测、隔离临时 HOME 端到端链路实测及可执行测试套件运行。

## Findings

### 1-未修复-中-存量安装同步后 endpoints.json 仍静默钉住旧版 glm-5.3/qwen3.8-max，造成 Codex 逻辑与上游模型分裂且 README 升级承诺失准

- **入口/函数**: `install.sh` -> `scripts/agent-endpoint.py:initialize()` -> 升级后的 `scripts/sync-agent-tools.sh` / `scripts/sync-codex-agent.sh` -> `scripts/agent-endpoint.py:load_endpoints()` / `launch_claude()` -> `codex-agent/bin/codex-auto-review-shim:Handler._handle()`。
- **文件(行号)**:
  - `README.md:152, 345`、`README.zh.md:143, 321`
  - `config/endpoints.example.json:15-26, 87-98, 135-170`
  - `scripts/agent-endpoint.py:184-191, 222-231, 275-291`
  - `install.sh:51`、`scripts/sync-agent-tools.sh:23-24`、`scripts/sync-codex-agent.sh:81-155, 180-183`
  - `codex-agent/bin/codex-auto-review-shim:630-632, 656-657, 674`
- **输入场景**:
  1. 存量安装（曾通过 `install.sh` 或 `agent-endpoint.py --initialize` 生成 `~/.config/agent-tools/endpoints.json`，其 `default.glm` 仍包含 `"upstream_model": "glm-5.3"`，`default.qwen` 仍包含 `"upstream_model": "qwen3.8-max"` / `"qwen3.8-max[1m]"`），在执行 `./scripts/sync-agent-tools.sh` 与 `./scripts/sync-codex-agent.sh` 后，直接调用 `glm_claude`、`qwen_claude`、`glm_codex` 或 `qwen_codex`；
  2. 同一存量安装在同步后直接调用新增的 `qwen-flash`、`hy-flash`、`minimax-flash` 启动器或 runner（尚未手工在 `endpoints.json` 中补充对应 `api_key`）。
- **实际分支**:
  - `install.sh:51` 调用 `agent-endpoint.py --initialize`（`scripts/agent-endpoint.py:222-231`），会把当时的完整 `factory_document()` 写入用户私有的 `~/.config/agent-tools/endpoints.json` 的 `default` 段；在 `main`（`b5c81f1`）中，该文件明确写入了 `default.glm.{codex,claude}.upstream_model = "glm-5.3"` 与 `default.qwen.{codex,claude}.upstream_model = "qwen3.8-max"` / `"qwen3.8-max[1m]"`。
  - `sync-agent-tools.sh:23-24` 和 `sync-codex-agent.sh:81-155, 180-183` 会把新版 `glm.config.toml`（`glm-5.4`）、`qwen.config.toml`（`qwen4-max`）、`model-catalogs/{glm,qwen}.json`、`shim-routes.json`（`to: "glm-5.4"` / `"qwen4-max"`）以及 `agent-endpoints.defaults.json` 全部部署到位，并按 `README.md:152` 约定不修改 `~/.config/agent-tools/endpoints.json`。
  - 运行时 `scripts/agent-endpoint.py:184-191` 先深拷贝新版 `factory["default"]`，再执行 `result[provider].update(copy.deepcopy(runtimes))` 用 `local["default"]` 覆盖。因此存量文件中已存在的 `default.glm` 与 `default.qwen` 会**静默覆盖**新版工厂默认值 `glm-5.4` / `qwen4-max`。
  - 随后：
    - Codex 启动 `glm_codex` / `qwen_codex` 时加载新卡与 catalog，向 shim 发送逻辑模型 `"glm-5.4"` / `"qwen4-max"`，但 `codex-auto-review-shim:631,656,674` 通过 `connection(route["endpoint_id"], "codex", require_key=True)` 读到旧 `default` 中的 `upstream_model`，在 `_swap()` 中把 `"glm-5.4"` / `"qwen4-max"` 及 `"codex-auto-review"` **静默改写回** `"glm-5.3"` / `"qwen3.8-max"`；
    - Claude 启动 `glm_claude` / `qwen_claude` 时，`launch_claude()`（`scripts/agent-endpoint.py:275-291`）仍以 `ANTHROPIC_MODEL="glm-5.3"` / `"qwen3.8-max[1m]"` 启动，而 `CLAUDE_CODE_AUTO_MODE_MODEL` 却分别解析为 `"glm-5.3-flash"` / `"qwen3.8-flash[1m]"`；
    - 新增的 `qwen-flash` / `hy-flash` / `minimax-flash` 因旧文件无此键，会继承新版工厂的 `upstream_model` 与 `base_url`，但 `api_key` 为 `""`（`config/endpoints.example.json:135-170`），直接启动即报 `Selected connection has no API key; fill its api_key in endpoints.json`。
- **预期行为**: 按 `README.md:345` / `README.zh.md:321` 的明确承诺（"`glm` now selects `glm-5.4` and `qwen` selects `qwen4-max` (`qwen4-max[1m]` for Claude)" / "`glm` 现在选择 `glm-5.4`，`qwen` 选择 `qwen4-max`（Claude 为 `qwen4-max[1m]`）"），存量用户升级同步后，要么在 `glm` / `qwen` 的上游模型上与声明一致、不出现 Codex 逻辑模型与 wire 模型静默分裂，要么按本仓库文档惯例（如 `README.md:347, 406, 605-610`）在 `README.md` / `README.zh.md` 中明确写出存量 `endpoints.json` 升级步骤（更新或移除 `default.glm` / `default.qwen` 中的旧 `upstream_model`，并为新增 `qwen-flash` / `hy-flash` / `minimax-flash` 填入 `api_key`）。
- **实际行为**: 在保留 `README.md:152`（sync 不改动用户 `endpoints.json`）的前提下，存量安装同步后无任何报错或提示：`glm_codex` / `qwen_codex` 对外展示并记录为 `glm-5.4` / `qwen4-max`，上游实际收到的却是被 shim 静默改写后的 `glm-5.3` / `qwen3.8-max`；`glm_claude` / `qwen_claude` 仍静默使用 `glm-5.3` / `qwen3.8-max[1m]`；且 `README.md:345` 与 `README.zh.md:321` 对 `glm`/`qwen` 升级作出了无条件陈述，同时未说明新 flash provider 需补充 `api_key` 的升级前置条件。
- **直接证据**:
  - `git show main:config/endpoints.example.json` 中 `default.glm.{codex,claude}.upstream_model` 为 `"glm-5.3"`，`default.qwen.{codex,claude}.upstream_model` 为 `"qwen3.8-max"` / `"qwen3.8-max[1m]"`；
  - `install.sh:51` + `scripts/agent-endpoint.py:222-231` 将该整份文档落盘至 `~/.config/agent-tools/endpoints.json`；
  - `scripts/agent-endpoint.py:184-191` 在 `load_endpoints()` 中以 `local["default"]` 覆盖 `factory["default"]`；
  - 实测构造上述旧版 `endpoints.json` 后调用当前工作区 `scripts/agent-endpoint.py:load_endpoints()`，输出确认：`glm.codex="glm-5.3"`、`glm.claude="glm-5.3"`、`qwen.codex="qwen3.8-max"`、`qwen.claude="qwen3.8-max[1m]"`，而 `qwen-flash`/`hy-flash`/`minimax-flash` 继承了新模型但 `api_key=""`；
  - `codex-agent/bin/codex-auto-review-shim:631,656,674` 将请求体中的逻辑 slug 替换为 `selected["upstream_model"]`，无任何逻辑/上游不一致告警；
  - `README.md:345` 与 `README.zh.md:321` 均无关于存量 `endpoints.json` 需更新模型或补填新 flash `api_key` 的说明。
- **影响**: 静默失效 / 状态不一致。存量用户按 README 执行同步后，以为已切换到 `glm-5.4` 与 `qwen4-max`，实际 Codex 会话记录显示 `glm-5.4`/`qwen4-max` 但上游 wire 仍跑在 `glm-5.3`/`qwen3.8-max` 上，Claude 也继续使用旧模型；新增的 3 个 flash provider 启动失败且文档未点明升级项。
- **建议改法和验证点**:
  - 保持 `sync-agent-tools.sh` / `sync-codex-agent.sh` 不修改用户 `endpoints.json`（遵守 `README.md:152`），在 `README.md:345` 与 `README.zh.md:321`（以及必要时在 `README.md:152` / `README.zh.md:143` 补充一句说明）明确写出升级说明：对已初始化的存量 `~/.config/agent-tools/endpoints.json`，`default` 段中已有的 `glm` / `qwen` 会继续覆盖新版工厂默认模型，需手工将 `default.glm` 改为 `glm-5.4`、`default.qwen` 改为 `qwen4-max` / `qwen4-max[1m]`（或删除对应 `default` 条目以继承新版工厂默认值），并为新增 `qwen-flash`、`hy-flash`、`minimax-flash` 补充 `api_key`；同时在 final closeout 的同步提醒中向用户明确列出该 `endpoints.json` 升级动作。
  - 验证点：按存量 `endpoints.json` 场景模拟同步前后行为，确认按文档更新或删除 `default.glm`/`default.qwen` 并填入 3 个 flash 的 `api_key` 后，`load_endpoints()` 对 `glm`/`qwen` 返回 `glm-5.4`/`qwen4-max`，`launch_claude()` 与 `codex-auto-review-shim` 发送一致的模型 ID，且 3 个新 flash provider 均可正常通过鉴权校验。
- **修复风险（低/中/高）**: 低（文档补充与升级说明清晰明确，不引入对用户私有 `endpoints.json` 的破坏性自动改写）
- **严重程度（低/中/高/严重）**: 中

## Open Questions

- 无（本次改动范围内的代码路径、配置/路由/目录契约、测试与文档陈述均已直接核对；线上模型可用性按任务说明已由总控完成实测，不重复发起网络探测）。

## Residual Risk

- **沙箱限制导致的未复跑测试项**：本次审核运行在受限沙箱内，禁止写 `/private/tmp`、zsh 默认 `/tmp` here-doc 临时目录、`~/Library/LaunchAgents` 以及本地 TCP 端口绑定（`PermissionError: [Errno 1] Operation not permitted`），因此以下测试未能在沙箱内完成全量通过，需总控在非受限环境复跑确认：
  - `tests/test_install_endpoints.py::EndpointTests::test_redirect_does_not_forward_gateway_key`
  - `tests/test_model_catalog_generation.py::ConversionSyncTests` 中 4 个触发 `shim-service` 或 zsh here-doc 的用例（`test_loaded_service_restart_*` 与 `test_loaded_kickstart_accepted_but_route_absent_or_job_exits_fails_sync`）
  - `tests/test_magnitude.py::MagnitudeTests::test_provider_catalog_help_results_and_retired_provider`（仅 `--help` 的 here-doc 临时文件受沙箱拦截）
  - `tests/test_shim_subagent_delivery.py::DeliveryTests::test_actual_http_handler_framing_compression_and_sanitized_400`
  - `tests/test_agent_sandbox.py` 中写 `/private/tmp` 或依赖本地 socket/Seatbelt 的用例（`CodexCATests`、`DanglingSetupTests`、`VerifyTests` 等）及 opt-in 的 `OFFICIAL_CATALOG_RUNTIME_TESTS=1` 原生运行时套件（注：本次审核已直接调用本机 `codex debug models` 验证全部 14 个组装 catalog 通过真实原生解析）。
- **测试覆盖缺口（非阻塞）**：
  - `tests/test_install_endpoints.py::RunnerNativeBoundaryTests::test_flash_runner_providers_dispatch_to_canonical_launchers` 使用 stub launcher 函数，未直接通过真实 `scripts/agent-tools.zsh` 调用 `qwen-flash_*`、`hy-flash_*`、`minimax-flash_*` 启动器（本次审核已人工核对全部 9 个函数并在隔离临时 HOME 中端到端实测两条 runner 链路无误）；
  - `tests/test_official_catalog_runtime.py` 的 `PROFILE_IDS` 已纳入 3 个新 flash profile，因此启用 `OFFICIAL_CATALOG_RUNTIME_TESTS=1` 时会在 staging 中校验全部 14 个 catalog，但尚无针对 `qwen-flash`、`hy-flash`、`minimax-flash` 及升级后 `glm` 的专项原生读写/审批用例。
- **新增未跟踪目录磁盘权限不一致**：未跟踪的 `codex-agent/profiles/{hy-flash,minimax-flash,qwen-flash}/` 及其 `config.toml` 当前磁盘权限为 `0700`/`0600`（源于 `codex-agent-run` 的 `umask 077`），其余 18 个既有 profile 目录为 `0755`/`0644`。不影响运行及 `sync-codex-agent.sh`（安装目标统一 `0600`），Git 也不记录非执行位权限，但提交前建议 `chmod 755` / `chmod 644` 统一工作区权限。
- **运行时与部署验证边界**：本次审核未发起真实网络/API 调用，未操作 live 部署；`CLAUDE_CODE_AUTO_MODE_MODEL` 在真实 Claude Code CLI（如 `--permission-mode auto`）下的运行时生效行为需总控同步部署后按需确认。

## 核对与验证明细

1. **`CLAUDE_CODE_AUTO_MODE_MODEL` 与 Claude 启动链路**：
   - `scripts/agent-endpoint.py:56-62, 268-354`：全部 14 个 Claude provider 均在 `--settings` 的 `env` 中设置 `CLAUDE_CODE_AUTO_MODE_MODEL`；继承环境中的 `CLAUDE_CODE_AUTO_MODE_MODEL`（含大小写变体）在 `env` 构造阶段被清除（`:339-341`），包括通过 `agent-tools.zsh`、`claude-agent-run`、`agent-sandbox` 或直接调用 `--launch-claude`。
   - Flash sibling 映射仅覆盖 `mimo->mimo-flash`、`glm->glm-flash`、`qwen->qwen-flash`、`hy->hy-flash`、`minimax->minimax-flash`，以 `flash["base_url"] == value["base_url"]` 精确匹配驱动；未配置或 `api_key=""` 的 sibling 可正常提供 `upstream_model` 而不参与鉴权；`mimo-fast`、`ds-flash`、`kimi`、各 `*-flash` 及 `magnitude`（使用动态发现的 `selected["model"]`）均保持自身模型。
   - `scripts/agent-sandbox` 与 `CLAUDE_CODE_AUTO_MODE_MODEL` 精确 `base_url` 匹配天然兼容：匹配命中时 sibling 与主 provider 共享同一 `base_url`，不会突破 `agent-sandbox` 仅允许所选 provider 域名的网络策略。
2. **跨文件一致性与目录/路由/端口契约**：
   - 14 个 `config/endpoints.example.json` provider == 14 个第三方 `codex-agent/profiles/*/config.toml` == `scripts/patch-codex-model-catalog.py:DEFAULT_PROFILES` == 14 个 `[model_providers.*]` 注册表项（端口 `8788..8800` 连续无冲突 + `magnitude` `10100`）。
   - `codex-agent/shim-routes.json` 13 条 managed cloud 路由（端口 `8788..8800`）全部显式启用 `agent_message_fix: true`；`qwen-flash`（8799）与 `qwen`（8792）启用 `id_fix: true`；`glm`（`glm-5.4`）、`glm-flash`（`glm-5.3-flash`）、`qwen`（`qwen4-max`）、`qwen-flash`（`qwen3.8-flash`）、`hy-flash`（`hy4-flash`）、`minimax-flash`（`MiniMax-M3.1-Flash`）的卡片 `model`、shim 路由 `to`、注册表 `base_url` 路径、`route_url()` 上游拼接、`agent-tools.zsh` 端口/标题/compact window 与两份 README / `skills/sub-agents/SKILL.md` / 两个 runner `--list-providers` 全部一致。
   - `AGENTS.md` 更新为总控工作流规则，按任务说明为有意改动，无语法或契约缺陷。
3. **Catalog 生成与原生解析**：
   - 校验 5 个受跟踪官方快照 SHA-256 全部匹配 `SOURCE_HASHES`。
   - 使用本机真实 `codex debug models --bundled` 对全部 14 个 `DEFAULT_PROFILES` 执行 `assemble()` 与 `native_models()` 解析，**14/14 全部通过真实原生解析**。
   - `glm`（`glm-5.4`）、`glm-flash`（`glm-5.3-flash`）、`qwen`（`qwen4-max`）均为深拷贝 donor 且仅修改 `slug`/`display_name`/`description`，保留原快照条目与未知字段，派生条目置于 `codex-auto-review` guardian 之前，donor 与 native 均未被原地修改；`qwen-flash` 直接映射官方 `qwen3.8-flash`；`hy-flash`、`minimax-flash` 严格卡片字典与篡改拒绝均验证通过。
   - `compose-codex-app-config.py` 对全部 13 个受管云端 profile 合成 TOML 并解析均通过。
4. **隔离端到端实测与测试运行**：
   - 在隔离临时 `$HOME` 中实测 `sync-agent-tools.sh`、`sync-codex-agent.sh`、`sub-agent-preflight`（全部新/升级 provider 的 claude 与 codex 组合）、真实 `claude-agent-run -> agent-tools.zsh -> agent-endpoint.py -> claude`（全部 13 个云端 provider）与真实 `codex-agent-run -> agent-tools.zsh -> codex`（全部 13 个云端 provider）均通过。
   - 运行 `bash scripts/validate-skills.sh`：**6/6 skills 有效**。
   - 运行非沙箱阻塞测试套件：
     - `tests/test_install_endpoints.py`（除 1 个本地 bind 用例外）：**52 passed, 308 subtests passed**；
     - `tests/test_provider_registry.py`：**15 passed, 46 subtests passed**；
     - `tests/test_codex_model_defaults.py`：**8 passed, 12 subtests passed**；
     - `tests/test_sub_agent_preflight.py`：**16 passed, 30 subtests passed**；
     - `tests/test_agent_sandbox.py::FullAccessTests`：**2 passed**；
     - `tests/test_shim_subagent_delivery.py`（除 1 个本地 bind 用例外）：**12 passed, 56 subtests passed**；
     - `tests/test_magnitude.py`（除 1 个 here-doc 用例外）：**38 passed, 60 subtests passed**；
     - `tests/test_model_catalog_generation.py`（除 4 个 here-doc/LaunchAgents 用例外）：**32 passed, 45 subtests passed**。
   - 全量测试运行中所有失败均已定位为沙箱权限限制（`/private/tmp`、`/tmp` here-doc、`~/Library/LaunchAgents`、本地端口 bind），未观察到由本次代码变更导致的断言失败。

## Re-review (2026-12-23)

- **范围**: 独立复审核验修复后的当前工作区（`git diff`、`git status --short`、受影响测试与隔离临时 `$HOME` 实测；未修改任何源码文件，未 commit，未发起网络/API 调用，未派发 subagent；未审阅仓库外私有 `~/.config/agent-tools/endpoints.json`）。
- **总体结论**: 全部已接纳 finding 与已决 open question 均已解决，**未发现修复引入的新缺陷**。

### 逐项核验结果

1. **[中] 存量私有 `endpoints.json` 覆盖新 `glm`/`qwen` 工厂模型、升级说明及新 flash provider `api_key` / sibling 与 override 校验说明 — 已解决**
   - `README.md:158` 与 `README.zh.md:149` 已明确写明：sync 不修改用户私有 `~/.config/agent-tools/endpoints.json`，`default` 条目会覆盖工厂默认值；已有安装需手动更新 `default.glm.{codex,claude}.upstream_model`（`glm-5.3` -> `glm-5.4`，或删除 `default.glm`）、更新 `default.qwen.codex.upstream_model`（`qwen4-max`）与 `default.qwen.claude.upstream_model`（`qwen4-max[1m]`，或删除 `default.qwen`），并为直接启动新增 `minimax-flash`、`qwen-flash`、`hy-flash` 补填非空 `api_key`；同时说明同端点 URL 可复用父 provider key、分类器 sibling 查找不读 sibling key，以及保持工厂默认（空 key）的私有 flash 条目仍可提供分类器模型但直接启动需要有效非空 key。逐条核对与 `scripts/agent-endpoint.py:138-139, 184-191, 275-285` 一致。
   - `README.md:185` 与 `README.zh.md:176` 已补充严格 `override` 校验要求每个云端 override 提供非空 `api_key`（父 provider 与 flash sibling 同时 override 时两项均需 key），与 `scripts/agent-endpoint.py:138-139` 一致。
   - `tests/test_install_endpoints.py:185-214` 新增 `test_legacy_private_defaults_shadow_factory_model_upgrades_until_removed`，回归验证存量 `default.glm`/`default.qwen` 覆盖新工厂模型、删除后继承工厂模型的行为；实测通过。
   - *非阻塞细微措辞观察（nit）*: `README.md:158` / `README.zh.md:149` 给出“（或删除 `default.glm` 以继承工厂默认值）/（或删除 `default.qwen`）”的替代路径时，未显式提醒工厂默认值 `api_key` 为空字符串，若用户原先将 `api_key` 存放在 `default.glm`/`default.qwen` 内并直接删除整块，也会一并移除原 `api_key`（但主指令已明确要求就地更新 `upstream_model`，且前文已说明云端启动需要非空 key，不影响正确性）。

2. **[低][ds-flash] `README.md` / `README.zh.md` 表中 `glm-flash` 文案与派生目录不一致 — 已解决**
   - `README.md:618` 已更新为 `model-name rewrite + derived catalog`（与相邻 `glm` 行一致），`README.zh.md:572` 已更新为 `改模型名 + 派生目录`（与相邻 `glm` 行一致），与 `scripts/patch-codex-model-catalog.py:49, 142-147`、`codex-agent/catalog-sources/README.md:31` 及 `README.md:680` / `README.zh.md:629` 完全一致。
   - 在隔离临时目录实际调用 `patch-codex-model-catalog.py:assemble()` 核验：`glm`（`glm-5.4`）、`glm-flash`（`glm-5.3-flash`）与 `qwen`（`qwen4-max`）均生成派生条目，`qwen-flash`（`qwen3.8-flash`）直接映射官方条目。

3. **已决 Open Question：Qwen / Qwen Flash Claude 压缩窗口对齐 `737712` — 已解决**
   - `scripts/agent-tools.zsh:67-69` 已将 `_claude_agent_compact_window` 中 `qwen|qwen-flash` 调整为 `737712`（`ds-flash|mimo|mimo-fast|mimo-flash|kimi|glm|glm-flash|hy|hy-flash` 保持 `786432`，`minimax|minimax-flash` 保持 `524288`，`magnitude` 保持 `229376`）；`qwen` 与 `qwen-flash` 的 `_claude_agent_max_context` 仍返回空字符串（均使用 `[1m]` 模型 ID）。
   - 与 `codex-agent/profiles/qwen/config.toml`、`codex-agent/profiles/qwen-flash/config.toml`（`983616` / `737712`）、`scripts/patch-codex-model-catalog.py:164, 172` 及官方 `qwen-model-catalogs.json`（两者 `context_window = 983616` 且无 `max_context_window`）一致。
   - `README.md:681-682` 与 `README.zh.md:630` 已明确写明 Qwen 与 Qwen Flash 在 Codex 卡片与 Claude 启动器均使用 `737712` 压缩窗口。
   - `tests/test_provider_registry.py:118-121, 192-227` 已更新 `qwen-flash` 期望值为 `"737712"` 并新增 `test_claude_compact_windows_match_provider_contracts` 覆盖全部 14 个 Claude provider 的压缩窗口契约。

### 新增缺陷检查与验证证据

- **新缺陷**: 无。修复仅涉及文档表述、`scripts/agent-tools.zsh` 压缩窗口分支及对应回归测试，未引入逻辑回归、契约漂移或语法错误。
- **静态与格式检查**: `git diff --check` 通过；`bash scripts/validate-skills.sh` 6/6 通过；`zsh -n scripts/agent-tools.zsh`、`bash -n`（4 个修改 shell 脚本）、`python3 -m py_compile`（4 个修改 Python 文件）全部通过；未跟踪的 `codex-agent/profiles/{hy-flash,minimax-flash,qwen-flash}/` 权限现为一致的 `0755`/`0644`。
- **隔离端到端实测**: 在隔离临时 `$HOME` 中通过真实 `zsh` 加载 `scripts/agent-tools.zsh` 并调用 `qwen_claude` 与 `qwen-flash_claude`，实测 `--settings` 的 `env` 均包含 `CLAUDE_CODE_AUTO_COMPACT_WINDOW="737712"`、对应 `ANTHROPIC_MODEL` 且未设置 `CLAUDE_CODE_MAX_CONTEXT_TOKENS`。
- **测试运行结果**:
  - `tests/test_provider_registry.py` + `tests/test_sub_agent_preflight.py` + `tests/test_codex_model_defaults.py`：**40 passed (OK)**。
  - `tests/test_install_endpoints.py`：**53/54 passed**（新增回归测试 `test_legacy_private_defaults_shadow_factory_model_upgrades_until_removed` 及全部 auto-mode / flash 测试均通过；唯一错误仍为沙箱禁止本地 TCP bind 导致的 `test_redirect_does_not_forward_gateway_key`）。
  - `tests/test_shim_subagent_delivery.py`：**12/13 passed**（唯一错误仍为沙箱禁止本地 TCP bind 导致的 `test_actual_http_handler_framing_compression_and_sanitized_400`）。
  - `tests.test_model_catalog_generation.OfficialAssemblyTests` + `SessionTemplateTests` + `tests.test_agent_sandbox.FullAccessTests`：**15 passed (OK)**。
  - `tests/test_magnitude.py`：**38/39 passed**（唯一失败仍为沙箱 `/tmp` heredoc 限制导致的 `test_provider_catalog_help_results_and_retired_provider`）。
- **残余风险**: 与初审一致（沙箱外完整复跑 bind/LaunchAgents/Seatbelt/opt-in 原生 runtime 套件、部署后真实 Claude Code `CLAUDE_CODE_AUTO_MODE_MODEL` 验证，以及 final closeout 同步提醒中明确列出私有 `endpoints.json` 升级步骤）。

