# 上线前的 HTTPS / 域名 / 隐私配置

小程序正式发布必须满足三条：**HTTPS 合法域名、已备案域名、后台配置隐私声明**。本机自签名证书只能用于浏览器调试，不能通过微信校验。

## 1. 域名与备案

准备一个已备案域名，例如 `canteen.example.com`，解析到部署服务器的公网 IP。微信公众平台 → 开发管理 → 开发设置 → 服务器域名，把 `https://canteen.example.com` 加入 request、uploadFile、downloadFile 合法域名。

## 2. 证书

在云厂商申请免费 DV 证书（阿里云/腾讯云均有一年期免费证书），下载 Nginx 格式，得到：

- `证书/server.crt`（或 `fullchain.pem`）
- `证书/server.key`

把两个文件放到后端目录 `证书/` 下。不要把私钥提交到代码仓库。

## 3. Nginx 反向代理（推荐）

`部署/nginx.conf.example` 已给出完整示例。核心是：

- 80 端口全部 301 到 443；
- 443 使用证书；
- `/api/`、`/food_images/`、`/uploads/`、`/admin` 全部代理到 `127.0.0.1:8000`；
- `client_max_body_size 20m`，否则拍照上传会 413。

修改 `server_name`、证书路径后：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

后端只监听本机更安全：

```bash
uvicorn 应用.主程序:app --host 127.0.0.1 --port 8000
```

## 4. 不用 Nginx 的临时 HTTPS

`启动后端_HTTPS.bat` 会读取 `证书/server.crt` 与 `证书/server.key`，直接以 HTTPS 启动 8000 端口。适合内网联调，不适合正式小程序（证书必须被微信信任）。

## 5. 小程序端改地址

`前端/app.js`：

```js
baseUrl: 'https://canteen.example.com/api'
```

真机调试如果仍是 HTTP，需要在微信开发者工具“详情 → 本地设置”勾选“不校验合法域名”，但这只是开发期方案，不能上线。

## 6. 隐私声明

- 小程序内已新增“用户协议与隐私说明”页面，登录页可打开。
- 微信公众平台 → 设置 → 服务内容声明 → 用户隐私保护指引，按实际收集项填写：账号信息、健康生理信息、照片、相册权限、订阅消息。
- 必须声明“健康生理信息”和“照片/相册”，否则相关接口审核会被驳回。

## 7. 上线检查清单

- [ ] 域名已备案，HTTPS 证书链完整（浏览器无警告）
- [ ] 微信后台 request/uploadFile/downloadFile 域名已配置
- [ ] `.env` 的 `APP_ENV=production`
- [ ] `ADMIN_PASSWORD`、`ADMIN_KEY`、`JWT_SECRET` 均为独立强口令
- [ ] 微信 `WECHAT_APPID`、`WECHAT_SECRET`、订阅模板 ID 已填
- [ ] 隐私保护指引已提交并通过
- [ ] 数据库已定时备份
