#!/usr/bin/env python3
"""
双门遥测离线对账 (O1, 2026-07-16 落地): 把 PRD §9-2/§9-6 的分析配方代码化。
只读、离线、在门的热路径之外——零行为改动; 每周手动跑一次:
    python3 ~/.claude/dual-gate/reconcile.py

输出四块:
  1) 裸 pass 清单   —— 同 session 内 qa_gate.decision=pass 之前无任一 qa_checker_verdict
                        (不设时间阈值: 真转化可间隔近 10 分钟, 实测 671615d7 为 9m36s)
     1b) FAIL 抢跑  —— pass 之前最近一条 verdict 是 FAIL (FAIL 后未复检先写 [QA-PASS])
  2) 入口疑似漏派   —— research_gate_fired >= 2 且零 research_scout_verdict 的会话
                        (§9-6 第五指标; 趋势参考、不定罪——遥测自身会静默漏抓, 见 d9ac842b)
  3) 健康基线当期值 —— exempt 占比 / block 占比 / FAIL+FIXES 占比 / 裸 pass 数 / 漏派占比
  4) 扩展模块观测窗 —— grill 判定分布 (enabled 首次出现 => 该复盘分级阈值, §9-7)

口径: 剔除测试事件 (sid 为空/'t'/'test'开头); 文件是活的 (§9-4), 数字以本次快照为准。
去重语义 (2026-07-16 QA 修正): 裸 pass 的 prior 检查用**原始** verdict 事件——复检闭环经
SendMessage 复用同一 qa-checker agent, "按 agent_id 去重取最后"会把早期 verdict 追溯性
抹掉、制造假阳性 (实测 fa6d68e2)。§9-1 的去重只用于第 [3] 块分布统计, 且收窄为
"剔除已被同 agent 后续真实判定取代的 UNPARSED 中间态"——FAIL→复检 PASS 两条都保留。
"""
import json, os, sys
from collections import defaultdict

JSONL = os.path.expanduser("~/.claude/dual-gate/gate-events.jsonl")

def is_test_sid(sid):
    return (not sid) or sid == "t" or sid.startswith("test")

def main():
    if not os.path.isfile(JSONL):
        print(f"no telemetry file: {JSONL}"); return
    rows = []
    with open(JSONL, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line: continue
            try: o = json.loads(line)
            except Exception: continue
            if not isinstance(o, dict): continue
            if is_test_sid(o.get("session_id", "") or ""): continue
            rows.append(o)

    sess = defaultdict(list)
    for o in rows:
        sess[o["session_id"]].append(o)

    def raw_events(events, evt_name):
        return [o for o in events if o.get("event") == evt_name]

    def dist_verdicts(raw):
        # 分布口径: 剔除已被同 agent 后续真实判定取代的 UNPARSED 中间态 (§9-1 收窄版);
        # 复检产生的多条真实 verdict (如 FAIL→PASS) 全部保留, 各算一次。
        real_agents = {o.get("agent_id") for o in raw if o.get("verdict") != "UNPARSED"}
        return [o for o in raw
                if not (o.get("verdict") == "UNPARSED" and o.get("agent_id") in real_agents)]

    naked, fail_rush, no_scout, qa_dec = [], [], [], defaultdict(int)
    all_qa_verdicts, all_scout_verdicts = [], []
    for sid, evs in sess.items():
        evs.sort(key=lambda o: o.get("ts", ""))
        raw_qav = raw_events(evs, "qa_checker_verdict")   # 裸 pass 判定用原始事件, 不去重
        raw_scv = raw_events(evs, "research_scout_verdict")
        all_qa_verdicts += dist_verdicts(raw_qav)
        all_scout_verdicts += dist_verdicts(raw_scv)
        fired = sum(1 for o in evs if o.get("event") == "research_gate_fired")
        for o in evs:
            if o.get("event") != "qa_gate": continue
            d = o.get("decision", "?"); qa_dec[d] += 1
            if d == "pass":
                prior = [v for v in raw_qav if v.get("ts", "") <= o.get("ts", "")]
                if not prior:
                    naked.append((sid, o.get("ts", "")))
                elif prior[-1].get("verdict") == "FAIL":
                    fail_rush.append((sid, o.get("ts", "")))
        if fired >= 2 and not raw_scv:
            no_scout.append((sid, fired))

    print("=" * 62)
    print("双门遥测对账 (reconcile.py) — 快照口径, 测试事件已剔除")
    print("=" * 62)

    print(f"\n[1] 裸 pass（写了 [QA-PASS] 但 session 内此前无任何终检 verdict）: {len(naked)} 例")
    for sid, ts in naked:
        print(f"    !! {sid[:8]}…  @ {ts}")
    if not naked:
        print("    无 — 出口纪律干净")

    print(f"\n[1b] FAIL 抢跑（pass 之前最近一条 verdict 是 FAIL——未复检先写 [QA-PASS]）: {len(fail_rush)} 例")
    for sid, ts in fail_rush:
        print(f"    !! {sid[:8]}…  @ {ts}")
    if not fail_rush:
        print("    无")

    total_sessions = len(sess)
    print(f"\n[2] 入口疑似漏派（fired>=2 且零 scout verdict; 趋势参考、不定罪）: "
          f"{len(no_scout)}/{total_sessions} 会话")
    for sid, n in no_scout:
        print(f"    ?  {sid[:8]}…  fired×{n}")

    dec_total = sum(qa_dec.values())
    pe = qa_dec.get("pass", 0) + qa_dec.get("exempt", 0)
    fx = sum(1 for v in all_qa_verdicts if v.get("verdict") in ("FAIL", "PASS_WITH_FIXES"))
    print(f"\n[3] 健康基线当期值（§9-6; 目标: exempt~2/3 · block 个位数% · FAIL+FIXES~50% · 零裸 pass）")
    print(f"    qa_gate decisions: {dict(qa_dec)}  (total {dec_total})")
    if pe: print(f"    exempt 占实质判定: {qa_dec.get('exempt',0)}/{pe} = {qa_dec.get('exempt',0)/pe:.0%}")
    if dec_total: print(f"    block 占比: {qa_dec.get('block',0)}/{dec_total} = {qa_dec.get('block',0)/dec_total:.0%}")
    if all_qa_verdicts: print(f"    FAIL+FIXES 占 verdict: {fx}/{len(all_qa_verdicts)} = {fx/len(all_qa_verdicts):.0%}")
    print(f"    裸 pass: {len(naked)}    入口疑似漏派: {len(no_scout)}/{total_sessions}")

    grill = defaultdict(int)
    for v in all_scout_verdicts:
        grill[v.get("grill", "(旧简报无字段)")] += 1
    print(f"\n[4] 扩展模块观测窗（§9-7）: scout verdict {len(all_scout_verdicts)} 条; grill 分布: {dict(grill)}")
    if grill.get("enabled"):
        print("    >> grill=enabled 已出现 — 按 §9-7 复盘一次分级判定阈值")

if __name__ == "__main__":
    main()
