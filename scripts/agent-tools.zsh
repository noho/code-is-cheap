# Re-sourcing after an upgrade must retire the previous public functions.
unfunction local_claude local_codex local_codex_app 2>/dev/null || true

# Runner-only pre-exec error contract. Ordinary interactive calls do not use it.
_agent_tools_runner_contract() {
  local helper
  helper="$(_agent_tools_connection_helper)" || return 1
  python3 "$helper" --runner-error-contract
}

# Agent launchers use private JSON connections. Loading this file exports no keys.
# Remove inherited credentials before helpers/Agents run; this is environment
# isolation, not protection against same-user reads of the private JSON file.
_agent_tools_scrub_credentials() {
  local variable_name
  for variable_name in ${(k)parameters}; do
    [[ ${parameters[$variable_name]} == *export* ]] || continue
    case "${(U)variable_name}" in
      *KEY*|*TOKEN*|*SECRET*|*PASSWORD*|*CREDENTIAL*|*AUTHORIZATION*|ANTHROPIC_CUSTOM_HEADERS|SSH_AUTH_SOCK)
        unset "$variable_name" || return 1
        ;;
    esac
  done
}

_agent_tools_connection_helper() {
  if [[ -n "${AGENT_SANDBOX_ENDPOINT_HELPER:-}" ]]; then
    print -r -- "$AGENT_SANDBOX_ENDPOINT_HELPER"
    return
  fi
  command -v agent-endpoint.py || {
    print -u2 -- "agent-endpoint.py 不在 PATH（请运行 sync-agent-tools.sh）"
    return 1
  }
}

_claude_agent_title() {
  case "$1" in
    ds-flash)    print -r -- "ClaudeAgent-DS-Flash" ;;
    mimo)  print -r -- "ClaudeAgent-MiMo" ;;
    mimo-fast) print -r -- "ClaudeAgent-MiMo-Fast" ;;
    mimo-flash) print -r -- "ClaudeAgent-MiMo-Flash" ;;
    qwen)  print -r -- "ClaudeAgent-Qwen" ;;
    qwen-flash) print -r -- "ClaudeAgent-Qwen-Flash" ;;
    kimi)  print -r -- "ClaudeAgent-Kimi" ;;
    kimi-flash) print -r -- "ClaudeAgent-Kimi-Flash" ;;
    glm)   print -r -- "ClaudeAgent-GLM" ;;
    glm-flash) print -r -- "ClaudeAgent-GLM-Flash" ;;
    magnitude) print -r -- "ClaudeAgent-Magnitude" ;;
    magpie) print -r -- "ClaudeAgent-Magpie" ;;
    hy)    print -r -- "ClaudeAgent-HY" ;;
    hy-flash) print -r -- "ClaudeAgent-HY-Flash" ;;
    minimax) print -r -- "ClaudeAgent-MiniMax" ;;
    minimax-flash) print -r -- "ClaudeAgent-MiniMax-Flash" ;;
    *)     return 1 ;;
  esac
}

_agent_tools_base_url() {
  local helper
  helper="$(_agent_tools_connection_helper)" || return 1
  python3 "$helper" --provider "$1" --runtime "${2:-claude}"
}

_claude_agent_base_url() { _agent_tools_base_url "$1" claude; }

_claude_agent_compact_window() {
  case "$1" in
    ds-flash|mimo|mimo-fast|mimo-flash|kimi|kimi-flash|glm|glm-flash|hy|hy-flash) print -r -- "786432" ;;
    qwen|qwen-flash)         print -r -- "737712" ;;
    minimax|minimax-flash) print -r -- "524288" ;;
    magnitude)                 print -r -- "229376" ;;
    magpie)                    print -r -- "" ;;
    *)                     return 1 ;;
  esac
}

_claude_agent_max_context() {
  case "$1" in
    glm|glm-flash)   print -r -- "1000000" ;;
    magnitude) print -r -- "262144" ;;
    *)     print -r -- "" ;;
  esac
}

_claude_agent_launch() (
  emulate -L zsh
  unsetopt xtrace verbose
  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    # Command substitutions inherit traps; only this launch subshell owns errors.
    local launch_subshell=$ZSH_SUBSHELL
    TRAPEXIT() {
      local launch_return=$?
      if (( ZSH_SUBSHELL == launch_subshell )); then
        print -r -u${AGENT_RUN_ERROR_FD} -- "launcher returned before native exec (exit $launch_return)"
      fi
    }
  fi
  local agent_id="$1"
  shift
  local title="$(_claude_agent_title "$agent_id")" || return 1
  local compact_window="$(_claude_agent_compact_window "$agent_id")" || return 1
  local max_context="$(_claude_agent_max_context "$agent_id")" || return 1
  local api_timeout="" helper
  local set_title=false
  local full_access=false
  local -a claude_args=()
  _agent_tools_scrub_credentials || return 1
  helper="$(_agent_tools_connection_helper)" || return 1
  [[ "$agent_id" == magnitude ]] && api_timeout="3600000"
  while (( $# > 0 )); do
    case "$1" in
      --) claude_args+=("$@"); break ;;
      --settings|--settings=*)
        if [[ "$agent_id" == magpie ]]; then
          print -u2 -- "magpie_claude manages --settings for local credential isolation"
          return 2
        fi
        claude_args+=("$1"); shift ;;
      --full-access) full_access=true; shift ;;
      --title)
        set_title=true
        shift
        if (( $# > 0 )); then title="$1"; shift; fi
        ;;
      *) claude_args+=("$1"); shift ;;
    esac
  done
  if [[ "$set_title" == true && -n "${TMUX:-}" ]] && command -v tmux >/dev/null 2>&1; then
    tmux select-pane -T "$title" >/dev/null 2>&1 || true
  fi
  # Private credentials stay in the child environment. Magpie's settings
  # carry only a public marker to override any saved Claude credentials.
  local -a helper_args=()
  if [[ "$agent_id" == magpie && "${claude_args[1]:-}" == (--help|-h|--version|-v) ]]; then
    command claude "${claude_args[@]}"
    return $?
  fi
  [[ "$full_access" == true ]] && helper_args+=(--full-access)
  if [[ "${AGENT_SANDBOX_CLAUDE:-}" == 1 ]]; then
    claude_args=(--safe-mode --setting-sources "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --tools 'Bash,Read,Write,Edit,Glob,Grep' "${claude_args[@]}")
  fi
  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    exec python3 "$helper" "${helper_args[@]}" --launch-claude "$agent_id" --compact-window "$compact_window" \
      --max-context "$max_context" --api-timeout "$api_timeout" -- "${claude_args[@]}"
  else
    python3 "$helper" "${helper_args[@]}" --launch-claude "$agent_id" --compact-window "$compact_window" \
      --max-context "$max_context" --api-timeout "$api_timeout" -- "${claude_args[@]}"
  fi
)

ds-flash_claude() { _claude_agent_launch ds-flash "$@"; }
mimo_claude()  { _claude_agent_launch mimo "$@"; }
mimo-fast_claude() { _claude_agent_launch mimo-fast "$@"; }
mimo-flash_claude() { _claude_agent_launch mimo-flash "$@"; }
qwen_claude()  { _claude_agent_launch qwen "$@"; }
qwen-flash_claude() { _claude_agent_launch qwen-flash "$@"; }
kimi_claude()  { _claude_agent_launch kimi "$@"; }
kimi-flash_claude() { _claude_agent_launch kimi-flash "$@"; }
glm_claude()   { _claude_agent_launch glm "$@"; }
glm-flash_claude() { _claude_agent_launch glm-flash "$@"; }
magnitude_claude() { _claude_agent_launch magnitude "$@"; }
magpie_claude() { _claude_agent_launch magpie "$@"; }
hy_claude()    { _claude_agent_launch hy "$@"; }
hy-flash_claude() { _claude_agent_launch hy-flash "$@"; }
minimax_claude() { _claude_agent_launch minimax "$@"; }
minimax-flash_claude() { _claude_agent_launch minimax-flash "$@"; }

# Shared home for every managed profile (`codex -p <id>` model cards): the real
# directory ~/.codex (must not be a symlink — the desktop app's sandbox rejects
# symlink components in its writable paths). business keeps its own CODEX_HOME
# (separate ChatGPT login) and is the sole exception.
_codex_agent_home() {
  if [[ -n "${AGENT_SANDBOX_CODEX_HOME:-}" ]]; then
    print -r -- "$AGENT_SANDBOX_CODEX_HOME"
    return
  fi
  if [[ "$1" == (business|business-x|business-max) ]]; then
    print -r -- "$HOME/.codex-agent/business"
  else
    print -r -- "$HOME/.codex"
  fi
}

_codex_agent_title() {
  case "$1" in
    ds-flash)       print -r -- "CodexAgent-DS-Flash" ;;
    mimo)     print -r -- "CodexAgent-MiMo" ;;
    mimo-fast) print -r -- "CodexAgent-MiMo-Fast" ;;
    mimo-flash) print -r -- "CodexAgent-MiMo-Flash" ;;
    qwen)     print -r -- "CodexAgent-Qwen" ;;
    qwen-flash) print -r -- "CodexAgent-Qwen-Flash" ;;
    kimi)     print -r -- "CodexAgent-Kimi" ;;
    kimi-flash) print -r -- "CodexAgent-Kimi-Flash" ;;
    glm)      print -r -- "CodexAgent-GLM" ;;
    glm-flash) print -r -- "CodexAgent-GLM-Flash" ;;
    hy) print -r -- "CodexAgent-HY" ;;
    hy-flash) print -r -- "CodexAgent-HY-Flash" ;;
    minimax)  print -r -- "CodexAgent-MiniMax" ;;
    minimax-flash) print -r -- "CodexAgent-MiniMax-Flash" ;;
    magnitude)    print -r -- "CodexAgent-Magnitude" ;;
    magpie)       print -r -- "CodexAgent-Magpie" ;;
    gpt-6-astra-max) print -r -- "CodexAgent-GPT-6-Astra-Max" ;;
    gpt-6-astra-x) print -r -- "CodexAgent-GPT-6-Astra-X" ;;
    gpt-6-astra) print -r -- "CodexAgent-GPT-6-Astra" ;;
    gpt-6-sol-x) print -r -- "CodexAgent-GPT-6-Sol-X" ;;
    gpt-6-sol-max) print -r -- "CodexAgent-GPT-6-Sol-Max" ;;
    gpt-6-sol)   print -r -- "CodexAgent-GPT-6-Sol" ;;
    gpt-6-luna)  print -r -- "CodexAgent-GPT-6-Luna" ;;
    business)    print -r -- "CodexAgent-Business" ;;
    business-x)  print -r -- "CodexAgent-Business-X" ;;
    business-max) print -r -- "CodexAgent-Business-Max" ;;
    *)        return 1 ;;
  esac
}

_codex_agent_shim_port() {
  case "$1" in
    ds-flash)   print -r -- "8788" ;;
    glm)  print -r -- "8789" ;;
    glm-flash) print -r -- "8795" ;;
    hy) print -r -- "8796" ;;
    minimax) print -r -- "8797" ;;
    minimax-flash) print -r -- "8798" ;;
    qwen-flash) print -r -- "8799" ;;
    hy-flash) print -r -- "8800" ;;
    kimi) print -r -- "8790" ;;
    kimi-flash) print -r -- "8801" ;;
    mimo) print -r -- "8791" ;;
    mimo-fast) print -r -- "8794" ;;
    mimo-flash) print -r -- "8793" ;;
    qwen) print -r -- "8792" ;;
    *)    print -r -- "" ;;
  esac
}

# 走反代的 profile 在启动前确认 shim 端口有监听；否则所有模型请求都会连接失败。
_codex_agent_require_shim() {
  local agent_id="$1"
  local port="$(_codex_agent_shim_port "$agent_id")" || return 1
  [[ -n "$port" ]] || return 0
  # The external sandbox already checked the selected route. ztcp bypasses
  # HTTP_PROXY and cannot reach a shim through srt's network proxy.
  [[ -z "${AGENT_SANDBOX_CODEX_HOME:-}" ]] || return 0

  zmodload zsh/net/tcp 2>/dev/null || {
    echo "无法加载 zsh/net/tcp，跳过 shim 端口检查" >&2
    return 0
  }
  local fd
  if ! ztcp 127.0.0.1 "$port" 2>/dev/null; then
    echo "Codex 反代 shim 未运行（127.0.0.1:$port 无监听）" >&2
    echo "启动：\"$HOME/.codex-agent/bin/codex-auto-review-shim-service\" install  # 已安装过则用 restart" >&2
    return 1
  fi
  fd=$REPLY
  ztcp -c "$fd" 2>/dev/null
}

_codex_agent_require_home() {
  local agent_id="$1"
  local codex_home="$(_codex_agent_home "$agent_id")" || return 1

  [[ -d "$codex_home" ]] || {
    echo "$agent_id Codex home 不存在：$codex_home" >&2
    return 1
  }
  if [[ "$agent_id" == (business|business-x|business-max) ]]; then
    if [[ -L "$codex_home:h" || -L "$codex_home" || "$codex_home" -ef "$HOME/.codex" ||
          ( -n "${AGENT_SANDBOX_CODEX_HOME:-}" && "${AGENT_SANDBOX_CODEX_PROVIDER:-}" != "$agent_id" ) ]]; then
      print -u2 -- "$agent_id 需要独立的 business home：$codex_home"
      return 1
    fi
    local file interactive_login=false
    if [[ "${2:-}" == login && -z "${AGENT_RUN_ERROR_FD:-}" && -z "${AGENT_SANDBOX_CODEX_HOME:-}" ]]; then
      interactive_login=true
    fi
    local -a links
    zmodload -F zsh/stat b:zstat || return 1
    for file in config.toml auth.json "$agent_id.config.toml"; do
      # Login may create a missing file, but an existing one must still be independent.
      if [[ "$interactive_login" == true && "$file" == auth.json && ! -L "$codex_home/$file" && ! -e "$codex_home/$file" ]]; then
        continue
      fi
      if [[ -L "$codex_home/$file" || ! -f "$codex_home/$file" || ! -r "$codex_home/$file" ]] ||
         ! zstat -L -A links +nlink -- "$codex_home/$file" || (( links[1] != 1 )); then
        print -u2 -- "$agent_id 需要独立的普通文件：$codex_home/$file（检查登录并运行 scripts/sync-codex-agent.sh）"
        return 1
      fi
      if [[ "$file" == auth.json && "$interactive_login" == false && ! -s "$codex_home/$file" ]]; then
        print -u2 -- "$agent_id 登录文件为空：$codex_home/$file，请运行 business_codex login"
        return 1
      fi
    done
    return 0
  fi
  [[ -r "$codex_home/$agent_id.config.toml" ]] || {
    echo "$agent_id 模型卡未部署：$codex_home/$agent_id.config.toml（跑 scripts/sync-codex-agent.sh）" >&2
    return 1
  }
  case "$agent_id" in
    magpie|magnitude|gpt-6-astra|gpt-6-astra-x|gpt-6-astra-max|gpt-6-sol|gpt-6-sol-x|gpt-6-sol-max|gpt-6-luna) ;;
    *)
      local helper
      helper="$(_agent_tools_connection_helper)" || return 1
      python3 "$helper" --check --provider "$agent_id" --runtime codex --require-key || return 1
      ;;
  esac
  _codex_agent_require_shim "$agent_id" || return 1
}

# Run only inside a Magpie launcher subshell. Some clients prefer lowercase.
_magpie_codex_no_proxy() {
  local upper="${NO_PROXY:-${no_proxy:-}}" lower="${no_proxy:-${NO_PROXY:-}}"
  [[ "$upper" == '*' || ",$upper," == *,127.0.0.1,* ]] || upper="${upper:+$upper,}127.0.0.1"
  [[ "$lower" == '*' || ",$lower," == *,127.0.0.1,* ]] || lower="${lower:+$lower,}127.0.0.1"
  export NO_PROXY="$upper" no_proxy="$lower"
}

_codex_agent_app() (
  emulate -L zsh
  unsetopt xtrace verbose
  local agent_id="$1"
  shift

  if [[ "$agent_id" == (business|business-x|business-max) && -n "${AGENT_SANDBOX_CODEX_HOME:-}" ]]; then
    print -u2 -- "Business App 需要独立的 business home，不能使用 sandbox 临时配置"
    return 1
  fi

  local magpie_model=""
  if [[ "$agent_id" == magpie ]]; then
    local -a paths=()
    while (( $# )); do
      case "$1" in
        -m|--model|-m=*|--model=*)
          [[ -z "$magpie_model" ]] || { print -u2 -- "Specify one Magpie model"; return 2; }
          if [[ "$1" == *=* ]]; then
            magpie_model="${1#*=}"
          else
            shift
            magpie_model="${1:-}"
          fi
          [[ -n "$magpie_model" ]] || { print -u2 -- "Missing Magpie model"; return 2; } ;;
        --) shift; paths+=("$@"); break ;;
        -*) print -u2 -- "Usage: magpie_codex_app [-m MODEL] [workspace]"; return 2 ;;
        *) paths+=("$1") ;;
      esac
      shift
    done
    set -- "${paths[@]}"
  fi
  (( $# <= 1 )) || {
    echo "${agent_id}_codex_app: 只接受一个 workspace 路径" >&2
    return 2
  }

  _agent_tools_scrub_credentials || return 1
  _codex_agent_require_home "$agent_id" || return 1
  command -v jq >/dev/null 2>&1 || {
    echo "jq 未安装" >&2
    return 1
  }
  [[ -d /Applications/ChatGPT.app ]] || {
    echo "未找到 /Applications/ChatGPT.app" >&2
    return 1
  }

  local codex_home="$(_codex_agent_home "$agent_id")"
  local user_data="$HOME/.codex-agent/app-data/$agent_id"
  local workspace="${1:-$PWD}"
  local workspace_url
  local -a open_args

  [[ -d "$workspace" ]] || {
    echo "workspace 不存在或不是目录：$workspace" >&2
    return 1
  }
  workspace="${workspace:A}"
  workspace_url="$(jq -rn --arg path "$workspace" '"codex://threads/new?path=\($path | @uri)"')" || return 1

  local magnitude_options
  if [[ "$agent_id" == magpie ]]; then
    local helper
    helper="$(_agent_tools_connection_helper)" || return 1
    magpie_model="$(CODEX_HOME="$codex_home" python3 "$helper" --magpie-codex app --magpie-model="$magpie_model")" || return 1
  elif [[ "$agent_id" == magnitude ]]; then
    local helper digest
    helper="$(_agent_tools_connection_helper)" || return 1
    magnitude_options="$(CODEX_HOME="$codex_home" python3 "$helper" --magnitude-codex-options)" || return 1
    # Keep the catalog basename and selection options stable across HOME moves.
    setopt pipefail
    digest="$(print -r -- "$magnitude_options" |
      sed 's|^model_catalog_json=".*/|model_catalog_json="|' | shasum -a 256)" || return 1
    user_data="$user_data/${digest%% *}"
  fi
  # Only Business high keeps its original full home and session history.
  # Other tiers compose a complete config because the app cannot layer -p.
  if [[ "$agent_id" == business ]]; then
    [[ ! -L "$user_data:h" && ! -L "$user_data" ]] || {
      print -u2 -- "Business App 数据目录不能是软链：$user_data"
      return 1
    }
    mkdir -p "$user_data" || return 1
    python3 -c '
import sys, tomllib
from pathlib import Path
home = Path(sys.argv[1])
base = tomllib.loads((home / "config.toml").read_text())
card = tomllib.loads((home / "business.config.toml").read_text())
sys.exit(any(base.get(k) != card[k] for k in ("model", "model_reasoning_effort")))
' "$codex_home" || {
      print -u2 -- "Business App 默认值与 high 模型卡不一致，请运行 scripts/sync-codex-agent.sh"
      return 1
    }
  else
    command -v compose-codex-app-config.py >/dev/null 2>&1 || {
      echo "compose-codex-app-config.py 不在 PATH（是否忘了跑 sync-agent-tools.sh？）" >&2
      return 1
    }
    local app_home="$user_data/home"
    if [[ "$agent_id" == (business-x|business-max) ]]; then
      local composed_home
      composed_home="$(compose-codex-app-config.py --business-tier "$agent_id")" || return 1
      if [[ "$composed_home" != "$app_home" || -L "$app_home" ||
            -L "$app_home/config.toml" || ! -f "$app_home/config.toml" || ! -s "$app_home/config.toml" ||
            -L "$app_home/auth.json" || ! -f "$app_home/auth.json" || ! -s "$app_home/auth.json" ]]; then
        print -u2 -- "$agent_id App 合成目录不匹配或配置、登录文件不完整：$app_home"
        return 1
      fi
    else
      if [[ "$agent_id" == magpie && ( -L "$HOME/.codex-agent" || -L "$HOME/.codex-agent/app-data" ||
            -L "$user_data" || -L "$app_home" || -L "$app_home/config.toml" ) ]]; then
        print -u2 -- "Magpie App requires its own directory and config without symlinks"
        return 1
      fi
      mkdir -p "$app_home" || return 1
      local -a compose_args=(--base "$HOME/.codex/config.toml" --card "$HOME/.codex/$agent_id.config.toml" --out "$app_home/config.toml")
      if [[ "$agent_id" == magnitude ]]; then
        compose_args+=(--magnitude-options "$magnitude_options")
      elif [[ "$agent_id" == magpie ]]; then
        compose_args+=(--magpie-model "$magpie_model")
      fi
      compose-codex-app-config.py "${compose_args[@]}" || return 1
      if [[ "$agent_id" != magpie ]]; then
        [[ -f "$app_home/auth.json" ]] || cp -p "$HOME/.codex/auth.json" "$app_home/auth.json" 2>/dev/null || true
      fi
    fi
    codex_home="$app_home"
  fi
  open_args=(
    -n
    --env "CODEX_HOME=$codex_home"
    --env "CODEX_SQLITE_HOME=$codex_home"
    --env "CODEX_ELECTRON_USER_DATA_PATH=$user_data"
  )
  if [[ "$agent_id" == magpie ]]; then
    _magpie_codex_no_proxy || return 1
    open_args+=(--env "NO_PROXY=$NO_PROXY" --env "no_proxy=$no_proxy")
  fi
  open_args+=(
    -a /Applications/ChatGPT.app
    "$workspace_url"
    --args "--user-data-dir=$user_data"
  )

  /usr/bin/open "${open_args[@]}"
)

_codex_agent_launch() (
  emulate -L zsh
  unsetopt xtrace verbose
  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    # Command substitutions inherit traps; only this launch subshell owns errors.
    local launch_subshell=$ZSH_SUBSHELL
    TRAPEXIT() {
      local launch_return=$?
      if (( ZSH_SUBSHELL == launch_subshell )); then
        print -r -u${AGENT_RUN_ERROR_FD} -- "launcher returned before native exec (exit $launch_return)"
      fi
    }
  fi
  local agent_id="$1"
  shift

  local title="$(_codex_agent_title "$agent_id")" || return 1
  local codex_home="$(_codex_agent_home "$agent_id")" || return 1
  local set_title=false
  local full_access=false
  local helper arg
  local -a codex_args=()

  while (( $# > 0 )); do
    case "$1" in
      --) codex_args+=("$@"); break ;;
      --full-access) full_access=true; shift ;;
      --title)
        set_title=true
        shift
        if (( $# > 0 )); then
          title="$1"
          shift
        fi
        ;;
      app)
        if (( ${#codex_args[@]} == 0 )); then
          [[ "$full_access" == false ]] || {
            print -u2 -- "--full-access applies to CLI launches, not the desktop App"; return 2
          }
          shift
          _codex_agent_app "$agent_id" "$@"
          return $?
        fi
        codex_args+=("$1")
        shift
        ;;
      *)
        codex_args+=("$1")
        shift
        ;;
    esac
  done
  if [[ "$full_access" == true ]]; then
    for arg in "${codex_args[@]}"; do
      [[ "$arg" == -- ]] && break
      case "$arg" in
        --sandbox|--sandbox=*|-s|--approve-for-me)
          print -u2 -- "--full-access conflicts with sandbox/approve-for-me"; return 2 ;;
      esac
    done
  fi

  _agent_tools_scrub_credentials || return 1
  _codex_agent_require_home "$agent_id" "${codex_args[1]:-}" || return 1
  if [[ "$set_title" == true && -n "${TMUX:-}" ]] && command -v tmux >/dev/null 2>&1; then
    tmux select-pane -T "$title" >/dev/null 2>&1 || true
  fi

  local -a overrides=()
  if [[ "$agent_id" == magpie ]]; then
    _magpie_codex_no_proxy || return 1
    local mode=new magpie_model
    for arg in "${codex_args[@]}"; do
      case "$arg" in
        --) break ;;
        --help|-h|--version|-V) mode=help; break ;;
        -m*|--model|--model=*) mode=native ;;
      esac
    done
    if [[ "$mode" != help ]]; then
      helper="$(_agent_tools_connection_helper)" || return 1
      magpie_model="$(CODEX_HOME="$codex_home" python3 "$helper" --magpie-codex "$mode")" || return 1
      [[ -z "$magpie_model" ]] || overrides+=(--model "$magpie_model")
    fi
  elif [[ "$agent_id" == magnitude ]]; then
    local magnitude_options option
    helper="$(_agent_tools_connection_helper)" || return 1
    magnitude_options="$(CODEX_HOME="$codex_home" python3 "$helper" --magnitude-codex-options)" || return 1
    for option in "${(@f)magnitude_options}"; do
      overrides+=(-c "$option")
    done
  fi

  # Select one card in the chosen account home, including on resume.
  # `exec resume` has no -p of its own, so the flag goes right after `exec`.
  case "${codex_args[1]:-}" in
    exec|resume|review)
      codex_args=("${codex_args[1]}" "${overrides[@]}" -p "$agent_id" "${(@)codex_args[2,-1]}")
      ;;
    *)
      codex_args=("${overrides[@]}" -p "$agent_id" "${codex_args[@]}")
      ;;
  esac

  [[ "$full_access" == true ]] && codex_args=(--dangerously-bypass-approvals-and-sandbox "${codex_args[@]}")
  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    helper="$(_agent_tools_connection_helper)" || return 1
    CODEX_HOME="$codex_home" CODEX_SQLITE_HOME="$codex_home" exec python3 "$helper" --exec-native -- codex "${codex_args[@]}"
  else
    CODEX_HOME="$codex_home" CODEX_SQLITE_HOME="$codex_home" command codex "${codex_args[@]}"
  fi
)

ds-flash_codex() { _codex_agent_launch ds-flash "$@"; }
mimo_codex()     { _codex_agent_launch mimo "$@"; }
mimo-fast_codex() { _codex_agent_launch mimo-fast "$@"; }
mimo-flash_codex() { _codex_agent_launch mimo-flash "$@"; }
hy_codex()       { _codex_agent_launch hy "$@"; }
hy-flash_codex() { _codex_agent_launch hy-flash "$@"; }
minimax_codex()  { _codex_agent_launch minimax "$@"; }
minimax-flash_codex() { _codex_agent_launch minimax-flash "$@"; }
qwen_codex()     { _codex_agent_launch qwen "$@"; }
qwen-flash_codex() { _codex_agent_launch qwen-flash "$@"; }
kimi_codex()     { _codex_agent_launch kimi "$@"; }
kimi-flash_codex() { _codex_agent_launch kimi-flash "$@"; }
glm_codex()      { _codex_agent_launch glm "$@"; }
glm-flash_codex() { _codex_agent_launch glm-flash "$@"; }
magnitude_codex()    { _codex_agent_launch magnitude "$@"; }
magpie_codex()       { _codex_agent_launch magpie "$@"; }
gpt-6-astra-x_codex() { _codex_agent_launch gpt-6-astra-x "$@"; }
gpt-6-astra-max_codex() { _codex_agent_launch gpt-6-astra-max "$@"; }
gpt-6-astra_codex() { _codex_agent_launch gpt-6-astra "$@"; }
gpt-6-sol_codex()   { _codex_agent_launch gpt-6-sol "$@"; }
gpt-6-sol-x_codex() { _codex_agent_launch gpt-6-sol-x "$@"; }
gpt-6-sol-max_codex() { _codex_agent_launch gpt-6-sol-max "$@"; }
gpt_codex()         { _codex_agent_launch gpt-6-sol "$@"; }
gpt-6-luna_codex()  { _codex_agent_launch gpt-6-luna "$@"; }
business_codex() { _codex_agent_launch business "$@"; }
business-x_codex() { _codex_agent_launch business-x "$@"; }
business-max_codex() { _codex_agent_launch business-max "$@"; }

ds-flash_codex_app() { _codex_agent_app ds-flash "$@"; }
mimo_codex_app()     { _codex_agent_app mimo "$@"; }
mimo-fast_codex_app() { _codex_agent_app mimo-fast "$@"; }
mimo-flash_codex_app() { _codex_agent_app mimo-flash "$@"; }
hy_codex_app()       { _codex_agent_app hy "$@"; }
hy-flash_codex_app() { _codex_agent_app hy-flash "$@"; }
minimax_codex_app()  { _codex_agent_app minimax "$@"; }
minimax-flash_codex_app() { _codex_agent_app minimax-flash "$@"; }
qwen_codex_app()     { _codex_agent_app qwen "$@"; }
qwen-flash_codex_app() { _codex_agent_app qwen-flash "$@"; }
kimi_codex_app()     { _codex_agent_app kimi "$@"; }
kimi-flash_codex_app() { _codex_agent_app kimi-flash "$@"; }
glm_codex_app()      { _codex_agent_app glm "$@"; }
glm-flash_codex_app() { _codex_agent_app glm-flash "$@"; }
magnitude_codex_app()    { _codex_agent_app magnitude "$@"; }
magpie_codex_app()       { _codex_agent_app magpie "$@"; }
gpt-6-astra-x_codex_app() { _codex_agent_app gpt-6-astra-x "$@"; }
gpt-6-astra-max_codex_app() { _codex_agent_app gpt-6-astra-max "$@"; }
gpt-6-astra_codex_app() { _codex_agent_app gpt-6-astra "$@"; }
gpt-6-sol_codex_app()   { _codex_agent_app gpt-6-sol "$@"; }
gpt-6-sol-x_codex_app() { _codex_agent_app gpt-6-sol-x "$@"; }
gpt-6-sol-max_codex_app() { _codex_agent_app gpt-6-sol-max "$@"; }
gpt-6-luna_codex_app()  { _codex_agent_app gpt-6-luna "$@"; }
business_codex_app() { _codex_agent_app business "$@"; }
business-x_codex_app() { _codex_agent_app business-x "$@"; }
business-max_codex_app() { _codex_agent_app business-max "$@"; }

_agy_agent_title() {
  case "$1" in
    neon)       print -r -- "AgyAgent-Neon" ;;
    neon-x)     print -r -- "AgyAgent-Neon-X" ;;
    carbon)     print -r -- "AgyAgent-Carbon" ;;
    hydrogen)   print -r -- "AgyAgent-Hydrogen" ;;
    hydrogen-x) print -r -- "AgyAgent-Hydrogen-X" ;;
    *)          return 1 ;;
  esac
}

_agy_agent_model() {
  case "$1" in
    neon)       print -r -- "gemini-4-neon-high" ;;
    neon-x)     print -r -- "gemini-4-neon-xhigh" ;;
    carbon)     print -r -- "gemini-4-carbon-high" ;;
    hydrogen)   print -r -- "gemini-4-hydrogen-high" ;;
    hydrogen-x) print -r -- "gemini-4-hydrogen-xhigh" ;;
    *)          return 1 ;;
  esac
}

_agy_agent_launch() (
  emulate -L zsh
  unsetopt xtrace verbose
  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    # Command substitutions inherit traps; only this launch subshell owns errors.
    local launch_subshell=$ZSH_SUBSHELL
    TRAPEXIT() {
      local launch_return=$?
      if (( ZSH_SUBSHELL == launch_subshell )); then
        print -r -u${AGENT_RUN_ERROR_FD} -- "launcher returned before native exec (exit $launch_return)"
      fi
    }
  fi
  local agent_id="$1"
  shift

  local title="$(_agy_agent_title "$agent_id")" || return 1
  local model_slug="$(_agy_agent_model "$agent_id")" || return 1
  local set_title=false
  local full_access=false
  local -a agy_args=()

  while (( $# > 0 )); do
    case "$1" in
      --) agy_args+=("$@"); break ;;
      --full-access) full_access=true; shift ;;
      --title)
        set_title=true
        shift
        if (( $# > 0 )); then
          title="$1"
          shift
        fi
        ;;
      *)
        agy_args+=("$1")
        shift
        ;;
    esac
  done

  if [[ "$full_access" == true ]]; then
    local arg normalized
    for arg in "${agy_args[@]}"; do
      [[ "$arg" == -- ]] && break
      normalized="$arg"
      [[ "$normalized" == --* ]] && normalized="${normalized#-}"
      case "$normalized" in
        -sandbox=0|-sandbox=f|-sandbox=F|-sandbox=false|-sandbox=FALSE|-sandbox=False)
          ;;
        -mode|-mode=*|-sandbox|-sandbox=*)
          print -u2 -- "--full-access conflicts with --mode/--sandbox"; return 2 ;;
      esac
    done
  fi

  _agent_tools_scrub_credentials || return 1
  if [[ "$set_title" == true && -n "${TMUX:-}" ]] && command -v tmux >/dev/null 2>&1; then
    tmux select-pane -T "$title" >/dev/null 2>&1 || true
  fi

  local -a launch_args=(--model "$model_slug")
  [[ "$full_access" == true ]] && launch_args+=(--dangerously-skip-permissions)
  launch_args+=("${agy_args[@]}")

  if [[ -n "${AGENT_RUN_ERROR_FD:-}" ]]; then
    local helper
    helper="$(_agent_tools_connection_helper)" || return 1
    exec python3 "$helper" --exec-native -- agy "${launch_args[@]}"
  else
    command agy "${launch_args[@]}"
  fi
)

neon_agy()       { _agy_agent_launch neon "$@"; }
neon-x_agy()     { _agy_agent_launch neon-x "$@"; }
carbon_agy()     { _agy_agent_launch carbon "$@"; }
hydrogen_agy()   { _agy_agent_launch hydrogen "$@"; }
hydrogen-x_agy() { _agy_agent_launch hydrogen-x "$@"; }
