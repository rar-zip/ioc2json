# ioc2json

[![CI](https://github.com/rar-zip/ioc2json/actions/workflows/ci.yml/badge.svg)](https://github.com/rar-zip/ioc2json/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)

> **Make STM32 hardware config code-reviewable.**
> 把 CubeMX 的 `.ioc` 和 Keil 的 `.uvprojx` 变成可 diff、可进 CI、AI 能读的结构化 JSON。

零依赖，单文件，只用 Python 3.8+ 标准库。

---

## 它解决什么问题

你改了引脚，提了个 PR。Reviewer 打开 diff，看到这个：

```diff
-PA11.Mode=Device
-PA11.Signal=USB_DM
+PA9.Mode=Asynchronous
+PA9.Signal=USART1_TX
+PA13.Signal=SYS_JTMS-SWDIO
+PA14.Signal=SYS_JTCK-SWCLK
+PLLSourceVirtualString=HSE
+PLLMUL=RCC_PLL_MUL6
+RCC.APB1Freq_Value=24000000
+RCC.USBFreq_Value=48000000
+PD0-OSC_IN.Signal=RCC_OSC_IN
```

**他能看出你干了什么吗？** 能看出「你动了不少东西」。但看不出这是一次「接晶振、把主频拉到 48M、终于让 USB 跑起来」的完整改动。

用 `ioc2json`（下面是**真实工程**，`examples/usb.ioc` → `examples/usb_2.ioc`）：

```console
$ python ioc2json.py diff examples/usb.ioc examples/usb_2.ioc

【引脚】
  ADD  pin       PD0-OSC_IN               - → (占用)
  ADD  pin       PD1-OSC_OUT              - → (占用)
  ADD  pin       PA13                     - → SYS_JTMS-SWDIO
  ADD  pin       PA14                     - → SYS_JTCK-SWCLK
  ADD  pin       PB6                      - → S_TIM4_CH1
  ADD  pin       PB7                      - → S_TIM4_CH2
  ADD  pin       PB8                      - → S_TIM4_CH3
  ADD  pin       PB9                      - → S_TIM4_CH4
  DEL  pin       VP_SYS_VS_ND             SYS_VS_ND → -

【时钟】
  MOD  clock     PLLSourceVirtualString   RCC_PLLSOURCE_HSI_DIV2 → -
  MOD  clock     PLLMUL                   - → RCC_PLL_MUL6
  MOD  clock     PLLCLKFreq_Value         8000000 → 48000000
  MOD  clock     USBFreq_Value            - → 48000000
  MOD  clock     PLLMCOFreq_Value         4000000 → 24000000
  MOD  clock     APB1Freq_Value           8000000 → 24000000
  MOD  clock     APB2Freq_Value           8000000 → 48000000
  MOD  clock     SYSCLKSource             - → RCC_SYSCLKSOURCE_PLLCLK
  …（共 19 项时钟变化）

【外设】
  ADD  peripheral SH                      - → (新增)
  ADD  peripheral TIM4                    - → (新增)

合计 30 处变化：致命 0 / 警告 30 / 提示 0
```

**一眼能读出来的故事**：接了 PD0/PD1 的外部晶振 → PLL×6 把主频拉到 48MHz → `USBFreq_Value` 终于有了 48MHz → USB 能枚举了；顺手把 SYS 从 `No_Debug` 换成 SWD（所以 `VP_SYS_VS_ND` 消失、PA13/PA14 出现），又加了 TIM4 四路 PWM。

**这正是硬件 review 要看的东西**，而原始 diff 里它是一堆散乱的 `key=value`。

Keil 工程同理：

```console
$ python ioc2json.py diff examples/Project.uvprojx examples/Project_v2.uvprojx

【目标】
  MOD  target.Target 1 device     STM32F103C8 → STM32F103CB
  MOD  target.Target 1 flash      0x08000000+0x10000(64KB) → 0x08000000+0x20000(128KB)
  MOD  target.Target 1 optim      1 → 3
  MOD  target.Target 1 output_name yun → yun_v2

【宏定义】
  ADD  define    HSE_VALUE=8000000        - → HSE_VALUE=8000000

【头文件路径】
  ADD  include   .\Bsp                    - → .\Bsp

【源文件】
  ADD  file      .\Hardware\motor.c       - → motor.c

合计 7 处变化：致命 2 / 警告 3 / 提示 2
```

换芯片会被标成 **致命**，并且直接告诉你 Flash 从 64KB 变成了 128KB——这类改动必须有人确认。

---

## 喂给 AI 也读得懂

`.ioc` 变成结构化 JSON 之后，模型才真正能判断硬件冲突。

```bash
python ioc2json.py parse board.ioc -o board.json
```

把 `board.json` 丢给任意 LLM，问「这份配置有什么硬件风险」，它会告诉你：

- PLL 源是 HSI/2 且未倍频，USB 拿不到 48MHz，根本无法枚举
- PA11 被配成 GPIO 输出，但它是 USB_DM 固定引脚，会和 D− 线争用
- SYS 设成 No_Debug 会释放 SWD 引脚，固件跑飞后救不回来

散在 100 多行 `key=value` 里的 `.ioc`，模型得自己拼这些信息；结构化之后 `pins.PA11.Signal = GPIO_Output` 加上 `mcu.CPN = STM32F103C8T6`，冲突一眼可见。

---

## 为什么不用普通 diff

| | 普通 `git diff` | `ioc2json diff` |
|---|---|---|
| 引脚从 USART 改成 GPIO | 两行 `Signal=` 变了，看不出语义 | `PA11: USB_DM → GPIO_Output` |
| 换芯片 | 一行 `<Device>` 变了 | 标为 **致命**，并提示 Flash/RAM 变化 |
| 时钟改动 | 一行频率数字 | 归到【时钟】，单独成组 |
| 引脚标签/上下拉 | 埋在一堆 key 里 | 归到对应的 `pin.PAxx` 下 |
| CI 能不能自动拦 | 不能 | 可以，非零退出 + annotation |

---

## 快速开始

```bash
# 转 JSON
python ioc2json.py parse board.ioc -o board.json
python ioc2json.py parse Project.uvprojx -o project.json

# 语义 diff（比原文件，也可以比已经转好的 json）
python ioc2json.py diff old.ioc new.ioc
python ioc2json.py diff old.json new.json

# 输出格式
python ioc2json.py diff a.ioc b.ioc --format human      # 默认，终端看
python ioc2json.py diff a.ioc b.ioc --format markdown   # 贴 PR 评论
python ioc2json.py diff a.ioc b.ioc --format github     # GitHub Actions annotation
python ioc2json.py diff a.ioc b.ioc --format json       # 给脚本/AI 用
```

退出码：有变化返回 `1`，无变化返回 `0`。用 `--fail-on` 调整灵敏度：

```bash
--fail-on none    # 永远返回 0，只打印
--fail-on fatal   # 只有换芯片/换核才失败
--fail-on any     # 默认，任何变化都失败
```

## 结构化输出长什么样

```json
{
  "mcu": {"CPN": "STM32F103C8T6", "Family": "STM32F1", "Package": "LQFP48"},
  "pins": {
    "PA11": {"Signal": "USB_DM", "Mode": "Device"},
    "PA12": {"Signal": "USB_DP", "Mode": "Device"}
  },
  "clock": {"APB1Freq_Value": "8000000", "PLLSourceVirtualString": "RCC_PLLSOURCE_HSI_DIV2"},
  "peripherals": {"USB_DEVICE": {"VirtualMode": "Cdc", "CLASS_NAME_FS": "CDC"}},
  "nvic": {"PriorityGroup": "NVIC_PRIORITYGROUP_4",
           "USB_LP_CAN1_RX0_IRQn": {"enabled": true, "preempt": "0", "sub": "0"}},
  "project": {"TargetToolchain": "MDK-ARM V5.32", "HeapSize": "0x200", "StackSize": "0x400"}
}
```

`raw` 字段保留全部原始 key，所以**不会丢信息**——新版本 CubeMX 加了新参数，JSON 里照样能找到、能 diff。

---

## 进 CI：让引脚改动必须被 review

`.github/workflows/hw-config-diff.yml`：

```yaml
name: Hardware Config Diff

on:
  pull_request:
    paths:
      - '**/*.ioc'
      - '**/*.uvprojx'

jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Semantic hardware diff
        run: |
          git diff --name-only "origin/${{ github.base_ref }}...HEAD" > changed.txt
          while read -r f; do
            case "$f" in
              *.ioc|*.uvprojx)
                base=$(basename "$f")
                git show "origin/${{ github.base_ref }}:$f" > "/tmp/old_$base" 2>/dev/null || continue
                echo "## $f" >> "$GITHUB_STEP_SUMMARY"
                python ioc2json.py diff "/tmp/old_$base" "$f" --format markdown >> "$GITHUB_STEP_SUMMARY"
                python ioc2json.py diff "/tmp/old_$base" "$f" --format github --fail-on fatal
                ;;
            esac
          done < changed.txt
```

效果：

- PR 的 **Summary 页**直接出现一张「硬件配置变更」表
- 换芯片、换内核这类改动会在 **Files changed** 页标红
- 引脚级改动只作为 warning，不阻断合并

---

## 支持范围

| 文件 | 解析出什么 |
|---|---|
| `.ioc` (CubeMX) | MCU 型号/封装、所有引脚 Signal/Mode/GPIO 参数、RCC 时钟树、NVIC 优先级、外设配置、工程设置（工具链/堆栈/固件包） |
| `.uvprojx` / `.uvproj` (Keil MDK) | 目标名、芯片、内核、Flash/RAM 布局、编译器版本、宏定义、include 路径、源文件分组与清单、优化等级 |

`.ioc` 的 `raw` 段保留全部原始键值，`.uvprojx` 保留完整 XML 树可追溯。

## 测试

```bash
python -m unittest discover -s tests -v
```

25 个用例，断言的是真实工程的演进：`examples/usb.ioc` → `examples/usb_2.ioc` 必须恰好被识别出「接晶振、PLL 到 48MHz、开 SWD、加 TIM4」这些变化。改坏解析器或 diff 逻辑会立刻红。

## 已知限制

- `.ioc` 的引脚用 `Signal`/`Mode` 判断，CubeMX 极少数版本会用别的字段名，此时回落到原始键值对比
- Keil 的 `.uvoptx`（调试/断点配置）不解析，那是个人本地文件，本来也不该进版本库
- 不解析 `.mxproject`（CubeMX 的工程元数据，几乎不含可 review 的信息）

## License

MIT
