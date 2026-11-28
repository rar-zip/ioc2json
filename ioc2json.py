#!/usr/bin/env python3
"""ioc2json —— 把 STM32CubeMX 的 .ioc 和 Keil MDK 的 .uvprojx 变成可 diff 的结构化 JSON。

为什么需要它：
  .ioc 是 INI 风格的一坨 key=value，.uvprojx 是几百行 XML。两者都没法 code review——
  你真去比两个 .ioc 的 diff，看到的是一堆乱序的 PA9.Signal=... 行，人眼根本看不出
  "引脚被改去哪了"。

这里做三件事：
  parse   → 结构化 JSON（给 AI 读、给脚本用）
  diff    → 语义化差异（"PA9 从 USART1_TX 改成了 GPIO_Output"）
  check   → CI 里跑，有变化就非零退出 + GitHub annotation

零依赖，只用标准库。

用法：
  python ioc2json.py parse board.ioc -o board.json
  python ioc2json.py parse Project.uvprojx -o proj.json
  python ioc2json.py diff old.ioc new.ioc
  python ioc2json.py diff old.ioc new.ioc --format github   # CI annotation
  python ioc2json.py diff old.json new.json --format json
"""
import argparse
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET

VERSION = "0.1.0"


# ============================================================ CubeMX .ioc

def _unescape(v):
    """CubeMX 用 \\: 转义冒号，还有 \\\\ 之类。"""
    if not isinstance(v, str):
        return v
    return v.replace("\\:", ":").replace("\\,", ",").replace("\\\\", "\\")


def parse_ioc(path):
    """把 .ioc 读成结构化 dict。

    .ioc 是 INI 风格但不分 section，key 本身用点号分层：
      Mcu.CPN=STM32F103C8T6
      PA9.Signal=USART1_TX
    所以按第一个点号切出「归属」，剩下的当属性名。
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")

    kv = {}
    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        kv[k.strip()] = _unescape(v.strip())

    doc = {
        "_meta": {"tool": "ioc2json", "version": VERSION, "kind": "cubemx",
                  "source": os.path.basename(path), "parsed_at":
                  time.strftime("%Y-%m-%dT%H:%M:%S")},
        "mcu": {}, "pins": {}, "peripherals": {}, "nvic": {},
        "clock": {}, "project": {}, "raw": kv,
    }

    # ---- MCU
    for k, v in kv.items():
        if k.startswith("Mcu."):
            doc["mcu"][k[4:]] = v

    # ---- 版本信息
    doc["generator"] = {
        "cubemx": kv.get("MxCube.Version"),
        "db": kv.get("MxDb.Version"),
        "file_version": kv.get("File.Version"),
    }

    # ---- RCC / 时钟（单拎出来，diff 时最常看）
    for k, v in kv.items():
        if k.startswith("RCC."):
            doc["clock"][k[4:]] = v

    # ---- NVIC
    for k, v in kv.items():
        if k.startswith("NVIC."):
            name = k[5:]
            if name == "PriorityGroup":
                doc["nvic"]["PriorityGroup"] = v
            elif name.endswith("IRQn"):
                # 值形如 true\:0\:0\:false\:false\:true\:false\:false\:false
                parts = _unescape(v).split(":")
                doc["nvic"][name] = {
                    "enabled": parts[0] == "true",
                    "preempt": parts[1] if len(parts) > 1 else None,
                    "sub": parts[2] if len(parts) > 2 else None,
                }
            else:
                doc["nvic"][name] = v

    # ---- 引脚（PA11.Signal / PA11.Mode / PA11.GPIO_Label ...）
    PIN_RE = re.compile(r"^(P[A-K]\d{1,2}|VP_[A-Za-z0-9_]+)\.(.+)$")
    for k, v in kv.items():
        m = PIN_RE.match(k)
        if not m:
            continue
        pin, attr = m.group(1), m.group(2)
        doc["pins"].setdefault(pin, {})[attr] = v
    # 没被任何 .xxx 提到的引脚（只在 Mcu.PinN 里出现）
    for i in range(int(kv.get("Mcu.PinsNb") or 0)):
        pin = kv.get("Mcu.Pin%d" % i)
        if pin:
            doc["pins"].setdefault(pin, {})

    # ---- 外设（TIM1.xxx / USB_DEVICE.xxx / GPIO.xxx）
    IP_RE = re.compile(r"^([A-Z][A-Z0-9_]*?)\.(.+)$")
    SKIP_PREFIX = {"Mcu", "RCC", "NVIC", "PCC", "CAD", "File", "MxCube",
                   "MxDb", "ProjectManager", "PinOutPanel", "board",
                   "GPIO", "KeepUserPlacement"}
    for k, v in kv.items():
        m = IP_RE.match(k)
        if not m:
            continue
        ip, attr = m.group(1), m.group(2)
        if ip in SKIP_PREFIX or re.match(r"^P[A-K]\d", ip) or ip.startswith("VP_"):
            continue
        doc["peripherals"].setdefault(ip, {})[attr] = v
    # GPIO.groupedBy 之类归到 gpio 段
    for k, v in kv.items():
        if k.startswith("GPIO."):
            doc.setdefault("gpio", {})[k[5:]] = v

    # ---- 工程设置
    for k, v in kv.items():
        if k.startswith("ProjectManager."):
            doc["project"][k[15:]] = v
    doc["project"]["board"] = kv.get("board")

    # 引脚排序，输出稳定
    doc["pins"] = dict(sorted(doc["pins"].items(),
                              key=lambda x: (x[0][:1] != "P", x[0])))
    return doc


# ============================================================ Keil .uvprojx

def _txt(node, tag, default=""):
    el = node.find(tag)
    return (el.text or default) if el is not None else default


def _child(node, tag):
    """Element 没有定义 __bool__，不能写 `a.find(x) or b`——空元素也是真值。"""
    el = node.find(tag) if node is not None else None
    return el if el is not None else ET.Element(tag)


def _num(code, pattern):
    m = re.search(pattern, code or "")
    return [m.group(1), m.group(2)] if m else [None, None]


def parse_uvprojx(path):
    """.uvprojx / .uvproj → 结构化 dict。xml 命名空间基本没用，直接按 tag 找。"""
    tree = ET.parse(path)
    root = tree.getroot()
    doc = {
        "_meta": {"tool": "ioc2json", "version": VERSION, "kind": "keil",
                  "source": os.path.basename(path), "parsed_at":
                  time.strftime("%Y-%m-%dT%H:%M:%S")},
        "schema_version": _txt(root, "SchemaVersion"),
        "targets": [],
    }

    for tgt in root.findall("./Targets/Target"):
        opt = _child(tgt, "TargetOption")
        common = _child(opt, "TargetCommonOption")
        arm = _child(opt, "TargetArmAds")
        cads = _child(arm, "Cads")
        various = _child(cads, "VariousControls")

        t = {
            "name": _txt(tgt, "TargetName"),
            "toolset": _txt(tgt, "ToolsetName"),
            "compiler": _txt(tgt, "pCCUsed"),
            "device": _txt(common, "Device"),
            "vendor": _txt(common, "Vendor"),
            "pack": _txt(common, "PackID"),
            "cpu": _txt(common, "Cpu"),
            "output_name": _txt(common, "OutputName"),
            "output_dir": _txt(common, "OutputDirectory"),
            "create_hex": _txt(common, "CreateHexFile") == "1",
            "defines": [d.strip() for d in _txt(various, "Define").split(",") if d.strip()],
            "include_paths": [p.strip() for p in _txt(various, "IncludePath").split(";") if p.strip()],
            "misc_controls": _txt(various, "MiscControls"),
            "optim": _txt(cads, "Optim"),
            "one_elf_per_func": _txt(cads, "OneElfS") == "1",
            "thumb": _txt(cads, "uThumb"),
            "groups": [],
        }
        # Cpu 那串 IRAM/IROM/CPUTYPE 拆开，diff 时好读
        cpu = t["cpu"]
        iram = _num(cpu, r"IRAM\((0x[0-9a-fA-F]+),\s*(0x[0-9a-fA-F]+)\)")
        irom = _num(cpu, r"IROM\((0x[0-9a-fA-F]+),\s*(0x[0-9a-fA-F]+)\)")
        mcore = re.search(r'CPUTYPE\("([^"]+)"\)', cpu)
        t["memory"] = {"iram": iram, "irom": irom,
                       "core": mcore.group(1) if mcore else None}

        for g in tgt.findall("./Groups/Group"):
            files = []
            for f in g.findall("./Files/File"):
                files.append({
                    "name": _txt(f, "FileName"),
                    "path": _txt(f, "FilePath"),
                    "type": _txt(f, "FileType"),
                })
            t["groups"].append({
                "name": _txt(g, "GroupName"),
                "files": files,
            })
        doc["targets"].append(t)
    return doc


# ============================================================ 统一的读入口

def load(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ioc":
        return parse_ioc(path)
    if ext in (".uvprojx", ".uvproj", ".uvoptx"):
        return parse_uvprojx(path)
    if ext == ".json":
        return json.load(open(path, encoding="utf-8"))
    raise SystemExit("不支持的格式: %s" % ext)


# ============================================================ 语义 diff

class Change:
    __slots__ = ("kind", "scope", "key", "old", "new", "severity")

    def __init__(self, kind, scope, key, old, new, severity="info"):
        self.kind = kind          # ADD / DEL / MOD
        self.scope = scope        # pin / mcu / clock / peripheral / nvic / project / file / define ...
        self.key = key
        self.old = old
        self.new = new
        self.severity = severity  # fatal / warn / info

    def as_dict(self):
        return {"kind": self.kind, "scope": self.scope, "key": self.key,
                "old": self.old, "new": self.new, "severity": self.severity}

    def human(self):
        o = "-" if self.old is None else self.old
        n = "-" if self.new is None else self.new
        return "%-4s %-9s %-24s %s → %s" % (self.kind, self.scope, self.key, o, n)


def _pick_pin_sig(pin_info):
    """引脚最有信息量的描述：优先 Signal，其次 Mode，最后整条打平。"""
    if not isinstance(pin_info, dict):
        return str(pin_info)
    for k in ("Signal", "Mode"):
        if pin_info.get(k):
            return pin_info[k]
    return ""


def diff_docs(a, b):
    changes = []
    kind_a = a.get("_meta", {}).get("kind")
    kind_b = b.get("_meta", {}).get("kind")
    if kind_a != kind_b:
        raise SystemExit("两份文件类型不同（%s vs %s），不能比" % (kind_a, kind_b))

    if kind_a == "cubemx":
        # ---- 引脚：最高优先级，直接用 Signal/Mode 比
        pa, pb = a.get("pins", {}), b.get("pins", {})
        for pin in sorted(set(pa) | set(pb)):
            sa, sb = _pick_pin_sig(pa.get(pin, {})), _pick_pin_sig(pb.get(pin, {}))
            if pin not in pa:
                changes.append(Change("ADD", "pin", pin, None, sb or "(占用)", "warn"))
            elif pin not in pb:
                changes.append(Change("DEL", "pin", pin, sa or "(占用)", None, "warn"))
            elif sa != sb:
                changes.append(Change("MOD", "pin", pin, sa, sb, "warn"))
            # 无论 Signal 变没变，都看一遍其它属性（GPIO_Label / Speed / 上下拉）
            if pin in pa and pin in pb:
                da, db = pa[pin], pb[pin]
                for k in sorted(set(da) | set(db)):
                    if k in ("Signal", "Mode"):
                        continue
                    if da.get(k) != db.get(k):
                        changes.append(Change("MOD", "pin." + pin, k,
                                              da.get(k), db.get(k), "info"))
                # Mode 单独比一下（Device → Output 这种也算语义变化）
                if pa[pin].get("Mode") != pb[pin].get("Mode"):
                    changes.append(Change("MOD", "pin." + pin, "Mode",
                                          pa[pin].get("Mode"), pb[pin].get("Mode"), "warn"))

        # ---- MCU
        ma, mb = a.get("mcu", {}), b.get("mcu", {})
        for k in sorted(set(ma) | set(mb)):
            if k.startswith(("IP", "Pin", "PinsNb", "ThirdPartyNb")):
                continue          # 这几个是派生索引，噪音
            if ma.get(k) != mb.get(k):
                sev = "fatal" if k in ("CPN", "Name", "Family", "Package") else "warn"
                changes.append(Change("MOD", "mcu", k, ma.get(k), mb.get(k), sev))

        # ---- 时钟
        ca, cb = a.get("clock", {}), b.get("clock", {})
        for k in sorted(set(ca) | set(cb)):
            if k == "IPParameters":
                continue
            if ca.get(k) != cb.get(k):
                changes.append(Change("MOD", "clock", k, ca.get(k), cb.get(k), "warn"))

        # ---- 外设
        pra, prb = a.get("peripherals", {}), b.get("peripherals", {})
        for ip in sorted(set(pra) | set(prb)):
            if ip not in pra:
                changes.append(Change("ADD", "peripheral", ip, None, "(新增)", "warn"))
                continue
            if ip not in prb:
                changes.append(Change("DEL", "peripheral", ip, "(移除)", None, "warn"))
                continue
            da, db = pra[ip], prb[ip]
            for k in sorted(set(da) | set(db)):
                if k == "IPParameters":
                    continue
                if da.get(k) != db.get(k):
                    changes.append(Change("MOD", "peripheral." + ip, k,
                                          da.get(k), db.get(k), "info"))

        # ---- NVIC
        na, nb = a.get("nvic", {}), b.get("nvic", {})
        for k in sorted(set(na) | set(nb)):
            if na.get(k) != nb.get(k):
                changes.append(Change("MOD", "nvic", k, na.get(k), nb.get(k), "warn"))

        # ---- 工程设置（工具链、堆栈、固件包）
        ja, jb = a.get("project", {}), b.get("project", {})
        KEY = ("TargetToolchain", "FirmwarePackage", "HeapSize", "StackSize",
               "Toolchain", "CompilerLinker", "DeviceId")
        for k in sorted(set(ja) | set(jb)):
            if k not in KEY:
                continue
            if ja.get(k) != jb.get(k):
                changes.append(Change("MOD", "project", k, ja.get(k), jb.get(k), "warn"))

    else:                       # ---- Keil
        ta = {t["name"]: t for t in a.get("targets", [])}
        tb = {t["name"]: t for t in b.get("targets", [])}
        for name in sorted(set(ta) | set(tb)):
            if name not in ta:
                changes.append(Change("ADD", "target", name, None, "(新增)", "warn")); continue
            if name not in tb:
                changes.append(Change("DEL", "target", name, "(移除)", None, "warn")); continue
            x, y = ta[name], tb[name]

            for k, sev in (("device", "fatal"), ("vendor", "fatal"),
                           ("pack", "warn"), ("compiler", "warn"),
                           ("output_name", "warn"), ("optim", "warn")):
                if x.get(k) != y.get(k):
                    changes.append(Change("MOD", "target." + name, k, x.get(k), y.get(k), sev))

            # cpu 整串太长，拆成核 / Flash / RAM 三段比，才有可读性
            mx, my = x.get("memory", {}), y.get("memory", {})
            if mx.get("core") != my.get("core"):
                changes.append(Change("MOD", "target." + name, "core",
                                      mx.get("core"), my.get("core"), "fatal"))
            for seg in ("irom", "iram"):
                sx, sy = mx.get(seg) or [None, None], my.get(seg) or [None, None]
                if sx != sy:
                    label = "flash" if seg == "irom" else "ram"
                    def _fmt(pair):
                        if not pair or not pair[1]:
                            return "-"
                        try:
                            kb = int(pair[1], 16) / 1024.0
                            return "%s+%s(%gKB)" % (pair[0], pair[1], kb)
                        except (TypeError, ValueError):
                            return "%s+%s" % (pair[0], pair[1])
                    changes.append(Change("MOD", "target." + name, label,
                                          _fmt(sx), _fmt(sy), "fatal"))

            # 宏定义
            for d in sorted(set(y["defines"]) - set(x["defines"])):
                changes.append(Change("ADD", "define", d, None, d, "warn"))
            for d in sorted(set(x["defines"]) - set(y["defines"])):
                changes.append(Change("DEL", "define", d, d, None, "warn"))

            # include 路径
            for p in sorted(set(y["include_paths"]) - set(x["include_paths"])):
                changes.append(Change("ADD", "include", p, None, p, "info"))
            for p in sorted(set(x["include_paths"]) - set(y["include_paths"])):
                changes.append(Change("DEL", "include", p, p, None, "info"))

            # 源文件（按 path 比，按 group 归类）
            fa = {(f["path"], f["name"]) for g in x["groups"] for f in g["files"]}
            fb = {(f["path"], f["name"]) for g in y["groups"] for f in g["files"]}
            for p, n in sorted(fb - fa):
                changes.append(Change("ADD", "file", p or n, None, n, "info"))
            for p, n in sorted(fa - fb):
                changes.append(Change("DEL", "file", p or n, n, None, "warn"))

    order = {"fatal": 0, "warn": 1, "info": 2}
    changes.sort(key=lambda c: (order[c.severity], c.scope, c.key))
    return changes


# ============================================================ 渲染

def render_human(changes, a, b):
    sa = a.get("_meta", {}).get("source", "a")
    sb = b.get("_meta", {}).get("source", "b")
    lines = ["%s  →  %s" % (sa, sb), ""]
    if not changes:
        lines.append("  无差异")
        return "\n".join(lines)
    groups = {}
    for c in changes:
        head = c.scope.split(".")[0]
        groups.setdefault(head, []).append(c)
    TITLE = {"pin": "引脚", "mcu": "芯片", "clock": "时钟", "peripheral": "外设",
             "nvic": "中断", "project": "工程设置", "target": "目标",
             "define": "宏定义", "include": "头文件路径", "file": "源文件"}
    for head in ("pin", "mcu", "clock", "peripheral", "nvic", "target",
                 "define", "include", "file", "project"):
        if head not in groups:
            continue
        lines.append("【%s】" % TITLE.get(head, head))
        for c in groups[head]:
            lines.append("  " + c.human())
        lines.append("")
    nf = sum(1 for c in changes if c.severity == "fatal")
    nw = sum(1 for c in changes if c.severity == "warn")
    lines.append("合计 %d 处变化：致命 %d / 警告 %d / 提示 %d"
                 % (len(changes), nf, nw, len(changes) - nf - nw))
    return "\n".join(lines)


def render_github(changes, a, b):
    """GitHub Actions 的 annotation 格式。"""
    fname = b.get("_meta", {}).get("source", "unknown")
    out = []
    for c in changes:
        if c.severity == "fatal":
            level = "error"
        elif c.severity == "warn":
            level = "warning"
        else:
            level = "notice"
        msg = "%s %s: %s → %s" % (c.kind, c.key,
                                  "-" if c.old is None else c.old,
                                  "-" if c.new is None else c.new)
        out.append("::%s file=%s,title=%s::%s" % (level, fname, c.scope, msg))
    return "\n".join(out)


def render_markdown(changes, a, b):
    """贴进 PR 评论的表格。"""
    sa = a.get("_meta", {}).get("source", "a")
    sb = b.get("_meta", {}).get("source", "b")
    lines = ["### 硬件配置变更：`%s` → `%s`" % (sa, sb), ""]
    if not changes:
        lines.append("无差异。")
        return "\n".join(lines)
    lines += ["| 类型 | 范围 | 项目 | 旧值 | 新值 |", "|---|---|---|---|---|"]
    for c in changes:
        lines.append("| %s | %s | `%s` | %s | %s |" % (
            c.kind, c.scope, c.key,
            "-" if c.old is None else "`%s`" % c.old,
            "-" if c.new is None else "`%s`" % c.new))
    return "\n".join(lines)


# ============================================================ CLI

def main():
    argv = sys.argv[1:]

    # 不带子命令时自动推断：两个文件 = diff，一个文件 = parse
    # 这样日常只需要 `ioc2json a.ioc b.ioc`，不用记子命令
    if not argv or argv[0] not in ("parse", "diff", "-h", "--help"):
        files = [a for a in argv if not a.startswith("-") and os.path.isfile(a)]
        if len(files) >= 2:
            argv = ["diff"] + argv
        elif len(files) == 1 and not any(a in ("-o", "--out") for a in argv):
            base = os.path.splitext(files[0])[0]
            argv = ["parse", files[0], "-o", base + ".json"]
        elif not argv:
            print("用法:\n"
                  "  ioc2json A.ioc B.ioc        # 比较两个工程（自动 diff）\n"
                  "  ioc2json board.ioc           # 转成 board.json\n"
                  "  ioc2json parse|diff ...      # 显式模式（见 --help）")
            sys.exit(0)

    ap = argparse.ArgumentParser(
        prog="ioc2json",
        description="STM32 .ioc / Keil .uvprojx 结构化与语义 diff",
        epilog="还可以直接 ioc2json A.ioc B.ioc 而省略 diff。")
    sub = ap.add_subparsers(dest="cmd")

    p1 = sub.add_parser("parse", help="转成 JSON")
    p1.add_argument("src")
    p1.add_argument("-o", "--out")
    p1.add_argument("--indent", type=int, default=2)

    p2 = sub.add_parser("diff", help="语义化比较两个工程文件")
    p2.add_argument("a")
    p2.add_argument("b")
    p2.add_argument("--format", default="human",
                    choices=["human", "json", "github", "markdown"])
    p2.add_argument("--fail-on", default="any",
                    choices=["none", "fatal", "warn", "any"],
                    help="出现什么级别就非零退出（默认 any：CI 里任何变化都让人来看一眼）")

    a = ap.parse_args(argv)

    if a.cmd == "parse":
        doc = load(a.src)
        txt = json.dumps(doc, ensure_ascii=False, indent=a.indent)
        if a.out:
            open(a.out, "w", encoding="utf-8").write(txt + "\n")
            n_pin = len(doc.get("pins", {}))
            n_ip = len(doc.get("peripherals", {}))
            n_tg = len(doc.get("targets", []))
            print("已写入 %s" % a.out)
            if doc["_meta"]["kind"] == "cubemx":
                print("  引脚 %d / 外设 %d" % (n_pin, n_ip))
            else:
                print("  目标 %d" % n_tg)
        else:
            print(txt)
        return

    doc_a, doc_b = load(a.a), load(a.b)
    changes = diff_docs(doc_a, doc_b)

    if a.format == "json":
        print(json.dumps([c.as_dict() for c in changes], ensure_ascii=False, indent=2))
    elif a.format == "github":
        print(render_github(changes, doc_a, doc_b))
    elif a.format == "markdown":
        print(render_markdown(changes, doc_a, doc_b))
    else:
        print(render_human(changes, doc_a, doc_b))

    nf = sum(1 for c in changes if c.severity == "fatal")
    nw = sum(1 for c in changes if c.severity == "warn")
    fail = {"none": -1, "fatal": nf, "warn": nf + nw, "any": len(changes)}[a.fail_on]
    sys.exit(1 if fail > 0 else 0)


if __name__ == "__main__":
    main()
