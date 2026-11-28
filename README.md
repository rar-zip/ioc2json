# ioc2json

> **Make STM32 hardware config code-reviewable.**
> 鎶?CubeMX 鐨?`.ioc` 鍜?Keil 鐨?`.uvprojx` 鍙樻垚鍙?diff銆佸彲杩?CI銆丄I 鑳借鐨勭粨鏋勫寲 JSON銆?
闆朵緷璧栵紝鍗曟枃浠讹紝鍙敤 Python 3.8+ 鏍囧噯搴撱€?
---

## 瀹冭В鍐充粈涔堥棶棰?
浣犳敼浜嗗紩鑴氾紝鎻愪簡涓?PR銆俁eviewer 鎵撳紑 diff锛岀湅鍒拌繖涓細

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

**浠栬兘鐪嬪嚭浣犲共浜嗕粈涔堝悧锛?* 鑳界湅鍑恒€屼綘鍔ㄤ簡涓嶅皯涓滆タ銆嶃€備絾鐪嬩笉鍑鸿繖鏄竴娆°€屾帴鏅舵尟銆佹妸涓婚鎷夊埌 48M銆佺粓浜庤 USB 鑳借窇璧锋潵銆嶇殑瀹屾暣鏀瑰姩銆?
鐢?`ioc2json`锛堜笅闈㈡槸**鐪熷疄宸ョ▼**锛宍examples/usb.ioc` 鈫?`examples/usb_2.ioc`锛夛細

```console
$ python ioc2json.py diff examples/usb.ioc examples/usb_2.ioc

銆愬紩鑴氥€?  ADD  pin       PD0-OSC_IN               - 鈫?(鍗犵敤)
  ADD  pin       PD1-OSC_OUT              - 鈫?(鍗犵敤)
  ADD  pin       PA13                     - 鈫?SYS_JTMS-SWDIO
  ADD  pin       PA14                     - 鈫?SYS_JTCK-SWCLK
  ADD  pin       PB6                      - 鈫?S_TIM4_CH1
  ADD  pin       PB7                      - 鈫?S_TIM4_CH2
  ADD  pin       PB8                      - 鈫?S_TIM4_CH3
  ADD  pin       PB9                      - 鈫?S_TIM4_CH4
  DEL  pin       VP_SYS_VS_ND             SYS_VS_ND 鈫?-

銆愭椂閽熴€?  MOD  clock     PLLSourceVirtualString   RCC_PLLSOURCE_HSI_DIV2 鈫?-
  MOD  clock     PLLMUL                   - 鈫?RCC_PLL_MUL6
  MOD  clock     PLLCLKFreq_Value         8000000 鈫?48000000
  MOD  clock     USBFreq_Value            - 鈫?48000000
  MOD  clock     PLLMCOFreq_Value         4000000 鈫?24000000
  MOD  clock     APB1Freq_Value           8000000 鈫?24000000
  MOD  clock     APB2Freq_Value           8000000 鈫?48000000
  MOD  clock     SYSCLKSource             - 鈫?RCC_SYSCLKSOURCE_PLLCLK
  鈥︼紙鍏?19 椤规椂閽熷彉鍖栵級

銆愬璁俱€?  ADD  peripheral SH                      - 鈫?(鏂板)
  ADD  peripheral TIM4                    - 鈫?(鏂板)

鍚堣 30 澶勫彉鍖栵細鑷村懡 0 / 璀﹀憡 30 / 鎻愮ず 0
```

**涓€鐪艰兘璇诲嚭鏉ョ殑鏁呬簨**锛氭帴浜?PD0/PD1 鐨勫閮ㄦ櫠鎸?鈫?PLL脳6 鎶婁富棰戞媺鍒?48MHz 鈫?`USBFreq_Value` 缁堜簬鏈変簡 48MHz 鈫?USB 鑳芥灇涓句簡锛涢『鎵嬫妸 SYS 浠?`No_Debug` 鎹㈡垚 SWD锛堟墍浠?`VP_SYS_VS_ND` 娑堝け銆丳A13/PA14 鍑虹幇锛夛紝鍙堝姞浜?TIM4 鍥涜矾 PWM銆?
**杩欐鏄‖浠?review 瑕佺湅鐨勪笢瑗?*锛岃€屽師濮?diff 閲屽畠鏄竴鍫嗘暎涔辩殑 `key=value`銆?
Keil 宸ョ▼鍚岀悊锛?
```console
$ python ioc2json.py diff examples/Project.uvprojx examples/Project_v2.uvprojx

銆愮洰鏍囥€?  MOD  target.Target 1 device     STM32F103C8 鈫?STM32F103CB
  MOD  target.Target 1 flash      0x08000000+0x10000(64KB) 鈫?0x08000000+0x20000(128KB)
  MOD  target.Target 1 optim      1 鈫?3
  MOD  target.Target 1 output_name yun 鈫?yun_v2

銆愬畯瀹氫箟銆?  ADD  define    HSE_VALUE=8000000        - 鈫?HSE_VALUE=8000000

銆愬ご鏂囦欢璺緞銆?  ADD  include   .\Bsp                    - 鈫?.\Bsp

銆愭簮鏂囦欢銆?  ADD  file      .\Hardware\motor.c       - 鈫?motor.c

鍚堣 7 澶勫彉鍖栵細鑷村懡 2 / 璀﹀憡 3 / 鎻愮ず 2
```

鎹㈣姱鐗囦細琚爣鎴?**鑷村懡**锛屽苟涓旂洿鎺ュ憡璇変綘 Flash 浠?64KB 鍙樻垚浜?128KB鈥斺€旇繖绫绘敼鍔ㄥ繀椤绘湁浜虹‘璁ゃ€?
---

## 涓轰粈涔堜笉鐢ㄦ櫘閫?diff

| | 鏅€?`git diff` | `ioc2json diff` |
|---|---|---|
| 寮曡剼浠?USART 鏀规垚 GPIO | 涓よ `Signal=` 鍙樹簡锛岀湅涓嶅嚭璇箟 | `PA11: USB_DM 鈫?GPIO_Output` |
| 鎹㈣姱鐗?| 涓€琛?`<Device>` 鍙樹簡 | 鏍囦负 **鑷村懡**锛屽苟鎻愮ず Flash/RAM 鍙樺寲 |
| 鏃堕挓鏀瑰姩 | 涓€琛岄鐜囨暟瀛?| 褰掑埌銆愭椂閽熴€戯紝鍗曠嫭鎴愮粍 |
| 寮曡剼鏍囩/涓婁笅鎷?| 鍩嬪湪涓€鍫?key 閲?| 褰掑埌瀵瑰簲鐨?`pin.PAxx` 涓?|
| CI 鑳戒笉鑳借嚜鍔ㄦ嫤 | 涓嶈兘 | 鍙互锛岄潪闆堕€€鍑?+ annotation |

---

## 蹇€熷紑濮?
```bash
# 杞?JSON
python ioc2json.py parse board.ioc -o board.json
python ioc2json.py parse Project.uvprojx -o project.json

# 璇箟 diff锛堟瘮鍘熸枃浠讹紝涔熷彲浠ユ瘮宸茬粡杞ソ鐨?json锛?python ioc2json.py diff old.ioc new.ioc
python ioc2json.py diff old.json new.json

# 杈撳嚭鏍煎紡
python ioc2json.py diff a.ioc b.ioc --format human      # 榛樿锛岀粓绔湅
python ioc2json.py diff a.ioc b.ioc --format markdown   # 璐?PR 璇勮
python ioc2json.py diff a.ioc b.ioc --format github     # GitHub Actions annotation
python ioc2json.py diff a.ioc b.ioc --format json       # 缁欒剼鏈?AI 鐢?```

閫€鍑虹爜锛氭湁鍙樺寲杩斿洖 `1`锛屾棤鍙樺寲杩斿洖 `0`銆傜敤 `--fail-on` 璋冩暣鐏垫晱搴︼細

```bash
--fail-on none    # 姘歌繙杩斿洖 0锛屽彧鎵撳嵃
--fail-on fatal   # 鍙湁鎹㈣姱鐗?鎹㈡牳鎵嶅け璐?--fail-on any     # 榛樿锛屼换浣曞彉鍖栭兘澶辫触
```

## 缁撴瀯鍖栬緭鍑洪暱浠€涔堟牱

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

`raw` 瀛楁淇濈暀鍏ㄩ儴鍘熷 key锛屾墍浠?*涓嶄細涓俊鎭?*鈥斺€旀柊鐗堟湰 CubeMX 鍔犱簡鏂板弬鏁帮紝JSON 閲岀収鏍疯兘鎵惧埌銆佽兘 diff銆?
---

## 杩?CI锛氳寮曡剼鏀瑰姩蹇呴』琚?review

`.github/workflows/hw-config-diff.yml`锛?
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

      - name: Collect changed hardware files
        id: changed
        run: |
          git diff --name-only origin/${{ github.base_ref }}...HEAD > changed.txt
          cat changed.txt

      - name: Semantic diff
        run: |
          set +e
          while read -r f; do
            case "$f" in
              *.ioc|*.uvprojx)
                base=$(basename "$f")
                dir=$(dirname "$f")
                git show origin/${{ github.base_ref }}:"$f" > "/tmp/old_$base" 2>/dev/null || continue
                echo "## $f" >> $GITHUB_STEP_SUMMARY
                python ioc2json.py diff "/tmp/old_$base" "$f" --format markdown >> $GITHUB_STEP_SUMMARY
                python ioc2json.py diff "/tmp/old_$base" "$f" --format github --fail-on fatal
                ;;
            esac
          done < changed.txt
```

鏁堟灉锛?
- PR 鐨?**Summary 椤?*鐩存帴鍑虹幇涓€寮犮€岀‖浠堕厤缃彉鏇淬€嶈〃
- 鎹㈣姱鐗囥€佹崲鍐呮牳杩欑被鏀瑰姩浼氬湪 **Files changed** 椤垫爣绾?- 寮曡剼绾ф敼鍔ㄥ彧浣滀负 warning锛屼笉闃绘柇鍚堝苟

---

## 鏀寔鑼冨洿

| 鏂囦欢 | 瑙ｆ瀽鍑轰粈涔?|
|---|---|
| `.ioc` (CubeMX) | MCU 鍨嬪彿/灏佽銆佹墍鏈夊紩鑴?Signal/Mode/GPIO 鍙傛暟銆丷CC 鏃堕挓鏍戙€丯VIC 浼樺厛绾с€佸璁鹃厤缃€佸伐绋嬭缃紙宸ュ叿閾?鍫嗘爤/鍥轰欢鍖咃級 |
| `.uvprojx` / `.uvproj` (Keil MDK) | 鐩爣鍚嶃€佽姱鐗囥€佸唴鏍搞€丗lash/RAM 甯冨眬銆佺紪璇戝櫒鐗堟湰銆佸畯瀹氫箟銆乮nclude 璺緞銆佹簮鏂囦欢鍒嗙粍涓庢竻鍗曘€佷紭鍖栫瓑绾?|

`.ioc` 鐨?`raw` 娈典繚鐣欏叏閮ㄥ師濮嬮敭鍊硷紝`.uvprojx` 淇濈暀瀹屾暣 XML 鏍戝彲杩芥函銆?
## 宸茬煡闄愬埗

- `.ioc` 鐨勫紩鑴氱敤 `Signal`/`Mode` 鍒ゆ柇锛孋ubeMX 鏋佸皯鏁扮増鏈細鐢ㄥ埆鐨勫瓧娈靛悕锛屾鏃跺洖钀藉埌鍘熷閿€煎姣?- Keil 鐨?`.uvoptx`锛堣皟璇?鏂偣閰嶇疆锛変笉瑙ｆ瀽锛岄偅鏄釜浜烘湰鍦版枃浠讹紝鏈潵涔熶笉璇ヨ繘鐗堟湰搴?- 涓嶈В鏋?`.mxproject`锛圕ubeMX 鐨勫伐绋嬪厓鏁版嵁锛屽嚑涔庝笉鍚彲 review 鐨勪俊鎭級

## License

MIT
