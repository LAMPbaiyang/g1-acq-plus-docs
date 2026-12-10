# -*- coding: utf-8 -*-
"""
quick_menu.py —— Google One 新方案快速启动交互菜单（由根目录 .bat 调用）
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import one_common  # noqa: E402

ultra0 = one_common.ultra0


def detect_adb() -> str:
    for c in ultra0.ADB_CANDIDATES:
        if not c:
            continue
        if c in ("adb", "adb.exe") or Path(c).exists():
            try:
                subprocess.run([c, "version"], capture_output=True, timeout=5)
                return c
            except Exception:
                continue
    return ""


def run_script(script_name: str, extra_args: list[str], serial: str):
    cmd = [sys.executable, str(HERE / script_name)] + extra_args
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if serial:
        env["SERIAL"] = serial
    else:
        env.pop("SERIAL", None)
    try:
        subprocess.run(cmd, cwd=str(HERE), env=env)
    except KeyboardInterrupt:
        print("\n[已中断当前操作]", flush=True)


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def pause():
    try:
        input("\n按回车键返回主菜单...")
    except (EOFError, KeyboardInterrupt):
        pass


def show_adb_devices(adb_bin: str):
    if not adb_bin:
        print("[提示] 未找到 adb 可执行文件，请检查 Android platform-tools 或设置 ADB_PATH。")
        return
    try:
        subprocess.run([adb_bin, "devices", "-l"], timeout=15)
    except Exception as e:
        print(f"[错误] 执行 adb devices 失败: {e}")


def main():
    serial = os.environ.get("SERIAL", "").strip()
    adb_bin = detect_adb()
    if adb_bin and not os.environ.get("ADB_PATH"):
        os.environ["ADB_PATH"] = adb_bin

    while True:
        clear_screen()
        print("=" * 72)
        print("  Google One 新方案快速启动 (Android Studio AVD / MuMu + Frida)")
        print("=" * 72)
        print(f"  Python   : {sys.executable}")
        print(f"  目标设备 : {serial if serial else '自动选择第一台在线设备'}")
        print(f"  ADB 路径 : {adb_bin if adb_bin else '未预设（脚本运行时自动探测）'}")
        print("=" * 72)
        print()
        print("  [1] 一键轮测 1 年+ 免费试用 SKU（推荐：预检过滤 + 逐个拉收银台）")
        print("  [2] 一键轮测 6 个月+ 免费试用 SKU（含 AI Pro 5TB 6m 叠加档）")
        print("  [3] 单独拉起 12 个月 AI Pro (.3 专用变体)  [g1.2tb.ai.12months_eft.3]")
        print("  [4] 自定义 SKU / offerId 拉起收银台       [launch_checkout.py]")
        print("  ----------------------------------------------------------------------")
        print("  [5] 环境自检 (Frida 16.x / Play 商店 / Java 桥)  [probe_env.py]")
        print("  [6] 只查询指定 SKU 全部 Offer (零风险)           [query_sku.py]")
        print("  [7] 全量扫描 60+ 候选 SKU                        [scan_all.py]")
        print("  [8] 穷举扫描账号全部 SKU                         [scan_everything.py]")
        print("  [9] 单 SKU 完整事件调试排查                      [scan_debug.py]")
        print("  ----------------------------------------------------------------------")
        print("  [S] 设置 / 清除目标设备序列号 (SERIAL)")
        print("  [A] 查看当前 ADB 在线设备 (adb devices)")
        print("  [I] 安装 / 修复依赖 (frida==16.7.19)")
        print("  [0] 退出")
        print()

        try:
            choice = input("请输入选项编号并回车: ").strip().upper()
        except (EOFError, KeyboardInterrupt):
            break

        if choice == "0":
            break
        elif choice == "1":
            print("\n[*] 启动 1 年+ 免费试用 SKU 轮测（先零风险预检，再逐个拉收银台）...")
            args = ["--min-months", "12"] + ([serial] if serial else [])
            run_script("rotate_free_trials.py", args, serial)
            pause()
        elif choice == "2":
            print("\n[*] 启动 6 个月+ 免费试用 SKU 轮测（含 1 年档 + 6 个月叠加档）...")
            args = ["--min-months", "6"] + ([serial] if serial else [])
            run_script("rotate_free_trials.py", args, serial)
            pause()
        elif choice == "3":
            print("\n[*] 正在拉起 g1.2tb.ai.12months_eft.3 收银台（仅弹出，不自动订阅）...")
            args = ["--sku", "g1.2tb.ai.12months_eft.3"] + ([serial] if serial else [])
            run_script("launch_checkout.py", args, serial)
            pause()
        elif choice == "4":
            print("\n常用 1 年免费试用 SKU 示例（未填 offerId 时自动优先选 $0 免费档）:")
            print("  g1.2tb.ai.12months_eft     (AI Pro 5TB 12个月免费, offerId: eft-12months)")
            print("  g1.2tb.ai.subs_variant     (AI Pro 5TB 12个月免费, offerId: 12months-eft)")
            print("  g1.2tb.ai.12months_eft.3   (AI Pro 5TB .3 专用变体)")
            print("  g1.play.helium             (AI Plus 400GB 12个月免费, offerId: eft-12mo)")
            print("  g1.play.20tb               (Ultra 20TB)\n")
            sku = input("请输入目标 SKU (留空默认 g1.2tb.ai.12months_eft): ").strip() or "g1.2tb.ai.12months_eft"
            oid = input("可选：请输入精确 offerId (留空自动优先选最长免费档): ").strip()
            args = ["--sku", sku]
            if oid:
                args += ["--offer-id", oid]
            if serial:
                args.append(serial)
            run_script("launch_checkout.py", args, serial)
            pause()
        elif choice == "5":
            print("\n[*] 正在运行环境自检...")
            run_script("probe_env.py", [serial] if serial else [], serial)
            pause()
        elif choice == "6":
            raw = input("\n请输入要查询的 SKU（多个用空格分隔，留空默认查常用 1 年档）: ").strip()
            skus = raw.split() if raw else [
                "g1.2tb.ai.12months_eft",
                "g1.2tb.ai.subs_variant",
                "g1.2tb.ai.12months_eft.3",
                "g1.play.helium",
            ]
            args = ([serial] if serial else []) + skus
            run_script("query_sku.py", args, serial)
            pause()
        elif choice == "7":
            print("\n[*] 正在全量扫描 60+ 候选 SKU...")
            run_script("scan_all.py", [serial] if serial else [], serial)
            pause()
        elif choice == "8":
            tag = input("\n可选：输入地区标签（如 us/hk/gb，留空默认输出 scan_result_all.json）: ").strip()
            args = []
            if tag:
                args += ["--tag", tag]
            if serial:
                args.append(serial)
            run_script("scan_everything.py", args, serial)
            pause()
        elif choice == "9":
            dbg_serial = serial
            if not dbg_serial:
                print("\n当前在线设备:")
                show_adb_devices(adb_bin)
                dbg_serial = input("\n请输入要调试的设备序列号（如 emulator-5554 或 127.0.0.1:16384）: ").strip()
            if not dbg_serial:
                print("[提示] scan_debug.py 必须指定设备序列号。")
                pause()
                continue
            sku = input("请输入要调试的 SKU (留空默认 g1.2tb.ai.12months_eft.3): ").strip() or "g1.2tb.ai.12months_eft.3"
            run_script("scan_debug.py", [dbg_serial, "--sku", sku], dbg_serial)
            pause()
        elif choice == "S":
            print("\n当前 ADB 在线设备:")
            show_adb_devices(adb_bin)
            new_serial = input("\n请输入目标设备序列号（直接回车则恢复为自动选择第一台）: ").strip()
            serial = new_serial
            if serial:
                os.environ["SERIAL"] = serial
                print(f"[已设置] 目标设备 = {serial}")
            else:
                os.environ.pop("SERIAL", None)
                print("[已清除] 将自动选择第一台在线设备")
            pause()
        elif choice == "A":
            print()
            show_adb_devices(adb_bin)
            pause()
        elif choice == "I":
            print("\n[*] 正在安装 / 对齐依赖 (frida==16.7.19)...")
            subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(HERE / "requirements.txt")])
            pause()
        else:
            print("\n[提示] 无效选项，请重新输入。")
            pause()


if __name__ == "__main__":
    main()
