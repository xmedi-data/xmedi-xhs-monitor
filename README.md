# xmedi-xhs-monitor · 小红书笔记监控

定时监控指定小红书号的笔记更新，新笔记自动归档到 SQLite，可选拉取笔记详情（点赞/评论/收藏/分享数、正文），并可通过 Webhook、Server酱或邮件推送通知。

数据来自[极媒数据](https://www.xmedi.cn)开放 API（小红书数据接口），按次计费、成功才扣费。

## 解决什么问题

- 需要持续跟踪一批小红书号（竞品、达人 KOL、客户账号）的发笔记动态，不想人工刷。
- 新笔记需要落到自己的数据库里做归档，后续做数据分析或接入 AI 流程。
- 笔记发布后想第一时间收到通知（Webhook / 微信 / 邮件）。

## 运行效果

以下为本机真实运行输出（监控「人民日报」，`fetch_detail: true`）：

```
2026-12-13 15:34:16 INFO 账户余额：500 分
2026-12-13 15:34:21 INFO 「人民日报」发现 20 条新笔记

小红书号「人民日报」发布新笔记
标题：……
发布时间：2026-12-13T05:00:14Z
数据：点赞 1206 / 评论 0 / 收藏 121 / 分享 36
类型：video
链接：https://www.xiaohongshu.com/explore/6b1d69f00000000013008d8a
笔记 ID：6b1d69f00000000013008d8a

2026-12-13 15:36:59 INFO 本轮完成：新笔记 20 条，费用 0 分，错误 0 个
```

第二轮（同一批笔记已在库里）：

```
2026-12-13 15:37:19 INFO 「人民日报」无新笔记（检查 20 条）
```

真实接口返回示例见 [examples/](examples/)。

## 支持平台

本仓库专注**小红书**。姊妹仓库：公众号文章监控 [xmedi-wechat-monitor](https://github.com/xmedi-data/xmedi-wechat-monitor)、视频号监控 [xmedi-channels-monitor](https://github.com/xmedi-data/xmedi-channels-monitor)、抖音监控 [xmedi-douyin-monitor](https://github.com/xmedi-data/xmedi-douyin-monitor)；其他平台数据接口见[极媒 API 目录](https://www.xmedi.cn/catalog)。

## 架构

```
cron/计划任务/常驻进程
        │
        ▼
   monitor.py ──► xmedi_client.py ──► 极媒 API（api.xmedi.cn）
        │                                    │
        ▼                                    │ 按次计费
   storage.py（SQLite 去重/归档）             │ 成功才扣费
        │                                    │
        ▼                                    │
   notify.py（Webhook / Server酱 / 邮件）◄───┘
```

每轮处理顺序：**先落库 → 再补详情 → 最后通知**。新笔记先写入 SQLite，之后才拉取详情；某一篇拉取失败不会卡住后续笔记，也不会丢——该篇以「待补」状态留在库里，下一轮自动重试（每轮补查上限 30 篇，积压会分摊到后续轮次）。通知在最后进行，通知失败只影响提醒，不影响归档。

调用的极媒接口：

| 用途 | 接口 | 说明 |
| --- | --- | --- |
| 按关键词搜用户 | `xhs.search.users` | 首次配置时解析 user_id |
| 用户笔记列表 | `xhs.users.notes` | 每轮监控调用 |
| 笔记详情 | `xhs.notes.detail` | 可选，互动数（点赞/评论/收藏/分享）、正文、图集数 |
| 余额查询 | `account.balance` | 免费，启动时自检 |

为什么需要详情接口：笔记列表返回的是标题、封面、发布时间、链接等基础字段，**不含互动数**（列表 schema 里虽然列了 `stats` 等字段，但实测不交付）。互动数和正文在 `xhs.notes.detail` 里，所以开了 `fetch_detail` 才会逐条补查。

## 安装

要求 Python 3.8+，仅一个依赖 PyYAML。

```bash
git clone https://github.com/xmedi-data/xmedi-xhs-monitor.git
cd xmedi-xhs-monitor
pip install -r requirements.txt
```

## 配置

1. 在 [xmedi.cn](https://www.xmedi.cn) 注册并创建 API Key（控制台：https://www.xmedi.cn/console）。
2. 设置环境变量（Key 不写入任何文件）：

```bash
# Windows PowerShell
$env:XMEDI_API_KEY = "xm_live_..."
# macOS / Linux
export XMEDI_API_KEY="xm_live_..."
```

3. 复制 `config.example.yaml` 为 `config.yaml`，填入要监控的小红书号。

不知道小红书号的 `user_id`？用内置的搜索工具：

```bash
python monitor.py --search "昵称关键词"
```

会打印候选账号的昵称、user_id 和主页链接。昵称可能重名，按主页链接确认目标后复制进 `config.yaml`。

也可以直接填小红书 App 里「分享主页」复制的链接作为 `share_url`，但建议用 `user_id`：两个标识在数据库里是不同的命名空间，中途换标识会把历史笔记当成新笔记重新入库、重新通知。

## 运行

```bash
# 持续运行（按 config.yaml 的 interval_minutes 轮询，默认 30 分钟）
python monitor.py

# 只跑一轮（配合 cron / Windows 计划任务）
python monitor.py --once
```

## 定时运行

**Linux cron**（每 30 分钟）：

```
*/30 * * * * cd /opt/xmedi-xhs-monitor && XMEDI_API_KEY=xm_live_... /usr/bin/python3 monitor.py --once >> monitor.log 2>&1
```

注意：上面这种写法会把 Key 留在 crontab 文本里。生产环境建议把 `export XMEDI_API_KEY=...` 放进权限受限的 `.env` 或启动脚本（`chmod 600`），crontab 里改用 `bash -c 'source /opt/xmedi-xhs-monitor/.env && ...'`。

**Windows 计划任务**：程序 `python.exe`，参数 `monitor.py --once`，起始位置填仓库目录，触发器按需设置；在系统环境变量中配置 `XMEDI_API_KEY`。

## 错误处理与日志

- 单账号失败不影响其他账号，错误计数写入日志。
- 余额不足（`INSUFFICIENT_BALANCE`）时监控主动停止并提示充值，避免无效轮询——失败调用不扣费。
- 通知发送失败只记警告，不影响归档。`notified=1` 表示「通知流程已执行」，不代表消息一定送达；notify 内部只做一次尝试不自动重发。
- 详情拉取失败的笔记入库为待补状态（`want_detail` 标记），下一轮自动补查；`fetch_detail: false` 期间入库的笔记不会被追溯补查。
- 旧版本的数据库文件首次打开时会自动升级（补 `want_detail` 列），历史数据不受影响、不会重复通知。
- 所有笔记落库前以 `note_id` 去重，重复轮询不会产生重复记录或重复通知。
- 偶发网络错误（连接重置等）客户端自动重试一次。

## 配置注意事项

- **账号标识确定后尽量不要换**：`user_id` 和 `share_url` 在数据库里是不同的 `user_key` 命名空间，中途更换会把同一账号的历史笔记当成新笔记重新入库、重新通知。建议一开始就用 `user_id`。
- 接口返回里的 `id` 字段已标记废弃（官方说明 2027-01-31 起不再交付），与 `user_id` / `note_id` 同值。本程序优先读 `user_id` / `note_id`，`id` 仅作旧数据兜底；你自己写下游代码时也应读新字段。

## 使用限制

- 每次接口调用按次计费，费用见响应 `meta.cost_fen`（单位：分）；价格以[官网](https://www.xmedi.cn)为准。
- 笔记列表接口只返回用户近期笔记，监控粒度受轮询间隔影响，高频需求请调小 `interval_minutes` 并注意成本。本程序每轮只取第一页，如需全量翻页请用 `cursor` 自行扩展（接口的 `page` 参数会被忽略）。
- 互动数是补查时刻的快照，不会随后续涨跌自动更新。
- 仅采集公开内容，请遵守相关平台规则与法律法规。

## 相关链接

- 极媒数据官网：https://www.xmedi.cn
- API 文档：https://www.xmedi.cn/docs
- 小红书数据 API 介绍：https://www.xmedi.cn/catalog/xhs
- MCP / AI Agent 接入：https://github.com/xmedi-data/xmedi-mcp

## 许可证

MIT，见 [LICENSE](LICENSE)。
