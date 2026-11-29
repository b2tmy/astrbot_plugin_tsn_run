# astrbot_plugin_tsn_run

体适能（TiShiNeng / 北京体适能）校园跑每日自动打卡插件，走纯接口，不需要开 App。

- 按学校下发的合格线（时长 / 距离 / 步数）反推参数，保证 `isValid=1`
- 有历史跑步记录就复用真实轨迹，没有就用校区打卡点合成环线
- 学校要求人脸验证时，自动用账号自己注册的照片重传
- 多账号、每天定时、失败重试、结果主动通知
- 只用 `refresh_token`，不碰账号密码

---

## 一、装插件

把整个 `astrbot_plugin_tsn_run` 目录放到 AstrBot 的插件目录：

```
AstrBot/data/plugins/astrbot_plugin_tsn_run/
```

或用打包好的 `dist/astrbot_plugin_tsn_run.zip` 在 WebUI 里上传安装。依赖：

```
httpx>=0.27
pycryptodome>=3.20
pillow>=10.0
```

重启 AstrBot 后在插件配置里按需调整（默认每天 06:30 跑一次）。

---

## 二、拿 refresh_token（关键一步）

**不要在 root 手机上开体适能 App**，它的反作弊会检测 root 并把账号标成作弊嫌疑。正确做法是只用浏览器登录体适能 H5。

1. 浏览器打开 `https://<学校入口>/?school=<学校代码>`，例如
   `https://tyxypb.swun.edu.cn/?school=swun`
2. 用统一身份认证登录（这一步的密码是学校统一认证的密码）
3. 按 F12 → Console，执行：

```js
copy(localStorage.getItem('refreshToken'))
```

4. 剪贴板里那串 UUID 就是 `refresh_token`

> 手机上也能取：用 Chrome 远程调试连手机，或者登录后把浏览器数据导出。最省事还是在电脑浏览器上登录一次。

---

## 三、命令

| 命令 | 作用 |
| --- | --- |
| `/trhelp` | 查看帮助 |
| `/tradd <别名> <学校代码> <refresh_token>` | 添加账号（会立刻验证 token 并打印学号姓名） |
| `/trlist` | 账号列表、启停、今天是否已完成 |
| `/trnow <别名\|all>` | 立刻跑一次（后台执行，完成后回报） |
| `/trstat <别名\|all>` | 查有效次数和里程 |
| `/trset <别名> km=2.5 type=sun time=06:30 enable=false` | 改参数 |
| `/trtoken <别名> <refresh_token>` | 换新 token |
| `/trdel <别名>` | 删账号 |
| `/trschool <关键词>` | 查学校代码 |
| `/trbind` / `/trunbind` | 绑定/解绑结果通知会话 |

添加示例：

```
/tradd me swun 27b1b990-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

---

## 四、配置项

| 键 | 说明 | 默认 |
| --- | --- | --- |
| `scheduler_enabled` | 是否启用每日自动跑 | `true` |
| `initial_time` | 每日开跑时间 | `06:30` |
| `random_offset_minutes` | 每天随机浮动分钟数 | `10` |
| `retry_interval_minutes` / `retry_count` | 失败重试间隔与次数 | `10` / `3` |
| `fallback_times_csv` | 兜底时间 | `12:30,18:30` |
| `run_type` | morning / sun / freedom | `sun` |
| `run_km` | 目标距离 | `2.0` |
| `simulate_wait` | 是否等跑完所需时间再提交 | `true` |
| `path_shape` / `path_radius_m` | 合成路径形状与半径 | `oval` / `130` |
| `campus_lon` / `campus_lat` | 拿不到打卡点时的校区中心 | `0` |
| `device` | 设备指纹（品牌/机型/Android 版本） | Xiaomi 2211133C |

---

## 五、几个必须知道的坑

**1. refresh_token 会被轮换，旧的一用就整族作废**

服务端每次刷新都会换发新的 refresh_token。插件已经做了自动回写，但注意：

- 同一个 token 不要在多处同时用（比如手动脚本和插件同时刷），会触发重用检测，整族失效
- 失效后重新在浏览器登录一次，用 `/trtoken <别名> <新token>` 换上

**2. root 手机上别开 App**

App 的 `lishang` 反作弊会检测 root（并加载 `libemulator_check.so` / `libproperty_get.so`），检测到就 `System.exit(0)` 闪退，同时可能把账号上报成作弊嫌疑，直接进禁跑黑名单。

**3. 黑名单是账号级的，换设备没用**

被封后接口会返回：

```
系统检测到您有作弊嫌疑已被拉入禁跑黑名单，请规范跑步行为
```

或者跑步相关接口直接 403。这是服务端判定，插件无法绕过，只能找学校管理员解除。

**4. 只支持公版学校（sysType=2）**

私版（sysType=1）走的是另一套接口（`appAddSportRecord` + AES-CBC + MD5），本插件没实现。

**5. 学校只开某个项目时插件会自动切换**

比如只开了阳光跑，即使配置 `run_type=morning` 也会自动改用阳光跑，结果里会带备注。

---

## 六、自检

```bash
# 核心引擎（不需要网络）
python selftest.py

# 端到端：本地模拟服务端，验证签名/加密/轨迹/提交/判定
python tests/e2e_mock.py

# 真实接口联调（需要一个有效 refresh_token）
python tests/live_probe.py <学校代码> <refresh_token>
```

`e2e_mock.py` 通过时的输出：

```
执行结果:
  run_type_label: 阳光跑
  distance_km: 2.13
  duration_s: 680
  steps: 2130
  points: 679
  判定: {'sportStatus': '1', 'remark': '模拟服务端：合格'}
  资格: {... 'isValid': 1}
✅ 端到端验证通过
```

---

## 七、实现要点

| 模块 | 作用 |
| --- | --- |
| `tsn_mod/sdk.py` | 签名（appId/appSecret 二次哈希 + AES-CBC + MD5）、AES-ECB 参数加密、RSA 传 key、风控字段 |
| `tsn_mod/track.py` | 沿折线重采样、速度抖动、60 秒步数分桶、生成 `a/c/e/i/l/o/s/t` 轨迹 |
| `tsn_mod/payload.py` | 时长窗口、步幅反推、合格性判定 |
| `tsn_mod/path_synth.py` | 椭圆/圆角矩形环线合成 + GPS 抖动 |
| `tsn_mod/service.py` | 一次跑步的完整编排 |
| `tsn_mod/scheduler.py` | 每日时间槽与重试 |
| `store.py` | 账号与通知目标存储（JSON，原子写） |

### 风控字段（和官方 App 逐字段对齐）

提交 `addExerciseRecord` 时共 37 个字段，与 App 2.0.26 完全一致，不多不少。其中风控相关的是：

| 字段 | 内容 | 插件怎么生成 |
| --- | --- | --- |
| `environment` | 嵌套对象 `{deviceId, oppo, safe}` | `sdk.build_environment()` |
| `environment.oppo` | JSON 字符串：`auth` + 11 项检测（root/selinux/xposed/proxy/vpn/separation/emulator/ptrace/frida/hook/breakpoint）+ `nonce` + `timestamp` + `checksum` | 全部报 `false`，`checksum = md5(去掉 checksum 后的紧凑 JSON)` |
| `environment.safe` | JSON 字符串：`sign/root/emulator/hook/debug/breakpoint` + `supported_abis` | `sign=true`，其余 `false`，abis 取设备指纹 |
| `d` | 开发者模式 + 离线次数 | `0` |
| `f` / `m` / `h` | 轨迹点风险位聚合（假定位/模拟器/hook） | `0`，因为逐点没有风险位 |
| `isValid` | 三项合格线判定 | 本地按 setting 算，提交前若不为 1 直接放弃 |
| `v` | App 签名哈希 | 内置常量，经会话 AES 加密后放进 `param` |
| `signatureMD5` | 安装包签名 MD5 | 请求公共字段里的常量 |

字段类型也按 App 来：`isFaceStatus`、`limitStepFrequency` 是字符串，`limitSpeed`/`limitStride` 是一位小数串，`uploadType` 是整数。

本地模拟服务端 `tests/mock_server.py` 会**真的校验**这些字段（oppo checksum 重算、检测项是否全 false、`v` 是否存在），缺任何一个都判不合格——所以 `tests/e2e_mock.py` 跑通就等于风控字段是对的。
