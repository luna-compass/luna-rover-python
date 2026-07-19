# -*- coding: utf-8 -*-
"""
arm_core.py — LUNA ARM SIM コアロジック(純粋ロジック層)
=========================================================
JS版 luna-arm-sim.html のPython移植。UIに依存しない層。
- Arm      : 3関節(肩・ひじ・手首)+グリッパー、順運動学(FK)
- Sim      : 岩・トレイ・重力・回収判定
- パーサー  : 日本語コマンド(肩 90 / つかむ / くりかえし…おわり)
- Program  : リアルタイム・インタープリター

実機(サーボモーター)に移行するときは、この層はそのまま使い、
角度の出力先をサーボ制御(robot_hw.py)に差し替える。
"""

import math
import random

# ---------------- 定数 ----------------
W, H = 1000, 700
GROUND = 640
BASE = (400.0, 560.0)              # 肩ピボット
L1, L2, L3 = 170.0, 130.0, 60.0    # リンク長
LIMITS = {"j1": (0.0, 180.0), "j2": (-135.0, 135.0), "j3": (-90.0, 90.0)}
JOINT_SPD = 100.0                  # deg/s(プログラム実行時)
GRAB_RANGE = 30.0                  # つかめる距離
TRAY = {"x": 640.0, "w": 120.0, "wall": 34.0}
STEP_CAP = 20000


# ---------------- アーム ----------------
class Arm:
    def __init__(self):
        self.reset()

    def reset(self):
        self.j1, self.j2, self.j3 = 90.0, -60.0, -30.0
        self.grip = False

    def clamp(self):
        for k, (lo, hi) in LIMITS.items():
            setattr(self, k, min(hi, max(lo, getattr(self, k))))

    def fk(self):
        """順運動学: (p1, p2, tip, 先端の絶対角[rad]) を返す"""
        r1 = math.radians(self.j1)
        p1 = (BASE[0] + L1 * math.cos(r1), BASE[1] - L1 * math.sin(r1))
        a2 = math.radians(self.j1 + self.j2)
        p2 = (p1[0] + L2 * math.cos(a2), p1[1] - L2 * math.sin(a2))
        a3 = math.radians(self.j1 + self.j2 + self.j3)
        tip = (p2[0] + L3 * math.cos(a3), p2[1] - L3 * math.sin(a3))
        return p1, p2, tip, a3


# ---------------- シミュレーション世界 ----------------
class Sim:
    def __init__(self, seed=None):
        self.arm = Arm()
        self.rng = random.Random(seed)
        self.rocks = []
        self.collected = 0
        self.gen_rocks()

    def gen_rocks(self):
        xs = (270.0, 500.0, 580.0)
        self.rocks = [
            {"x": x + self.rng.uniform(-20, 20), "y": GROUND - 11.0, "r": 11.0,
             "state": "ground", "vy": 0.0, "shape": self.rng.random()}
            for x in xs
        ]
        self.collected = 0

    def reset(self):
        self.arm.reset()
        self.gen_rocks()

    # ---- グリッパー ----
    def held_rock(self):
        for r in self.rocks:
            if r["state"] == "held":
                return r
        return None

    def grab(self):
        """グリッパーを閉じる。近くに岩があれば保持。保持できたらTrue"""
        if self.arm.grip:
            return False
        self.arm.grip = True
        _, _, tip, _ = self.arm.fk()
        best, best_d = None, GRAB_RANGE
        for r in self.rocks:
            if r["state"] != "ground":
                continue
            d = math.hypot(r["x"] - tip[0], r["y"] - tip[1])
            if d < best_d:
                best, best_d = r, d
        if best:
            best["state"] = "held"
            return True
        return False

    def release(self):
        if not self.arm.grip:
            return
        self.arm.grip = False
        h = self.held_rock()
        if h:
            h["state"] = "falling"
            h["vy"] = 0.0

    # ---- 物理更新(保持追従・落下・回収判定) ----
    def step_physics(self, dt):
        """回収イベントが起きたら 'secured' / 全回収で 'complete' を返す"""
        _, _, tip, _ = self.arm.fk()
        h = self.held_rock()
        if h:
            h["x"], h["y"] = tip[0], tip[1] + 6.0
        event = None
        for r in self.rocks:
            if r["state"] != "falling":
                continue
            r["vy"] += 900.0 * dt
            r["y"] += r["vy"] * dt
            in_tray = TRAY["x"] + 8 < r["x"] < TRAY["x"] + TRAY["w"] - 8
            floor = (GROUND - 10.0 - r["r"]) if in_tray else (GROUND - r["r"])
            if r["y"] >= floor:
                r["y"] = floor
                if in_tray:
                    r["state"] = "tray"
                    self.collected += 1
                    event = "complete" if self.collected >= len(self.rocks) else "secured"
                else:
                    r["state"] = "ground"
                    r["vy"] = 0.0
        return event


# ---------------- 言語: パーサー ----------------
ALIAS = {
    "j1": ["肩", "かた", "shoulder", "j1"],
    "j2": ["ひじ", "肘", "elbow", "j2"],
    "j3": ["手首", "てくび", "wrist", "j3"],
    "grab": ["つかむ", "にぎる", "閉じる", "grab", "close"],
    "release": ["はなす", "放す", "離す", "開く", "release", "open"],
    "wait": ["まつ", "待つ", "待機", "wait"],
    "repeat": ["くりかえし", "繰り返し", "繰り返す", "くり返し", "repeat"],
    "end": ["おわり", "終わり", "終了", "end"],
}
_ZEN2HAN = str.maketrans("０１２３４５６７８９－", "0123456789-")


class ParseError(Exception):
    def __init__(self, line, msg):
        super().__init__(f"{line}行目: {msg}")
        self.line = line
        self.msg = msg


def _op_of(word):
    w = word.lower()
    for op, names in ALIAS.items():
        if w in names or word in names:
            return op
    return None


def parse_program(src):
    src = src.translate(_ZEN2HAN)
    toks = []
    for i, ln in enumerate(src.split("\n")):
        t = ln.strip()
        if not t or t.startswith("#") or t.startswith("//"):
            continue
        parts = [p for p in t.replace("、", " ").replace(",", " ").split() if p]
        toks.append({"op": _op_of(parts[0]), "parts": parts,
                     "line": i + 1, "raw": parts[0]})

    def parse_block(i, stops):
        body = []
        while i < len(toks):
            t = toks[i]
            if t["op"] and t["op"] in stops:
                return body, i, t["op"]
            if t["op"] == "repeat":
                try:
                    n = int(float(t["parts"][1]))
                except (IndexError, ValueError):
                    raise ParseError(t["line"], "くりかえし回数を指定してください")
                if not (1 <= n <= 500):
                    raise ParseError(t["line"], "くりかえし回数は 1〜500 で指定してください")
                inner, j, closer = parse_block(i + 1, ["end"])
                if closer != "end":
                    raise ParseError(t["line"], "「おわり」が見つかりません")
                body.append({"t": "repeat", "n": n, "body": inner, "line": t["line"]})
                i = j + 1
            elif t["op"] == "end":
                raise ParseError(t["line"], "「おわり」に対応するブロックがありません")
            elif t["op"] in ("grab", "release"):
                body.append({"t": "cmd", "op": t["op"], "val": 0.0, "line": t["line"]})
                i += 1
            elif t["op"] in ("j1", "j2", "j3", "wait"):
                try:
                    val = float(t["parts"][1])
                except (IndexError, ValueError):
                    raise ParseError(t["line"], "数値を指定してください(例: 肩 90)")
                if t["op"] == "wait":
                    if val < 0:
                        raise ParseError(t["line"], "待ち時間は0以上にしてください")
                else:
                    lo, hi = LIMITS[t["op"]]
                    if not (lo <= val <= hi):
                        raise ParseError(t["line"], f"可動範囲は {lo:.0f}〜{hi:.0f} です")
                body.append({"t": "cmd", "op": t["op"], "val": val, "line": t["line"]})
                i += 1
            else:
                raise ParseError(t["line"], f"不明なコマンド「{t['raw']}」")
        if stops:
            last = toks[-1]["line"] if toks else 1
            raise ParseError(last, "「おわり」が見つかりません")
        return body, i, None

    body, _, _ = parse_block(0, [])
    return body


# ---------------- インタープリター ----------------
class RuntimeErr(Exception):
    pass


class Program:
    """使い方:
        prog = Program(parse_program(src))
        毎フレーム: prog.step(dt, sim)
        prog.state: 'running' | 'done' | 'error' | 'stopped'
    """

    def __init__(self, body):
        self.stack = [{"body": body, "idx": 0}]
        self.cur = None
        self.remain = 0.0
        self.steps = 0
        self.state = "running"
        self.message = ""

    def _next_cmd(self):
        spin = 0
        while self.stack:
            spin += 1
            if spin > 8000:
                raise RuntimeErr("内部ループエラー")
            f = self.stack[-1]
            if f["idx"] >= len(f["body"]):
                if "reps" in f:
                    f["reps"] -= 1
                    if f["reps"] > 0:
                        f["idx"] = 0
                        continue
                self.stack.pop()
                continue
            node = f["body"][f["idx"]]
            f["idx"] += 1
            if node["t"] == "cmd":
                self.steps += 1
                if self.steps > STEP_CAP:
                    raise RuntimeErr(f"ステップ上限({STEP_CAP})に達しました")
                return node
            if node["t"] == "repeat":
                self.stack.append({"body": node["body"], "idx": 0, "reps": node["n"]})
        return None

    def _advance(self, sim):
        try:
            c = self._next_cmd()
        except RuntimeErr as e:
            self.state = "error"
            self.message = str(e)
            return
        if c is None:
            self.state = "done"
            self.message = f"プログラム完了({self.steps}ステップ)"
            return
        if c["op"] == "grab":
            sim.grab()
            self._advance(sim)
            return
        if c["op"] == "release":
            sim.release()
            self._advance(sim)
            return
        self.cur = c
        self.remain = c["val"]  # waitのみ使用
        self.message = f"実行中 {c['line']}行目 [{self.steps}ステップ]"

    def stop(self):
        self.state = "stopped"
        self.message = "停止しました"

    def step(self, dt, sim):
        if self.state != "running":
            return
        if self.cur is None:
            self._advance(sim)
            if self.state != "running":
                return
        c = self.cur
        if c["op"] == "wait":
            self.remain -= dt
            if self.remain <= 0:
                self.cur = None
                self._advance(sim)
        else:  # j1 / j2 / j3
            cur = getattr(sim.arm, c["op"])
            diff = c["val"] - cur
            step = math.copysign(min(abs(diff), JOINT_SPD * dt), diff)
            setattr(sim.arm, c["op"], cur + step)
            if abs(c["val"] - getattr(sim.arm, c["op"])) < 0.4:
                setattr(sim.arm, c["op"], c["val"])
                self.cur = None
                self._advance(sim)


# ---------------- ティーチング ----------------
def pose_snippet(arm):
    """現在の姿勢をプログラム行として書き出す(ティーチングペンダント機能)"""
    return f"肩 {round(arm.j1)}\nひじ {round(arm.j2)}\n手首 {round(arm.j3)}\n"


# ---------------- サンプル ----------------
SAMPLES = {
    "warmup": (
        "# ウォームアップ体操\n"
        "くりかえし 2\n"
        "  肩 130\n  ひじ -100\n  肩 50\n  ひじ -20\n"
        "おわり\n"
        "肩 90\nひじ -60\n手首 -30"
    ),
    "pick": (
        "# 回収デモ(1個目の岩 → トレイ)\n"
        "# 岩の位置は毎回少しずれるので、外したら手動で微調整して\n"
        "# Gキー(姿勢を記録)で自分の値に置き換えてください\n"
        "肩 155\nひじ 100\n手首 90\nまつ 0.3\nつかむ\nまつ 0.3\n"
        "肩 90\nひじ 0\n手首 0\n"
        "肩 24\nひじ -72\n手首 65\nまつ 0.3\nはなす\n"
        "肩 90\nひじ -60\n手首 -30"
    ),
}
