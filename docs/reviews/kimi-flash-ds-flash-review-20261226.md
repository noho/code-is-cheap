# Code Review

## Scope

- Mode: current changes（相对 `main` 的全部 workspace changes，含未跟踪新文件）
- Branch or PR: `feat/kimi-3-1-pro-kimi-flash`（未提交）
- Base: `main` = `835b45faf4ea95d7c1ee0b1cfd2efc4e97df97e1`（`Use flash classifiers for Claude providers and add flash variants (#82)`）
- Review timestamp: `20261226-090143 CST`（本机系统时钟）
- Output file: `docs/reviews/kimi-flash-ds-flash-review-20261226.md`
- Included scope:
  - 21 个已修改文件：`AGENTS.md`、`README.md`、`README.zh.md`、`codex-agent/catalog-sources/README.md`、`codex-agent/model-providers.toml`、`codex-agent/profiles/kimi/config.toml`、`codex-agent/shim-routes.json`、`config/endpoints.example.json`、`scripts/agent-endpoint.py`、`scripts/agent-tools.zsh`、`scripts/claude-agent-run`、`scripts/codex-agent-run`、`scripts/patch-codex-model-catalog.py`、`skills/sub-agents/SKILL.md`、`tests/test_install_endpoints.py`、`tests/test_model_catalog_generation.py`、`tests/test_official_catalog_runtime.py`、`tests/test_provider_registry.py`、`tests/test_shim_native_namespace.py`、`tests/test_shim_subagent_delivery.py`、`tests/test_sub_agent_preflight.py`
  - 1 个未跟踪新文件：`codex-agent/profiles/kimi-flash/config.toml`
  - 关联只读核对链路：`codex-agent/bin/codex-auto-review-shim`（route loader、`_swap`、flags）、`codex-agent/bin/codex-auto-review-shim-service`、`scripts/sync-codex-agent.sh`、`scripts/sync-agent-tools.sh`、`scripts/sub-agent-preflight`、`scripts/agent-endpoint.py`、`codex-agent/catalog-sources/kimi-model-catalogs.json`（hash）、现有 README/测试契约
- Excluded scope: 未变更生产代码的逐行走读；live 服务/网关/API 调用；真实登录与桌面 App 启动；历史 `docs/reviews`、`docs/gateflow`、`evidence` 中既有记录（仅作为历史上下文，不作为本次变更证据）
- Parallel review coverage: 无（本次为独立审核；未派发 subagent，未读取任何当前并行 review 结论）

## 变更意图与主链路核对

本次变更意图：

1. 将 `kimi` 的 Codex/Claude 模型从 `k3`/`kimi-k3`（Claude `[1m]`）升级为 `k3.1-pro`/`k3.1-pro[1m]`，目录身份由官方 `k3` 快照派生，快照字节保持不变；
2. 新增完整 provider `kimi-flash`（`k3.2-flash` / `k3.2-flash[1m]`），接入 endpoint factory、registry、shim route、profile card、派生 catalog、launcher/runner、文档与测试；
3. 将 `kimi` 加入 `AUTO_MODE_FLASH_SIBLINGS`；
4. 更新 `AGENTS.md` 的开发/审核路由规则。

逐段核对结果（均为静态代码与离线测试证据；未做网络/API 调用）：

- **`kimi` 升级一致性**：
  - 模型卡 `codex-agent/profiles/kimi/config.toml:5` 为 `k3.1-pro`，provider `kimi`，context/compact `1048576/786432`，catalog 路径 `kimi.json`。
  - shim route `codex-agent/shim-routes.json:29-40` 的 `port=8790`、`to=k3.1-pro`、`endpoint_id=kimi`、`request_prefix=/coding/v1`，并保持 `agent_message_fix`、`native_agent_request_flatten`、`native_agent_response_restore` 全开（与既有 Kimi namespace 适配一致）。
  - endpoint factory `config/endpoints.example.json:39-49` 的 Codex/Claude 上游模型分别为 `k3.1-pro` / `k3.1-pro[1m]`，URL 为 `https://api.kimi.com/coding/v1` 与 `https://api.kimi.com/coding/`。
  - catalog 生成器 `scripts/patch-codex-model-catalog.py:46-57` 将 `kimi` 映射为 `("kimi", "k3", "k3.1-pro")`；`official_catalog():139-182` 从 `k3` donor 深拷贝，仅修改 `slug`、`display_name`、`description`，原 `k3`/`k3-256k` 源条目保留，源文件 `codex-agent/catalog-sources/kimi-model-catalogs.json` 字节未变且 SHA-256 仍匹配 `61990fe8...`。
  - 升级说明 `README.md:158` / `README.zh.md:149` 明确旧私有 `default.kimi` 的 `kimi-k3`/`kimi-k3[1m]` 需手工更新；`tests/test_install_endpoints.py:194-226` 覆盖旧私有 default 遮蔽与删除后继承新 factory 值的路径。
- **`kimi-flash` 全链路一致性**：
  - 新 profile `codex-agent/profiles/kimi-flash/config.toml`：`model="k3.2-flash"`、`model_provider="kimi_flash"`、`max`、`1048576/786432`、`@HOME@/.codex/model-catalogs/kimi-flash.json`、`web_search="disabled"`。
  - registry `codex-agent/model-providers.toml:31-35`：`[model_providers.kimi_flash]` → `http://127.0.0.1:8801/coding/v1`。
  - shim route `codex-agent/shim-routes.json:161-172`：`port=8801`、`to=k3.2-flash`、`endpoint_id=kimi-flash`、`request_prefix=/coding/v1`，flags 与 `kimi` 路由完全一致（`agent_message_fix=true`、`native_agent_request_flatten=true`、`native_agent_response_restore=true`，其余 false）；loader 的 flatten-requires-restore 校验通过（`codex-agent/bin/codex-auto-review-shim:491-492`）。
  - endpoint factory `config/endpoints.example.json:51-61`：Codex/Claude 为 `k3.2-flash` / `k3.2-flash[1m]`，base URL 与 `kimi` 完全相同；父/子 endpoint 工厂地址一致供 Claude 分类器精确匹配。
  - catalog 生成器 `scripts/patch-codex-model-catalog.py:29-33,51`：`DEFAULT_PROFILES` 增加 `kimi-flash`，`OFFICIAL["kimi-flash"]=("kimi","k3","k3.2-flash")`；实际组装结果包含保留的官方 `k3`/`k3-256k`、派生 `k3.2-flash` 与独立 guardian，派生字段仅改变 `slug/display_name/description`。
  - 计数与文档：15 个第三方 profile/gateway、14 条 managed cloud route、10 个 official-snapshot profile，README/README.zh/catalog-sources README/SKILL 表与代码数量一致；`README.md:345` / `README.zh.md:321` 记录模型、URL 与端口 8790/8801。
  - launcher/runner：`scripts/agent-tools.zsh` 的 Claude/Codex title、compact `786432`、shim port `8801`、`kimi-flash_claude`/`kimi-flash_codex`/`kimi-flash_codex_app` 均存在；两个 runner 的 usage、`--list-providers` 与 dispatch 分支都包含 `kimi-flash`；`tests/test_provider_registry.py:97-196`、`tests/test_sub_agent_preflight.py:18-19`、`tests/test_install_endpoints.py:2140-2168` 覆盖 registry/route/compact/title/runner dispatch。
  - 端口集合：registry（除 magnitude）与 shim routes 均为 `8788..8801` 连续无重复，`tests/test_provider_registry.py:47-61` 断言通过；launcher 端口映射一致。
- **Claude auto-mode flash sibling**：
  - `scripts/agent-endpoint.py:56-63` 增加 `"kimi": "kimi-flash"`；`launch_claude():269-354` 默认 classifier 为本次 launch 模型，仅当 snapshot 中 sibling 的 `claude.base_url` 与所选 provider 的 `base_url` 字符串完全一致时才改用 `flash["upstream_model"]`，不读取 sibling `api_key`（`:281-285`），鉴权仍使用所选 provider 的 `value["api_key"]`（`:349`）。
  - 测试 `tests/test_install_endpoints.py:758-848` 覆盖 `kimi`/`kimi-flash` 的默认 classifier、精确 URL 匹配/尾斜杠不匹配、无 key sibling 可用、sibling 缺失回退自身模型；全部通过。
- **AGENTS.md workflow 规则核对**：
  - 实际 `codex-agent-run --list-providers`（`scripts/codex-agent-run:242`）包含 `gpt-6-astra`、`ds-flash`、`business`、`kimi-flash`；case dispatch 中 `kimi-flash`（`:293-296`）与 `business`/`biz`（`:337-340`）均为合法 provider；`agent-tools.zsh` 对应 launcher 函数存在（`kimi-flash_codex`、`business_codex`）。仓库内不存在 `gpt-6-business` 这一 provider 名称。
  - 因此 `AGENTS.md:6-8` 的 provider 名称与 `codex-agent-run` 实际列表及 dispatch **一致、自洽**：plan/implement/fix 的 `gpt-6-astra` + `ds-flash` 备用、两位 review 路由 `business` 与 `kimi-flash`（均为 Codex runtime）+ 各自 `ds-flash` 备用均为真实可用 provider 名称；此判断仅核对名称/runner 能力一致性，不评价路由选择本身。运行前提是 `business` 的独立 home/login 与 `kimi-flash` 的非空 API key/已同步 card/catalog/provider/route 8801 已按文档部署（正常安装/同步流程产物）。

## Findings

### 1-未修复-[低]-`patch-codex-model-catalog.py` 模块 docstring 仍声称只应用 GLM/Qwen 派生，遗漏本次新增的 Kimi/Kimi Flash 派生

- **入口/函数**: `scripts/patch-codex-model-catalog.py` 模块 docstring（`OFFICIAL` 与 `official_catalog()` 的生成器契约说明；也是 CLI `--help` 描述的来源）
- **文件(行号)**: `scripts/patch-codex-model-catalog.py:4-7`（“Only the user-authorized GLM and Qwen identity derivations ...”）；对照实际映射 `scripts/patch-codex-model-catalog.py:46-57`（新增 `kimi`/`kimi-flash` 派生）与已更新的文档 `codex-agent/catalog-sources/README.md:44-53`、`README.md:685` / `README.zh.md:634`
- **输入场景**: 维护者或审核者依据生成器头部说明判断“哪些模型身份属于用户授权的派生改写”，例如审计源快照与授权范围、或在新增/删除派生 profile 时确定生成器契约。
- **实际分支**: 代码静态读取 `scripts/patch-codex-model-catalog.py` 顶部 docstring；该文本仍只说 “Only the user-authorized GLM and Qwen identity derivations ... are applied. Qwen Flash maps directly ...”。
- **预期行为**: 生成器的权威契约说明应与 `OFFICIAL` 实际行为及 catalog-sources README 一致，明确列出/概括 GLM（`glm`, `glm-flash`）、Kimi（`kimi`, `kimi-flash`）、Qwen（`qwen`）的派生身份以及 `qwen-flash` 的直接映射。
- **实际行为**: docstring 对派生范围的描述已过时，与实际执行 `kimi`/`kimi-flash` 的 `selected_slug != source_slug` 派生分支（`scripts/patch-codex-model-catalog.py:139-148`）不一致；运行期行为不受影响。
- **直接证据**: `scripts/patch-codex-model-catalog.py:4-7` 与 `:46-57`、`:141-148` 直接对照；`codex-agent/catalog-sources/README.md:44-53` 已改为 “GLM, Kimi and Qwen use user-authorized derived identities”，但生成器自身 docstring 未同步。
- **影响**: 文档/维护认知漂移：读者可能误以为 Kimi 派生不属于生成器声明的授权范围，或按错误契约审查/扩展 `OFFICIAL`；无运行期错误、无数据或状态变更。
- **建议改法和验证点**: 将 `scripts/patch-codex-model-catalog.py:4-7` 更新为同时提及 Kimi/Kimi Flash 派生（可概括为 “user-authorized derived identities listed in `OFFICIAL`”，避免今后再按 family 手写枚举）；可顺手更新 `--help` 首行描述以覆盖派生身份。无需新增运行期测试，核对 docstring 与 `OFFICIAL`/catalog-sources README 一致即可。
- **修复风险（低）**: 仅修改 Python docstring/CLI 描述文本，不影响生成结果、哈希或安装行为。
- **严重程度（低）**

## Open Questions

- `AGENTS.md:7` 规定若任一 reviewer 不可用，可用 `ds-flash` 作为该 reviewer 的备份；若 `business` 与 `kimi-flash` 同时不可用，按字面规则两者都可退回 `ds-flash`，此时“preserving independent parallel review with the other reviewer”在进程/会话独立性上仍成立，但两位 reviewer 不再使用不同 provider。是否需要在规则中限制“仅单一 reviewer 失败时允许备份”或允许双备份，属于 controller 工作流策略选择，不构成 provider 名称/runner 能力错误。
- 旧版 Kimi Codex 会话记录的 logical model 为 `k3`（旧 card/route）：若用户绕过 launcher 直接执行裸 `codex resume <session-id>` 使请求以 `model: "k3"` 发往 8790，shim 的 `_swap` 只匹配 `route["to"]=k3.1-pro` 与 `codex-auto-review`（`codex-agent/bin/codex-auto-review-shim:121-132,656-674`），不会把旧 `k3` 改写为新模型或旧上游 `kimi-k3`。这是否需要兼容别名属于产品/迁移决策；通过仓库 launcher（`kimi_codex resume` 会传 `-p kimi`）时 card 模型为 `k3.1-pro`，不触发该问题。真实 Codex 是否会以旧模型发起请求及 Kimi 上游是否接受裸 `k3` 未在本次离线审核中验证。

## Residual Risk

- **已执行验证**：`git diff main --check` 通过；修改/新增 JSON（`config/endpoints.example.json`、`codex-agent/shim-routes.json`）与 TOML（`model-providers.toml`、`kimi/config.toml`、`kimi-flash/config.toml`）解析通过；`tests.test_provider_registry`、`tests.test_sub_agent_preflight`、`tests.test_model_catalog_generation.OfficialAssemblyTests`、`tests.test_model_catalog_generation.NativeParserTests` 共 44 项全部通过（含真实本机 `codex debug models` 解析全部 15 个组装目录）；`tests.test_shim_native_namespace` 非 socket 的 `RequestContracts`/`ResponseContracts` 与 `tests.test_shim_subagent_delivery` 的 route flag/transform 测试通过；`tests.test_shim_native_evidence` 36 项通过；`tests.test_sync_skills` + `tests.test_repair_codex_reasoning_history` 23 项通过；`tests.test_model_catalog_generation.ConversionSyncTests` 的 21 项中 16 项通过（含同步成功/幂等/回滚、15 个 profile），5 项失败均由 sandbox 禁止 zsh heredoc 临时文件（`can't create temp file for here document: operation not permitted`）级联导致；`tests.test_install_endpoints` 54 项中仅 `test_redirect_does_not_forward_gateway_key` 因 sandbox 禁止本地 loopback bind 报 `PermissionError`，其余 53 项（含新增 Kimi/Kimi Flash contract、legacy default、auto-mode sibling、runner dispatch）通过；完整 `python3 -m unittest discover -s tests` 共 454 项，6 failures / 119 errors 均为 sandbox 的 loopback bind、`/private/tmp` 或 Seatbelt/权限限制，未发现与本次变更相关的新失败。
- **未执行/未验证**：未设置 `OFFICIAL_CATALOG_RUNTIME_TESTS=1`，因此 `test_official_catalog_runtime.py` 的真实 native CLI 工作流（含更新后的 `test_kimi_native_logical_wire_separation` 对 `kimi`/`kimi-flash` 的端到端断言）未运行；未做任何真实 Kimi/GPT/Claude 网关或 API 调用，未验证真实 Claude Code 分类器执行、`kimi-flash` 厂商可用性/权限或真实桌面 App 启动。
- **测试覆盖缺口**：`kimi-flash` 没有独立的真实 native runtime/namespace capture 证据或 live probe（复用 `kimi` 的 route flags 与 generic shim 契约测试）；`test_model_catalog_generation.py` 的卡片负例只针对 `kimi` 卡，未单独对 `kimi-flash` 卡跑全部错误变体（共享同一生成路径与该卡正例已通过）。
- **升级残留风险**：已有安装的私有 `~/.config/agent-tools/endpoints.json` 仍由用户手工迁移（README 已提供 `kimi` 更新步骤与 `kimi-flash` 需非空 key 的说明，sync 不修改私有文件）；未更新 `default.kimi` 的旧安装会继续把逻辑 `k3.1-pro` 映射到私有旧上游模型 `kimi-k3`，属于已在文档披露的既有迁移模型。旧 `k3` 会话经裸 `codex resume` 的模型字符串兼容性见 Open Questions。

## Re-review (2026-12-26)

- **复审范围**：`git status --short` 与 `git diff main` 核对当前工作树；重点复核修复涉及的 4 个文件：`AGENTS.md`、`scripts/patch-codex-model-catalog.py`、`README.md`、`README.zh.md`。未修改源码，未做网络/API 调用，未派发 subagent。
- **Finding 1（Low，stale docstring）→ 已解决**：
  - `scripts/patch-codex-model-catalog.py:4-7` 现为 “Only the user-authorized identity derivations defined in OFFICIAL and independent native guardian transport adaptations are applied. The qwen-flash profile maps directly to its tracked official entry.”，与 `OFFICIAL`（`:48-59`，含 `kimi`/`kimi-flash` 派生）及 `codex-agent/catalog-sources/README.md:44` 一致；不再按 family 手写枚举（后续新增派生无需再改 docstring）。
  - 验证：`python3 scripts/patch-codex-model-catalog.py --help` 正常输出、`py_compile` 通过；全仓（`tests/`、`scripts/`、`codex-agent/`、两份 README）无 “GLM and Qwen” 旧表述残留；`git diff main --check` 通过。
- **Open Question 1（AGENTS.md 双 `ds-flash` 备份）→ 已解决**：
  - `AGENTS.md:7` 明确 `ds-flash` 备份 “applies only while the other primary reviewer (`business` or `kimi-flash`) is available”，两位主 reviewer 均不可用时 “must pause the review gate and ask the user how to proceed”，并明确 “Do not dispatch both reviews to `ds-flash`”。
  - 与 `AGENTS.md:6`（`gpt-6-astra` 的独立 `ds-flash` 备份）及 `AGENTS.md:20` 的收束说明一致；三种情形（单方失败→备份、另一方仍为主 reviewer；双方失败→暂停询问）逻辑自洽，不再存在字面允许双备份的歧义。
- **Open Question 2（旧 `k3` 裸 resume 兼容）→ 按产品决策关闭（document-only）**：
  - Controller 记录 live-probe `api.kimi.com` 对 `k3`/`kimi-k3`/`k3-256k` 仍返回 HTTP 200，用户明确 “不考虑兼容性”，故不加 shim legacy alias 属已裁决范围；本次复审未重复网络验证。
  - 文档已披露实际行为：`README.md:158` / `README.zh.md:149` 说明记录逻辑模型 `k3` 的旧会话裸 `codex resume <session-id>` 仍留在 `k3`（shim 不再改写 `k3`、网关仍接受），并给出切换到 `k3.1-pro` 的方式（`kimi_codex resume <session-id>` 或新建会话）。
  - 静态核对文档与代码一致：`codex-agent/shim-routes.json:29-40` 的 `to` 已从 `k3` 改为 `k3.1-pro`；`codex-agent/bin/codex-auto-review-shim:656-657,674` 的 `_swap` source 取 `route["to"]`，请求模型 `k3` 不匹配故原样透传；`scripts/agent-tools.zsh:531` 的 `kimi_codex` 走 `codex -p kimi`，卡片 `codex-agent/profiles/kimi/config.toml:5-6` 为 `k3.1-pro`/`kimi`，与旧会话同 provider（within-provider 切换路径见 `README.md:574-575`）。
  - 升级说明段落拆分（`README.md:158-160`、`README.zh.md:149-151`）保留了原有 flash 连接条目说明，中文表述与英文一致；Markdown 结构正常。
- **新缺陷检查**：未发现修复引入的新缺陷。仅记录两处非阻塞观察：docstring 概括为 “defined in OFFICIAL” 后不再逐项列出直接映射 profile（`ds-flash`/`mimo*` 与既有 `qwen-flash` 说明方式保持原状，无回归）；旧 `k3` 会话的具体 runtime 行为（Codex `-p kimi resume` 实际切换模型与网关接受度）依赖 controller 的 live probe 与既有 README 通用 resume 契约，本次离线复审未执行端到端验证。
- **结论**：原 Low finding 已修复；两个 Open Questions 均按 controller 裁决与文档/代码静态一致性关闭；未引入新的正确性、稳定性或维护性缺陷。
