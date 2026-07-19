# -*- coding: utf-8 -*-
"""
arm_display.py — LUNA ARM SIM 描画層(Pygame)
==============================================
起動方法:
    pip install pygame
    python arm_display.py

操作:
    Q / A : 肩を上げる / 下げる
    W / S : ひじを上げる / 下げる
    E / D : 手首を上げる / 下げる
    SPACE : つかむ / はなす
    G     : 姿勢を program.txt に追記(ティーチング)
    P     : program.txt を実行 / O : 停止
    1     : ウォームアップ体操 / 2 : 回収デモ
    R     : リセット / T : 岩を再配置 / ESC : 終了

arm_core.py(純粋ロジック層)を import して使う。
"""

import math
import os
import sys

import pygame

import arm_core as core
from arm_core import W, H, GROUND, BASE, TRAY

# ---- 色 ----
SPACE = (5, 7, 12)
INK = (232, 234, 239)
DIM = (139, 147, 165)
AMBER = (255, 180, 84)
OK = (123, 216, 143)
ALERT = (255, 107, 107)
REGOLITH = (142, 147, 157)
DARK = (42, 48, 62)
PANEL = (57, 65, 90)

PROGRAM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "program.txt")
MANUAL_SPD = 70.0   # 手動操作の関節速度 deg/s


def main():
    pygame.init()
    #screen = pygame.display.set_mode((W, H + 60), pygame.SCALED | pygame.RESIZABLE)
    info = pygame.display.Info()
    fit = min(1.0, (info.current_h - 120) / (H + 60))   # 画面に収まる倍率を自動計算
    win = pygame.display.set_mode((int(W * fit), int((H + 60) * fit)), pygame.RESIZABLE)
    screen = pygame.Surface((W, H + 60))                 # 描画用の裏画面(原寸)    

    pygame.display.set_caption("LUNA ARM SIM — Python版")
    clock = pygame.time.Clock()

    font = None
    for name in ("notosanscjkjp", "meiryo", "msgothic", "hiraginosans",
                 "ipagothic", "notosansjp", "yugothic"):
        path = pygame.font.match_font(name)
        if path:
            font = pygame.font.Font(path, 16)
            break
    if font is None:
        font = pygame.font.Font(None, 18)

    sim = core.Sim()
    prog = None
    status = "MISSION READY — 岩をトレイへ(Pでプログラム / Gで姿勢記録)"
    mission_t = 0.0
    done = False

    import random
    stars = [(random.uniform(0, W), random.uniform(0, GROUND - 120),
              random.uniform(0.5, 1.8), random.randint(60, 220)) for _ in range(90)]

    def run_program():
        nonlocal prog, status
        try:
            with open(PROGRAM_FILE, encoding="utf-8") as f:
                src = f.read()
        except FileNotFoundError:
            with open(PROGRAM_FILE, "w", encoding="utf-8") as f:
                f.write(core.SAMPLES["warmup"])
            with open(PROGRAM_FILE, encoding="utf-8") as f:
                src = f.read()
            status = "program.txt を作成しました(ウォームアップ)"
        try:
            body = core.parse_program(src)
            if not body:
                status = "program.txt にコマンドがありません"
                return
            prog = core.Program(body)
            status = "PROGRAM RUNNING"
        except core.ParseError as e:
            prog = None
            status = f"✕ {e}"

    def load_sample(key):
        nonlocal status
        with open(PROGRAM_FILE, "w", encoding="utf-8") as f:
            f.write(core.SAMPLES[key])
        status = f"サンプル '{key}' を書き出しました"
        run_program()

    running = True
    while running:
        dt = min(0.05, clock.tick(60) / 1000.0)
        if not done:
            mission_t += dt

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_SPACE and not prog:
                    if sim.arm.grip:
                        sim.release()
                        status = "RELEASE"
                    else:
                        got = sim.grab()
                        status = "SAMPLE GRABBED" if got else "GRAB(空振り)"
                elif ev.key == pygame.K_g:
                    snippet = core.pose_snippet(sim.arm)
                    with open(PROGRAM_FILE, "a", encoding="utf-8") as f:
                        f.write(snippet)
                    status = "POSE RECORDED → program.txt に追記"
                elif ev.key == pygame.K_p:
                    run_program()
                elif ev.key == pygame.K_o:
                    if prog:
                        prog.stop()
                        status = "■ 停止しました"
                    prog = None
                elif ev.key == pygame.K_r:
                    sim.reset()
                    prog = None
                    mission_t = 0.0
                    done = False
                    status = "MISSION READY"
                elif ev.key == pygame.K_t:
                    sim.gen_rocks()
                    status = "ROCKS REPOSITIONED"
                elif ev.key == pygame.K_1:
                    load_sample("warmup")
                elif ev.key == pygame.K_2:
                    load_sample("pick")

        # ---- 更新 ----
        if prog and prog.state == "running":
            prog.step(dt, sim)
            status = prog.message
            if prog.state in ("done", "error"):
                status = prog.message
                prog = None
        elif not prog:
            keys = pygame.key.get_pressed()
            pairs = ((pygame.K_q, pygame.K_a, "j1"),
                     (pygame.K_w, pygame.K_s, "j2"),
                     (pygame.K_e, pygame.K_d, "j3"))
            for up, dn, j in pairs:
                if keys[up]:
                    setattr(sim.arm, j, getattr(sim.arm, j) + MANUAL_SPD * dt)
                if keys[dn]:
                    setattr(sim.arm, j, getattr(sim.arm, j) - MANUAL_SPD * dt)
            sim.arm.clamp()

        event = sim.step_physics(dt)
        if event == "secured":
            status = f"SAMPLE SECURED ({sim.collected}/{len(sim.rocks)})"
        elif event == "complete":
            done = True
            status = f"🌑 ALL SAMPLES SECURED! TIME {mission_t:.1f}s"

        # ---- 描画 ----
        screen.fill(SPACE)
        for sx, sy, sr, sa in stars:
            c = (sa, sa, sa)
            pygame.draw.circle(screen, c, (int(sx), int(sy)), int(sr))
        # 地球
        pygame.draw.circle(screen, (61, 123, 200), (880, 120), 42)
        pygame.draw.circle(screen, (143, 208, 255), (868, 108), 14)
        pygame.draw.ellipse(screen, (200, 230, 255), (880, 126, 24, 13))
        # 月面
        pygame.draw.rect(screen, REGOLITH, (0, GROUND, W, H - GROUND))
        pygame.draw.line(screen, INK, (0, GROUND), (W, GROUND), 1)
        # トレイ
        tx, tw, twall = int(TRAY["x"]), int(TRAY["w"]), int(TRAY["wall"])
        pygame.draw.rect(screen, PANEL, (tx, GROUND - 10, tw, 10))
        pygame.draw.rect(screen, PANEL, (tx, GROUND - twall, 8, twall))
        pygame.draw.rect(screen, PANEL, (tx + tw - 8, GROUND - twall, 8, twall))
        screen.blit(font.render("SAMPLE TRAY", True, AMBER), (tx + 14, GROUND - twall - 22))
        # ランダー
        bx, by = int(BASE[0]), int(BASE[1])
        pygame.draw.rect(screen, DARK, (bx - 52, by + 30, 104, 40))
        pygame.draw.line(screen, DARK, (bx - 44, by + 70), (bx - 62, GROUND), 5)
        pygame.draw.line(screen, DARK, (bx + 44, by + 70), (bx + 62, GROUND), 5)
        pygame.draw.rect(screen, PANEL, (bx - 16, by - 4, 32, 38))

        # アーム
        p1, p2, tip, a3 = sim.arm.fk()
        for a, b, wpx, col in ((BASE, p1, 13, INK), (p1, p2, 10, (210, 214, 222)),
                               (p2, tip, 7, (188, 194, 204))):
            pygame.draw.line(screen, DARK, a, b, wpx + 3)
            pygame.draw.line(screen, col, a, b, wpx)
        for p, r in ((BASE, 11), (p1, 9), (p2, 7)):
            pygame.draw.circle(screen, DARK, (int(p[0]), int(p[1])), r)
            pygame.draw.circle(screen, AMBER, (int(p[0]), int(p[1])), max(2, int(r * 0.4)))

        # グリッパー(2本爪)
        open_amt = 4 if sim.arm.grip else 13
        gcol = AMBER if sim.arm.grip else INK
        ca, sa_ = math.cos(a3), math.sin(a3)
        def gp(lx, ly):
            # ローカル(x=先端方向, y=横)→ワールド。画面はy下向きなので -sin
            return (tip[0] + lx * ca + ly * sa_, tip[1] - lx * sa_ + ly * ca)
        for s in (-1, 1):
            pts = [gp(-4, s * 4), gp(10, s * open_amt), gp(20, s * open_amt * 0.55)]
            pygame.draw.lines(screen, gcol, False, pts, 4)

        # 岩
        for r in sim.rocks:
            col = (107, 114, 128) if r["state"] == "tray" else (86, 92, 104)
            pts = []
            n = 7
            for i in range(n):
                th = i / n * math.tau + r["shape"] * 6
                rr = r["r"] * (0.82 + 0.28 * math.sin(th * 3 + r["shape"] * 9))
                pts.append((r["x"] + rr * math.cos(th), r["y"] + rr * math.sin(th)))
            pygame.draw.polygon(screen, col, pts)
            pygame.draw.polygon(screen, (120, 126, 138), pts, 1)
            # つかめる範囲ヒント
            if r["state"] == "ground" and not sim.arm.grip:
                d = math.hypot(r["x"] - tip[0], r["y"] - tip[1])
                if d < core.GRAB_RANGE:
                    pygame.draw.circle(screen, OK, (int(r["x"]), int(r["y"])),
                                       int(r["r"] + 6), 1)

        # ---- テレメトリ帯 ----
        pygame.draw.rect(screen, (20, 26, 38), (0, H, W, 60))
        pygame.draw.line(screen, (42, 51, 71), (0, H), (W, H), 1)
        tele = (f"肩 {sim.arm.j1:4.0f}°  ひじ {sim.arm.j2:5.0f}°  手首 {sim.arm.j3:4.0f}°  "
                f"先端 ({tip[0]:4.0f},{tip[1]:4.0f})  回収 {sim.collected}/{len(sim.rocks)}  "
                f"TIME {mission_t:5.1f}s")
        screen.blit(font.render(tele, True, AMBER), (12, H + 6))
        screen.blit(font.render("▸ " + status, True, INK), (12, H + 32))

        #pygame.display.flip()
        win.blit(pygame.transform.smoothscale(screen, win.get_size()), (0, 0))
        pygame.display.flip()

    pygame.quit()
    sys.exit(0)


if __name__ == "__main__":
    main()
