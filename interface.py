"""Demonstração do caixeiro: cálculo, percurso e visitas no mesmo ritmo."""

import math
import queue
import threading
import time
from itertools import pairwise
from pathlib import Path

import pygame

import maps
from tsp import solve_tsp_brute_force_metric, solve_tsp_dijkstra

BACKGROUND = (245, 245, 245)
WHITE = (255, 255, 255)
TEXT = (23, 23, 23)
MUTED = (105, 105, 105)
FAINT = (154, 154, 154)
BORDER = (217, 217, 217)
ACTIVE = (239, 239, 239)
EDGE = (209, 209, 209)
BASE_WIDTH, BASE_HEIGHT = 1440, 950

MAP_CONFIG = {
    "brute_force": {
        "title": "Mapa de 5 vértices",
        "control": "5 vértices · Força bruta",
        "subtitle": "24 ordens possíveis · caminhos mínimos por busca exaustiva",
        "loader": maps.brute_force_map,
        "node_radius": 26,
    },
    "dijkstra": {
        "title": "Mapa de 18 vértices",
        "control": "18 vértices · Dijkstra",
        "subtitle": "Vizinho mais próximo por Dijkstra · sem garantia de ótimo",
        "loader": maps.dijkstra_map,
        "node_radius": 18,
    },
}


def load_font(size, weight=400):
    names = {400: "Regular", 500: "Medium", 600: "SemiBold"}
    path = Path(__file__).resolve().parent / "assets" / "fonts" / f"Poppins-{names[weight]}.ttf"
    if path.exists():
        return pygame.font.Font(str(path), size)
    return pygame.font.SysFont("sans", size, bold=weight >= 600)


def draw_text(surface, text, font, color, pos, anchor="topleft"):
    image = font.render(str(text), True, color)
    rect = image.get_rect(**{anchor: pos})
    surface.blit(image, rect)
    return rect


def draw_card(surface, rect, color=WHITE, border=True):
    pygame.draw.rect(surface, color, rect)
    if border:
        pygame.draw.rect(surface, BORDER, rect, 1)


def wrap_text(text, font, max_width):
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and font.size(candidate)[0] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    return lines + [current]


def fit_positions(raw_positions, center, max_width, max_height):
    xs, ys = zip(*raw_positions.values())
    width, height = max(xs) - min(xs) or 1, max(ys) - min(ys) or 1
    scale = min(max_width / width, max_height / height)
    return {
        v: (round(center[0] + (x - (min(xs) + max(xs)) / 2) * scale),
            round(center[1] + (y - (min(ys) + max(ys)) / 2) * scale))
        for v, (x, y) in raw_positions.items()
    }


def route_edges(route):
    return {tuple(sorted((a, b))) for a, b in pairwise(route)}


def cost_text(value):
    return "—" if value is None else f"{value:g}"


class Button:
    def __init__(self, rect, label, primary=False):
        self.rect = pygame.Rect(rect)
        self.label, self.primary = label, primary
        self.enabled, self.hovered = True, False

    def update(self, pos, enabled=True):
        self.enabled = enabled
        self.hovered = enabled and self.rect.collidepoint(pos)

    def clicked(self, event, pos=None):
        return (self.enabled and event.type == pygame.MOUSEBUTTONDOWN
                and event.button == 1 and self.rect.collidepoint(pos or event.pos))

    def draw(self, screen, font):
        bg = TEXT if self.primary else WHITE
        fg = WHITE if self.primary else TEXT
        if not self.enabled:
            bg, fg = BORDER, MUTED
        elif self.hovered:
            bg = (55, 55, 55) if self.primary else ACTIVE
        draw_card(screen, self.rect, bg)
        draw_text(screen, self.label, font, fg, self.rect.center, "center")


class SegmentedControl:
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.active = "brute_force"
        self.hovered = None
        self.options = list(MAP_CONFIG)

    def segment(self, index):
        return pygame.Rect(self.rect.x + index * self.rect.w // 2,
                           self.rect.y, self.rect.w // 2, self.rect.h)

    def update(self, pos, enabled=True):
        self.hovered = next((i for i in range(2) if enabled and self.segment(i).collidepoint(pos)), None)

    def clicked(self, event, pos):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            return next((key for i, key in enumerate(self.options) if self.segment(i).collidepoint(pos)), None)
        return None

    def draw(self, screen, font):
        for i, key in enumerate(self.options):
            selected = key == self.active
            draw_card(screen, self.segment(i), TEXT if selected else ACTIVE if i == self.hovered else WHITE)
            draw_text(screen, MAP_CONFIG[key]["control"], font, WHITE if selected else TEXT,
                      self.segment(i).center, "center")


class App:
    def __init__(self, fullscreen=True, size=None):
        pygame.init()
        pygame.display.set_caption("Problema do Caixeiro Viajante")
        if size is None:
            info = pygame.display.Info()
            size = (info.current_w, info.current_h) if fullscreen else (BASE_WIDTH, BASE_HEIGHT)
        self.display = pygame.display.set_mode(size, pygame.FULLSCREEN if fullscreen else 0)
        # Preserve legibility on narrow displays by fitting the full composition.
        self.height = BASE_HEIGHT
        self.width = max(1200, round(self.height * size[0] / size[1]))
        self.screen = pygame.Surface((self.width, self.height))
        self.clock = pygame.time.Clock()
        self.font_title = load_font(30, 600)
        self.font_section = load_font(17, 600)
        self.font_body = load_font(15)
        self.font_small = load_font(13)
        self.font_tiny = load_font(11)
        self.font_medium = load_font(14, 500)
        self.font_value = load_font(34, 600)
        self.font_tab = load_font(14, 600)
        gap, margin = 20, 24
        available = self.width - 2 * margin - gap
        panel_width = max(330, round(available * .30))
        map_width = available - panel_width
        self.map_rect = pygame.Rect(margin, 150, map_width, 574)
        self.visits_rect = pygame.Rect(margin, 744, map_width, 158)
        self.panel_rect = pygame.Rect(self.map_rect.right + gap, 150, panel_width, 752)
        self.content_x = self.panel_rect.x + 22
        self.content_width = panel_width - 44
        self.map_control = SegmentedControl((24, 88, min(590, map_width), 42))
        self.play_button = Button((self.content_x, 299, self.content_width - 106, 46), "Executar", True)
        self.reset_button = Button((self.play_button.rect.right + 10, 299, 96, 46), "Reiniciar")
        self.buttons = [self.play_button, self.reset_button]
        self.updates = queue.Queue()
        self.load_map("brute_force")

    def load_map(self, name):
        self.map_name, self.config = name, MAP_CONFIG[name]
        self.vertices, self.graph, raw = self.config["loader"](scaled_positions=False)
        self.node_radius = self.config["node_radius"]
        self.positions = fit_positions(raw, (self.map_rect.centerx, self.map_rect.centery + 20),
                                       self.map_rect.w - 120, self.map_rect.h - 172)
        self.font_node = load_font(20 if name == "brute_force" else 13, 500)
        self.font_node_active = load_font(20 if name == "brute_force" else 13, 600)
        self.font_edge = load_font(14 if name == "brute_force" else 12, 500)
        self.start = self.vertices[0]
        self.map_control.active = name
        self.reset_result()

    def reset_result(self):
        self.running, self.phase = False, "idle"
        self.result = None
        self.best_route, self.best_cost = [], None
        self.current_route, self.current_cost = [], None
        self.travel_route = [self.start]
        self.arrived_index = 0
        self.segment_fraction = 0.0
        self.animation_at = None
        self.ready_at = 0.0
        self.pending_result = None
        self.history = []
        self.evaluated, self.total = 0, 0
        self.elapsed = 0.0
        self.started_at = None
        self.status = "Escolha a cidade inicial no mapa e execute."
        self.step_detail = "Os cálculos aparecerão aqui durante a execução."
        self.updates = queue.Queue()

    def start_run(self):
        if self.running:
            return
        self.reset_result()
        self.running = True
        self.started_at = time.perf_counter()
        self.phase = "calculating"
        self.status = "Preparando os caminhos mínimos…"
        threading.Thread(target=self._compute, daemon=True).start()

    def _compute(self):
        try:
            if self.map_name == "brute_force":
                result = solve_tsp_brute_force_metric(
                    self.vertices, self.graph, start=self.start,
                    progress_callback=lambda state: self.updates.put(("brute", state)))
            else:
                result = solve_tsp_dijkstra(
                    self.graph, self.vertices, start=self.start,
                    step_callback=lambda state: self.updates.put(("dijkstra", state)))
            self.updates.put(("finished", result))
        except Exception as error:
            self.updates.put(("error", str(error)))

    def animate_route(self, route, preserve=False):
        old_index = self.arrived_index if preserve else 0
        self.travel_route = list(route) or [self.start]
        self.arrived_index = min(old_index, len(self.travel_route) - 1)
        self.segment_fraction = 0.0
        self.animation_at = time.perf_counter() if self.arrived_index < len(self.travel_route) - 1 else None
        self.ready_at = time.perf_counter() + .35

    def update_animation(self):
        if self.animation_at is None:
            return
        duration = .23 if self.map_name == "brute_force" and self.phase != "final_route" else .48
        progress = (time.perf_counter() - self.animation_at) / duration
        while progress >= 1 and self.arrived_index < len(self.travel_route) - 1:
            self.arrived_index += 1
            self.animation_at += duration
            progress -= 1
        self.segment_fraction = max(0, min(1, progress))
        if self.arrived_index == len(self.travel_route) - 1:
            self.animation_at = None
            self.segment_fraction = 0.0
            self.ready_at = time.perf_counter() + .35

    def process_updates(self):
        self.update_animation()
        if self.animation_at is not None or time.perf_counter() < self.ready_at:
            return
        if self.pending_result is not None:
            self._apply_finished(self.pending_result)
            self.pending_result = None
            return
        try:
            kind, state = self.updates.get_nowait()
        except queue.Empty:
            return
        if kind == "brute":
            self.phase = "brute"
            self.evaluated, self.total = state["evaluated"], state["total"]
            self.current_route, self.current_cost = state["current_route"], state["current_cost"]
            self.best_route, self.best_cost = state["best_route"] or [], state["best_cost"]
            self.status = f"Rota em análise · {self.evaluated} de {self.total}"
            self.step_detail = " > ".join(self.current_route)
            self.history.append((self.step_detail, self.current_cost))
            self.animate_route(state["current_expanded"])
        elif kind == "dijkstra":
            self.phase = "dijkstra"
            self.evaluated, self.total = state["step"], state["total"]
            previous_cost = self.current_cost or 0
            self.current_cost = state["cost"]
            self.current_route = state["tour"]
            self.status = f"Dijkstra · cidade {state['origin']} > {state['target']}"
            self.step_detail = f"Menor distância: {cost_text(self.current_cost - previous_cost)} · acompanhando o caminho mínimo."
            self.history.append((f"{state['origin']} > {state['target']} · distância", self.current_cost - previous_cost))
            self.animate_route(state["expanded"], preserve=True)
        elif kind == "finished":
            # Show the selected final route, including the trip back to the start.
            if self.travel_route != state["expanded"]:
                self.pending_result = state
                self.phase = "final_route"
                self.status = "Percorrendo a melhor rota encontrada"
                self.current_route = state["route"]
                self.current_cost = state["cost"]
                self.step_detail = " > ".join(state["route"])
                self.animate_route(state["expanded"])
            else:
                self._apply_finished(state)
        elif kind == "error":
            self.running, self.phase = False, "error"
            self.status, self.step_detail = "Não foi possível concluir", state

    def _apply_finished(self, result):
        self.result = result
        self.running, self.phase = False, "done"
        self.best_route, self.best_cost = result["route"], result["cost"]
        self.current_cost = result["cost"]
        self.elapsed = time.perf_counter() - self.started_at if self.started_at else 0
        self.status = "Concluído · retorno à cidade inicial"
        self.step_detail = ("Menor custo entre as 24 ordens avaliadas." if self.map_name == "brute_force"
                            else "Rota pelo vizinho mais próximo. O ótimo não é garantido.")

    def to_virtual(self, pos):
        w, h = self.display.get_size()
        return round(pos[0] * self.width / w), round(pos[1] * self.height / h)

    def node_at(self, pos):
        return next((v for v, (x, y) in self.positions.items()
                     if math.hypot(pos[0] - x, pos[1] - y) <= self.node_radius + 6), None)

    def set_start(self, vertex):
        if not self.running and vertex != self.start:
            self.start = vertex
            self.reset_result()

    def handle_events(self):
        idle = not self.running
        mouse = self.to_virtual(pygame.mouse.get_pos())
        for button in self.buttons:
            button.update(mouse, idle)
        self.map_control.update(mouse, idle)
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                return False
            if self.running:
                continue
            pos = self.to_virtual(event.pos) if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) else None
            selected = self.map_control.clicked(event, pos) if idle else None
            if selected and selected != self.map_name:
                self.load_map(selected)
            elif self.play_button.clicked(event, pos) or (event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE and idle):
                self.start_run()
            elif self.reset_button.clicked(event, pos):
                self.reset_result()
            elif idle and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                vertex = self.node_at(pos)
                if vertex:
                    self.set_start(vertex)
        return True

    @property
    def current_city(self):
        return self.travel_route[self.arrived_index]

    def active_edge(self):
        if self.animation_at is None:
            return None
        return tuple(sorted(self.travel_route[self.arrived_index:self.arrived_index + 2]))

    def _edge_list(self):
        return [(a, b, weight, tuple(sorted((a, b)))) for a in self.vertices
                for b, weight in self.graph[a].items() if a < b]

    def draw_graph_area(self):
        draw_card(self.screen, self.map_rect)
        x, y = self.map_rect.x + 24, self.map_rect.y + 20
        draw_text(self.screen, self.config["title"], self.font_section, TEXT, (x, y))
        draw_text(self.screen, self.config["subtitle"], self.font_small, MUTED, (x, y + 29))
        completed = route_edges(self.travel_route[:self.arrived_index + 1])
        active = self.active_edge()
        edges = self._edge_list()
        # Draw the available graph first, so crossings never erase the route.
        for a, b, _, _ in edges:
            pygame.draw.line(self.screen, EDGE, self.positions[a], self.positions[b], 1)
        for a, b, _, key in edges:
            if key in completed or key == active:
                pygame.draw.line(self.screen, TEXT if key in completed else MUTED,
                                 self.positions[a], self.positions[b], 4 if key in completed else 2)
        for a, b, weight, key in edges:
            p, q = self.positions[a], self.positions[b]
            mid = ((p[0] + q[0]) // 2, (p[1] + q[1]) // 2)
            emphasized = (key == active or self.map_name == "brute_force"
                          or (self.result is not None and key in completed))
            label = self.font_edge.render(str(weight), True, TEXT if emphasized else FAINT)
            rect = label.get_rect(center=mid).inflate(8, 2)
            pygame.draw.rect(self.screen, WHITE, rect)
            self.screen.blit(label, label.get_rect(center=mid))
        order = {}
        for index, vertex in enumerate(self.travel_route[:self.arrived_index + 1]):
            order[vertex] = index + 1
        for vertex, pos in self.positions.items():
            current = vertex == self.current_city
            pygame.draw.circle(self.screen, WHITE, pos, self.node_radius)
            pygame.draw.circle(self.screen, TEXT if current else MUTED, pos, self.node_radius, 3 if current else 1)
            if vertex == self.start:
                pygame.draw.circle(self.screen, BORDER, pos, self.node_radius + 5, 1)
            draw_text(self.screen, vertex, self.font_node_active if current else self.font_node,
                      MUTED if self.running and self.map_name == "dijkstra" and not current else TEXT,
                      pos, "center")
            if vertex in order and self.phase != "idle":
                badge = pygame.Rect(pos[0] + self.node_radius - 5, pos[1] - self.node_radius - 6, 20, 19)
                draw_card(self.screen, badge, TEXT)
                draw_text(self.screen, order[vertex], self.font_tiny, WHITE, badge.center, "center")
        if active:
            a, b = self.travel_route[self.arrived_index:self.arrived_index + 2]
            p, q = self.positions[a], self.positions[b]
            t = self.segment_fraction
            pos = (round(p[0] + (q[0] - p[0]) * t), round(p[1] + (q[1] - p[1]) * t))
            pygame.draw.circle(self.screen, WHITE, pos, 9)
            pygame.draw.circle(self.screen, TEXT, pos, 6)
        legend_y = self.map_rect.bottom - 24
        pygame.draw.line(self.screen, EDGE, (x, legend_y), (x + 24, legend_y), 1)
        draw_text(self.screen, "Disponível", self.font_tiny, MUTED, (x + 32, legend_y), "midleft")
        pygame.draw.line(self.screen, TEXT, (x + 140, legend_y), (x + 164, legend_y), 4)
        draw_text(self.screen, "Percorrido", self.font_tiny, MUTED, (x + 172, legend_y), "midleft")
        pygame.draw.circle(self.screen, TEXT, (x + 300, legend_y), 5)
        draw_text(self.screen, "Caixeiro", self.font_tiny, MUTED, (x + 314, legend_y), "midleft")

    def visit_chips(self):
        route = self.travel_route
        area = self.visits_rect
        # All physical visits remain visible, including intermediate cities and returns.
        for chip_width in (67, 60, 54, 48):
            columns = max(1, (area.w - 40) // (chip_width + 6))
            rows = math.ceil(len(route) / columns)
            if rows <= 2:
                break
        chip_height = min(32, (area.h - 62) // max(1, rows) - 5)
        return [(pygame.Rect(area.x + 20 + (i % columns) * (chip_width + 6),
                             area.y + 50 + (i // columns) * (chip_height + 5), chip_width, chip_height), v)
                for i, v in enumerate(route)]

    def draw_visits(self):
        draw_card(self.screen, self.visits_rect)
        x, y = self.visits_rect.x + 20, self.visits_rect.y + 15
        draw_text(self.screen, "Ordem das visitas", self.font_section, TEXT, (x, y))
        draw_text(self.screen, "Percurso pelas arestas · inclui retornos", self.font_tiny, MUTED,
                  (self.visits_rect.right - 20, y + 6), "topright")
        for i, (rect, vertex) in enumerate(self.visit_chips()):
            current = i == self.arrived_index
            draw_card(self.screen, rect, TEXT if current else WHITE)
            draw_text(self.screen, f"{i + 1:02}", self.font_tiny, WHITE if current else FAINT,
                      (rect.x + 7, rect.centery), "midleft")
            draw_text(self.screen, vertex, self.font_medium, WHITE if current else TEXT,
                      (rect.right - 9, rect.centery), "midright")

    def panel_text(self, text, y, font=None, color=TEXT, max_lines=3):
        font = font or self.font_body
        lines = wrap_text(text, font, self.content_width)
        for i, line in enumerate(lines[:max_lines]):
            draw_text(self.screen, line, font, color, (self.content_x, y + i * 23))
        return y + min(len(lines), max_lines) * 23

    def draw_panel(self):
        draw_card(self.screen, self.panel_rect)
        x, w = self.content_x, self.content_width
        self.panel_text("Cálculos", 170, self.font_section)
        label = "Custo total" if self.result else "Menor custo encontrado" if self.map_name == "brute_force" else "Custo acumulado"
        self.panel_text(label, 208, self.font_small, MUTED)
        cost = self.best_cost if self.map_name == "brute_force" else self.current_cost
        draw_text(self.screen, cost_text(cost), self.font_value, TEXT, (x, 228))
        draw_text(self.screen, f"Início: {self.start}", self.font_medium, MUTED,
                  (x + w, 257), "midright")
        for button in self.buttons:
            button.enabled = not self.running
        self.play_button.label = "Executando…" if self.running else "Executar"
        self.play_button.draw(self.screen, self.font_tab)
        self.reset_button.draw(self.screen, self.font_small)
        pygame.draw.line(self.screen, BORDER, (x, 368), (x + w, 368))
        self.panel_text("ETAPA ATUAL", 386, self.font_tiny, MUTED)
        end = self.panel_text(self.status, 412, self.font_section, max_lines=2)
        self.panel_text(self.step_detail, end + 8, self.font_small, MUTED, max_lines=3)
        if self.current_cost is not None and self.map_name == "brute_force":
            self.panel_text(f"Custo da rota: {cost_text(self.current_cost)}", 548, self.font_medium)
        progress = self.evaluated / self.total if self.total else 0
        pygame.draw.rect(self.screen, ACTIVE, (x, 590, w, 5))
        pygame.draw.rect(self.screen, TEXT, (x, 590, round(w * progress), 5))
        unit = "rotas avaliadas" if self.map_name == "brute_force" else "trechos calculados"
        self.panel_text(f"{self.evaluated}/{self.total} {unit}", 605, self.font_tiny, MUTED)
        self.panel_text("CÁLCULOS RECENTES", 648, self.font_tiny, MUTED)
        if not self.history:
            self.panel_text("Aguardando execução.", 686, self.font_small, MUTED)
        for i, (label, value) in enumerate(self.history[-4:][::-1]):
            row = pygame.Rect(x - 8, 680 + i * 39, w + 16, 36)
            if i == 0:
                pygame.draw.rect(self.screen, ACTIVE, row)
            # Reserve a fixed column for right-aligned costs.
            font = self.font_small
            while font.size(label)[0] > w - 65 and len(label) > 1:
                label = label[:-2].rstrip("…") + "…"
            draw_text(self.screen, label, font, TEXT if i == 0 else MUTED, (x, row.centery), "midleft")
            draw_text(self.screen, cost_text(value), self.font_medium, TEXT, (x + w, row.centery), "midright")
        elapsed = time.perf_counter() - self.started_at if self.running else self.elapsed
        draw_text(self.screen, f"Tempo da demonstração: {elapsed:.1f} s", self.font_tiny, MUTED, (x, 865))

    def draw(self):
        self.screen.fill(BACKGROUND)
        draw_text(self.screen, "Problema do Caixeiro Viajante", self.font_title, TEXT, (24, 22))
        self.map_control.draw(self.screen, self.font_tab)
        draw_text(self.screen, "DEMONSTRAÇÃO DE GRAFOS", self.font_tiny, MUTED,
                  (self.width - 24, 112), "midright")
        self.draw_graph_area()
        self.draw_visits()
        self.draw_panel()
        draw_text(self.screen, "Clique em uma cidade para definir o início   ·   ESPAÇO executa   ·   ESC sai",
                  self.font_tiny, MUTED, (24, 922))
        self.display.blit(pygame.transform.smoothscale(self.screen, self.display.get_size()), (0, 0))
        pygame.display.flip()

    def run(self):
        running = True
        while running:
            running = self.handle_events()
            self.process_updates()
            self.draw()
            self.clock.tick(60)
        pygame.quit()


def run_app():
    App().run()


if __name__ == "__main__":
    run_app()
