# ioc2json

[![CI](https://github.com/rar-zip/ioc2json/actions/workflows/ci.yml/badge.svg)](https://github.com/rar-zip/ioc2json/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)

> **Make STM32 hardware config code-reviewable.**
> 把 CubeMX 的 `.ioc` 和 Keil 的 `.uvprojx` 变成可 diff、可进 CI、AI 能读的结构化 JSON。

零依赖，单文件，Python 3.8+ 即可。

---

## 30 秒上手

下载 [ioc2json.py](ioc2json.py)，然后：

```bash
# 1. 比较两个工程 ← 就这么用
python ioc2json.py old.ioc new.ioc

# 2. 转成 JSON
python ioc2json.py board.ioc          # 生成 board.json
```

就这样。没有 `pip install`，没有配置文件，没有子命令要记。

```
$ python ioc2json.py examples/usb.ioc examples/usb_2.ioc

【引脚】
  ADD  pin       PA13                     - → SYS_JTMS-SWDIO
  ADD  pin       PA14                     - → SYS_JTCK-SWCLK
  ADD  pin       PD0-OSC_IN               - → (占用)
  ADD  pin       PD1-OSC_OUT              - → (占用)
  ADD  pin       PB6                      - → S_TIM4_CH1
  DEL  pin       VP_SYS_VS_ND             SYS_VS_ND → -

【时钟】
  MOD  clock     PLLCLKFreq_Value         8000000 → 48000000
  MOD  clock     USBFreq_Value            - → 48000000
  MOD  clock     PLLMUL                   - → RCC_PLL_MUL6
  …

【外设】
  ADD  peripheral TIM4                    - → (新增)

合计 30 处变化：致命 0 / 警告 30 / 提示 0
```

有变化退出码 `1`，无变化 `0`——所以 `git diff` 里能直接用，CI 里能直接拦。

---

## 这解决了什么

你改了引脚，提了个 PR。Reviewer 打开 diff，看到这个：

```diff
-PA11.Signal=USB_DM
+PLLSourceVirtualString=HSE
+PLLMUL=RCC_PLL_MUL6
+RCC.APB1Freq_Value=24000000
+RCC.USBFreq_Value=48000000
+PD0-OSC_IN.Signal=RCC_OSC_IN
+PA13.Signal=SYS_JTMS-SWDIO
```

他能看出「你动了不少东西」，但看不出这是**「接晶振 → PLL×6 拉到 48MHz → USB 终于能枚举」**这一整套动作。

换上面那个输出，他一眼就知道你干了什么，以及**该不该批准**。

### 对比

| | 普通 `git diff` | `ioc2json` |
|---|---|---|
| 引脚从 USART 改成 GPIO | 两行 `Signal=` 变了 | `PA11: USB_DM → GPIO_Output` |
| 换芯片 | 一行 `<Device>` | 标 **致命**，并提示 Flash/RAM 变化 |
| 时钟改动 | 一行数字 | 归到【时钟】单独成组 |
| 引脚标签/上下拉 | 埋在一堆 key 里 | 归到对应 `pin.PAxx` 下 |
| CI 能不能拦 | 不能 | 能，非零退出 + annotation |

---

## 喂给 AI 也读得懂

`.ioc` 变成结构化 JSON 之后，模型才真能判断硬件冲突。

```bash
python ioc2json.py board.ioc        # → board.json
```

把 `board.json` 丢给任意 LLM，问「这份配置有什么硬件风险」：

- PLL 源是 HSI/2 且未倍频，USB 拿不到 48MHz，根本无法枚举
- PA11 被配成 GPIO 输出，但它是 USB_DM 固定引脚，会和 D− 线争用
- SYS 设成 No_Debug 会释放 SWD 引脚，固件跑飞后救不回来

散在 100 多行 `key=value` 里的 `.ioc`，模型得自己拼；结构化之后 `pins.PA11.Signal = GPIO_Output` + `mcu.CPN = STM32F103C8T6`，冲突一眼可见。

---

## 进 CI（可选）

复制 [`.github/workflows/ci.yml`](.github/workflows/ci.yml) 里的 `hw-diff` job 即可。效果：

- PR 的 **Summary 页**自动出现「硬件配置变更」表
- 换芯片/换核这类改动在 **Files changed** 页标红
- 引脚级改动只作 warning，不阻断合并

---

## 完整用法

```bash
# 显式模式（和上面的简写等价）
python ioc2json.py parse board.ioc -o board.json
python ioc2json.py diff old.ioc new.ioc

# 输出格式
--format human      # 默认，终端看
--format markdown   # 贴 PR 评论的表格
--format github     # GitHub Actions annotation
--format json       # 给脚本 / AI

# CI 灵敏度
--fail-on none      # 永远返回 0，只打印
--fail-on fatal     # 只有换芯片/换核才失败
--fail-on any       # 默认，任何变化都失败
```

`parse` 出来的 JSON 长这样：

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
           "USB_LP_CAN1_RX0_IRQn": {"enabled": true, "preempt": "0", "sub": "0"}}
}
```

`raw` 字段保留全部原始键值，新版本 CubeMX 加参数也不会丢信息。

---

## 支持范围

| 文件 | 解析出什么 |
|---|---|
| `.ioc` (CubeMX) | MCU 型号/封装、引脚 Signal/Mode/GPIO 参数、RCC 时钟树、NVIC 优先级、外设配置、工程设置 |
| `.uvprojx` / `.uvproj` (Keil MDK) | 目标、芯片、内核、Flash/RAM 布局、编译器、宏定义、include 路径、源文件清单、优化等级 |

## 测试

```bash
python -m unittest discover -s tests -v
```

25 个用例，断言真实工程 `usb.ioc → usb_2.ioc` 的演进必须被精确识别。CI 上跑 3 个 OS × 2 个 Python 版本。

## 已知限制

- Keil 的 `.uvoptx`（调试/断点配置）不解析——那是个人本地文件，不该进版本库
- 不解析 `.mxproject`（CubeMX 工程元数据，几乎没有可 review 的信息）
- `.ioc` 引脚用 `Signal`/`Mode` 判断，极少数 CubeMX 版本字段名不同，此时回落到原始键值对比

## License

MIT
