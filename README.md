# G1 ACQ Plus

G1 ACQ Plus 整合了 Google One 订阅商品的 iOS 代理模块、Android / MuMu 脚本和一套独立的 Android 工具包。查看已采集的商品、价格和计费周期，可以直接阅读随附的 [SKU 清单](google-one-tools/SKU-清单.md)，无需连接手机或登录账号。

## 合并后的结构

| 位置 | 职责 |
| --- | --- |
| 根目录的 `*.sgmodule` 和 `g1-*.js` | iOS 代理客户端使用的模块和脚本，涉及响应改写、商品标识收集、本地报告及导出。 |
| `android-mumu-scripts/` | 原有的 Android / MuMu 工具集，包含 Windows 启动脚本、环境准备和设备端实验。 |
| `google-one-tools/` | 新整合的 Android 工具包，包含独立菜单、公共设备环境、采集结果和 Markdown 报告。 |
| [sku-catalog.json](sku-catalog.json) | 旧版商品目录快照，以 `hits` 保存记录。 |
| [SKU 清单](google-one-tools/SKU-清单.md) | 新工具包生成的可读报告，可直接查看商品名称、计价阶段、周期和币种。 |
| `docs/`、`assets/`、根目录的两张 PNG | 历史说明、研究记录和配图，反映各自记录日期的状态。 |
| [tests/sku-tools.test.cjs](tests/sku-tools.test.cjs) | 用 Node.js 内置测试工具和模拟的代理客户端环境验证 JavaScript 行为。 |

这次整合保留了两套 Android 入口。根目录的 Windows 启动器进入新工具包的菜单，新工具包加载自己目录内的公共环境和核心模块。原有脚本仍在 `android-mumu-scripts/` 内维护。公共设备逻辑有两份实现，修改其中一处时需要核对另一处是否受影响。

本次修复主要影响 Windows 环境。旧工具集的前三个编号启动脚本设置了 Python 的 UTF-8 模式并查找可用解释器，多个脚本增加了同目录 `platform-tools` 的 ADB 查找路径。环境准备脚本会运行 ADB 检查可用性，并在解压遇到文件占用时给出提示。

## 离线阅读与复核

部分 Android 实验会打开商店收银台或自动确认订阅。复核历史统计时，在项目根目录用 Python 3 执行下面的命令即可，它只读取本地 JSON。

```shell
python -c "import json; from pathlib import Path; data = json.loads(Path('google-one-tools/scan_result_us.json').read_text(encoding='utf-8')); rows = data['offers']; print('candidates', data['candidates'], 'products', len({r['product'] for r in rows}), 'offers', len(rows))"
```

随附的 US 快照应输出 `candidates 180 products 35 offers 60`。180 是扫描时的候选商品数，35 是结果中按 `product` 去重后的商品数，60 是返回的方案记录数。同一商品可以有多个方案，一条方案又可以包含多个连续的计价阶段。

| 随附快照 | 记录数组 | 方案记录 | 不同商品 | 快照时间 |
| --- | --- | ---: | ---: | --- |
| 根目录 `sku-catalog.json` | `hits` | 238 | 124 | 文件未记录 |
| `google-one-tools/scan_result_us.json` | `offers` | 60 | 35 | 2026-12-10 11:24，文件未注明时区 |

两份文件使用不同的采集范围和结构。两行计数不能直接相减来推断新增或下架了多少商品。

### 如何读一条记录

- `product` 是商品标识，适合用来统计商品数。`title` 是展示名称。`id` 标识方案，不能代替商品字段做去重。
- `phases` 按顺序保存计价阶段。阅读价格时应同时看金额、币种、周期和循环次数。首期金额只描述该阶段。
- 两种格式都在阶段中保存 `micros`、`period` 和 `cycles`。旧格式使用 `currency` 和 `formatted` 表示币种及展示价格，新格式对应 `cur` 和 `fmt`。
- 原始记录包含 `token`，新快照还包含 `serial`。分享统计时可只导出计数和所需展示字段，保留原始文件在本地。

## 运行环境与验证

离线统计只依赖 Python 标准库。报告导出测试使用 Node.js 内置模块，在项目根目录运行以下命令即可。

```shell
node --test --test-name-pattern="TXT and JSON exports" tests/sku-tools.test.cjs
```

该用例覆盖 TXT 和 JSON 导出，以及清空采集数据后保留自定义配置的行为。新 Android 工具包在连接设备时使用的 Python 依赖单列于 [requirements.txt](google-one-tools/requirements.txt)。离线阅读和报告导出测试都无需安装该依赖。

2026-12-10 的本地核验使用 Python 3.13.7 和 Node.js 26.12.1。两份 JSON 均可解析，两个 Android 目录顶层共 39 个 Python 文件均通过语法解析，报告导出用例通过。

旧 README 在 2026-12-06 已将当时的 Ultra 开通方式标记为失效。本次只做了离线验证，商店实时价格、账号资格和实际订阅结果均未验证。

## 来源

原项目 `Dgkncn/g1-acq-plus` 的说明将 iOS 部分追溯到 `crhywun/g1-acq`，并致谢 `duwqijlk` 和 `cehomecambodia-lang`。新工具包的抽取脚本将其核心来源标为 `google-ultra-main/ultra0.py`。当前项目根目录未附统一的许可证文件。
