# LUNA ROVER SIM — Python版

JS版(luna-rover-sim-v2.html)の移動ロボットシミュレーターをPythonに移植したものです。
将来のRaspberry Pi実機化を見据えた3層分離の設計になっています。

## ファイル構成

| ファイル | 役割 |
|---|---|
| `rover_core.py` | 純粋ロジック層(状態・センサー・パーサー・インタープリター)。画面にもハードにも依存しない |
| `sim_display.py` | 描画層(Pygame)。仮想の月面を表示 |
| `program.txt` | ローバーのプログラム(初回実行時に自動生成) |
| (将来) `robot_hw.py` | 実機層。sensors()を超音波センサーに、try_move()をモーターに差し替える |

## 起動方法

```bash
pip install pygame
python sim_display.py
```

## 操作

- 矢印キー : 手動運転
- P : program.txt を実行 / S : 停止
- 1〜5 : サンプル読み込み+実行(5=改良版自律回避、40地形で接触ゼロを検証済み)
- R : リセット / T : 地形再生成 / +- : 速度 / ESC : 終了

## プログラム言語(JS版と同じ)

```
前進 100 / 後退 50 / 右 90 / 左 45 / まつ 1
くりかえし 4 … おわり
ずっと … おわり
もし 前方 < 80 … そうでなければ … おわり
```

センサー: 前方 / 左前 / 右前(px、最大420)

## コアだけ使う(ヘッドレス実行)

```python
import rover_core as core

world = core.World(seed=42)
rover = core.Rover()
prog = core.Program(core.parse_program(core.SAMPLES["avoid3"]))
while prog.state == "running":
    prog.step(1/60, 120, world, rover)
print(prog.state, rover.dist)
```

描画なしで動くので、「どのプログラムが一番速くゴールするか」を
何百回も自動実験する、といった使い方もできます。



# LUNA ARM SIM — Python版

月面サンプル採取アーム(3関節+グリッパー)のシミュレーター。
JS版 luna-arm-sim.html のPython移植版です。

## ファイル構成

| ファイル | 役割 |
|---|---|
| `arm_core.py` | 純粋ロジック層(FK・つかむ/はなす・落下物理・パーサー・インタープリター) |
| `arm_display.py` | 描画層(Pygame) |
| `program.txt` | アームのプログラム(初回実行時に自動生成、Gキーで姿勢追記) |
| (将来) `robot_hw.py` | 実機層。関節角度の出力先をサーボモーターに差し替える |

## 起動方法

```bash
pip install pygame
python arm_display.py
```

## 操作

- Q/A : 肩 ↑↓ / W/S : ひじ ↑↓ / E/D : 手首 ↑↓
- SPACE : つかむ/はなす
- **G : 姿勢を program.txt に追記(ティーチング)**
- P : program.txt 実行 / O : 停止
- 1 : ウォームアップ / 2 : 回収デモ
- R : リセット / T : 岩を再配置 / ESC : 終了

## ティーチングの流れ(本物の産業用ロボットと同じ)

1. Q/W/E/A/S/Dで岩をつかめる姿勢を作る → G で記録
2. program.txt を開いて「つかむ」を書き足す
3. トレイ上の姿勢も G で記録 →「はなす」を書き足す
4. P で再生 → アームが自動で回収!

## 検証済み

- FK(順運動学)の幾何学的検証
- 3個すべての岩が回収可能な配置(自動回収の通しテスト合格)
- 回収デモ(サンプル2)はランダム岩配置10回中10回成功
