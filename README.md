# 街线短报·试读版换版成效

发行主任要在下周两张 1000 份备选印单之间选一张，并按**同一张印单**比较新旧两版的完读率，
输出「换版增幅（百分点）」与「退步区数」。服务还负责入账期间迟到回执的幂等补记、并发一致出数与重启可查。

只依赖 Python 3.11 标准库，状态保存在 WAL 模式的 SQLite 中。

## 背景口径

- 旧版实发 1000 份：北区 200、南区 800，每份一栏。
- 旧版每百份完读：北区 80、南区 20；新版当前每百份完读：北区 85、南区 15。
- 新版北区发 200/500/800 份时，若直接拿新版整体率减旧版原始印单整体率，会出现 0/18/36 个百分点；
  两地率其实与旧版持平，**拿同一张印单比较时三次增幅都应为零**（辛普森悖论，`demo`/`/v1/simpson` 复现）。
- 下周两张备选印单（各 1000 份，余下 200 份送另一区）：
  - `renewal-first`：北 200 / 南 800（保南区常订户续读）
  - `bookfair-first`：北 800 / 南 200（吃满北区书展派发位）

## 本地运行

```sh
export CATALOG_DB=data/streetline.sqlite3
python3 -m app seed            # 写入新旧两版各 1000 份回执 + 两张备选印单
python3 -m app demo            # 复现 0/18/36 假增幅，并预演两张印单的换版成效
python3 -m app simpson         # 只看辛普森演示
python3 -m app candidates      # 两张备选印单
python3 -m app --role publisher adopt examples/adopt.json --key adopt-1
python3 -m app adopted-report  # 本次采用印单 + 换版增幅 + 退步区数
python3 -m app report --order-id renewal-first
python3 -m app --role editor late-receipt --key late-1   # 补记旧版南区迟到回执
python3 -m app receipt OLD-SOUTH-LATE-0001               # 重启后仍可按原版次查到
python3 -m app audit
python3 -m pytest -q
```

当前读数下两张印单的结果（补记迟到回执前）：续读优先 -3.00 个百分点、书展优先 +3.00 个百分点，
退步区数均为 1（南区完读率 20% → 15%）。补记旧版南区那份未读完迟到回执后，续读优先变为 -2.98。

## 并发与性能

四人并发查询在测试中以 4 线程 × 各 30~100 次压测，取印单报告的第 95 百分位耗时约 3–4 毫秒，
上限要求为 90 毫秒（见 `tests/test_entry_points.py::HttpTests::test_p95_latency_under_four_concurrent_query_workers`）。
所有出数在单个只读事务的同一快照上完成；迟到回执补记期间，读者只会看到补记前或补记后的自洽结果。

## HTTP 服务

三枚不同、长度至少 24 位的 ASCII 令牌经环境变量传入：

```sh
export CATALOG_VIEWER_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
export CATALOG_EDITOR_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
export CATALOG_PUBLISHER_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
python3 -m app serve --seed          # 或 docker compose up --build -d
```

接口字段见 [HTTP 字段](docs/http.md)，口径、幂等与重启保证见 [出数与入账说明](docs/releases.md)。

## 目录结构

```text
app/
  schema.py db.py        SQLite WAL 表结构与事务
  receipts.py            回执种子、同事务快照、迟到补记与业务去重
  orders.py              备选印单与本次采用决定
  domain/
    contracts.py         版次/发行区、种子率、迟到回执、备选印单等领域约定
    metrics.py           区内率、同印单整体率、换版增幅、退步区数、辛普森演示
  service.py             事务边界与用例编排（出数与写入）
  journal.py             幂等键指纹与审计事件
  access.py              viewer/editor/publisher 三角色授权
  protocol.py http_api.py  路由、JSON 边界、并发上限
  cli*.py                命令行入口
tests/                   领域计算、印单决策、回执幂等、HTTP、并发 p95、重启持久化
examples/                印单、采用决定与回执的 JSON 样例
docs/                    HTTP 合约与口径/一致性说明
```
