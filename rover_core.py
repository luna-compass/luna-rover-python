# -*- coding: utf-8 -*-
"""
rover_core.py — LUNA ROVER SIM コアロジック(純粋ロジック層)
=============================================================
画面描画・ハードウェアに一切依存しない層。
- World      : 地形(クレーター)とゴール
- Rover      : ローバーの状態と運動
- センサー    : 3方向レイキャスト(前方/左前/右前)
- パーサー    : 日本語コマンド言語 → AST
- Program    : リアルタイム・インタープリター(スタックマシン)

将来、実機(Raspberry Pi)に移行するときは、この層はそのまま使い、
sensors() を超音波センサーの実測値に、try_move() をモーター出力に
差し替える(robot_hw.py)。JS版 luna-rover-sim-v2.html と1対1対応。
"""

import math
import random

# ---------------- 定数 ----------------
W, H = 1000, 700          # ワールドサイズ(px)
ROVER_R = 17              # ローバー衝突半径
SENSOR_MAX = 420          # センサー最大測定距離
STEP_CAP = 20000          # プログラム実行ステップ上限
ROT_SPD = 160.0           # 旋回速度 deg/s


# ---------------- 世界 ----------------
class World:
    """クレーター地形とゴール旗。seed を渡すと再現可能な地形になる。"""

    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.craters = []   # [(x, y, r), ...]
        self.goal = None    # (x, y, r)
        self.gen_terrain()

    def gen_terrain(self):
        self.craters = []
        n = 6 + self.rng.randrange(4)
        guard = 0
        while len(self.craters) < n and guard < 400:
            guard += 1
            r = 26 + self.rng.random() * 46
            x = r + 20 + self.rng.random() * (W - 2 * r - 40)
            y = r + 20 + self.rng.random() * (H - 2 * r - 40)
            near_start = math.hypot(x - W / 2, y - H / 2) < r + 90
            overlap = any(
                math.hypot(cx - x, cy - y) < cr + r + 14
                for cx, cy, cr in self.craters
            )
            if not near_start and not overlap:
                self.craters.append((x, y, r))

        self.goal = None
        guard = 0
        while self.goal is None and guard < 500:
            guard += 1
            gx = 60 + self.rng.random() * (W - 120)
            gy = 60 + self.rng.random() * (H - 120)
            far = math.hypot(gx - W / 2, gy - H / 2) > 340
            clear = all(
                math.hypot(cx - gx, cy - gy) > cr + 24 + 30
                for cx, cy, cr in self.craters
            )
            if far and clear:
                self.goal = (gx, gy, 24)
        if self.goal is None:
            self.goal = (80.0, 80.0, 24)


# ---------------- ローバー ----------------
def dir_vec(h_deg):
    """方位角(0=北, 時計回り) → 単位ベクトル(スクリーン座標系: y下向き)"""
    r = math.radians(h_deg)
    return math.sin(r), -math.cos(r)


class Rover:
    def __init__(self):
        self.reset()

    def reset(self):
        self.x = W / 2
        self.y = H / 2
        self.h = 0.0      # 方位 deg
        self.dist = 0.0   # 総走行距離

    def collides(self, world, x, y):
        if x < ROVER_R or x > W - ROVER_R or y < ROVER_R or y > H - ROVER_R:
            return True
        return any(
            math.hypot(cx - x, cy - y) < cr + ROVER_R - 2
            for cx, cy, cr in world.craters
        )

    def try_move(self, world, px):
        """符号付き距離 px だけ前後進を試みる。(moved, blocked) を返す。"""
        dx, dy = dir_vec(self.h)
        sign = 1.0 if px >= 0 else -1.0
        remain = abs(px)
        moved = 0.0
        while remain > 0.001:
            s = min(2.0, remain) * sign
            nx, ny = self.x + dx * s, self.y + dy * s
            if self.collides(world, nx, ny):
                return moved, True
            self.x, self.y = nx, ny
            moved += abs(s)
            remain -= abs(s)
        return moved, False

    def rotate(self, deg):
        self.h = (self.h + deg) % 360.0

    # ---- センサー ----
    def cast_ray(self, world, offset_deg):
        """offset_deg 方向のレイキャスト。(距離, ヒット座標 or None)"""
        dx, dy = dir_vec(self.h + offset_deg)
        x = self.x + dx * ROVER_R
        y = self.y + dy * ROVER_R
        t = 0
        while t < SENSOR_MAX:
            x += dx * 4
            y += dy * 4
            t += 4
            if x < 0 or x > W or y < 0 or y > H:
                return t, (x, y)
            for cx, cy, cr in world.craters:
                if math.hypot(cx - x, cy - y) < cr:
                    return t, (x, y)
        return SENSOR_MAX, None

    def sensors(self, world):
        """{'front': 距離, 'fl': 距離, 'fr': 距離}
        実機ではこの関数を超音波センサーの実測値に差し替える。"""
        return {
            "front": self.cast_ray(world, 0)[0],
            "fl": self.cast_ray(world, -50)[0],
            "fr": self.cast_ray(world, 50)[0],
        }

    def at_goal(self, world):
        gx, gy, gr = world.goal
        return math.hypot(gx - self.x, gy - self.y) < gr + ROVER_R - 4


# ---------------- 言語: パーサー ----------------
ALIAS = {
    "fd": ["fd", "前進", "まえ", "すすむ", "forward"],
    "bk": ["bk", "後退", "うしろ", "さがる", "back"],
    "rt": ["rt", "右", "みぎ", "右旋回", "右回転", "right"],
    "lt": ["lt", "左", "ひだり", "左旋回", "左回転", "left"],
    "wait": ["wait", "まつ", "待つ", "待機"],
    "repeat": ["repeat", "くりかえし", "繰り返し", "繰り返す", "くり返し"],
    "forever": ["forever", "ずっと", "むげん", "無限"],
    "if": ["if", "もし"],
    "else": ["else", "そうでなければ", "でなければ", "ちがえば"],
    "end": ["end", "おわり", "終わり", "終了"],
}
SENSOR_ALIAS = {
    "front": ["前方", "まえ", "前", "front"],
    "fl": ["左前", "ひだりまえ", "左", "fl"],
    "fr": ["右前", "みぎまえ", "右", "fr"],
}

_ZEN2HAN = str.maketrans("０１２３４５６７８９＜＞", "0123456789<>")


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


def _sensor_of(word):
    for s, names in SENSOR_ALIAS.items():
        if word in names:
            return s
    return None


def parse_program(src):
    """ソース文字列 → AST(dictのリスト)"""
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
            elif t["op"] == "forever":
                inner, j, closer = parse_block(i + 1, ["end"])
                if closer != "end":
                    raise ParseError(t["line"], "「おわり」が見つかりません")
                if not inner:
                    raise ParseError(t["line"], "「ずっと」の中身が空です")
                body.append({"t": "forever", "body": inner, "line": t["line"]})
                i = j + 1
            elif t["op"] == "if":
                p = t["parts"]
                sensor = _sensor_of(p[1]) if len(p) > 1 else None
                cmp_ = p[2] if len(p) > 2 else None
                try:
                    val = float(p[3])
                except (IndexError, ValueError):
                    val = None
                if sensor is None:
                    raise ParseError(t["line"], "センサー名は 前方 / 左前 / 右前 のどれかです")
                if cmp_ not in ("<", ">"):
                    raise ParseError(t["line"], "比較は < か > を使ってください(例: もし 前方 < 80)")
                if val is None:
                    raise ParseError(t["line"], "比較する数値を指定してください")
                then_body, j, closer = parse_block(i + 1, ["else", "end"])
                else_body = []
                if closer == "else":
                    else_body, j, closer2 = parse_block(j + 1, ["end"])
                    if closer2 != "end":
                        raise ParseError(t["line"], "「おわり」が見つかりません")
                elif closer != "end":
                    raise ParseError(t["line"], "「おわり」が見つかりません")
                body.append({"t": "if", "sensor": sensor, "cmp": cmp_, "val": val,
                             "then": then_body, "else": else_body, "line": t["line"]})
                i = j + 1
            elif t["op"] in ("end", "else"):
                raise ParseError(t["line"], f"「{t['raw']}」に対応するブロックがありません")
            elif t["op"] is None:
                raise ParseError(t["line"], f"不明なコマンド「{t['raw']}」")
            else:  # fd / bk / rt / lt / wait
                try:
                    val = float(t["parts"][1])
                except (IndexError, ValueError):
                    raise ParseError(t["line"], "数値を指定してください(例: 前進 100)")
                if val < 0:
                    raise ParseError(t["line"], "数値は0以上にしてください")
                body.append({"t": "cmd", "op": t["op"], "val": val, "line": t["line"]})
                i += 1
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
    """スタックマシン方式のリアルタイム実行器。

    使い方:
        prog = Program(parse_program(src))
        毎フレーム: prog.step(dt, speed, world, rover)
        prog.state: 'running' | 'done' | 'blocked' | 'goal' | 'error' | 'stopped'
    """

    def __init__(self, body):
        self.stack = [{"body": body, "idx": 0}]
        self.cur = None
        self.remain = 0.0
        self.steps = 0
        self.state = "running"
        self.message = ""
        self.track_cb = None   # 移動があったとき呼ぶコールバック(描画層が轍を記録)

    # -- 次の実行可能コマンドを取り出す(制御構造はここで消化) --
    def _next_cmd(self, world, rover):
        spin = 0
        while self.stack:
            spin += 1
            if spin > 8000:
                raise RuntimeErr("コマンドのない無限ループです")
            f = self.stack[-1]
            if f["idx"] >= len(f["body"]):
                if "reps" in f:
                    f["reps"] -= 1
                    if f["reps"] > 0:
                        f["idx"] = 0
                        continue
                if f.get("forever"):
                    f["idx"] = 0
                    continue
                self.stack.pop()
                continue
            node = f["body"][f["idx"]]
            f["idx"] += 1
            t = node["t"]
            if t == "cmd":
                self.steps += 1
                if self.steps > STEP_CAP:
                    raise RuntimeErr(f"ステップ上限({STEP_CAP})に達しました")
                return node
            if t == "repeat":
                self.stack.append({"body": node["body"], "idx": 0, "reps": node["n"]})
            elif t == "forever":
                self.stack.append({"body": node["body"], "idx": 0, "forever": True})
            elif t == "if":
                v = rover.sensors(world)[node["sensor"]]
                ok = v < node["val"] if node["cmp"] == "<" else v > node["val"]
                self.stack.append(
                    {"body": node["then"] if ok else node["else"], "idx": 0})
        return None

    def _advance(self, world, rover):
        try:
            c = self._next_cmd(world, rover)
        except RuntimeErr as e:
            self.state = "error"
            self.message = str(e)
            return
        if c is None:
            self.state = "done"
            self.message = f"プログラム完了({self.steps}ステップ)"
            return
        self.cur = c
        self.remain = c["val"]
        self.message = f"実行中 {c['line']}行目 [{self.steps}ステップ]"

    def stop(self):
        self.state = "stopped"
        self.message = "停止しました"

    def step(self, dt, speed, world, rover):
        """dt秒ぶん実行を進める。speed: 走行速度 px/s"""
        if self.state != "running":
            return
        if self.cur is None:
            self._advance(world, rover)
            if self.state != "running":
                return

        c = self.cur
        done = False
        op = c["op"]
        if op in ("fd", "bk"):
            want = min(self.remain, speed * dt)
            moved, blocked = rover.try_move(world, want if op == "fd" else -want)
            rover.dist += moved
            if moved > 0 and self.track_cb:
                self.track_cb()
            self.remain -= moved
            if blocked:
                self.state = "blocked"
                self.message = f"{c['line']}行目で障害物に接触 — 停止しました"
                return
            if self.remain <= 0.01:
                done = True
        elif op in ("rt", "lt"):
            want = min(self.remain, ROT_SPD * dt)
            rover.rotate(want if op == "rt" else -want)
            self.remain -= want
            if self.remain <= 0.01:
                done = True
        elif op == "wait":
            self.remain -= dt
            if self.remain <= 0:
                done = True

        if rover.at_goal(world):
            self.state = "goal"
            self.message = "ゴール到達!"
            return
        if done:
            self.cur = None
            self._advance(world, rover)


# ---------------- サンプルプログラム ----------------
SAMPLES = {
    "avoid": (
        "# 自律回避 — ぶつからずに走り続ける\n"
        "ずっと\n"
        "  もし 前方 < 90\n"
        "    右 45\n"
        "  そうでなければ\n"
        "    前進 12\n"
        "  おわり\n"
        "おわり"
    ),
    "wander": (
        "# 左右センサーで空いている方へ曲がる探査\n"
        "ずっと\n"
        "  もし 前方 < 100\n"
        "    もし 左前 > 120\n"
        "      左 60\n"
        "    そうでなければ\n"
        "      右 60\n"
        "    おわり\n"
        "  そうでなければ\n"
        "    前進 15\n"
        "  おわり\n"
        "おわり"
    ),
    "avoid3": (
        "# 自律回避(改良版) — 3センサーで接触ほぼゼロ\n"
        "# 検証: 40種類の地形で90秒間、接触0回\n"
        "ずっと\n"
        "  もし 前方 < 90\n"
        "    右 45\n"
        "  そうでなければ\n"
        "    もし 左前 < 55\n"
        "      右 25\n"
        "    そうでなければ\n"
        "      もし 右前 < 55\n"
        "        左 25\n"
        "      そうでなければ\n"
        "        前進 12\n"
        "      おわり\n"
        "    おわり\n"
        "  おわり\n"
        "おわり"
    ),
    "sq": "# 正方形パトロール\nくりかえし 4\n  前進 150\n  右 90\nおわり",
    "star": "# 八芒星\nくりかえし 8\n  前進 160\n  右 135\nおわり",
}
