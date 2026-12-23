# Business Astra 三档

1. 在已有独立 `~/.codex-agent/business` 中复用账号、配置与会话。同步时从现有 Astra 卡派生 `business`、`business-x`、`business-max` 三张卡（`gpt-6.3-astra`，依次 high、xhigh、max），仅更新基础配置的模型及默认 high。缺少独立配置时不创建账号。
2. CLI、runner 与 resume 按调用传入 `-p`，保留 runner 别名 `biz`。preflight 和 sandbox 使用相同独立 home、卡及订阅路径。同步模型卡后允许 `business_codex login` 在没有 `auth.json` 时首次登录。常规调用缺少登录仍停止，禁止回落到个人账号。
3. 三档均支持 `<provider>_codex app [workspace]` 和 `<provider>_codex_app [workspace]`。high 保留原 Business home 与状态，校验基础配置与 high 卡。xhigh 和 max 复用 Astra 的 `compose-codex-app-config.py`，仅从 Business home 读取基础配置和对应卡，各自使用 `~/.codex-agent/app-data/<provider>/home/` 和独立会话。
4. 新档缺少登录副本时，仅从 Business home 安全复制 `auth.json`，权限为 `0600`。拒绝软链和多重硬链接，复制失败或目标被抢先创建时停止启动。已有副本由各 App 维护，CLI 登录变化不会同步。需重新初始化时，退出对应 App，核对 Business 账号，仅移除该档副本后重启。
5. 使用临时 HOME、不同的模拟登录和模拟 App 入口验证三档、两种调用形式、配置来源、会话保留、登录隔离、首次登录与失败路径。同步双语 README 和 sub-agents skill。实施者只做定向检查，全套测试、审核、收尾、提交及 PR 交总控，不操作 live。
