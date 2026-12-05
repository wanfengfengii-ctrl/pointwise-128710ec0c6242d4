# 回声排练台

导演为社区广播剧排练登记演员席位和返听线，以小整数样值试听并签出固定稿。音台按该稿逐拍发出各席返听，带教员用收场原件核对实际峰值和裁幅次数。服务使用 Python 3.11 标准库和单个 SQLite 数据库。

## 运行

在项目根目录运行以下命令。

```sh
python3 -B -m session.server --database rehearsal.sqlite3 --port 8080
python3 -B check_project.py
python3 -B -m tests.test_workday
```

第一条命令在 `127.0.0.1:8080` 提供服务。重复使用同一库会保留原场次、席位、草稿、校样、签稿、实拍和收场件。第二条命令运行由平台提供标准入口的完整回归。独立导出且尚无该入口时，可用 `python3 -B -m unittest discover -s tests -t .`。第三条命令在独立临时库和临时端口运行整日 HTTP 样例，校验后打印实测业务记录，退出码由 unittest 给出。

## 排练请求

请求体使用 UTF-8 JSON 对象。下面的 A、B 是本场席号，L 是场内线路号。路径中的场号和收场号应按一个 URL 路径段编码。修订、校样和拍号是正整数，由接口按场次解析。失败响应以 `error` 字段给出错误码。

| 请求 | 请求体 | 成功响应 |
| --- | --- | --- |
| `POST /runs` | `{"run":"workday","name":"广播剧走排","seats":["A","B"]}` | 201，`run`、`name`、`phase`、有序 `seats` |
| `POST /runs/workday/drafts` | `{"line":"L","source":"A","target":"B","gain":2}` | 201，`run`、新 `revision` 及完整 `lines` |
| `POST /runs/workday/previews` | `{"revision":1,"inputs":{"A":70,"B":1}}` | 201，`run`、`preview`、`revision`、`inputs`、`seats` 及 `contributions` |
| `POST /runs/workday/scores` | `{"score":"S","preview":1}` | 201，固定 `score` 对象及原 `preview` 对象 |
| `POST /runs/workday/open` | `{"score":"S"}` | 200，`run`、`phase`、固定 `score` 对象及 `nextTick` |
| `POST /runs/workday/ticks` | `{"tick":1,"inputs":{"A":70,"B":1}}` | 200，`run`、`tick`、实际 `score` 号、`inputs` 及 `seats` |
| `POST /runs/workday/close` | `{"close":"R"}` | 201，固定收场件 |
| `GET /reviews/R` |  | 200，同一收场件 |

固定稿对象含 `run`、`score`、`revision`、`preview` 号、登记 `seats` 和 `lines`。每条线路由 `line`、`source`、`target`、`gain` 表示。线路首次登记后两端固定，每次提交只增加一条线路或修改同号线路的增益，并产生一个完整修订。端点必须属于本场。同一场的旧修订可继续试听。首次签稿只受理当前修订的校样。同号同校样复领不受后来编辑影响，同号换校样返回 409。一个已开启的轮次始终采用开轮时的正式稿。

校样和实拍的 `seats` 条目含 `seat`、`total` 和 `output`，按席位登记顺序返回。校样的 `contributions` 按线路号排序，条目含 `line`、`source`、`target` 和 `value`。`value` 等于源席本拍已裁幅的输出乘增益。增益取 -2、-1、1、2。目标席将本地输入和全部入线贡献相加，求和后一次裁到 [-127,127]。平行线分别计入，所有分量都必须无环。样值以整数单位传入，输入对象须恰好覆盖本场全部席位。

以 A 到 B 增益 2 为例，输入 A=70、B=1，B 线贡献为 140，裁幅前为 141，实际输出为 127。次拍输入 A=15、B=0，B 输出为 30。收场件含 `close`、`run`、实际 `score` 号、`firstTick`、`lastTick`、顺序 `takes`（各含 `tick` 和 `score`）及 `seats`。示例中 B 的 `peak` 为 127，`clippedTicks` 为 1。峰值取实际输出的绝对值最大值，裁幅次数按裁幅前严格越界的拍计数，恰为正负 127 均不计入。

## 失败和复领

缺失或非法参数返回 400，未知路由、场次或所需记录返回 404。重复场号、反馈环、过期校样首次签发、开轮阶段冲突、跳拍、原拍改参、没有实拍的收场、收场号争用和收场后的新拍返回 409。首拍是 1。走拍与待收号一起提交，收场与封场一起提交。若新拍先提交，它进入收场范围；若收场先提交，新拍被拒绝。

同一拍号以原席号和原值重投，JSON 键顺序可以不同，重启或收场后仍返回保存的 200 回执。签发号在场内唯一，收场号为全局领取键。同场同收场号重投返回原 201，GET 返回相同的原件。一次失败请求不推进相应业务状态。

完整原场景位于 `tests/test_prepare.py`、`tests/test_perform.py` 和 `tests/test_review.py`。协议、重开和整日样例由 `tests/test_http.py`、`tests/test_persistence.py` 和 `tests/test_workday.py` 覆盖。

## 单拍对照听

场次至多五席，收场前后均可凭已提交的同一原拍办件。原档使用该拍实交干声，去声档只将 `mute` 席的本地干声视为零，该席收到的线路贡献照算。两档都按实际稿逐级求和裁幅。重算所需的每个未静音干声按席号和原拍区分，实际值为零也占一个干声槽。成品是指定回听席的裁后值，只能播放。同席同值的两档可共占一个成品槽，不同席的成品各有自己的槽。请求能用一份包办齐所有席的两档就签发。

| 请求 | JSON 请求体 | 成功响应 |
| --- | --- | --- |
| 控台 `POST /runs/study/listen-packs` | `{"pack":"P","tick":1,"seats":["B","C","D"],"mute":"A"}` | 201，`run`、`pack`、`tick`、原拍 `score` 号和 `bundle` |
| 返听盒 `POST /load` | 完整的控台 201 响应 | 200，`run`、`pack`、`tick` 和 `score` |
| 返听盒 `POST /listen` | `{"run":"study","pack":"P","mode":"mute"}`，原档用 `original` | 200，`run`、`pack`、`tick`、`score`、`mode` 和以席号为键的 `outputs` 整数对象 |

`pack` 为场内唯一的非空文本号。`seats` 是非空、无重复的回听席列表，同一组席位换序视为同参。`bundle` 含整数数组 `slots` 和对象 `metadata`。数组每项计一槽。元数据只记录出处、接线和槽的对应关系，随包携带的样值全部计入 `slots`。成功后重投原参返回保存的原包，适用容量按首次签发确定。字段无效返回 400，场、已提交拍或席引用查无返回 404，成功号改参或装不下返回 409。装不下的请求可原号续办。

盒内一次装一包，装入完整的新包才替换旧包。格式无效返回 400，容量不足或槽材料无法兑现整个请求返回 409，查非当前包返回 404。选档可反复进行，每次只回所选档和办件指定的席位。同一次装载在控台停止后仍可用。

回听 B、C、D 的一拍登记 A→B、A→C、A→D 增益各 2，E→D 增益 1。原干声 A、B、C、D、E 依次是 20、1、2、127、0。去声席为 A。四槽盒须能切换原档 `{"B":41,"C":42,"D":127}` 与去声档 `{"B":1,"C":2,"D":127}`，三槽拒签。原拍 D 裁前 167，仍在原收场件中计一次裁幅。

控台 `--listen-slots` 与返听盒 `--slots` 指定正整数槽容量，均默认为四。盒端可用 `python3 -B -m monitor.listen_box --port 8081 --slots 4` 单独启动，两端各有 `GET /health`。根目录的 `.pointwise-runtime.json` 提供控台启动和业务检查入口。`python3 -B -m tests.listen_pack_scenario` 运行原拍、校样、收场及盒端就绪检查。加 `--feature` 则在实现对照听后运行装包、控台停机、离线切换和重开的请求链路。检查失败时命令以非零状态退出。
