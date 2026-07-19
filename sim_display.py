# -*- coding: utf-8 -*-
"""
sim_display.py — LUNA ROVER SIM 描画層(Pygame)
================================================
起動方法:
    pip install pygame
    python sim_display.py

操作:
    矢印キー      : 手動運転(↑前進 ↓後退 ←→旋回)
    P             : program.txt を読み込んで実行
    S             : プログラム停止
    R             : ローバーをリセット
    T             : 地形を再生成
    1〜4          : サンプルプログラムを program.txt に書き出して実行
                    (1=自律回避 2=左右探査 3=正方形 4=八芒星 5=改良版回避)
    +/-           : 速度変更
    ESC           : 終了

rover_core.py(純粋ロジック層)を import して使う。
このファイルを robot_hw.py に差し替えれば実機制御になる、という設計。
"""

import math
import os
import sys

import pygame

import rover_core as core
from rover_core import W, H, ROVER_R, SENSOR_MAX, ROT_SPD

# ---------------- 色(JS版と同じパレット) ----------------
SPACE = (10, 13, 20)
REGOLITH = (142, 147, 157)
CRATER_IN = (60, 66, 80)
CRATER_RIM = (118, 124, 136)
INK = (232, 234, 239)
DIM = (139, 147, 165)
AMBER = (255, 180, 84)
ALERT = (255, 107, 107)
OK = (123, 216, 143)
TRACK = (60, 66, 80)

PROGRAM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "program.txt")


def main():
    pygame.init()
    #screen = pygame.display.set_mode((W, H + 60))  # 下60pxはテレメトリ帯
    #screen = pygame.display.set_mode((W, H + 60), pygame.SCALED | pygame.RESIZABLE)
    info = pygame.display.Info()
    fit = min(1.0, (info.current_h - 120) / (H + 60))
    win = pygame.display.set_mode((int(W * fit), int((H + 60) * fit)), pygame.RESIZABLE)
    screen = pygame.Surface((W, H + 60))
    pygame.display.set_caption("LUNA ROVER SIM — Python版")
    clock = pygame.time.Clock()

    # 日本語フォント(環境にあるものを探す。無ければデフォルト)
    font = None
    for name in ("notosanscjkjp", "meiryo", "msgothic", "hiraginosans",
                 "ipagothic", "notosansjp"):
        path = pygame.font.match_font(name)
        if path:
            font = pygame.font.Font(path, 16)
            break
    if font is None:
        font = pygame.font.Font(None, 18)
    font_s = pygame.font.Font(font.get_ascent() and None or None, 14) if False else font

    world = core.World()
    rover = core.Rover()
    prog = None
    tracks = []          # [((lx,ly),(rx,ry)), ...]
    last_track = None
    speed = 120.0
    status = "MISSION READY — 旗を目指せ(Pキーでプログラム実行)"
    goal_reached = False
    mission_t = 0.0

    def push_track():
        nonlocal last_track
        dx, dy = core.dir_vec(rover.h)
        px, py = dy, -dx
        off = 8
        t = ((rover.x + px * off, rover.y + py * off),
             (rover.x - px * off, rover.y - py * off))
        if last_track is None or math.hypot(
                t[0][0] - last_track[0][0], t[0][1] - last_track[0][1]) > 5:
            tracks.append(t)
            if len(tracks) > 1600:
                del tracks[:200]
            last_track = t

    def reset_rover():
        nonlocal prog, tracks, last_track, status, goal_reached, mission_t
        rover.reset()
        tracks = []
        last_track = None
        prog = None
        goal_reached = False
        mission_t = 0.0
        status = "MISSION READY — 旗を目指せ"

    def run_program():
        nonlocal prog, status
        try:
            with open(PROGRAM_FILE, encoding="utf-8") as f:
                src = f.read()
        except FileNotFoundError:
            # 初回はサンプルを書き出してあげる
            with open(PROGRAM_FILE, "w", encoding="utf-8") as f:
                f.write(core.SAMPLES["avoid"])
            with open(PROGRAM_FILE, encoding="utf-8") as f:
                src = f.read()
            status = "program.txt を作成しました(自律回避サンプル)"
        try:
            body = core.parse_program(src)
            if not body:
                status = "program.txt にコマンドがありません"
                return
            prog = core.Program(body)
            prog.track_cb = push_track
            status = "PROGRAM RUNNING"
        except core.ParseError as e:
            prog = None
            status = f"✕ {e}"

    def load_sample(key):
        nonlocal status
        with open(PROGRAM_FILE, "w", encoding="utf-8") as f:
            f.write(core.SAMPLES[key])
        status = f"サンプル '{key}' を program.txt に書き出しました"
        run_program()

    sample_keys = {pygame.K_1: "avoid", pygame.K_2: "wander",
                   pygame.K_3: "sq", pygame.K_4: "star",
                   pygame.K_5: "avoid3"}

    running = True
    while running:
        dt = min(0.05, clock.tick(60) / 1000.0)
        if not goal_reached:
            mission_t += dt

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_p:
                    run_program()
                elif ev.key == pygame.K_s:
                    if prog:
                        prog.stop()
                        status = "■ 停止しました"
                    prog = None
                elif ev.key == pygame.K_r:
                    reset_rover()
                elif ev.key == pygame.K_t:
                    world.gen_terrain()
                    reset_rover()
                    status = "NEW TERRAIN — 旗を目指せ"
                elif ev.key in sample_keys:
                    load_sample(sample_keys[ev.key])
                elif ev.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    speed = min(240.0, speed + 20)
                elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    speed = max(40.0, speed - 20)

        # ---- 更新 ----
        if prog and prog.state == "running":
            prog.step(dt, speed, world, rover)
            status = prog.message
            if prog.state in ("done", "blocked", "error", "goal"):
                status = ("🏁 " if prog.state == "goal" else "") + prog.message
                if prog.state == "goal":
                    goal_reached = True
                prog = None
        else:
            keys = pygame.key.get_pressed()
            if keys[pygame.K_LEFT]:
                rover.rotate(-ROT_SPD * dt)
            if keys[pygame.K_RIGHT]:
                rover.rotate(ROT_SPD * dt)
            if keys[pygame.K_UP] or keys[pygame.K_DOWN]:
                sgn = 1 if keys[pygame.K_UP] else -1
                moved, blocked = rover.try_move(world, sgn * speed * dt)
                rover.dist += moved
                if moved > 0:
                    push_track()
                if blocked:
                    status = "OBSTACLE CONTACT"
            if not goal_reached and rover.at_goal(world):
                goal_reached = True
                status = f"🏁 GOAL! TIME {mission_t:.1f}s / 距離 {rover.dist:.0f}px"

        # ---- 描画 ----
        screen.fill(SPACE)
        pygame.draw.rect(screen, REGOLITH, (0, 0, W, H))

        for cx, cy, cr in world.craters:
            pygame.draw.circle(screen, CRATER_IN, (int(cx), int(cy)), int(cr))
            pygame.draw.circle(screen, CRATER_RIM, (int(cx), int(cy)), int(cr), 3)

        # ゴール
        gx, gy, gr = world.goal
        color = OK if goal_reached else AMBER
        pygame.draw.circle(screen, color, (int(gx), int(gy)), int(gr), 2)
        pygame.draw.line(screen, (42, 48, 62), (gx, gy + 10), (gx, gy - 16), 3)
        pygame.draw.polygon(screen, color,
                            [(gx, gy - 16), (gx + 16, gy - 11), (gx, gy - 6)])

        # 轍
        for (l, r) in tracks:
            pygame.draw.circle(screen, TRACK, (int(l[0]), int(l[1])), 2)
            pygame.draw.circle(screen, TRACK, (int(r[0]), int(r[1])), 2)

        # センサービーム(3方向)
        for off, main_beam in ((0, True), (-50, False), (50, False)):
            dist, hit = rover.cast_ray(world, off)
            dx, dy = core.dir_vec(rover.h + off)
            bx = rover.x + dx * ROVER_R
            by = rover.y + dy * ROVER_R
            ex = hit[0] if hit else bx + dx * dist
            ey = hit[1] if hit else by + dy * dist
            near = dist < 60
            c = ALERT if near else AMBER
            width = 2 if main_beam else 1
            pygame.draw.line(screen, c, (bx, by), (ex, ey), width)
            if hit and main_beam:
                pygame.draw.circle(screen, ALERT, (int(ex), int(ey)), 4)

        # ローバー(回転した多角形で描く)
        rad = math.radians(rover.h)
        cos_h, sin_h = math.cos(rad), math.sin(rad)

        def rot(px, py):
            # ローカル座標(x右, y下, 前方は -y)を方位で回転
            rx = px * cos_h - py * sin_h
            ry = px * sin_h + py * cos_h
            return rover.x + rx, rover.y + ry

        body = [rot(-11, -15), rot(11, -15), rot(11, 15), rot(-11, 15)]
        pygame.draw.polygon(screen, INK, body)
        pygame.draw.polygon(screen, (60, 66, 80), body, 2)
        panel = [rot(-8, -4), rot(8, -4), rot(8, 10), rot(-8, 10)]
        pygame.draw.polygon(screen, (57, 65, 90), panel)
        nx, ny = rot(0, -11)
        pygame.draw.circle(screen, AMBER, (int(nx), int(ny)), 3)

        # ---- テレメトリ帯 ----
        pygame.draw.rect(screen, (20, 26, 38), (0, H, W, 60))
        pygame.draw.line(screen, (42, 51, 71), (0, H), (W, H), 1)
        s = rover.sensors(world)
        f = s["front"]
        tele = (f"X {rover.x:4.0f}   Y {rover.y:4.0f}   方位 {rover.h:3.0f}°   "
                f"距離 {rover.dist:5.0f}   前方 {'---' if f >= SENSOR_MAX else f'{f:3.0f}'}   "
                f"速度 {speed:.0f}   TIME {mission_t:5.1f}s")
        screen.blit(font.render(tele, True, AMBER), (12, H + 6))
        screen.blit(font.render("▸ " + status, True, INK), (12, H + 32))

        #pygame.display.flip()
        win.blit(pygame.transform.smoothscale(screen, win.get_size()), (0, 0))
        pygame.display.flip()

    pygame.quit()
    sys.exit(0)


if __name__ == "__main__":
    main()
