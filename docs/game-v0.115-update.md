# Beta v0.115.0 兼容更新（2026-12-12，发布前验证记录）

- 源码版本：插件 0.8.8 / mod 0.1.14。
- 本地 `release_info.json`：v0.115.0，游戏提交 5b7e59a8；Steam public-beta build 27301894。
- CombatSolver：1.0.0 → 1.1.1，固定官方标签提交
  `4b70ef5ff87470330bbbf91f0f97975ac019c5eb`。不修改上游检出。
- mod 最低游戏版本升至 0.115.0，RitsuLib 最低 0.6.16；本地已安装 0.6.19。
  引用目标为 RitsuLib 的 0.114.0 API 家族，与上游 1.1.1 相同，不要求不存在的 compat/0.115.0。

## 修复内容

1. 重放多人本地玩家和敌人缩放补丁，保留新上游主线程校验、Murderous 快照信息。
2. 补齐新增球体/卡牌/能力私有状态读取；强制同步计数和生成清单继续检查漂移。
3. 移除旧箭矢销毁补丁，使用新引擎原生生命周期。
4. 策略编码器桥接新增伤害 timing 和持有旋律 API；旧训练帧格式和目录不混用。
5. 求解器新预算字段映射到原插件配置：正常默认 12 秒，接缝默认 4 秒，避免隐式变成 300 秒。
6. 多选建议增加 `choice_card_ids`，保留旧单选字段；插件按列表选择，重复卡名按不同实例处理，
   仅成功派发后推进，避免雕琢打击+第二张建议被丢弃。

## 模型检查结论

AlphaDefect 最新 main 是 `51b6ccba61d181740a040be0d76874a8f72ad544`（2026-11-28）；
相对当前固定编码器 `f77831b6` 的后续提交是训练时丢弃引擎错误回合的修复，不是新推理权重。
最新 Release `weights-v7`（2026-11-22）明确是 Defect student e / Regent student e8 的
**蒸馏前起始模型，用于论文 Appendix B 对照**，不能当成学生模型升级。
因此保留六个现有 checkpoint 的 URL、大小、SHA-256 和训练目录，不触发无意义重下载。
观测源仍为 `game-v0.114.0@f77831b6`，本地追加 v0.115.0 API 兼容补丁；这不是重新训练。

## 重现同步

```powershell
python game_mod/scripts/vendor-combat-solver.py --upstream tmp/upstreams/CombatSolver
python game_mod/scripts/vendor-alphadefect.py --archive tmp/alphadefect-f77831b-verified.zip
```

`tmp/` 归档不发布；源码再生成时应从官方固定提交重新获取。
旧游戏兼容 fixture 只验证桥接，不代表新版求解器可运行于旧游戏。
离线检查不能替代真实 Godot 界面/联机加载验证；本记录描述源码验收阶段，不代表已完成部署或发布。

## 验证结果

- 非增量 Release 构建：0 错误，11 个 nullable 警告（包括生成代码的可空状态读取）。
- Python 工作树完整回归：1977 passed；改动 Python 文件 ruff 全通过。
- SafetyTests：150 checks；SimTests：ALL PASS。
- GameApiCompatTests：当前 API 26 项，旧 API 28 项，均通过。
- 六角色求解器离线烟测：各 2 回合通过；FOOL + SILENT/DEFECT 三人根规划/回放通过。
- 新增 Data 状态 / 指挥棒 / Possess 字典根捕获烟测通过。
- 六个现有模型都完成新版游戏观测编码及真实推理；五角色完成 2 回合策略动作回放。
  SILENT 在 Survivor 的 Godot 弃牌界面处因无界面 harness 抛 NullReferenceException，
  **不计为完整策略回放通过**；需要游戏内继续验证选牌链路。
- FOOL 三人策略帧推理和动作回放：2 回合、8 次决策通过。队友未来动作仍未建模。
- 两套 vendoring dry-run：0 待写文件 / 0 陈旧文件，固定提交可重现。
- 旧 v0.114.0 的逐字节 PolicyFidelity 未重跑：本地缺少该版游戏数据。
- 未进行新版真实游戏进程加载、完整爬塔或真实 Steam 联机验证。
- 源码验收时未部署或发布；后续按用户要求推送 Git 和工坊 0.1.14，GitHub Release 与本地部署不在本次发布范围内。
