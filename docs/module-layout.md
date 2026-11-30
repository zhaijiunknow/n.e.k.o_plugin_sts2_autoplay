# 手写代码模块布局

本次拆分保留 `STS2AutoplayService`、`STS2HeuristicPlanner` 及 Mod 两个静态服务类的调用入口。
Python 使用显式 mixin 组合；C# 使用同一命名空间下的 `partial` 类。不是复制一份旧实现再加转发，
也没有引入动态代码加载。未修改上游 vendored 引擎/编码器。

## Python 服务

| 文件 | 职责 |
| --- | --- |
| `service.py` | 服务初始化/生命周期、执行与恢复、状态协调，组合其余内部 mixin |
| `service_gameplay.py` | 联机游玩实例发现、入口路由和切换时清理旧实例计划；建房/续局仍走主机 |
| `service_settings.py` | 参数读取/应用、直播/地图配置；读取兼容旧错误值，写入仍严格校验 |
| `service_history.py` | 玩家选择、路线/血量记录、局末历史与复盘 |
| `service_host.py` | 宿主速报、聊天点评、发送与去重 |
| `service_danmaku.py` | 即时/静止画面/LLM 弹幕、生成与发送节奏 |
| `service_status.py` | 状态接口、求解器状态、最小化静态控制页快照 |

各 mixin 使用由服务构造函数初始化的共享状态，不应单独实例化。修改方法后，测试应在其所属模块
mock `time`、`monotonic`、历史写入等依赖，而不是在 `service.py` 中补一个不起作用的同名对象。

## Python 规划器

| 文件 | 职责 |
| --- | --- |
| `heuristic_planner.py` | 公共入口、计划分发与状态协调、跨领域规则；兼容导出旧常量/工具函数 |
| `planner_common.py` | 公共常量、正规化与无状态工具函数 |
| `planner_combat.py` | 战斗/出牌与目标选择 |
| `planner_choices.py` | 选牌、奖励/事件选择、牌组评估 |
| `planner_map.py` | 地图路径、联机等待/跟随策略 |
| `planner_shop.py` | 商店购买/移除评估 |
| `planner_lessons.py` | 历史教训匹配与评分 |

领域模块不要反向导入 facade；公共依赖放在 `planner_common.py`，否则容易形成循环导入。
新的领域功能优先加到对应模块，而不是继续堆入主文件。

## Mod 游戏桥接

目录均为 `game_mod/nekospire/Game/`：

- `GameStateService.cs` 保留状态组装入口和核心辅助逻辑；对应 partial 文件：
  `AvailableActions`、`Combat`、`AgentView`、`Rooms`、`Cards`、`ScreenActions`、`UiLookup`。
- `GameActionService.cs` 保留动作分发与通用处理；对应 partial 文件：
  `Combat`、`Menus`、`MenuTransitions`、`Map`、`Rewards`、`Events`、`Shop`。
- 两组 `*.Payloads.cs` 单独存放 DTO，不是另一个静态服务实例。
- 方法仍共享原类的私有成员；HTTP 路由、动作名字和数据结构未因拆分改名。
- 解析源码的测试需合并相关 partial 文件；不能假定方法全部在无后缀的主文件中。

## 前端生成文件与本地资源

- `static/control_status.json`：后台状态更新时最多每 2 秒原子写入一次，字段白名单，
  不含完整游戏状态/聊天包。前端每 5 秒读取，过期 45 秒后显示未知；隐藏页不轮询。
  首次/手动读取和实际控制操作仍使用宿主入口；快照不替代控制 API。
- `static/local-art/`：随插件分发的六张角色立绘、一张背景及来源清单；参与 Git 和插件打包，无图片时仍保留可操作的文字卡片。版权说明见 `static/assets/NOTICE.md`。
- 两者均有 Git 忽略与插件打包排除规则，不能只依赖 `.gitignore` 控制分发。

验证命令和环境要求见根目录 `AGENTS.md`。真实 Godot 界面、网络下载与实际游玩仍需单独联调。

## 联机控制目标

- 建房、继续联机存档始终使用配置中的主机客户端，不随当前游玩实例变化。
- 游玩入口（控制档位、自动玩/恢复、执行计划、选地图）和状态轮询从真实
  `/state.multiplayer.is_multiplayer` 发现主机联机局，再通过主机 `/config.coop_client_port`
  绑定猫娘。插件重启、从游戏菜单建房也适用；不凭持久化开关或残留猫娘进程判断联机。
- 发现联机后，猫娘断线不会回退控制主机；端口不可知时拒绝联机动作。本地停手仍生效。
- 切换实例清空旧快照、求解器计划和步进游标，禁止把主机算出的牌索引发送给猫娘。
- 单人仍控制主机；直接配置到联机加入端（`net_game_type=Client`）不再跳到另一个进程。
  已退出联机、要回到单人时，可显式选择 `host`；若仍在联机，后续游玩入口重新绑定猫娘。

### 直播投票

- `livestream_votes.py`：纯计票、候选白名单、隐私化状态；不读网络或执行游戏。
- `service_votes.py`：有超时的 SDK 弹幕桥接、候选重验、投票动作注册；复用联机路由。
- `integrations/neko_live/`：随包附带的直播端事件桥接与显式安装器，不自动修改运行目录。
- `livestream.py`：普通解说／投票共用窗口，暂停、切实例或重配置时一并重置。
