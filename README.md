# astrbot_plugin_tsn_run

西南民族大学的体适能校园跑，改成接口调用挂在 AstrBot 上，每天替你跑一趟。不用开 App，只要学号和密码。

这插件只写了这一所学校。学校入口和 openId 直接写死在 `tsn_mod/swun.py` 里，别的学校想用就自己去改——前提是对方的接口结构跟这套一样。

另外说清楚：能跑通是因为这套接口本身校验不严，能用到什么程度取决于学校那边。遇到改版或者账号被盯上，该失效就会失效。

## 装上

把目录丢进 AstrBot 的插件目录，或者用 `dist/astrbot_plugin_tsn_run.zip` 在 WebUI 里上传：

```
AstrBot/data/plugins/astrbot_plugin_tsn_run/
```

依赖三个包，一般环境里 httpx 和 pillow 已经有了，pycryptodome 可能要补：

```
pip install httpx pycryptodome pillow
```

装完重启。默认每天 06:30 跑，时间在插件配置里改。

## 准备账号

现在只要学号和密码，插件自己换 token；token 过期它也会用密码重新登，不用你管。

```
/tradd me 20230001 你的密码
```

密码是**体适能账号的密码**，不是学校统一认证的密码，这两个不是一套。如果一直是点统一身份认证进去的、从没设过体适能密码，去这里点「忘记密码」设一个：

```
https://tyxypb.swun.edu.cn/?school=swun
```

密码会明文存在 `data/accounts.json` 里。介意的话可以改成只用 `/trtoken` 塞 token，代价是 token 活不过两小时，得经常换。

为什么必须 RSA 加密：服务端拿到 `password` 会直接做 RSA 解密。发明文会抛 `IllegalBlockSizeException`，发 AES 密文解出来是乱码报密码错，只有用内置公钥 RSA 加密才对上。这条路不需要图形验证码。

还有，别在 root 过的手机上开体适能 App。它自带的检测模块发现 root 会直接退出，还可能顺手把账号报成作弊嫌疑。

## 命令

```
/trhelp
/tradd <别名> <学号> <密码>       添加账号，会先登录验证再存
/trlist                           看账号和最近结果
/trnow <别名|all>                 立刻跑一次
/trstat <别名|all>                查有效次数和里程
/trset <别名> km=2.5 type=sun time=06:30 enable=false
/trtoken <别名> <refresh_token>   手动塞 token（一般用不着）
/trdel <别名>
/trbind /trunbind                 绑定自动结果通知
```

添加的时候这样：

```
/tradd me 20230001 ********
```

成功会回你学号、姓名和当前开放的项目。如果学校只开了阳光跑，就算你配了 morning 也会自动改成阳光跑，结果里会写一句备注。

顺手兼容了老写法 `/tradd <别名> swun <token>`，但填别的学校代码会直接拒绝。

## 配置

| 键 | 说明 | 默认 |
| --- | --- | --- |
| `scheduler_enabled` | 要不要每天自动跑 | `true` |
| `initial_time` | 几点开跑 | `06:30` |
| `random_offset_minutes` | 每天前后浮动多少分钟 | `10` |
| `retry_interval_minutes` / `retry_count` | 失败重试间隔和次数 | `10` / `3` |
| `fallback_times_csv` | 兜底时间点 | `12:30,18:30` |
| `run_type` | morning / sun / freedom | `sun` |
| `run_km` | 跑多远 | `2.0` |
| `simulate_wait` | 是否等真实用时才提交 | `true` |
| `path_shape` / `path_radius_m` | 合成路线的形状和半径 | `oval` / `130` |
| `campus_lon` / `campus_lat` | 校区中心，拿不到打卡点时兜底 | 航空港校区 |
| `device` | 设备指纹，品牌机型系统版本 | Xiaomi 2211133C |

`simulate_wait` 建议留着。关掉会立刻提交，时间戳虽然还是一次完整跑步，但提交时刻会很早，看着不像人干的事。

## 跑一次是怎么跑的

先用 refresh_token 换 access_token，拉一遍跑步项目看哪个开着，再取这个项目的 setting（距离、步数、时长上下限都在里面），然后准备路线。

路线优先用你自己历史的跑步记录，这最稳，轨迹和打卡点都是真的。没跑过就退一步，用学校下发的打卡点算个中心点，在附近合成一条环线——带 GPS 抖动和速度抖动，不至于是一条完美的圆。

参数按学校的合格线反推。时长夹进 `startQualifiedTime` 和 `endQualifiedTime` 之间，步幅用「距离 ÷ 要求步数」倒算，这样总步数刚好达标。三项算完如果判不合格，插件会直接放弃提交，而不是发一条注定被判无效的记录上去。

学校要人脸的话，插件会把账号自己注册的照片拉下来，加几个随机像素后按开始、中途、结束的位置传回去。没上传过人脸就没办法，只能先去 App 里传一张。

## 提交时带的那些字段

这块花的时间最多。官方 App 每次提交带 37 个字段，其中一些是风控用的：

- `environment`：里面是 `deviceId`、`oppo`、`safe`。`oppo` 是个 JSON 字符串，塞了 root、selinux、xposed、proxy、vpn、双开、模拟器、ptrace、frida、hook、断点这 11 项的检测结果，还带 nonce、timestamp 和一个 `checksum`（去掉 checksum 后的紧凑 JSON 求 md5）。
- `d` / `f` / `m` / `h`：开发者模式、离线、以及逐点风险位的聚合计数。
- `v`：App 签名的哈希，跟着参数一起加密。
- `isValid`：三项合格线的判定结果。

插件对这些的处理是：`environment` 报一台干净机器（检测项全 false），checksum 本地算好，`f/m/h` 全 0。原因很实际——账号要是刚因为 root 被 App 举报过，再老实上报真实环境就是自己往枪口上撞。代价是这份指纹和 App 历史上报的对不上，学校真去比对设备信息是能看出来的。

字段类型也照 App 抄了：`isFaceStatus` 和 `limitStepFrequency` 是字符串，`limitSpeed`、`limitStride` 是一位小数的字符串，`uploadType` 是整数。类型错了服务端解析就出问题。

## 自己验一下

```bash
python selftest.py             # 只看轨迹生成和合格判定，不联网
python tests/e2e_mock.py       # 起一个本地假服务端，走完整提交流程
python tests/test_commands.py  # 命令层：参数解析、加号、增删改查（假客户端，不联网）
python tests/live_probe.py <学号> <密码>     # 打真接口，验登录和账号状态
```

第二个值得说。它会在本地起一个模拟服务端，签名和加解密规则跟真实的一致，收到请求后会重算 `oppo.checksum`、检查 11 项检测是不是全 false、看 `v` 在不在、`appVersion` 对不对，再按三条合格线判定。所以这个跑通了，说明发出去的包在结构上是对的。

输出大概长这样：

```
执行结果:
  run_type_label: 阳光跑
  distance_km: 2.12
  duration_s: 620
  steps: 2118
  points: 620
  判定: {'sportStatus': '1', 'remark': '模拟服务端：合格'}

风控字段校验:
  environment: True
  oppo_checksum: True
  clean_env: True
  appVersion: 2.0.26
  d/f/m/h: [0, 0, 0, 0]
  v: True
```

## 会遇到的报错

`refresh_token 已失效` —— 重新登浏览器拿新的，然后 `/trtoken`。

`接口返回 403` 或者提示进了禁跑黑名单 —— 学校端的封禁，账号级的，换设备没用，只能找管理员解。

`该学校要求人脸验证，但账号没有可用的底图` —— 先去官方 App 上传一张。

`学校当前没有开放中的跑步项目` —— 真没开，等时段。

## 换学校怎么改

`tsn_mod/swun.py` 里四个常量：

```python
SCHOOL_CODE = "swun"
CLOUD_URL = "https://tyxypb.swun.edu.cn/"
OPEN_ID = "621015f4ff714441b446eccbd2796878"
CAMPUS_LON, CAMPUS_LAT = 103.965939, 30.562634
```

前三个从体适能官方学校列表拿（`https://m.boxkj.com/app/sch/listSchoolDatas`，签名是 `appId=move&appSecret=...&timestamp=...` 排序后 md5），最后一个填校区中心坐标。

改完还得确认几件事：对方是公版（sysType=2），OAuth 客户端 id 也是学校代码，接口路径没变。这些变了一样就白搭，得重新逆。私版学校（sysType=1）走的是另一套接口，这插件完全没做。

## 代码结构

```
main.py              AstrBot 命令入口
store.py             账号和通知目标的存储
tsn_mod/swun.py      西南民族大学的固定参数
tsn_mod/sdk.py       签名、加解密、风控字段
tsn_mod/track.py     轨迹重采样和步数分桶
tsn_mod/payload.py   合格线判定和参数反推
tsn_mod/path_synth.py 合成环线
tsn_mod/service.py   一次跑步的编排
tsn_mod/scheduler.py 每日调度
```

签名这块稍微绕：每次请求会生成一个会话密钥（`md5(token+timestamp)` 取前 16 位），所有参数拼成 JSON 用 AES-ECB 加密成 `param`，这把会话密钥本身用内置公钥 RSA 加密成 `key`。签名则是把 appId 和 appSecret 各自用 AES-CBC 哈希一遍，再拼成 `k=v&...` 求 md5。所以重放请求没用——`appId` 里混了 token 和时间戳。

## 最后

用之前想清楚：这是在跟学校的规则对着干，被发现了后果自己担。我不承担任何责任，写在这里只是把话说清楚。
