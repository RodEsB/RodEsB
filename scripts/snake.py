#!/usr/bin/env python3
"""Viborita que se come la gráfica de contribuciones y crece un segmento por cuadrito.

En GitHub Actions usa GITHUB_TOKEN y GITHUB_USER. Para probar en local:
    python3 scripts/snake.py --input calendario.json --out-dir salida
Solo usa la librería estándar.
"""
import argparse
import json
import os
import urllib.request
from collections import deque

CELL, DOT, STEP_MS, ROWS = 16, 12, 100, 7
HOME = [(0, -1), (1, -1), (2, -1), (3, -1)]  # ahí empieza y termina cada vuelta
START_LENGTH = len(HOME)
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
THEMES = {
    "snake.svg": dict(cb="#1b1f230a", cs="#7A5CFF", ce="#ebedf0", c0="#ebedf0",
                      c1="#d6ccff", c2="#b09bff", c3="#8a6bff", c4="#5400F7"),
    "snake-dark.svg": dict(cb="#1b1f230a", cs="#7A5CFF", ce="#161b22", c0="#161b22",
                           c1="#2d1b69", c2="#4c2bb3", c3="#6a3df0", c4="#9f7aea"),
}
QUERY = """query($login: String!) { user(login: $login) { contributionsCollection {
  contributionCalendar { weeks { contributionDays { weekday contributionLevel } } } } } }"""


def fetch_weeks(user, token):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": user}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "contribution-snake"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise SystemExit(f"GraphQL: {body['errors']}")
    return body["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]


# --- Recorrido ----------------------------------------------------------------

def search(body, width, blocked=()):
    """BFS desde la cabeza. El segmento k del cuerpo libera su celda en el paso len-k."""
    free_at = {}
    for k, cell in enumerate(body):
        free_at.setdefault(cell, len(body) - k)
    start = body[0]
    prev, dist, queue = {start: None}, {start: 0}, deque([start])
    while queue:
        x, y = cell = queue.popleft()
        for nxt in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
            if nxt in prev or nxt in blocked:
                continue
            if not (-1 <= nxt[0] <= width and -1 <= nxt[1] <= ROWS):
                continue
            if free_at.get(nxt, 0) > dist[cell] + 1:
                continue
            prev[nxt], dist[nxt] = cell, dist[cell] + 1
            queue.append(nxt)
    return prev, dist


def trace(prev, goal):
    route = []
    while prev[goal] is not None:
        route.append(goal)
        goal = prev[goal]
    return route[::-1]


def advance(body, route, food):
    """Mueve la serpiente por la ruta. Regresa (cuerpo, comida) o None si chocaría."""
    body, food = deque(body), set(food)
    for cell in route:
        if cell not in food:
            body.pop()  # al comer, la cola no se mueve: así crece
        if cell in body:
            return None
        body.appendleft(cell)
        food.discard(cell)
    return body, food


def safe_step(body, food, width):
    """Un paso que no la encierre, para esperar a que se libere el camino."""
    x, y = body[0]
    options = []
    for nxt in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
        if not (-1 <= nxt[0] <= width and -1 <= nxt[1] <= ROWS):
            continue
        result = advance(body, [nxt], food)
        if result:
            _, dist = search(result[0], width)
            tail = result[0][-1]
            if tail in dist:
                options.append((dist[tail], nxt))
    return [max(options)[1]] if options else None


def plan_greedy(grid, width, max_steps=4000):
    """Va por la comida más cercana sin quedar encerrada. None si no lo logra."""
    food = {cell for cell, level in grid.items() if level}
    body = deque(reversed(HOME))
    path = [body[0]]
    while food:
        prev, dist = search(body, width)
        for target in sorted((c for c in food if c in dist), key=lambda c: (dist[c], c)):
            route = trace(prev, target)
            result = advance(body, route, food)
            if result and result[0][-1] in search(result[0], width)[1]:
                break
        else:
            route = safe_step(body, food, width)
            result = route and advance(body, route, food)
        if not result:
            return None
        body, food = result
        path += route
        if len(path) > max_steps:
            return None

    door = (-1, -1)  # regresa a casa entrando por la izquierda
    while len(path) <= max_steps:
        prev, dist = search(body, width, blocked=set(HOME))
        if door in dist:
            route = trace(prev, door) + HOME
            if advance(body, route, ()):
                return path + route
        route = safe_step(body, (), width)
        if not route:
            return None
        body = advance(body, route, ())[0]
        path += route
    return None


def plan_sweep(width):
    """Plan B: una vuelta fija por toda la cuadrícula. Nunca se cruza consigo misma."""
    path = [HOME[-1]]
    path += [(x, -1) for x in range(HOME[-1][0] + 1, width + 1)]
    path.append((width, 0))
    for i, x in enumerate(range(width - 1, -1, -1)):
        rows = range(ROWS) if i % 2 == 0 else range(ROWS - 1, -1, -1)
        path += [(x, y) for y in rows]
    last_row = path[-1][1]
    path += [(-1, y) for y in range(last_row, -2, -1)]
    path += HOME
    return path


# --- Dibujo -------------------------------------------------------------------

def render(grid, width, path, colors):
    steps = len(path) - 1
    total = steps * STEP_MS

    def pct(step):
        return f"{step * 100 / steps:.3f}%"

    def switch(step):  # cambio instantáneo cuando la cabeza entra a la celda
        return pct(step - 0.5), pct(step - 0.4)

    eaten = {}
    for t, cell in enumerate(path):
        if grid.get(cell) and cell not in eaten:
            eaten[cell] = t
    order = list(eaten)  # en el orden en que se comen
    rank = {cell: i for i, cell in enumerate(order)}

    css = [
        ":root{" + ";".join(f"--{k}:{v}" for k, v in colors.items()) + "}",
        f".c{{shape-rendering:geometricPrecision;fill:var(--ce);stroke-width:1px;stroke:var(--cb);"
        f"width:{DOT}px;height:{DOT}px;animation:none {total}ms linear infinite}}",
        f".u{{transform:scale(0,1);animation:none {total}ms linear infinite}}",
        f".s{{shape-rendering:geometricPrecision;fill:var(--cs);animation:m {total}ms linear infinite}}",
    ]
    shapes = []

    for cell, level in sorted(grid.items()):
        x, y = cell
        name = ""
        if cell in rank:
            name = f"c{rank[cell]}"
            before, after = switch(eaten[cell])
            css.append(f"@keyframes {name}{{0%,{before}{{fill:var(--c{level})}}{after},100%{{fill:var(--ce)}}}}"
                       f".c.{name}{{fill:var(--c{level});animation-name:{name}}}")
        shapes.append(f'<rect class="c {name}" x="{x * CELL + 2}" y="{y * CELL + 2}" rx="2" ry="2"/>')

    # Barra de progreso: un bloque por cada racha del mismo nivel.
    blocks = []
    for cell in order:
        if blocks and blocks[-1][0] == grid[cell]:
            blocks[-1][1].append(eaten[cell])
        else:
            blocks.append((grid[cell], [eaten[cell]]))
    done = 0
    for b, (level, times) in enumerate(blocks):
        unit = width * CELL / len(order)
        x = done * unit
        done += len(times)
        frames = "0%{transform:scale(0,1)}"
        for i, t in enumerate(times):
            before, after = switch(t)
            frames += (f"{before}{{transform:scale({i / len(times):.3f},1)}}"
                       f"{after}{{transform:scale({(i + 1) / len(times):.3f},1)}}")
        frames += "100%{transform:scale(1,1)}"
        css.append(f"@keyframes u{b}{{{frames}}}"
                   f".u.u{b}{{fill:var(--c{level});animation-name:u{b};transform-origin:{x:.1f}px 0}}")
        shapes.append(f'<rect class="u u{b}" x="{x:.1f}" y="{(ROWS + 2) * CELL}" '
                      f'width="{len(times) * unit + 0.6:.1f}" height="{DOT}"/>')

    # Todos los segmentos siguen el mismo recorrido; el k va k pasos detrás de la cabeza.
    turns = [0]
    for t in range(1, steps):
        (ax, ay), (bx, by), (cx, cy) = path[t - 1], path[t], path[t + 1]
        if (bx - ax, by - ay) != (cx - bx, cy - by):
            turns.append(t)
    turns.append(steps)
    css.append("@keyframes m{" + "".join(
        f"{pct(t)}{{transform:translate({path[t][0] * CELL}px,{path[t][1] * CELL}px)}}" for t in turns) + "}")

    for k in reversed(range(START_LENGTH + len(order))):  # la cabeza se dibuja al final, arriba
        taper = (1 - min(k, 4) / 4) ** 2
        size = DOT * 0.8 + taper * (CELL * 0.9 - DOT * 0.8)
        margin, radius = (CELL - size) / 2, min(4.5, 4 * size / DOT)
        delay = -((steps - k) % steps) * STEP_MS
        if k < START_LENGTH:
            css.append(f".s.s{k}{{animation-delay:{delay}ms}}")
        else:  # aparece cuando se come el cuadrito que le toca
            before, after = switch(eaten[order[k - START_LENGTH]])
            css.append(f"@keyframes g{k}{{0%,{before}{{opacity:0}}{after},100%{{opacity:1}}}}"
                       f".s.s{k}{{opacity:0;animation-name:m,g{k};animation-delay:{delay}ms,0ms}}")
        shapes.append(f'<rect class="s s{k}" x="{margin:.1f}" y="{margin:.1f}" width="{size:.1f}" '
                      f'height="{size:.1f}" rx="{radius:.1f}" ry="{radius:.1f}"/>')

    view_w, view_h = (width + 2) * CELL, (ROWS + 5) * CELL
    return (f'<svg viewBox="{-CELL} {-2 * CELL} {view_w} {view_h}" width="{view_w}" height="{view_h}" '
            f'xmlns="http://www.w3.org/2000/svg"><desc>Viborita que crece (scripts/snake.py)</desc>'
            f'<style>{"".join(css)}</style>{"".join(shapes)}</svg>')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="JSON con las semanas del calendario (pruebas locales)")
    parser.add_argument("--out-dir", default="profile")
    args = parser.parse_args()

    if args.input:
        with open(args.input) as handle:
            weeks = json.load(handle)
    else:
        weeks = fetch_weeks(os.environ["GITHUB_USER"], os.environ["GITHUB_TOKEN"])

    width = len(weeks)
    grid = {(x, day["weekday"]): LEVELS[day["contributionLevel"]]
            for x, week in enumerate(weeks) for day in week["contributionDays"]}
    path = plan_greedy(grid, width) or plan_sweep(width)

    os.makedirs(args.out_dir, exist_ok=True)
    for filename, colors in THEMES.items():
        with open(os.path.join(args.out_dir, filename), "w") as handle:
            handle.write(render(grid, width, path, colors))
    food = sum(1 for level in grid.values() if level)
    print(f"{food} cuadritos, largo final {START_LENGTH + food}, {len(path) - 1} pasos")


if __name__ == "__main__":
    main()
