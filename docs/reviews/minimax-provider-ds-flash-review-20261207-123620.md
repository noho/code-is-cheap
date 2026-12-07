# Code Review

## Scope

- Mode: current changes
- Branch or PR: `feat/minimax-provider` (workspace changes; branch has no commits ahead of base)
- Base: `main`
- Output file: `docs/reviews/minimax-provider-ds-flash-review-20261207-123620.md`
- Included scope: full `git diff` of the 18 modified files plus untracked `codex-agent/profiles/minimax/config.toml`:
  `minimax` provider registration in `codex-agent/model-providers.toml`, `codex-agent/shim-routes.json`,
  `config/endpoints.example.json`, the profile card and authored catalog generation, launcher/runner registration,
  `skills/sub-agents/SKILL.md`, bilingual READMEs, and all changed tests. Also reviewed from source: the whole
  `scripts/agent-endpoint.py` merge/validation path (item B) and the shim route resolution/catalog assembly it feeds.
- Excluded scope: committed history before this workspace diff; historical `docs/` evidence; live MiniMax API calls
  (no vendor credential was available/authorized); executing install/sync/deployment against real homes.
- Parallel review coverage: 无. The task boundary prohibits dispatching sub-agents, so one reviewer performed all
  passes; no subagent coverage is claimed.
- Project instructions checked: `AGENTS.md`. The change is on an existing work branch; no commit/push/deploy was
  performed during review. The user's explicit read-only/no-subagent boundary takes precedence over the default
  review-route instructions.
- Verification performed:
  - `python3 -m unittest discover -s tests` outside the sandbox: **380 tests, OK, 28 skipped** (opt-in prerequisites).
  - The same suite inside the sandbox produced only environment failures (local port bind / here-doc temp files);
    every failing test passed when rerun outside the sandbox (`ConversionSyncTests`: 17/17).
  - Targeted B tests: `test_private_unknown_entries_are_inert_and_known_entries_still_apply`,
    `test_backup_selection_keeps_default_factory_and_json_validation_strict`,
    `test_hy_factory_override_mapping_and_old_schema_ordering`, and the malformed/known-entry tests all passed.
  - Native parser + minimax catalog: `NativeParserTests` passed with the installed `codex-cli 0.174.0`.
  - Real-Codex synthetic-upstream probe with the minimax profile: logical model `MiniMax-M4` was sent unchanged,
    the shim rewrote it to the synthetic wire model, and canary/artifact checks passed (`runtime_exit_code=0`).
  - Claude launcher probe (`minimax_claude` with a stubbed `claude`): settings carried
    `https://api.minimax.cn/anthropic`, `MiniMax-M4[1m]`, `CLAUDE_CODE_EFFORT_LEVEL=max`,
    `CLAUDE_CODE_AUTO_COMPACT_WINDOW=524288`.
  - `bash scripts/validate-skills.sh`: all skills valid. `git diff --check`: clean.

## Findings

### 01-未修复-中-README 私有连接文档仍声称 default 段未知 provider/runtime 与空 provider 对象会报错，与本次统一跳过语义相反

- **入口/函数**: 文档契约：`~/.config/agent-tools/endpoints.json` 的 `default` 校验语义；对应实现
  `scripts/agent-endpoint.py::validate_document` / `load_endpoints`
- **文件(行号)**: `README.md:154`、`README.md:160`；`README.zh.md:145`、`README.zh.md:151`（实现：
  `scripts/agent-endpoint.py:63-77`）
- **输入场景**: 用户阅读 “Private connections: default and override” 章节，在私有文件 `default` 段写入
  拼错的 provider（如 `ds-flahs`）、拼错的 runtime（如 `ds-flash.codx`）或空 provider 对象
  （`"ds-flash": {}`），并期望文档所述的失败行为。
- **实际分支**: `known is not None`（私有文件按已安装 factory 校验）时，`providers` 在第 66 行被过滤掉未知
  provider，`runtimes` 在第 74 行被过滤掉未知 runtime；因此 `elif not runtimes`（第 75 行）不会触发，未知条目
  和空 map 都不抛错。`load_endpoints` 第 144-150 行随后只合并已知条目。实测
  `validate_document({'default': {'ds-flash': {}}, 'override': {}}, FACTORY['default'])` 返回
  `{'default': {'ds-flash': {}}, 'override': {}}`；未知 provider/default 条目返回空 map。
- **预期行为**: 按本次已决语义，`default` 与 `override` 两段一致跳过已安装 factory 不存在的 provider/runtime；
  仅已知 provider/runtime 的值与策略保持严格；factory 根文档（`known=None`）保持严格。项目文档应准确描述该行为。
- **实际行为**: 实现已按上述语义工作，但两份 README 的私有连接章节仍写着 `default` “remains strict: unknown
  provider/runtime names and empty provider objects fail” / “仍严格校验：未知 provider/runtime 和空 provider
  对象均会报错”，并且 `default` 条目仍写着 “Provider/runtime names must be recognized” /
  “provider/runtime 名称必须受支持”。只有另一处的 Hy Token Plan 段落（`README.md:341`、`README.zh.md:317`）
  更新为“两段都忽略”。主文档章节与新行为、以及同一 README 的另一段互相矛盾。
- **直接证据**: `scripts/agent-endpoint.py:63-66`（provider 过滤）、`:71-77`（runtime 过滤、空 map 放行）、
  `:146-149`（防御性跳过）；`tests/test_install_endpoints.py:409-419` 明确断言空 provider 与未知 runtime
  在私有 `default` 中不报错，`:456-480` 断言未知 provider/runtime 惰性且 `--check` 退出 0。
- **影响**: 用户可能误以为 `default` 中的拼写错误会被严格拒绝；实际该条目被静默忽略并回退到 factory 默认值。
  对云端 provider 通常还会因空 key 报错，但对 `local` 等有可用 factory 默认值的连接可能表现为“配置了却没生效”
  的静默漂移，增加排障成本。属于文档契约与行为的直接冲突，而非风格问题。
- **建议改法和验证点**: 把 `README.md:154`、`README.md:160`、`README.zh.md:145`、`README.zh.md:151` 改为
  与实现一致的表述：未知 provider/runtime 在两段中惰性跳过；已知条目的字段/URL/model/key 策略仍严格；
  factory 根文档仍严格；空 provider 对象不再使私有 `default` 整体失败。可在私有连接章节直接引用
  `test_private_unknown_entries_are_inert_and_known_entries_still_apply` 的行为。验证：双语 diff 对照，
  并保留现有 B 正/反例测试。
- **修复风险（低/中/高）**: 低（仅文档；不改变实现）。
- **严重程度（低/中/高/严重）**: 中。

### 02-未修复-低-根 README 的 catalog 来源段落只把 Hy 列为仓库自编，遗漏新增 MiniMax

- **入口/函数**: 文档契约：`model-catalogs/<id>.json` 的来源/哈希说明；对应实现
  `scripts/patch-codex-model-catalog.py::minimax_catalog`
- **文件(行号)**: `README.md:569-579`；`README.zh.md:523-530`
- **输入场景**: 维护者阅读根 README 的 catalog 生成说明，判断哪些 profile 使用受跟踪官方快照、哪些由仓库
  独立编写，以及哪些条目“没有 source hash”。
- **实际分支**: 该段落写 “Eight cloud profiles use byte-verified official source snapshots … Hy separately
  uses the repository-authored compatibility entry described above”，只点名 Hy 为自编目录；同一 README 的
  `README.md:339`（中文 `README.zh.md:315`）和 `codex-agent/catalog-sources/README.md:74-91` 已明确说明
  MiniMax 也是仓库独立编写、无受跟踪 source file/hash。
- **预期行为**: 根 README 的 catalog 来源段落应同时覆盖两个仓库自编 profile（Hy、MiniMax），或至少不暗示只有
  Hy 例外。
- **实际行为**: 新增 MiniMax 后该段落未更新。虽然它没有明说“只有 Hy”，但在“八个官方快照 + Hy 例外”的
  上下文中遗漏 MiniMax，会误导对 catalog 来源和哈希完整性的判断。
- **直接证据**: `README.md:569` 的 “Eight cloud profiles … official source snapshots” 与 `README.md:579` 的
  Hy 例外句；`README.zh.md:523`、`:530` 同；`codex-agent/catalog-sources/README.md:74-80` 明确说明
  MiniMax “has no tracked source file or file hash”；`scripts/patch-codex-model-catalog.py:331-373` 不读取
  `official_source`（测试也以 `official_source` 抛错验证）。
- **影响**: 仅文档完整性与来源审计可读性；不影响运行时行为或 catalog 生成结果（生成路径本身由测试覆盖）。
- **建议改法和验证点**: 在英文段落中把 “Hy separately uses …” 扩为 “Hy and MiniMax separately use the
  repository-authored compatibility entries described above”；中文对应更新。验证：双语 diff 与
  `catalog-sources/README.md` 的 source/hash 表一致。
- **修复风险（低/中/高）**: 低（仅文档）。
- **严重程度（低/中/高/严重）**: 低。

## Open Questions

- 无。四个任务给定的事实（无 `none` 档位、context 524288、effort max、`supports_reasoning_summaries=true`）
  在同步的 code/blob 中均有直接证据；其余厂商能力声明属于验证范围问题，不阻碍对本次改动的判断。

## Residual Risk

- **未做真实厂商 API 验收**: 本次复核使用合成上游验证了 Codex 端的真实 CLI→catalog→shim→wire 路径，但未调用
  MiniMax 实际 API（无凭据/授权）。`image input`、`parallel tool calls`、`freeform apply-patch`、
  `shell_command` 以及 1M 上限等扩展声明来自改动文档/代码，未在本审查中独立对照厂商文档或实测接受度；仓库既有
  README 也声明“模拟转发不证明厂商接受”。上线前仍应由 controller 按既有流程做最小验收探针。
- **无永久性的 minimax runtime 自动化用例**: `tests/test_official_catalog_runtime.py` 已把 `minimax` 纳入
  `PROFILE_IDS` staging 和路由断言，但没有对应的 `test_minimax_*` runtime case；本次审查用同一 harness 手工
  跑通了 minimax 的合成上游 case。runner dispatch 与 Claude launcher 也仅做了本次手工探针，没有自动化覆盖。
- **Codex 解析器归一化**: 安装的 `codex-cli 0.174.0` 在 `debug models` 输出中把
  `supports_reasoning_summaries` / `supports_parallel_tool_calls` 归一化为 `null`（官方快照同样如此），并把
  `shell_type="shell_command"` 呈现为 `unified_exec`；catalog 文件本身包含任务要求的字段，但这些字段在该
  Codex 版本的实际运行时效果未独立验证。实际请求观察到的工具面为 `exec_command`、`apply_patch`、
  `view_image`、`multi_agent_v1` 等。
- **compact 值的 per-runtime 差异**: 根 README 的 “Context/compact is 524288 / 393216” 与 Codex card 一致；
  本次探针确认 Claude launcher 使用 `CLAUDE_CODE_AUTO_COMPACT_WINDOW=524288`（符合任务给的上游事实），但
  README 未区分这两个 runtime 的 compact 取值。若该差异是有意的，建议后续文档明确，避免读者误以为 Claude 也
  使用 393216。
- **沙箱/kernel 路径**: `agent-sandbox` 对 minimax 走通用云端路径（registry base URL + shim port），本次未运行
  可选 kernel-boundary 测试；该路径与既有云 provider 共用实现，未发现 minimax 专属分支。
- **沙箱内测试环境噪声**: 在默认沙箱内跑全套测试会出现 local port bind / here-doc temp 限制导致的失败；已通过
  沙箱外重跑确认全部 380 个测试通过（28 个 opt-in 跳过），因此不将这些环境失败计入改动缺陷。
