# -*- coding: utf-8 -*-
"""
rotate_free_trials.py —— 一键轮测免费试用 SKU（先零风险预检过滤，再逐个拉起收银台）

用途：
  当某个专用 SKU（如 g1.2tb.ai.12months_eft.3）在当前账号收银台显示原价时，
  自动聚合「本地扫描结果 + 内置 12~18 个月高价值 EFT 变体池」，先零风险查询
  当前账号真正上架的候选，再按优先级逐个拉起 Play 收银台供人工肉眼确认：
    - 看屏幕不是免费 → 直接按 回车（自动按返回键关窗并立即拉起下一个）
    - 看屏幕显示免费 → 输入 y（保持收银台打开并结束轮测，方便直接下单）

用法：
  python rotate_free_trials.py                      # 默认轮测 12 个月及以上免费试用
  python rotate_free_trials.py --min-months 6       # 轮测 6 个月及以上免费试用（含 6m 叠加档）
  python rotate_free_trials.py --pro-only           # 仅测 AI Pro 5TB / Ultra 高阶档
  python rotate_free_trials.py 127.0.0.1:16384      # 多开时指定设备序列号
"""
import argparse
import json
import re
import threading
import time
from pathlib import Path

import one_common
import scan_everything as se

ultra0 = one_common.ultra0
HERE = Path(__file__).parent
CHUNK = 18

# 内置高价值长试用候选池：
# (sku, 推荐offerId或None, 中文备注, 预期月数, 是否属隐式EFT[纯查询可能不显式含$0但收银台可能免费])
BUILTIN_TARGETS = [
    # ---- AI Pro 5TB (12~18个月) ----
    ("g1.2tb.ai.18months_eft", "eft-18months", "Google AI Pro 5TB · 18个月免费", 18, False),
    ("g1.2tb.ai.15months_eft", "eft-15months", "Google AI Pro 5TB · 15个月免费", 15, False),
    ("g1.2tb.ai.12months_eft", "eft-12months", "Google AI Pro 5TB · 12个月免费 (独立EFT)", 12, False),
    ("g1.2tb.ai.subs_variant", "12months-eft", "Google AI Pro 5TB · 12个月免费 (subs_variant)", 12, False),
    ("g1.2tb.ai.12months_eft.3", None, "Google AI Pro 5TB · 12个月免费 (.3专用变体)", 12, True),
    ("g1.2tb.ai.12months_eft.2", None, "Google AI Pro 5TB · 12个月免费 (.2专用变体)", 12, True),
    # ---- AI Ultra 20TB / 30TB (12个月) ----
    ("g1.play.20tb", "eft-12month", "Google AI Ultra 20TB · 12个月免费", 12, False),
    ("g1.20tb.12months_eft", None, "Google AI Ultra 20TB · 12个月免费 (独立EFT)", 12, True),
    ("g1.30tb.12months_eft", None, "Google AI Ultra 30TB · 12个月免费 (独立EFT)", 12, True),
    # ---- AI Plus 400GB (12个月) ----
    ("g1.play.helium", "eft-12mo", "Google AI Plus 400GB · 12个月免费", 12, False),
    ("g1.play.helium.student", "eft-12mo", "Google AI Plus 400GB 学生版 · 12个月免费", 12, False),
    # ---- 6 个月档（AI Pro 5TB 叠加 / AI Plus 2TB / 400GB）----
    ("g1.2tb.ai.subs_variant", "6months-eft", "Google AI Pro 5TB · 6个月免费 (可叠加)", 6, False),
    ("g1.2tb.ai.subs_variant", "6months-eft-2", "Google AI Pro 5TB · 6个月免费 (备1/可叠加)", 6, False),
    ("g1.2tb.ai.subs_variant", "6months-eft-ss-2026", "Google AI Pro 5TB · 6个月免费 (备2/可叠加)", 6, False),
    ("g1.2tb.ai.6months_eft", None, "Google AI Pro 5TB · 6个月免费 (独立EFT)", 6, True),
    ("g1.2tb.ai.6months_eft.2", None, "Google AI Pro 5TB · 6个月免费 (.2变体)", 6, True),
    ("g1.2tb.ai.6months_eft.3", None, "Google AI Pro 5TB · 6个月免费 (.3变体)", 6, True),
    ("g1.2tb.6months_eft", "freetrial", "Google AI Plus 2TB · 6个月免费", 6, False),
    ("g1.2tb.subs_variant", "6months-eft", "Google AI Plus 2TB · 6个月免费 (subs_variant)", 6, False),
    ("g1.play.helium", "eft-6mo", "Google AI Plus 400GB · 6个月免费", 6, False),
]


def is_pro_or_ultra(sku: str) -> bool:
    s = (sku or "").lower()
    return (
        "2tb.ai" in s
        or "5tb" in s
        or "10tb" in s
        or "20tb" in s
        or "30tb" in s
        or "ai.pro" in s
        or "ultra" in s
    )


def tier_rank(sku: str) -> int:
    """数值越小优先级越高：AI Pro 5TB / Ultra 优先于 AI Plus / 普通存储。"""
    s = (sku or "").lower()
    if "2tb.ai" in s or "5tb.ai" in s:
        return 0
    if "20tb" in s or "30tb" in s or "ai.pro" in s or "ultra" in s:
        return 1
    if "2tb" in s:
        return 2
    if "helium" in s:
        return 3
    return 4


def normalize_oid(oid) -> str:
    if oid in (None, "null", "None", ""):
        return ""
    return str(oid)


def load_extra_skus_from_json(json_arg: str | None) -> tuple[list[str], str]:
    """自动读取最新扫描 JSON 中的免费试用 SKU，避免遗漏地区新上架的免费档。"""
    target_file = None
    if json_arg:
        p = Path(json_arg)
        if p.exists():
            target_file = p
    else:
        candidates = sorted(
            HERE.glob("scan_result*.json"),
            key=lambda x: x.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            target_file = candidates[0]
    if not target_file:
        return [], ""

    try:
        raw = json.loads(target_file.read_text(encoding="utf-8"))
        offers = raw.get("offers", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    except Exception:
        return [], ""

    skus = []
    seen = set()
    for o in offers:
        prod = o.get("product")
        if not prod or prod in seen:
            continue
        phases = o.get("phases") or []
        if phases and phases[0].get("free"):
            seen.add(prod)
            skus.append(prod)
        elif str(o.get("micros")) == "0":
            seen.add(prod)
            skus.append(prod)
    return skus, target_file.name


def ensure_google_one(force_restart: bool = False) -> int:
    """确保 Google One 在前台运行并返回 PID（含 AVD LauncherActivity 兜底）。"""
    if force_restart:
        ultra0.sh("shell", f"am force-stop {one_common.GOOGLE_ONE}")
        time.sleep(1.5)
    raw = ultra0.sh("shell", f"pidof {one_common.GOOGLE_ONE}")
    pid = int(raw.split()[0]) if raw and raw.split()[0].isdigit() else 0
    if pid and not force_restart:
        return pid

    pid = ultra0.launch_app()
    if not pid:
        ultra0.sh("shell", f"am start -W -n {one_common.GOOGLE_ONE}/.LauncherActivity")
        time.sleep(4)
        raw = ultra0.sh("shell", f"pidof {one_common.GOOGLE_ONE}")
        pid = int(raw.split()[0]) if raw and raw.split()[0].isdigit() else 0
    return pid


def bring_google_one_front():
    """关闭收银台后把 Google One 拉回前台，确保下一个拉起拿到有效 Activity。"""
    try:
        ultra0.sh("shell", "input keyevent 4", timeout=10)
    except Exception:
        pass
    time.sleep(1.2)
    try:
        ultra0.sh("shell", f"am start -n {one_common.GOOGLE_ONE}/.LauncherActivity", timeout=15)
    except Exception:
        pass
    time.sleep(1.5)


def precheck_offers(sess, skus: list[str]) -> list[dict]:
    """零风险批量查询候选 SKU 的完整 offer 与定价阶段。"""
    template = (HERE / "scan_offers.js").read_text(encoding="utf-8")
    all_offers = []
    total_batches = (len(skus) + CHUNK - 1) // CHUNK

    for i in range(0, len(skus), CHUNK):
        part = skus[i:i + CHUNK]
        idx = i // CHUNK + 1
        js = template.replace("var PRODUCTS = [];", "var PRODUCTS = " + json.dumps(part) + ";", 1)
        got = []
        done = threading.Event()

        def on_msg(m, _d):
            p = m.get("payload") or {}
            ev = p.get("ev")
            if ev == "offer":
                got.append(p)
            elif ev in ("done", "query_err") or (ev == "setup" and p.get("code") != 0):
                done.set()

        sc = sess.create_script(js)
        sc.on("message", on_msg)
        sc.load()
        done.wait(timeout=18)
        time.sleep(0.3)
        try:
            sc.unload()
        except Exception:
            pass
        print(f"   预检批次 {idx}/{total_batches}: 查询 {len(part)} 个 SKU → 返回 {len(got)} 条 offer", flush=True)
        all_offers.extend(got)
        time.sleep(0.3)
    return all_offers


def build_test_queue(live_offers: list[dict], min_months: int, pro_only: bool, include_implicit: bool) -> list[dict]:
    """结合实时预检结果，构建按价值与时长排序的轮测队列。"""
    min_days = max(1, min_months * 30 - 5)
    builtin_meta = {}
    implicit_skus = {}
    for sku, oid, note, months, is_imp in BUILTIN_TARGETS:
        builtin_meta[(sku, oid or "")] = (note, months, is_imp)
        if is_imp and months >= min_months:
            implicit_skus[sku] = (oid, note, months)

    # 按 SKU 分组
    by_sku: dict[str, list[dict]] = {}
    for o in live_offers:
        prod = o.get("product")
        if prod:
            by_sku.setdefault(prod, []).append(o)

    queue = []
    seen_keys = set()

    # 1) 收集所有显式免费（micros==0 且时长达标）的 offer
    for sku, olist in by_sku.items():
        if pro_only and not is_pro_or_ultra(sku):
            continue
        for o in olist:
            phases = o.get("phases") or []
            if not phases:
                continue
            first = phases[0]
            if not first.get("free"):
                continue
            days = se.period_days(first.get("period")) or 0
            if days < min_days:
                continue
            oid = normalize_oid(o.get("id"))
            key = (sku, oid)
            if key in seen_keys:
                continue
            seen_keys.add(key)

            nxt = phases[1] if len(phases) > 1 else {}
            after_price = se.money(nxt.get("micros"), nxt.get("cur")) if nxt else "-"
            note = builtin_meta.get((sku, oid), (None, 0, False))[0]
            title = o.get("title") or note or sku
            queue.append({
                "sku": sku,
                "offer_id": oid or None,
                "title": title,
                "kind": "explicit_free",
                "days": days,
                "free_label": se.period_cn(first.get("period")),
                "after_price": f"{after_price}/期" if after_price != "-" else "-",
                "tags": o.get("tags", ""),
            })

    # 2) 补充隐式 EFT 变体（例如 g1.2tb.ai.12months_eft.3：查询只返续费价，但收银台可能出 12 月免费）
    if include_implicit:
        skus_with_explicit = {item["sku"] for item in queue}
        for sku, (pref_oid, note, months) in implicit_skus.items():
            if pro_only and not is_pro_or_ultra(sku):
                continue
            if sku in skus_with_explicit:
                continue
            olist = by_sku.get(sku) or []
            if not olist:
                # 当前账号地区完全未上架该 SKU，直接过滤
                continue
            # 选一条代表展示价格
            sample = olist[0]
            ph = (sample.get("phases") or [{}])[0]
            after_price = se.money(ph.get("micros"), ph.get("cur")) or "-"
            oid = pref_oid if pref_oid and any(normalize_oid(x.get("id")) == pref_oid for x in olist) else None
            key = (sku, oid or "")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            queue.append({
                "sku": sku,
                "offer_id": oid,
                "title": sample.get("title") or note,
                "kind": "implicit_eft",
                "days": months * 30,
                "free_label": f"待收银台确认(约{months}个月)",
                "after_price": f"{after_price}/期" if after_price != "-" else "-",
                "tags": sample.get("tags", ""),
            })

    # 排序：显式免费优先 → 档位等级(AI Pro/Ultra优先) → 免费天数从长到短 → SKU 名称
    queue.sort(key=lambda x: (
        0 if x["kind"] == "explicit_free" else 1,
        tier_rank(x["sku"]),
        -x["days"],
        x["sku"],
        x["offer_id"] or "",
    ))
    return queue


def launch_one(sess, sku: str, offer_id: str | None, wait_purchase: bool = False):
    """使用 launch_checkout.js 拉起单个 SKU/offerId 的 Play 收银台。"""
    js = (HERE / "launch_checkout.js").read_text(encoding="utf-8")
    js = re.sub(r'var TARGET_PRODUCT = "[^"]+";', f'var TARGET_PRODUCT = {json.dumps(sku)};', js, count=1)
    if offer_id:
        js = re.sub(
            r'var TARGET_OFFER_ID = null;',
            f'var TARGET_OFFER_ID = {json.dumps(offer_id)};',
            js,
            count=1,
        )

    state = {"launched": None, "selected": None, "err": None, "purchase": None}
    done = threading.Event()

    def on_msg(m, _d):
        p = m.get("payload") or {}
        ev = p.get("ev")
        if ev == "selected":
            state["selected"] = p
            tag = "免费$0" if p.get("free") else "回退原价/隐式EFT"
            print(f"   → 已选档位: offerId={p.get('id')} period={p.get('period')} ({tag})", flush=True)
        elif ev == "launched":
            state["launched"] = p
            done.set()
        elif ev in ("no_offer", "no_activity_ui", "launch_err", "act_err"):
            state["err"] = p
            done.set()
        elif ev == "purchase_cb":
            state["purchase"] = p
            print("   EVENT purchase_cb:", json.dumps(p, ensure_ascii=False), flush=True)

    sc = sess.create_script(js)
    sc.on("message", on_msg)
    sc.load()
    done.wait(timeout=22)
    return sc, state


def unload_quietly(sc):
    if sc is None:
        return
    try:
        sc.unload()
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="一键轮测 Google One 免费试用 SKU（预检 + 逐个拉收银台）")
    ap.add_argument("serial", nargs="?", help="设备序列号（多开时指定）")
    ap.add_argument("--min-months", type=int, default=12, help="最低免费试用月数门槛，默认 12（可设 6）")
    ap.add_argument("--pro-only", action="store_true", help="仅测试 AI Pro / Ultra 高阶档位")
    ap.add_argument("--no-implicit", action="store_true", help="不测无显式 $0 阶段的隐式 EFT 变体（如 .3）")
    ap.add_argument("--wait-purchase", action="store_true", help="命中免费并输入 y 后等待购买回调")
    ap.add_argument("--json", default=None, help="可选：额外从指定 scan_result*.json 导入免费 SKU")
    args = ap.parse_args()

    print("=" * 72, flush=True)
    print(f"  Google One 免费试用轮测工具（门槛：≥ {args.min_months} 个月免费）", flush=True)
    print("=" * 72, flush=True)

    # 1. 聚合候选 SKU
    extra_skus, src_name = load_extra_skus_from_json(args.json)
    cand_skus = []
    seen = set()
    for sku, _oid, _note, months, _imp in BUILTIN_TARGETS:
        if months >= args.min_months or args.min_months <= 6:
            if args.pro_only and not is_pro_or_ultra(sku):
                continue
            if sku not in seen:
                seen.add(sku)
                cand_skus.append(sku)
    for sku in extra_skus:
        if args.pro_only and not is_pro_or_ultra(sku):
            continue
        if sku not in seen:
            seen.add(sku)
            cand_skus.append(sku)

    if src_name:
        print(f"[*] 已合并本地扫描文件 {src_name} 的免费档，共 {len(cand_skus)} 个候选 SKU 待预检", flush=True)
    else:
        print(f"[*] 使用内置长试用池，共 {len(cand_skus)} 个候选 SKU 待预检", flush=True)

    # 2. 环境准备
    one_common.setup(serial=args.serial)
    if not one_common.ensure_vending():
        one_common.reboot_and_recover()

    pid = ensure_google_one(force_restart=True)
    print("GOOGLE_ONE_PID =", pid, flush=True)
    if not pid:
        raise SystemExit("❌ Google One 启动失败，请在模拟器里手动打开一次后重试")

    import frida
    dev = frida.get_device(ultra0.SERIAL, timeout=10)
    sess = dev.attach(pid)

    # 3. 零风险实时预检
    print("\n[步骤 1/2] 正在执行零风险实时预检（查询当前账号真正上架的免费试用档）...", flush=True)
    live_offers = precheck_offers(sess, cand_skus)
    queue = build_test_queue(
        live_offers,
        min_months=args.min_months,
        pro_only=args.pro_only,
        include_implicit=not args.no_implicit,
    )

    if not queue:
        print("\n❌ 当前账号预检未发现符合条件的上架免费试用档。", flush=True)
        print("   建议：① 放宽门槛（如 --min-months 6） ② 先跑 probe_env.py 检查 Play 商店与网络。", flush=True)
        return

    # 展示预检结果表
    print("\n" + "=" * 72, flush=True)
    print(f"  预检命中 {len(queue)} 个可轮测项（已自动过滤未上架 SKU，按优先级排序）：", flush=True)
    print("=" * 72, flush=True)
    for idx, item in enumerate(queue, 1):
        badge = "✅显式$0" if item["kind"] == "explicit_free" else "⚠️隐式EFT"
        oid_str = item["offer_id"] or "(自动/首个)"
        print(
            f"  [{idx:2d}] {badge} | {item['sku']:28s} | offer={oid_str:18s} | "
            f"{item['free_label']} → {item['after_price']}",
            flush=True,
        )
        print(f"       名称: {item['title']}", flush=True)

    print("-" * 72, flush=True)
    print("提示：拉起收银台后请看模拟器屏幕的「首期金额」和「首次扣费日期」：", flush=True)
    print("  · 看到不是免费 → 终端按【回车】自动关窗并拉起下一个", flush=True)
    print("  · 看到是免费的 → 终端输入【y】保持收银台打开并结束轮测", flush=True)
    print("-" * 72, flush=True)

    start_raw = input("直接回车从第 [1] 项开始轮测，输入序号从指定项开始，输入 q 仅看不拉起: ").strip().lower()
    if start_raw == "q":
        print("已退出（未拉起任何收银台，零消耗）。", flush=True)
        return

    start_idx = 0
    if start_raw.isdigit():
        n = int(start_raw)
        if 1 <= n <= len(queue):
            start_idx = n - 1

    # 4. 逐个轮测收银台
    print("\n[步骤 2/2] 开始逐个轮测 Play 收银台...", flush=True)
    results = []
    i = start_idx
    while i < len(queue):
        item = queue[i]
        oid_str = item["offer_id"] or "(自动优选免费)"
        print("\n" + "=" * 72, flush=True)
        print(f"▶ [{i + 1}/{len(queue)}] 测试: {item['sku']}   offerId={oid_str}", flush=True)
        print(f"   套餐: {item['title']} | 预检: {item['free_label']} → 续费 {item['after_price']}", flush=True)
        print("=" * 72, flush=True)

        # 确保进程存活与会话有效
        cur_pid = ensure_google_one(force_restart=False)
        if cur_pid != pid or cur_pid == 0:
            pid = ensure_google_one(force_restart=True)
            if not pid:
                print("   ❌ Google One 重启失败，终止轮测。", flush=True)
                break
            sess = dev.attach(pid)

        sc = None
        try:
            sc, state = launch_one(sess, item["sku"], item["offer_id"], wait_purchase=args.wait_purchase)
        except Exception as e:
            print(f"   ⚠️ 会话异常({e})，尝试重新附加 Google One 再拉一次...", flush=True)
            pid = ensure_google_one(force_restart=True)
            if not pid:
                results.append((item, "失败: Google One 启动失败"))
                i += 1
                continue
            sess = dev.attach(pid)
            sc, state = launch_one(sess, item["sku"], item["offer_id"], wait_purchase=args.wait_purchase)

        # 若因前台 Activity 丢失失败，拉回前台自动补救一次
        if (state["err"] or {}).get("ev") == "no_activity_ui":
            unload_quietly(sc)
            print("   ⚠️ Google One 不在前台，正在拉回前台并重试一次...", flush=True)
            bring_google_one_front()
            sc, state = launch_one(sess, item["sku"], item["offer_id"], wait_purchase=args.wait_purchase)

        launched = state["launched"]
        code = launched.get("code") if launched else None

        if code == 0:
            print("   ✅ 收银台已弹出！请立刻看模拟器屏幕确认【金额是否 $0 / 首扣费日是否约 1 年后】", flush=True)
            ans = input("   操作: [回车/n]=不是免费,关窗测下一个 | [y]=免费!保留收银台 | [r]=重测当前 | [q]=结束 > ").strip().lower()
            if ans == "y":
                results.append((item, "✅ 命中免费（保留收银台）"))
                print("\n🎉 已保留当前免费收银台！请直接在模拟器中核对并点击订阅。", flush=True)
                if args.wait_purchase:
                    print("   正在等待购买回调（最多 180 秒）...", flush=True)
                    for _ in range(180):
                        time.sleep(1)
                        if state["purchase"] is not None:
                            print("   PURCHASE_RESULT:", json.dumps(state["purchase"], ensure_ascii=False), flush=True)
                            break
                unload_quietly(sc)
                break
            elif ans == "r":
                unload_quietly(sc)
                bring_google_one_front()
                continue
            elif ans == "q":
                results.append((item, "手动停止（保留界面）"))
                unload_quietly(sc)
                break
            else:
                results.append((item, "非免费/跳过"))
                unload_quietly(sc)
                if i + 1 < len(queue):
                    print("   ↪ 正在关闭当前收银台并准备拉起下一项...", flush=True)
                    bring_google_one_front()
                i += 1
        else:
            err_info = state["err"] or launched or "timeout"
            print(f"   ❌ 本项未能拉起收银台: {err_info}", flush=True)
            unload_quietly(sc)
            ans = input("   操作: [回车]=继续测下一个 | [r]=重试本项 | [q]=结束 > ").strip().lower()
            if ans == "r":
                bring_google_one_front()
                continue
            results.append((item, f"拉起失败({err_info})"))
            if ans == "q":
                break
            i += 1

    # 5. 本轮汇总
    print("\n" + "=" * 72, flush=True)
    print("  本轮测试汇总：", flush=True)
    print("=" * 72, flush=True)
    if not results:
        print("  （无测试记录）", flush=True)
    for item, status in results:
        oid_str = item["offer_id"] or "(自动)"
        print(f"  - {item['sku']:28s} offer={oid_str:18s} → {status}", flush=True)


if __name__ == "__main__":
    main()
