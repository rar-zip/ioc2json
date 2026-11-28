"""ioc2json 回归测试。

跑法：
    python -m unittest discover -s tests -v
    python tests/test_ioc2json.py

断言的是「真实工程的自然演进」：examples/usb.ioc 和 examples/usb_2.ioc
是同一台机器上先后两个 CubeMX 工程，后者修好了前者的 USB 时钟问题。
这些断言用来保证解析器和 diff 逻辑改坏时会立刻发现。
"""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import ioc2json as m  # noqa: E402

EX = os.path.join(ROOT, "examples")
IOC_A = os.path.join(EX, "usb.ioc")
IOC_B = os.path.join(EX, "usb_2.ioc")
UV_A = os.path.join(EX, "Project.uvprojx")
UV_B = os.path.join(EX, "Project_v2.uvprojx")


class TestParseIoc(unittest.TestCase):
    def setUp(self):
        self.doc = m.parse_ioc(IOC_A)

    def test_meta(self):
        self.assertEqual(self.doc["_meta"]["kind"], "cubemx")
        self.assertEqual(self.doc["mcu"]["CPN"], "STM32F103C8T6")
        self.assertEqual(self.doc["mcu"]["Package"], "LQFP48")
        self.assertEqual(self.doc["generator"]["file_version"], "6")

    def test_pins(self):
        pins = self.doc["pins"]
        self.assertEqual(pins["PA11"]["Signal"], "USB_DM")
        self.assertEqual(pins["PA11"]["Mode"], "Device")
        self.assertEqual(pins["PA12"]["Signal"], "USB_DP")
        # 虚拟引脚也要认出来（大小写混合的那个曾经漏掉过）
        self.assertIn("VP_SYS_VS_Systick", pins)
        self.assertEqual(pins["VP_SYS_VS_Systick"]["Signal"], "SYS_VS_Systick")

    def test_nvic_unescape(self):
        """NVIC 值里的 \\: 要反转义成 :，否则拆不出优先级。"""
        irq = self.doc["nvic"]["USB_LP_CAN1_RX0_IRQn"]
        self.assertTrue(irq["enabled"])
        self.assertEqual(irq["preempt"], "0")
        self.assertEqual(self.doc["nvic"]["PriorityGroup"], "NVIC_PRIORITYGROUP_4")

    def test_peripherals_and_clock(self):
        self.assertIn("USB_DEVICE", self.doc["peripherals"])
        self.assertEqual(self.doc["peripherals"]["USB_DEVICE"]["CLASS_NAME_FS"], "CDC")
        self.assertEqual(self.doc["clock"]["PLLCLKFreq_Value"], "8000000")

    def test_raw_kept(self):
        """raw 段必须保留全部键值，新版本 CubeMX 加参数也不丢信息。"""
        self.assertEqual(self.doc["raw"]["MxCube.Version"], "6.17.0")
        self.assertGreater(len(self.doc["raw"]), 90)


class TestParseUvprojx(unittest.TestCase):
    def setUp(self):
        self.doc = m.parse_uvprojx(UV_A)
        self.t = self.doc["targets"][0]

    def test_meta(self):
        self.assertEqual(self.doc["_meta"]["kind"], "keil")
        self.assertEqual(self.doc["schema_version"], "2.1")

    def test_target(self):
        self.assertEqual(self.t["device"], "STM32F103C8")
        self.assertEqual(self.t["vendor"], "STMicroelectronics")
        self.assertEqual(self.t["output_name"], "yun")
        self.assertTrue(self.t["create_hex"])

    def test_memory_split(self):
        """<Cpu> 那串要拆成 core / flash / ram，不能整串输出。"""
        mem = self.t["memory"]
        self.assertEqual(mem["core"], "Cortex-M3")
        self.assertEqual(mem["irom"], ["0x08000000", "0x10000"])
        self.assertEqual(mem["iram"], ["0x20000000", "0x5000"])

    def test_defines_includes(self):
        self.assertEqual(self.t["defines"], ["USE_STDPERIPH_DRIVER"])
        self.assertIn(".\\Hardware", self.t["include_paths"])

    def test_groups(self):
        names = [g["name"] for g in self.t["groups"]]
        self.assertEqual(names, ["Start", "Library", "System", "Hardware", "User"])
        total = sum(len(g["files"]) for g in self.t["groups"])
        self.assertEqual(total, 66)


class TestDiffIoc(unittest.TestCase):
    def setUp(self):
        self.a = m.parse_ioc(IOC_A)
        self.b = m.parse_ioc(IOC_B)
        self.changes = m.diff_docs(self.a, self.b)

    def _find(self, scope, key):
        return [c for c in self.changes if c.scope == scope and c.key == key]

    def test_not_empty(self):
        self.assertGreaterEqual(len(self.changes), 25)

    def test_usb_clock_fix_is_visible(self):
        """真实演进：usb 用 HSI/2 的 8MHz，usb_2 接晶振拉到 48MHz 才跑得了 USB。"""
        pll = self._find("clock", "PLLCLKFreq_Value")
        self.assertTrue(pll, "PLLCLK 变化必须被捕捉")
        self.assertEqual((pll[0].old, pll[0].new), ("8000000", "48000000"))

        usb = self._find("clock", "USBFreq_Value")
        self.assertTrue(usb, "USBFreq 从无到有必须被捕捉")
        self.assertIsNone(usb[0].old)
        self.assertEqual(usb[0].new, "48000000")

    def test_crystal_pins_added(self):
        names = {c.key for c in self.changes if c.scope == "pin" and c.kind == "ADD"}
        self.assertIn("PD0-OSC_IN", names)
        self.assertIn("PD1-OSC_OUT", names)

    def test_debug_port_switched(self):
        """SYS_VS_ND 消失 + SWD 引脚出现 = 从 No_Debug 换成 Serial Wire。"""
        deld = {c.key for c in self.changes if c.scope == "pin" and c.kind == "DEL"}
        self.assertIn("VP_SYS_VS_ND", deld)
        added = {c.key for c in self.changes if c.scope == "pin" and c.kind == "ADD"}
        self.assertIn("PA13", added)
        self.assertIn("PA14", added)

    def test_tim4_pwm_added(self):
        added = {c.key for c in self.changes if c.scope == "peripheral" and c.kind == "ADD"}
        self.assertIn("TIM4", added)
        pin_sig = {c.key: c.new for c in self.changes if c.scope == "pin" and c.kind == "ADD"}
        self.assertEqual(pin_sig.get("PB6"), "S_TIM4_CH1")

    def test_self_diff_is_empty(self):
        self.assertEqual(m.diff_docs(self.a, self.a), [])


class TestDiffKeil(unittest.TestCase):
    def setUp(self):
        self.a = m.parse_uvprojx(UV_A)
        self.b = m.parse_uvprojx(UV_B)
        self.changes = m.diff_docs(self.a, self.b)

    def test_chip_swap_is_fatal(self):
        ch = [c for c in self.changes if c.key == "device"]
        self.assertTrue(ch)
        self.assertEqual(ch[0].severity, "fatal")
        self.assertEqual((ch[0].old, ch[0].new), ("STM32F103C8", "STM32F103CB"))

    def test_flash_grows(self):
        ch = [c for c in self.changes if c.key == "flash"]
        self.assertTrue(ch)
        self.assertIn("0x10000", ch[0].old)
        self.assertIn("0x20000", ch[0].new)

    def test_define_and_file_added(self):
        defs = [c for c in self.changes if c.scope == "define" and c.kind == "ADD"]
        self.assertTrue(any("HSE_VALUE" in (c.new or "") for c in defs))
        files = [c for c in self.changes if c.scope == "file" and c.kind == "ADD"]
        self.assertTrue(any("motor.c" in (c.new or "") for c in files))


class TestCli(unittest.TestCase):
    def _run(self, *args):
        # Windows runner 上 Python 默认 stdout 编码可能是 cp1252/cp936，
        # 子进程输出中文会直接丢字节。强制 UTF-8，保证测试跨平台一致。
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, os.path.join(ROOT, "ioc2json.py")] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_exit_code_when_changed(self):
        r = self._run("diff", IOC_A, IOC_B)
        self.assertEqual(r.returncode, 1, "有变化必须返回 1，否则 CI 拦不住")

    def test_exit_code_when_same(self):
        r = self._run("diff", IOC_A, IOC_A)
        self.assertEqual(r.returncode, 0)

    def test_fail_on_fatal_ignores_warn(self):
        """usb→usb_2 没有致命项，--fail-on fatal 应该放行。"""
        r = self._run("diff", IOC_A, IOC_B, "--fail-on", "fatal")
        self.assertEqual(r.returncode, 0)

    def test_json_format_is_valid(self):
        r = self._run("diff", IOC_A, IOC_B, "--format", "json")
        data = json.loads(r.stdout)
        self.assertIsInstance(data, list)
        self.assertTrue(all({"kind", "scope", "key", "old", "new", "severity"} <= set(d)
                            for d in data))

    def test_github_format(self):
        r = self._run("diff", IOC_A, IOC_B, "--format", "github")
        self.assertIn("::warning file=", r.stdout)
        self.assertIn("title=pin::", r.stdout)
        # 每行都必须是合法的 annotation 语法
        for line in filter(None, r.stdout.strip().split("\n")):
            self.assertRegex(line, r"^::(error|warning|notice) file=.+,title=.+::.+$")

    def test_markdown_format(self):
        r = self._run("diff", IOC_A, IOC_B, "--format", "markdown")
        self.assertIn("| 类型 | 范围 | 项目 | 旧值 | 新值 |", r.stdout)

    # ---- 免子命令的简写入口 ----

    def test_auto_diff_without_subcommand(self):
        """两个文件就自动 diff，这是 README 首屏教的用法。"""
        r = self._run(IOC_A, IOC_B)
        self.assertEqual(r.returncode, 1)
        self.assertIn("【引脚】", r.stdout)

    def test_auto_parse_without_subcommand(self):
        """一个文件就自动转 JSON，输出到同名 .json。"""
        import shutil
        d = os.path.join(HERE, "_tmp_autoparse")
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        try:
            src = os.path.join(d, "board.ioc")
            shutil.copyfile(IOC_A, src)
            r = self._run(src)
            self.assertEqual(r.returncode, 0, r.stderr)
            out = os.path.join(d, "board.json")
            self.assertTrue(os.path.exists(out), "应生成 board.json")
            with open(out, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(data["mcu"]["CPN"], "STM32F103C8T6")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_no_args_prints_usage(self):
        r = self._run()
        self.assertEqual(r.returncode, 0)
        self.assertIn("ioc2json A.ioc B.ioc", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
