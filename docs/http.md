# HTTP 字段

启动前设置 `CATALOG_VIEWER_TOKEN`、`CATALOG_EDITOR_TOKEN` 和 `CATALOG_PUBLISHER_TOKEN`，三个值须各不相同且至少 24 字符。
通过 `Authorization: Bearer …` 传递凭据。各角色可用 `CATALOG_<ROLE>_ACTOR` 绑定稳定业务账号。

角色：`viewer` 可查成效/印单/回执；`editor` 额外可补记回执、维护印单；`publisher` 额外可采用印单、看审计。

| 方法 | 路径 | 输入或作用 |
|---|---|---|
| GET | /healthz | 免鉴权；WAL 模式、当前采用印单、两版回执总数 |
| GET | /v1/profile | 场景说明与接口清单 |
| GET | /v1/simpson | 复现 0/18/36 百分点的假增幅及同印单正确算法（恒为 0） |
| GET | /v1/candidates | 两张各 1000 份的备选印单 |
| GET | /v1/adopted | 本次采用的印单 |
| GET | /v1/report?order_id=… | 按指定印单出换版增幅与退步区数；不传 order_id 用采用印单 |
| GET | /v1/adopted-report | 采用印单与其换版成效合并出数 |
| GET | /v1/receipts?edition=&region=&limit= | 按版次（old/new）、发行区（north/south）列回执 |
| GET | /v1/receipts/{receipt_id} | 按回执编号查询；重启后补记仍可查 |
| POST | /v1/orders | 新增一张南北合计 1000 份的印单（editor 起） |
| POST | /v1/adopt | 采用一张备选印单作为本次印单（publisher） |
| POST | /v1/receipts | 补记一份回执（editor 起） |
| POST | /v1/late-receipt | 补记题目指定的旧版南区迟到回执（无请求体） |
| GET | /v1/audit?after= | 审计事件（publisher） |

写请求建议带 `Idempotency-Key`。同账号同键且内容一致时重放读回首次响应；同键换内容返回 409。
即使不带幂等键，相同 `receipt_id` 也只落库一次（业务去重），重试不会重复计入。

报告字段：

- `uplift_pct_points`：换版增幅（百分点）= 新版按该印单加权整体完读率 − 旧版按**同一印单**加权整体完读率。
- `regressing_region_count` / `regressing_regions`：完读率严格低于旧版的发行区个数与名单。
- `snapshot.receipt_totals`：本次出数实际使用的两版已收回执数；增幅与区数在同一事务、同一批回执上算出。

输入错误、未授权/越权、版本或决策冲突、未找到分别返回 400、401/403、409、404，错误体带 `error` 和 `message`。
