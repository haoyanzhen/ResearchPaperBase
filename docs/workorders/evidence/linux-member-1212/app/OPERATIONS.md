# Linux 成员试用工作台

2026-12-12，v1.0。地址为 `https://192.168.252.143:18974/workspace`。Mac 到 Linux 的私网地址已经通过直接 TCP/TLS 验证。客户端须能路由至该地址。将 `member-test-ca.pem` 导入试用浏览器配置前，与 `ca-public.txt` 核对指纹及有效期；试用结束后可移除该证书。

成员凭据在部署操作者 Mac 的 `~/.local/share/rpb-member-1212/new-member.json`，目录权限 0700，文件权限 0600。用专用用户名、密码登录，在“新建 Project”表单填写名称并创建，在“项目链接”打开后可重新访问。用户级服务及数据库的持久目录均在 Linux，Mac 关闭不影响 Linux 自身运行。本实例从新数据库开始，内有专用管理员、普通试用成员和本次创建的项目。模型端点、旧专题和后台生成 Worker 均未迁入。

## 维护

- Linux 服务归 hyz 的 systemd 用户管理器所有，`loginctl show-user hyz -p Linger` 应为 yes。可执行 `systemctl --user status rpb-member-1212-web`、`systemctl --user restart rpb-member-1212-web`，用 `journalctl --user -u rpb-member-1212-web` 查看启动日志。服务绑定到指定地址，正式 API 和前端同源，登录 Cookie 具备 Secure 和 HttpOnly 属性。
- 服务目录为 `~/.local/share/rpb-member-1212/app`。独立数据库的受限角色、专用目录及恢复操作见同级交付证据 db。部署所需的数据库 URL 和新加密密钥在 Linux 的 private 目录。数据库迁移必须在独立数据库执行，服务启动验证数据库名、角色、隔离标记和迁移版本。重新启动 API 不会重建库。数据库需先就绪。
- 再现应用构建时，从对应源码运行 `cd frontend && npm ci && npm run build`；将 `package.py` 生成的包解开到 Linux 的 app/repo，逐文件与 `source.json` 验证。后端依赖来自同包的 backend/uv.lock。将 `server.py` 放在 app 中，按本目录 unit 配置及 systemd 用户级服务安装路径部署；在 Linux 的 app/tls 生成短期 IP 证书。安装流程及实际运行证据保存在本目录。
- 首次部署先在该数据库通过 `bootstrap-admin.py` 的临时回环 API 执行原生注册，再允许 Web 监听。首位用户按产品规则成为管理员，凭据仅保存在 Linux 的 private 目录。Mac 的 `register-member.py` 随后通过 HTTPS 注册真正的普通成员；重复执行会验证现有账户。公开交付材料不含密码及私钥。
- 证书到期前在受控窗口更新服务端叶证书并核对有效期、IP SAN 和 CA 链。若更换 CA，需要向成员提供新公钥和指纹，然后重启 Web 服务并重新验证。数据库和应用密钥分别保管。
