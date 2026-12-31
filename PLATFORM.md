# TOPIK 平台模式

保留个人模式。共享部署用 ClassBridge 登录，TOPIK 仅读取会话身份和会员状态，不接触密码、支付、余额或 ClassBridge 数据库。

## 首次配置

1. 在独立虚拟环境中执行 python -m pip install -r requirements.txt。按 README 核对题库与录音的使用授权，内测只放入获准对外提供的内容。原程序会直接加载 app/data 中的题库清单、正答表和译文，发布前也要核对这些文件。
2. 备份已有 data 目录，在 .env 中配置下列参数。应用启动前必须设置平台模式，默认 personal 模式保留原来的个人访问策略。请将域名换成实际的浏览器 HTTPS 来源，不带尾部斜杠。TOPIK_ACCESS_URL 仅指向可信 ClassBridge 后端，使用受保护的回环或私网地址，跨主机传输使用 HTTPS。

   ~~~dotenv
   TOPIK_MODE=platform
   TOPIK_PUBLIC_ORIGIN=https://example.com
   TOPIK_ACCESS_URL=http://127.0.0.1:8000/api/platform/v1/access
   TOPIK_PREFIX=/topik
   TOPIK_FREE_AI_DAILY=3
   TOPIK_MEMBER_AI_DAILY=50
   TOPIK_FREE_WRITING_DAILY=0
   TOPIK_MEMBER_WRITING_DAILY=3
   TOPIK_AI_WORKERS=6
   ~~~

3. 同机部署可先用下列命令启动。若 ClassBridge 使用 Docker Compose 且 API 没有映射宿主机端口，可将 TOPIK 放入同一受限容器网络并改用 http://api:8000/api/platform/v1/access，或只在回环地址映射该端口。不要将内部端口开放到公网。

   ~~~sh
   python -m uvicorn server:app --host 127.0.0.1 --port 8080 --workers 2
   ~~~

4. 在最外层宝塔或 Nginx 的同一个 HTTPS 站点加入下面两个 location。原有 /、/api/ 和 /ws/ 继续到 ClassBridge。proxy_pass 的末尾斜杠会去掉 /topik/ 前缀，子域名部署需要另行设计登录流程。不要将个人模式反代上线。

   ~~~nginx
   location = /topik { return 308 /topik/; }
   location ^~ /topik/ {
       proxy_pass http://127.0.0.1:8080/;
       proxy_set_header Host $host;
       proxy_set_header X-Forwarded-Proto $scheme;
       proxy_read_timeout 150s;
       client_max_body_size 2m;
   }
   ~~~

## 数据与并发

- 页面、API 和试卷资源均由服务端向 GET /api/platform/v1/access 校验会话。版本 1 的响应包含 user_id、member 和 version。认证服务不可用时返回 503，不退回个人密码。入口页面遇到失效会话会回到主站。
- 每个用户独立使用 data/users/用户UUID/。身份只来自后端响应。浏览器按账号保存草稿和待交试卷，旧标签页的 X-Page-Owner 与会话不一致时返回 409。切换账号后重新打开页面。
- 仅公共题目解析及词源缓存保存在 data/shared/。各账号使用独立文件锁和原子替换，同题并发生成在同一机器跨进程合并。作文内容不进共享缓存。AI 调用在独立的并发限制下运行，上限按进程计算。共享解析禁止学生强制刷新。
- 每日按韩国时间重置使用额度。命中缓存不消耗生成次数。模型请求发出前预占一次调用，供应商报错依然会占用次数。写作与其他 AI 请求分别计数。具体模型成本统计保存在各自的 ai_usage.json。
- 当前适合单机、多进程、同一持久化本地文件系统。多机部署前将 study_store.py 替换为支持事务与分布式锁的存储适配器，不能给多个实例分别挂载不共享的目录。

## 迁移与回退

旧 data 根目录和旧浏览器草稿不会自动分配给新注册用户。首次迁移时先在个人模式完成待交试卷并备份，核对原记录持有人的 ClassBridge UUID。停服后仅向该用户的空目录复制 records.json、active.json、study.json、favorites.json、notebook.json。若目标已有数据则停止并分别核对，禁止覆盖。保留原文件供回退，重启并验证两个账号互相不可见。

删除 ClassBridge 账号会使登录失效，TOPIK 的独立目录需管理员按对应 UUID 备份或清理。撤下平台时先从网关移除公开路由，再恢复个人模式。原个人数据与新平台记录不会自动合并。

运行 python -m unittest discover -s tests 可检查账号隔离、切号、草稿、并发写入和额度。测试需要项目中完整的原始本地资源，部署用内容请另行核对授权。
