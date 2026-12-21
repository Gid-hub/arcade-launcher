from __future__ import annotations

import time
import pygame

from .config import InputConfig, OperatorConfig


ACTION_UP = "UP"
ACTION_DOWN = "DOWN"
ACTION_LEFT = "LEFT"
ACTION_RIGHT = "RIGHT"
ACTION_CONFIRM = "CONFIRM"
ACTION_BACK = "BACK"
ACTION_INFO = "INFO"
ACTION_OPERATOR = "OPERATOR"
ACTION_QUIT = "QUIT"

_DIRECTIONS = (ACTION_UP, ACTION_DOWN, ACTION_LEFT, ACTION_RIGHT)


class InputHandler:
    """Normalizes DragonRise USB joysticks, 6-button keypad, and keyboard events."""

    def __init__(
        self,
        input_cfg: InputConfig,
        operator_cfg: OperatorConfig,
        keypad6: bool = False,
    ) -> None:
        self.cfg = input_cfg
        self.operator_cfg = operator_cfg
        self.keypad6 = keypad6

        self.joysticks: list[pygame.joystick.Joystick] = []
        self._held_dirs: dict[str, int] = {}  # direction -> next repeat timestamp (ms)
        self._last_joy_dirs: dict[int, set[str]] = {}
        self._knock_buffer: list[str] = []
        self._last_knock_time: float = 0.0

    def init_joysticks(self) -> None:
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        self.joysticks = []
        self._last_joy_dirs.clear()
        for idx in range(pygame.joystick.get_count()):
            try:
                joy = pygame.joystick.Joystick(idx)
                joy.init()
                self.joysticks.append(joy)
            except pygame.error:
                continue

    def joystick_names(self) -> list[str]:
        names: list[str] = []
        for joy in self.joysticks:
            try:
                names.append(joy.get_name())
            except pygame.error:
                names.append("USB Joystick")
        return names

    def reset_state(self) -> None:
        self._held_dirs.clear()
        self._last_joy_dirs.clear()
        self._knock_buffer.clear()

    def _record_knock(self, action: str) -> bool:
        seq = self.operator_cfg.secret_sequence
        if not seq:
            return False
        now = time.monotonic()
        if now - self._last_knock_time > 3.0:
            self._knock_buffer.clear()
        self._last_knock_time = now
        self._knock_buffer.append(action)
        if len(self._knock_buffer) > len(seq):
            self._knock_buffer = self._knock_buffer[-len(seq):]
        if self._knock_buffer == seq:
            self._knock_buffer.clear()
            return True
        return False

    def _read_joystick_dirs(self, joy: pygame.joystick.Joystick) -> set[str]:
        dirs: set[str] = set()
        dz = self.cfg.deadzone
        try:
            if joy.get_numaxes() >= 2:
                x = joy.get_axis(0)
                y = joy.get_axis(1)
                if x < -dz:
                    dirs.add(ACTION_LEFT)
                elif x > dz:
                    dirs.add(ACTION_RIGHT)
                if y < -dz:
                    dirs.add(ACTION_UP)
                elif y > dz:
                    dirs.add(ACTION_DOWN)
            if joy.get_numhats() > 0:
                hx, hy = joy.get_hat(0)
                if hx < 0:
                    dirs.add(ACTION_LEFT)
                elif hx > 0:
                    dirs.add(ACTION_RIGHT)
                if hy > 0:
                    dirs.add(ACTION_UP)
                elif hy < 0:
                    dirs.add(ACTION_DOWN)
        except pygame.error:
            pass
        return dirs

    def _map_keydown(self, event: pygame.event.Event) -> list[str]:
        key = event.key
        mod = event.mod

        if key == pygame.K_q and (mod & pygame.KMOD_CTRL):
            return [ACTION_QUIT]
        if key == pygame.K_F12 or (key == pygame.K_o and (mod & pygame.KMOD_CTRL)):
            return [ACTION_OPERATOR]

        if key in (pygame.K_UP, pygame.K_w):
            return [ACTION_UP]
        if key in (pygame.K_DOWN, pygame.K_s):
            return [ACTION_DOWN]
        if key in (pygame.K_LEFT, pygame.K_a):
            return [ACTION_LEFT]
        if key in (pygame.K_RIGHT, pygame.K_d):
            return [ACTION_RIGHT]
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            return [ACTION_CONFIRM]
        if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            return [ACTION_BACK]
        if key in (pygame.K_i, pygame.K_TAB):
            return [ACTION_INFO]

        if self.keypad6:
            if key in (pygame.K_2, pygame.K_KP2):
                return [ACTION_UP]
            if key in (pygame.K_5, pygame.K_KP5):
                return [ACTION_DOWN]
            if key in (pygame.K_4, pygame.K_KP4):
                return [ACTION_LEFT]
            if key in (pygame.K_6, pygame.K_KP6):
                return [ACTION_RIGHT]
            if key in (pygame.K_1, pygame.K_KP1, pygame.K_3, pygame.K_KP3):
                return [ACTION_CONFIRM]

        return []

    def _map_joybutton(self, event: pygame.event.Event) -> list[str]:
        btn = event.button
        # K7 + K8 simultaneous chord -> BACK
        joy_idx = getattr(event, "instance_id", None)
        for joy in self.joysticks:
            try:
                if joy.get_instance_id() == joy_idx and joy.get_numbuttons() >= 8:
                    if joy.get_button(6) and joy.get_button(7):
                        return [ACTION_BACK]
            except pygame.error:
                pass

        if btn in self.cfg.confirm_buttons:
            return [ACTION_CONFIRM]
        if btn in self.cfg.back_buttons:
            return [ACTION_BACK]
        if btn in self.cfg.info_buttons:
            return [ACTION_INFO]
        return []

    def poll(self, events: list[pygame.event.Event]) -> list[str]:
        actions: list[str] = []
        now_ms = pygame.time.get_ticks()

        for ev in events:
            if ev.type == pygame.QUIT:
                actions.append(ACTION_QUIT)
            elif ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                self.init_joysticks()
            elif ev.type == pygame.KEYDOWN:
                mapped = self._map_keydown(ev)
                for act in mapped:
                    actions.append(act)
                    if act in _DIRECTIONS:
                        self._held_dirs[act] = now_ms + self.cfg.repeat_delay_ms
            elif ev.type == pygame.KEYUP:
                for act in self._map_keydown(ev):
                    if act in _DIRECTIONS:
                        self._held_dirs.pop(act, None)
            elif ev.type == pygame.JOYBUTTONDOWN:
                actions.extend(self._map_joybutton(ev))

        # Poll joystick axes/hats for edge + repeat
        active_joy_dirs: set[str] = set()
        for idx, joy in enumerate(self.joysticks):
            cur = self._read_joystick_dirs(joy)
            prev = self._last_joy_dirs.get(idx, set())
            newly_pressed = cur - prev
            for d in newly_pressed:
                if d not in actions:
                    actions.append(d)
                self._held_dirs[d] = now_ms + self.cfg.repeat_delay_ms
            self._last_joy_dirs[idx] = cur
            active_joy_dirs.update(cur)

        # Clear held directions released on joystick (if keyboard not holding them)
        keys = pygame.key.get_pressed() if pygame.display.get_init() else None
        for d in list(self._held_dirs.keys()):
            kb_held = False
            if keys is not None:
                if d == ACTION_UP:
                    kb_held = bool(keys[pygame.K_UP] or keys[pygame.K_w])
                elif d == ACTION_DOWN:
                    kb_held = bool(keys[pygame.K_DOWN] or keys[pygame.K_s])
                elif d == ACTION_LEFT:
                    kb_held = bool(keys[pygame.K_LEFT] or keys[pygame.K_a])
                elif d == ACTION_RIGHT:
                    kb_held = bool(keys[pygame.K_RIGHT] or keys[pygame.K_d])
            if d not in active_joy_dirs and not kb_held:
                self._held_dirs.pop(d, None)
            elif now_ms >= self._held_dirs[d]:
                if d not in actions:
                    actions.append(d)
                self._held_dirs[d] = now_ms + self.cfg.repeat_interval_ms

        # Secret knock detection (replace triggering action with ACTION_OPERATOR)
        final_actions: list[str] = []
        for act in actions:
            if act in (*_DIRECTIONS, ACTION_CONFIRM) and self._record_knock(act):
                if ACTION_OPERATOR not in final_actions:
                    final_actions.append(ACTION_OPERATOR)
            else:
                final_actions.append(act)

        return final_actions
