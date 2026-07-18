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
