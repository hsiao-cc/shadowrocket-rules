# 个人分流规则

给 Shadowrocket、Clash Verge 和 OpenClash 使用。每份清单只描述匹配条件，策略组、节点和默认出口由客户端配置决定。Mihomo 读取这类文本时使用 `behavior: classical` 和 `format: text`。

## 维护入口

改个人规则时编辑 [sources/personal/](sources/personal/)，更换公共规则库时编辑 [sources/public/public.json](sources/public/public.json)。客户端使用 [published/](published/) 中的发布版本。旧根目录的清单链接已停用，已有的 `published/` 订阅地址保持不变。

| 路径 | 内容 | 维护方式 |
| --- | --- | --- |
| [sources/personal/](sources/personal/) | 11 份个人清单，含来源、范围、域名及 4 条 ASN | 手动维护，增删域名时保留说明和 ASN |
| [sources/public/public.json](sources/public/public.json) | 公共仓库、分支、文件路径与输出名称 | 更换来源时核对文件格式和输出名称 |
| [published/personal/](published/personal/) | 个人清单中的域名规则 | 自动生成 |
| [published/public/](published/public/) | 公共规则库的域名规则 | 自动生成 |
| [published/asn/](published/asn/) | 从个人清单提取的网络编号规则 | 自动生成 |
| [published/manifest.json](published/manifest.json) | 公共来源版本、文件条数和 SHA-256 | 自动生成 |
| [scripts/](scripts/)、[tests/](tests/)、[.github/workflows/](.github/workflows/) | 校验、转换、测试和定时发布 | 修改逻辑时同步维护 |

日常只改来源文件，保持输出名称稳定。修改后查看 [发布记录](https://github.com/hsiao-cc/shadowrocket-rules/actions/workflows/publish.yml)。外部维护工具如果保存了旧路径，也要改用上面的维护入口。

## 个人清单与建议顺序

按表格从上到下匹配。手动例外优先，AI 在社交和通用 Apple 规则之前。游戏共用一个可手动切换的组，默认直连。未命中时继续匹配客户端的其他规则，最终默认直连。

| 清单 | 覆盖范围 | 建议去向 |
| --- | --- | --- |
| [Direct.list](sources/personal/Direct.list) | 手动指定直连 | DIRECT |
| [Proxy.list](sources/personal/Proxy.list) | 手动指定代理 | 手选代理 |
| [AppleIntelligence.list](sources/personal/AppleIntelligence.list) | Siri、听写、私有云计算与扩展的指定主机 | AI |
| [Claude.list](sources/personal/Claude.list) | Claude、Claude Code、Anthropic | AI |
| [Cursor.list](sources/personal/Cursor.list) | 编辑器、云端代理与下载 | AI |
| [Grok.list](sources/personal/Grok.list) | Grok、xAI、相关登录与 grok.x.com | AI |
| [Muse.list](sources/personal/Muse.list) | Muse、Meta AI、Llama、Vibes | AI |
| [OpenAI.list](sources/personal/OpenAI.list) | ChatGPT、API、登录与资源 | AI |
| [X.list](sources/personal/X.list) | X、Twitter、短链与媒体 | X |
| [Meta.list](sources/personal/Meta.list) | Facebook、Instagram、WhatsApp、Threads、Messenger、账户与 Quest | Meta |
| [PlayStation.list](sources/personal/PlayStation.list) | PSN、商店、游戏与更新下载 | 游戏 |

**旧订阅迁移**　原 `SpaceX.list` 已删除，改用 Cursor、Grok、X 三份。原 `Meta.list` 拆成 Meta 和 Muse 两份。仅保留旧链接会漏掉规则。Direct 和 Proxy 仅供手工维护，文件只有注释时应跳过，不生成空的规则提供器。

Grok 的 `grok.x.com` 要先于 X 的 `x.com`。Muse 的 `ai.meta.com`、`aidemos.meta.com` 要先于 Meta 的 `meta.com`。仅凭域名无法区分同一主机上不同页面或共享登录流量。若只有 IP，可能命中更宽的 ASN 规则。

## ASN 如何匹配

ASN 是网络的自治系统编号。客户端已经知道目标 IP 时，可以通过本地 ASN 数据库识别它所属的网络。以 `IP-ASN,32934,no-resolve` 为例，Mihomo 不会为了这条规则单独解析域名，已有目标 IP 时仍可匹配。

| 源清单 | 网络 | 发布文件 |
| --- | --- | --- |
| [Claude.list](sources/personal/Claude.list) | Anthropic，AS399358 | [asn/Claude.list](published/asn/Claude.list) |
| [Meta.list](sources/personal/Meta.list) | Meta，AS32934 | [asn/Meta.list](published/asn/Meta.list) |
| [PlayStation.list](sources/personal/PlayStation.list) | Sony Interactive Entertainment，AS33353 和 AS25562 | [asn/PlayStation.list](published/asn/PlayStation.list) |

这 4 条规则来自上表中的个人清单。多个服务可能共用网络，例如 Meta 社交服务和 Muse。先匹配具体服务域名，再匹配 ASN，最后检查 GFW。客户端若仅有 IP，则无法保证区分同一网络内的所有服务。调整 ASN 前需核实归属，同步复核发布脚本中的编号和回归测试。普通域名更新不会改动这些编号。

## 修改和检查

- 这是公开仓库。不要上传订阅地址、密钥、内网信息或含私人标识的域名。
- 查看清单头部的服务范围和来源。优先核对官方文档，社区清单提供候选。共享服务只写确认过的具体主机。短时访问失败不作为删规则的依据。
- 一行一条，使用小写域名。精确主机写 `DOMAIN,host.example.com`，整组子域写 `DOMAIN-SUFFIX,example.com`。保留已有的 `IP-ASN,编号,no-resolve`。同一域名只放一处，手动清单允许覆盖服务清单下更具体的子域。
- 在仓库根目录用 Node.js 22 或更新版本和 Python 3 运行以下命令，无需安装依赖。

```sh
node --check scripts/update_rules.mjs
node scripts/validate.mjs
node --test scripts/validate.test.mjs
python3 tests/publication.py
```

检查包括缺失或空的服务清单、格式、重复、父子域覆盖、常见公共后缀和部分共享域名。单标签后缀只允许 PlayStation 清单原有的 `playstation`。检查范围有限，域名用途和可用性仍需核实。

推送到 main、向 main 提交拉取请求或手动运行 [Validate personal rules](https://github.com/hsiao-cc/shadowrocket-rules/actions/workflows/validate.yml) 时，GitHub Actions 会执行相同检查。检查只读，直接提交后才会出结果，失败不会自动回滚。这项只读检查不调用模型，也不部署客户端。

`scripts/update_rules.mjs` 是独立的手动维护工具。联网执行 `plan` 时会检查服务清单的来源，设置了 `OPENAI_API_KEY` 时还会请求模型。计划中的文件名仍使用 `Claude.list` 这样的短文件名。手动审核后用 `apply` 复查新增主机，整批通过校验才写回 `sources/personal/`。两份手动清单不参与自动增补。

## 客户端规则发布

外部调度器每天北京时间 01:30 发起[发布任务](https://github.com/hsiao-cc/shadowrocket-rules/actions/workflows/publish.yml)。GitHub 将这类调用和手动运行都标为 `workflow_dispatch`。工作流本身没有配置 `schedule`。发布失败后，调度器重试一次。若两次都失败，当天的自动流程停止，保留上次发布。成功后再进行下游验证，验证没有独立定时。

个人清单、公共来源配置或构建代码提交到 main 后也会触发发布，GitHub 标为 `push`。这类运行与每日调度分开核对。上方的只读检查独立运行。个人清单仍由维护者编辑，定时运行只读取已经提交的清单。

客户端只订阅 [published](published/) 下的稳定文件。例如 [OpenAI.list](https://raw.githubusercontent.com/hsiao-cc/shadowrocket-rules/main/published/personal/OpenAI.list) 和 [gfw.list](https://raw.githubusercontent.com/hsiao-cc/shadowrocket-rules/main/published/public/gfw.list)。格式为 classical text，所有客户端共用。域名优先，asn 目录放在域名规则后、GFW 前。按 [manifest.json](published/manifest.json) 里的 count 跳过空表。一个提交发布整批文件，各客户端刷新时间可能不同。

每个公共仓库固定到一个提交后再下载。来源超期、网络失败、格式异常、关键样例未通过、单表增删合计超过 15%（至少允许 3 条）或全批超过 500 条都会阻止本次发布。无内容变化不提交。失败时已发布文件保持原样。大幅变化需核对后手工更新基线。发布历史可在 [提交记录](https://github.com/hsiao-cc/shadowrocket-rules/commits/main/published) 查看。

三端先匹配 Google，再匹配 GFW。只有当 Google 清单也包含完全相同的后缀规则时，才从 GFW 去掉重复的 `.gle`、`.goog` 和 `.google`。若 Google 缺少其中一条，GFW 里的新增规则仍须通过原有检查。其他顶级域名没有例外。

GFW 来源允许每个域名使用配对的单引号或双引号。广告清单仍只允许单引号。

[上游规则](https://github.com/v2fly/domain-list-community/pull/4537)用正则表达式匹配 GitHub Actions 存储地址，导出的文本清单会丢失这条规则。发布脚本在 `public/github.list` 中精确列出 `productionresultssa数字.blob.core.windows.net` 的 0–19、30–49 和 100–199 共 140 个主机。其他 Azure 主机沿用原有分流。固定的 140 条不计入上游变更比例的分母。扩容时请对照 [GitHub 公告](https://github.blog/changelog/2026-10-22-meta-api-endpoints-updated-for-actions-blob-storage/) 和 [Meta API](https://api.github.com/meta) 的 `domains.actions`，同步审核发布与客户端校验清单。

Gemini 清单中的 8 个已核对的接口保留原来的子域名覆盖范围，名单见 [GEMINI_SUFFIXES](scripts/publish.py)。例如，上游只列出 `aida.googleapis.com` 时，仍保留对 `test.aida.googleapis.com` 这类地址的匹配。上游删除某个地址时，脚本不会把它加回来。其他地址沿用上游的匹配范围。

校验日志会按清单列出本批的变更量、过宽规则和关键域名异常。精确匹配改成后缀匹配，或反向调整，都算一删一增。核对时要检查域名本身和下一级地址是否仍走预期的策略组。

如需回退，在发布任务的 Run workflow 中填写历史稳定提交的完整 SHA 到 rollback。只恢复 published 并暂停后续发布。修正源文件后，留空 rollback，勾选 resume 重新检查。客户端下一次成功拉取时才会看到恢复的版本。

### 公共数据来源与许可

[来源路径](sources/public/public.json) 与清单中的提交号可定位原文，原项目作者保留各自权利。public 目录是以下公开规则的转换版本，按 [GNU GPL v3](licenses/GPL-3.0.txt) 提供。[转换脚本](scripts/publish.py) 提取域名，转换精确匹配和后缀语法，并去除重复项。各版本的变更日期见 Git 提交时间。

- [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) 提供服务分类。
- [Loyalsoldier/clash-rules](https://github.com/Loyalsoldier/clash-rules) 提供 GFW。
- [TG-Twilight/AWAvenue-Ads-Rule](https://github.com/TG-Twilight/AWAvenue-Ads-Rule) 提供广告域名。
