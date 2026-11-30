# Zapret Launcher - Bypass restrictions
# Copyright (C) 2026 avaxngard corp
#
# This is free software: you can redistribute it and/or modify it
# under the terms of the GNU GPL v3 or any later version.
#
# Distributed WITHOUT ANY WARRANTY.

import tkinter as tk
from utils.messagebox import messagebox, _CustomMessageBox
from pathlib import Path
from PIL import Image, ImageTk
from datetime import datetime
from utils.languages import tr
from typing import Optional
from gui.theme import get_theme
from gui.theme import get_theme_names
from utils.update_verifier import is_safe_to_install
from utils.version import compare_builds, compare_zapret_versions
from update_source import get_source, get_all_sources, normalize_source_name
from config import APPDATA_DIR, ICON_PATH, THEME_ICON_FILES
import urllib.request
import subprocess
import sys
import pywinstyles
import webbrowser
import tempfile
import threading
import re
import ctypes
import psutil
import json
import time
import zipfile
import shutil
import os

class SplashWindow:
    def _log(self, ctx: str, e: Exception):
        try:
            log_file = APPDATA_DIR / "logs.txt"
            ts = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"[{ts}] [splash] {ctx}: {e}\n")
        except Exception:
            pass

    def __init__(self, theme='Dark', current_version=None, current_build=None, zapret_version=None, auto_update_enabled=True, update_source='main'):
        self.window = tk.Tk()
        if theme not in get_theme_names():
            theme = 'Dark'

        self.colors_name = theme
        self.colors = get_theme(theme)
        
        if current_version is None:
            for arg in sys.argv:
                if arg.startswith('--version='):
                    current_version = arg.split('=')[1]
                    break
        self.current_version = current_version if current_version else "0.0"
        
        if current_build is None:
            for arg in sys.argv:
                if arg.startswith('--build='):
                    current_build = arg.split('=')[1]
                    break
        self.current_build = current_build if current_build else "0"

        if zapret_version is None:
            for arg in sys.argv:
                if arg.startswith('--zapret-version='):
                    zapret_version = arg.split('=')[1]
                    break
        self.current_zapret_version = zapret_version if zapret_version else "0.0"

        self.width = 320
        self.height = 260
        self._is_closing = False

        self.auto_update_enabled = auto_update_enabled
        self._source_names = [normalize_source_name(update_source)]
        for s in get_all_sources():
            if s.name not in self._source_names:
                self._source_names.append(s.name)

        self.current_source_index = 0
        
        self.appdata_path = APPDATA_DIR
        self.internal_path = self.appdata_path / "_internal"

        self._target_progress = 0
        self._animation_id = None

        self._launched = False

        self._update_check_done = False
        self._update_check_timer_id = None
        self._update_check_timeout_ms = 6000
        self._update_check_error_display_ms = 2000
        self._update_cancel = threading.Event()

        self.setup_window()
        self.setup_ui()
        self.current_theme = self.colors_name
        self.scale_factor = 1.0
        _CustomMessageBox.register_app(self)

    def is_admin(self):
        try:
            return ctypes.windll.shell32.IsUserAnAdmin()
        except:
            return False

    def run_as_admin(self):
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, " ".join(sys.argv), None, 1
        )
        sys.exit()
        
    def after(self, ms, func):
        if not self._is_closing:
            try:
                return self.window.after(ms, func)
            except:
                pass
        return None

    def _get_url(self, url_type):
        if 0 <= self.current_source_index < len(self._source_names):
            return get_source(self._source_names[self.current_source_index]).get(url_type)
        return None

    def _get_source_name(self, index):
        if 0 <= index < len(self._source_names):
            return self._source_names[index].capitalize()
        return "Unknown"
        
    def setup_window(self):
        self.window.overrideredirect(False)
        self.window.title("Zapret Launcher")
        self.window.configure(bg=self.colors['bg_dark'])
        self.window.resizable(False, False)

        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        x = (screen_width - self.width) // 2
        y = (screen_height - self.height) // 2
        self.window.geometry(f"{self.width}x{self.height}+{x}+{y}")

        try:
            icon_paths = [ICON_PATH]
            for path in icon_paths:
                if path and path.exists():
                    try:
                        if path.suffix.lower() == '.ico':
                            self.window.iconbitmap(default=str(path))
                            break
                    except Exception as e:
                        self._log("iconbitmap", e)
                        continue
        except Exception as e:
            self._log("setup_window", e)

        self.window.attributes('-alpha', 0.0)
        self._update_window_title_color()
        self.window.update_idletasks()
        self.window.attributes('-alpha', 1.0)

    def _update_window_title_color(self):
        try:
            if self.colors_name == 'Dark':
                header_color = "#0F0F12"
            elif self.colors_name == 'Pink':
                header_color = "#1E1B2E"
            elif self.colors_name == 'Old':
                header_color = "#0F172A"
            elif self.colors_name == 'Sakura':
                header_color = "#1F1519"
            elif self.colors_name == 'Orange':
                header_color = "#1A120B"
            elif self.colors_name == 'Contrast':
                header_color = "#FFFFFF"
            else:
                header_color = "#F0F0F2"
            pywinstyles.change_header_color(self.window, header_color)
            
        except ImportError:
            pass
        except Exception as e:
            self._log("_update_window_title_color", e)
        
    def center_window(self):
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        x = (screen_width - self.width) // 2
        y = (screen_height - self.height) // 2
        self.window.geometry(f"{self.width}x{self.height}+{x}+{y}")
        
    def setup_ui(self):
        main_frame = tk.Frame(self.window, bg=self.colors['bg_dark'])
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        center_container = tk.Frame(main_frame, bg=self.colors['bg_dark'])
        center_container.place(relx=0.5, rely=0.45, anchor="center")
        
        self.logo_label = tk.Label(center_container, bg=self.colors['bg_dark'])
        self.logo_label.pack(pady=(0, 3))
        self.load_logo()
        
        self.status_label = tk.Label(
            center_container,
            bg=self.colors['bg_dark'],
            bd=0
        )
        self.status_label.pack(pady=(0, 4))
        
        self._status_anim_frames = {}
        self._status_anim_index = 0
        self._status_anim_running = True
        self._status_text = tr('splash_check_connecting')
        self._build_status_animation(self._status_text)
        
        self.progress_var = tk.IntVar(value=0)
        
        self.progress_width = 260
        self.progress_height = 6
        self.progress_radius = 3
        
        self.progress_canvas = tk.Canvas(
            center_container,
            width=self.progress_width,
            height=self.progress_height,
            bg=self.colors['bg_dark'],
            highlightthickness=0,
            bd=0
        )
        self.progress_canvas.pack(pady=(0, 2))
        
        self._current_progress = 0
        self._bg_ids = None
        self._fill_ids = None
        self._draw_progress(0)
        
        bottom_frame = tk.Frame(center_container, bg=self.colors['bg_dark'])
        bottom_frame.pack(fill=tk.X, pady=(15, 0))
        
        manual_label = tk.Label(
            bottom_frame,
            text=tr('splash_help_update'),
            font=("Inter", 8),
            fg=self.colors['text_secondary'],
            bg=self.colors['bg_dark'],
            cursor="hand2"
        )
        manual_label.pack()
        
        def on_enter_manual(event):
            manual_label.config(fg=self.colors['accent_hover'])
        
        def on_leave_manual(event):
            manual_label.config(fg=self.colors['text_secondary'])
        
        def on_click_manual(event):
            url = self._get_url('installer')
            if not url:
                url = get_source('main').installer_url
            webbrowser.open(url)
        
        manual_label.bind("<Enter>", on_enter_manual)
        manual_label.bind("<Leave>", on_leave_manual)
        manual_label.bind("<Button-1>", on_click_manual)
        
        self._animate_status()
        
    def load_logo(self):
        try:
            name = THEME_ICON_FILES.get(self.colors_name, 'icon.png')
            candidates = [
                ICON_PATH.parent / name,
                ICON_PATH.parent / 'icon.png',
            ]
            icon_file = None
            for p in candidates:
                try:
                    if p and p.exists():
                        icon_file = p
                        break
                except Exception:
                    continue

            if icon_file:
                img = Image.open(icon_file)
                img = img.resize((140, 140), Image.Resampling.LANCZOS)
                self.logo_image = ImageTk.PhotoImage(img)
                self.logo_label.config(image=self.logo_image)
                return

            self.logo_label.config(image='', text='')
        except Exception as e:
            self._log("load_logo", e)
            try:
                self.logo_label.config(image='', text='')
            except Exception:
                pass
    
    def update_status(self, text, progress=None):
        if self._is_closing:
            return
        
        try:
            if text is not None and hasattr(self, '_status_text'):
                if text != self._status_text:
                    self._status_text = text
                    self._build_status_animation(text)
            
            if progress is not None:
                self._target_progress = progress
                if self._animation_id:
                    try:
                        self.window.after_cancel(self._animation_id)
                    except:
                        pass
                    self._animation_id = None
                self._animate_progress()
        except Exception as e:
            self._log("update_status", e)

    def _draw_rounded_rect(self, canvas, x1, y1, x2, y2, radius, color, tags=None):
        max_radius = min((x2 - x1) // 2, (y2 - y1) // 2)
        r = min(radius, max_radius)

        if r <= 0:
            return [canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline='', tags=tags)]

        ids = []
        ids.append(canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=color, outline='', tags=tags))
        ids.append(canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=color, outline='', tags=tags))
        ids.append(canvas.create_oval(x1, y1, x1 + r * 2, y1 + r * 2, fill=color, outline='', tags=tags))
        ids.append(canvas.create_oval(x2 - r * 2, y1, x2, y1 + r * 2, fill=color, outline='', tags=tags))
        ids.append(canvas.create_oval(x1, y2 - r * 2, x1 + r * 2, y2, fill=color, outline='', tags=tags))
        ids.append(canvas.create_oval(x2 - r * 2, y2 - r * 2, x2, y2, fill=color, outline='', tags=tags))
        return ids

    def _draw_progress(self, value):
        if not hasattr(self, 'progress_canvas'):
            return

        try:
            if not self.progress_canvas.winfo_exists():
                return
        except Exception as e:
            self._log("_draw_progress winfo", e)
            return

        w = self.progress_width
        h = self.progress_height
        r = self.progress_radius

        if not getattr(self, '_bg_ids', None):
            self._bg_ids = self._draw_rounded_rect(
                self.progress_canvas, 0, 0, w, h, r,
                self.colors['bg_light'], tags="bg"
            )

        if not getattr(self, '_fill_ids', None):
            self._fill_ids = self._draw_rounded_rect(
                self.progress_canvas, 0, 0, max(h, 1), h, r,
                self.colors['accent_hover'], tags="fill"
            )

        if value <= 0:
            self.progress_canvas.itemconfig("fill", state="hidden")
            return
        else:
            self.progress_canvas.itemconfig("fill", state="normal")

        fill_width = int(w * value / 100)
        if fill_width < h:
            fill_width = h

        max_radius = min((fill_width) // 2, h // 2)
        rr = min(r, max_radius)

        x1, y1, x2, y2 = 0, 0, fill_width, h

        if rr <= 0:
            self.progress_canvas.coords(self._fill_ids[0], x1, y1, x2, y2)
        else:
            cv = self.progress_canvas
            ids = self._fill_ids
            cv.coords(ids[0], x1 + rr, y1, x2 - rr, y2)
            cv.coords(ids[1], x1, y1 + rr, x2, y2 - rr)
            cv.coords(ids[2], x1, y1, x1 + rr * 2, y1 + rr * 2)
            cv.coords(ids[3], x2 - rr * 2, y1, x2, y1 + rr * 2)
            cv.coords(ids[4], x1, y2 - rr * 2, x1 + rr * 2, y2)
            cv.coords(ids[5], x2 - rr * 2, y2 - rr * 2, x2, y2)

    def _build_status_animation(self, text):
        if not text:
            return
        
        if text in self._status_anim_frames:
            self.status_label.configure(image=self._status_anim_frames[text][0])
            return

        from PIL import Image, ImageDraw, ImageFont
        import tkinter.font as tkfont
        import math

        font_size = 10
        pil_size_px = max(11, int(round(font_size * 1.333)))

        f = tkfont.Font(family="Inter", size=font_size)
        
        text_w = f.measure(text)
        pad_x = 10
        pad_y = 4
        w = text_w + pad_x * 2
        h = pil_size_px + pad_y * 2

        pil_font = None
        for path in (
            r"C:\Windows\Fonts\Inter-Regular.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf"
        ):
            try:
                pil_font = ImageFont.truetype(path, pil_size_px)
                break
            except Exception:
                continue
        if pil_font is None:
            pil_font = ImageFont.load_default()

        mask = Image.new("L", (w, h), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.text((w // 2, h // 2), text, font=pil_font, fill=255, anchor="mm")

        def hex2rgb(c):
            c = c.lstrip("#")
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))

        c1 = hex2rgb(self.colors['text_secondary'])
        c3 = hex2rgb(self.colors['text_primary'])
        c2 = hex2rgb("#FFFFFF")

        grad_w = w * 2
        grad = Image.new("RGB", (grad_w, h), (0, 0, 0))
        px = grad.load()

        for x in range(grad_w):
            t = (math.sin((x / grad_w) * 2 * math.pi - math.pi / 2) + 1) / 2
            r = int(c1[0] + (c3[0] - c1[0]) * t)
            g = int(c1[1] + (c3[1] - c1[1]) * t)
            b = int(c1[2] + (c3[2] - c1[2]) * t)

            shine_intensity = max(0, math.sin((x / grad_w) * 2 * math.pi)) ** 4
            r = int(r + (c2[0] - r) * shine_intensity)
            g = int(g + (c2[1] - g) * shine_intensity)
            b = int(b + (c2[2] - b) * shine_intensity)

            for y in range(h):
                px[x, y] = (r, g, b)

        frames = []
        num_frames = 60
        for i in range(num_frames):
            t = i / num_frames
            offset = int(grad_w - (t * grad_w))
            if offset >= grad_w:
                offset = 0
            
            frame_grad = Image.new("RGB", (w, h), (0, 0, 0))
            crop_w = min(w, grad_w - offset)
            
            frame_grad.paste(grad.crop((offset, 0, offset + crop_w, h)), (0, 0))
            if crop_w < w:
                frame_grad.paste(grad.crop((0, 0, w - crop_w, h)), (crop_w, 0))

            frame_grad.putalpha(mask)
            rgba = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            rgba.alpha_composite(frame_grad.convert("RGBA"))
            frames.append(ImageTk.PhotoImage(rgba))

        self._status_anim_frames[text] = frames
        self.status_label.configure(image=frames[0])

    def _animate_status(self):
        if not getattr(self, '_status_anim_running', False) or self._is_closing:
            return
            
        text = getattr(self, '_status_text', '')
        frames = self._status_anim_frames.get(text)
        
        if frames:
            self._status_anim_index = (self._status_anim_index + 1) % len(frames)
            try:
                self.status_label.configure(image=frames[self._status_anim_index])
            except Exception:
                pass
            
        self._status_anim_id = self.window.after(30, self._animate_status)
    
    def _animate_progress(self):
        if self._is_closing:
            return

        if self._animation_id:
            try:
                self.window.after_cancel(self._animation_id)
            except Exception:
                pass
            self._animation_id = None

        current = self._current_progress
        target = self._target_progress

        if abs(current - target) <= 0.5:
            self._current_progress = target
            self.progress_var.set(int(target))
            self._draw_progress(target)
            return

        if current < target:
            diff = target - current
            step = max(0.5, diff / 8)
            new_value = min(current + step, target)
        else:
            diff = current - target
            step = max(0.5, diff / 8)
            new_value = max(current - step, target)

        self._current_progress = new_value
        self.progress_var.set(int(new_value))
        self._draw_progress(new_value)
        self._animation_id = self.window.after(16, self._animate_progress)
    
    def start(self):
        if not self.is_admin():
            self.run_as_admin()
            return

        threading.Thread(target=self.cleanup_old_internal_folders, daemon=True).start()

        self._update_check_done = False
        if self.auto_update_enabled:
            self._update_check_timer_id = self.window.after(
                self._update_check_timeout_ms, self._on_update_check_timeout
            )

        self._check_internet()
        self.window.mainloop()

    def _check_internet(self):
        self.update_status(tr('splash_check_connecting'), 10)
        def check():
            try:
                if self._is_winws_running():
                    self.after(0, self._check_for_update)
                    return

                req = urllib.request.Request("https://www.google.com/generate_204", headers={'User-Agent': 'Mozilla/5.0'})
                urllib.request.urlopen(req, timeout=3)
                
                if self.auto_update_enabled:
                    self.after(0, self._check_for_update)
                else:
                    self.after(200, lambda: self.update_status(tr('splash_starting_exe'), 100))
                    self.after(1000, self._launch_main_app)

            except Exception:
                self.after(0, lambda: self._show_no_internet_dialog())
        
        threading.Thread(target=check, daemon=True).start()

    def _is_winws_running(self):
        try:
            for proc in psutil.process_iter(['name']):
                try:
                    if proc.info['name'] and proc.info['name'].lower() == 'winws.exe':
                        return True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception as e:
            self._log("_is_winws_running", e)
        return False

    def _reset_dev_mode_flag(self):
        try:
            config_file = self.appdata_path / "config.json"
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                if data.get('dev_mode') is not False:
                    data['dev_mode'] = False
                    with open(config_file, 'w', encoding='utf-8') as f:
                        json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass
        
    def get_current_zapret_version(self):
        try:
            version_file = self.appdata_path / "zapret_core" / "version.txt"
            if version_file.exists():
                version = version_file.read_text(encoding='utf-8').strip()
                version = re.sub(r'[^\d\.a-z]', '', version.lower())
                return version
        except Exception as e:
            self._log("get_current_zapret_version", e)
        return "0.0"

    def _get_auto_update_lists_enabled(self) -> bool:
        try:
            config_file = self.appdata_path / "config.json"
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return bool(data.get('auto_update_lists_enabled', False))
        except Exception as e:
            self._log("_get_auto_update_lists_enabled", e)
        return False
    
    def _get_current_strategy(self):
        try:
            config_file = self.appdata_path / "config.json"
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    strategy = data.get('current_strategy')
                    if strategy and strategy != "null" and strategy.strip():
                        return strategy
        except Exception as e:
            self._log("_get_current_strategy", e)
        return None
    
    def _run_strategy_and_restart(self, strategy=None):
        try:
            if strategy is None:
                strategy = self._get_current_strategy()
                if not strategy:
                    strategy = "general (EXP).bat"
            
            zapret_dir = self.appdata_path / "zapret_core"
            strategy_path = zapret_dir / strategy
            
            if not strategy_path.exists():
                self._log("_run_strategy_and_restart", f"Strategy file not found: {strategy_path}")
                self._restart_splash_without_internet_check()
                return
            
            try:
                subprocess.Popen(
                    ["cmd.exe", "/c", str(strategy_path)],
                    cwd=str(zapret_dir),
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                self._log("_run_strategy_and_restart", f"Launched strategy: {strategy}")
            except Exception as e:
                self._log("_run_strategy_and_restart spawn", e)
            
            max_wait = 15
            waited = 0
            while waited < max_wait:
                if self._is_winws_running():
                    self._log("_run_strategy_and_restart", f"winws.exe up after {waited}s")
                    break
                time.sleep(0.5)
                waited += 0.5
            else:
                self._log("_run_strategy_and_restart", f"winws.exe did not start in {max_wait}s")
            
            self._restart_splash_without_internet_check()
            
        except Exception as e:
            self._log("_run_strategy_and_restart", e)
            self._restart_splash_without_internet_check()

    def _restart_splash_without_internet_check(self):
        try:
            if getattr(sys, 'frozen', False):
                exe_path = sys.executable
            else:
                exe_path = sys.argv[0]
            
            args = [exe_path, '--strategy-started']
            
            for arg in sys.argv[1:]:
                if arg not in ('--no-splash', '--from-splash', '--strategy-started'):
                    args.append(arg)
            
            subprocess.Popen(
                args,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
            )
            self.close()
        except Exception as e:
            self._log("_restart_splash_without_internet_check", e)

    def _show_no_internet_dialog(self):
        if self._update_check_timer_id:
            try:
                self.window.after_cancel(self._update_check_timer_id)
            except Exception:
                pass
            self._update_check_timer_id = None
        self._update_check_done = True

        strategy = self._get_current_strategy()
        
        if strategy:
            strategy_display = strategy.replace(".bat", "").replace("general", "").strip()
            if not strategy_display:
                strategy_display = tr('splash_no_internet_default_strategy')
        else:
            strategy_display = tr('splash_no_internet_default_strategy')
            strategy = "general (EXP).bat"
        
        text = tr('splash_no_internet_text').format(strategy=strategy_display)
        result = messagebox.askyesno(tr('error'), text)
        
        if result:
            self._run_strategy_and_restart(strategy)
        else:
            self._launch_main_app()

    def _download_file_with_fallback(self, url_type, dest_path, start_progress=0, end_progress=100):
        order = list(range(self.current_source_index, len(self._source_names))) + \
                list(range(0, self.current_source_index))

        last_error = None
        for attempt, i in enumerate(order):
            try:
                if attempt > 0:
                    source_name = self._get_source_name(i)
                    self.after(0, lambda n=source_name: self.update_status(
                        tr('splash_trying_source').format(source=n), start_progress))
                url = get_source(self._source_names[i]).get(url_type)
                result = self._download_with_progress(url, dest_path, start_progress, end_progress)
                if result:
                    self.current_source_index = i
                    return True
            except Exception as e:
                last_error = e
                continue
        raise Exception(f"Failed to download {url_type} from all sources: {last_error}")

    def _on_update_check_timeout(self):
        if self._update_check_done:
            return
        self._update_check_done = True
        self._update_check_timer_id = None
        self._update_cancel.set()

        try:
            self.update_status(tr('splash_update_check_failed'), 100)
        except Exception as e:
            self._log("_on_update_check_timeout status", e)

        def _launch_after_error():
            if self._is_closing:
                return
            self._launch_main_app()

        self.after(self._update_check_error_display_ms, _launch_after_error)

    def _fetch_update_control(self, source_index: int) -> bool:
        try:
            src = get_source(self._source_names[source_index])
            url = getattr(src, 'update_control_url', None)
            if not url:
                return True
            
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'Mozilla/5.0', 'Connection': 'close'}
            )
            with urllib.request.urlopen(req, timeout=3) as response:
                text = response.read().decode('utf-8', errors='ignore')
            
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                
                low = line.lower()
                for sep in ('=', ':', ' '):
                    if low.startswith('internal' + sep):
                        val = line.split(sep, 1)[1].strip().lower()
                        return val in ('1', 'true')
            
            return True
        
        except Exception as e:
            self._log("_fetch_update_control", e)
            return True

    def _fetch_text(self, url: str, timeout: float = 4.0) -> str:
        if self._update_cancel.is_set() or self._is_closing:
            raise RuntimeError("cancelled")
        req = urllib.request.Request(
            url, headers={'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read().decode('utf-8', errors='ignore').strip()

    def _fetch_build(self, source_index: int):
        url = get_source(self._source_names[source_index]).build_number_url
        text = self._fetch_text(url, timeout=4.0)
        latest_build = re.sub(r'[^\d]', '', text)
        if not latest_build:
            raise ValueError("empty build")
        return source_index, latest_build

    def _fetch_zapret(self, source_index: int):
        url = get_source(self._source_names[source_index]).zapret_version_url
        text = self._fetch_text(url, timeout=4.0)
        if not text:
            raise ValueError("empty zapret version")
        return source_index, text

    def _check_for_update(self):
        self.update_status(tr('splash_check_updates'), 30)

        def _finish_check():
            if self._update_check_done:
                return False
            self._update_check_done = True
            if self._update_check_timer_id:
                try:
                    self.window.after_cancel(self._update_check_timer_id)
                except Exception:
                    pass
                self._update_check_timer_id = None
            return True

        def check():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            order = list(range(self.current_source_index, len(self._source_names))) + \
                    list(range(0, self.current_source_index))

            winner_index = None
            latest_build = None

            try:
                with ThreadPoolExecutor(max_workers=min(3, max(1, len(order)))) as ex:
                    futures = {ex.submit(self._fetch_build, i): i for i in order}
                    results = {}
                    try:
                        for fut in as_completed(futures, timeout=6.0):
                            if self._update_check_done or self._is_closing or self._update_cancel.is_set():
                                return
                            try:
                                idx, build = fut.result()
                                results[idx] = build
                            except Exception as e:
                                self._log("_check_for_update build source", e)
                                continue
                    except Exception as e:
                        self._log("_check_for_update as_completed", e)

                    if self.current_source_index in results:
                        winner_index = self.current_source_index
                        latest_build = results[self.current_source_index]
                    elif results:
                        winner_index = next(iter(results))
                        latest_build = results[winner_index]
                    else:
                        winner_index = None
                        latest_build = None

                if winner_index is None:
                    if not _finish_check():
                        return
                    self.after(0, lambda: self.update_status(tr('splash_all_sources_failed'), 100))
                    self.after(1000, self._launch_main_app)
                    return

                self.current_source_index = winner_index
                need_launcher_update = compare_builds(self.current_build, latest_build)

                if self._update_check_done or self._is_closing or self._update_cancel.is_set():
                    return

                need_zapret_update, latest_zapret = self._check_zapret_core_update(winner_index)

                if not _finish_check():
                    return

                if need_launcher_update or need_zapret_update:
                    source_name = self._get_source_name(winner_index)
                    self.after(0, lambda: self.update_status(
                        tr('splash_trying_source').format(source=source_name), 40))

                if need_launcher_update:
                    self.after(0, lambda: self._start_update(latest_build))
                elif need_zapret_update:
                    self.after(0, lambda: self._start_zapret_update(latest_zapret))
                else:
                    self.after(0, lambda: self.update_status(tr('splash_starting_exe'), 100))
                    self.after(1000, self._launch_main_app)

            except Exception as e:
                self._log("_check_for_update outer", e)
                if not _finish_check():
                    return
                self.after(0, lambda: self.update_status(tr('splash_all_sources_failed'), 100))
                self.after(1000, self._launch_main_app)

        threading.Thread(target=check, daemon=True).start()

    def _check_zapret_core_update(self, source_index: int) -> tuple[bool, Optional[str]]:
        if self._update_check_done or self._is_closing or self._update_cancel.is_set():
            return False, None
        try:
            _, latest_version = self._fetch_zapret(source_index)
            current_version = self.get_current_zapret_version()
            need_update = compare_zapret_versions(current_version, latest_version)
            return need_update, latest_version
        except Exception as e:
            self._log(f"_check_zapret_core_update source={source_index}", e)
            return False, None

    def _start_zapret_update(self, new_version):
        try:
            version_text = f"v{new_version}" if new_version else tr('update_available')
        except Exception:
            version_text = tr('update_available')
        
        text = tr('splash_zapret_update_confirm').format(version=version_text)
        
        result = messagebox.askyesno(tr('update_title'), text)
        if not result:
            self.after(0, lambda: self.update_status(tr('splash_starting_exe'), 100))
            self.after(1000, self._launch_main_app)
            return
        
        self.after(0, lambda: self._update_zapret_core_only(new_version))

    def _start_update(self, new_build):
        def fetch_version():
            latest_version = None
            try:
                url = get_source(self._source_names[self.current_source_index]).launcher_version_url
                latest_version = self._fetch_text(url, timeout=4.0)
            except Exception as e:
                self._log("_start_update version fetch", e)
            if self._is_closing or self._update_cancel.is_set():
                return
            self.after(0, lambda: self._show_update_dialog(new_build, latest_version))

        threading.Thread(target=fetch_version, daemon=True).start()

    def _show_update_dialog(self, new_build, latest_version):
        source_name = self._get_source_name(self.current_source_index)

        if latest_version:
            version_text = f"v{latest_version} (build {new_build})"
        else:
            version_text = f"build {new_build}"

        text = tr('splash_update_confirm').format(version=version_text)

        result = messagebox.askyesno(tr('update_title'), text)
        if not result:
            self.after(0, lambda: self.update_status(tr('splash_starting_exe'), 100))
            self.after(1000, self._launch_main_app)
            return

        self.after(500, self._download_and_update)

    def _download_with_progress(self, url, dest_path, start_progress=0, end_progress=100):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36', 'Connection': 'close'})
            
            with urllib.request.urlopen(req, timeout=120) as response:
                total_size = int(response.headers.get('Content-Length', 0))
                downloaded = 0
                
                with open(dest_path, 'wb') as f:
                    chunk_size = 8192
                    last_update = 0
                    
                    while True:
                        chunk = response.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        
                        if total_size > 0:
                            progress = start_progress + int((downloaded / total_size) * (end_progress - start_progress))
                            progress = min(end_progress, max(start_progress, progress))
                            
                            now = time.time() * 1000
                            if now - last_update > 50:
                                last_update = now
                                if not self._is_closing:
                                    if progress > self._target_progress:
                                        self._target_progress = progress
                                    if self._animation_id is None:
                                        self._animate_progress()
            return True
        except Exception as e:
            self._log("_download_with_progress", e)
            return False
        
    def _update_zapret_core_only(self, new_version):
        self.update_status(tr('splash_updating_zapret'), 80)
        
        def update_zapret_thread():
            try:
                self._stop_zapret_processes()
                success = self._download_zapret_core()
                
                if success:
                    version_file = self.appdata_path / "zapret_core" / "version.txt"
                    version_file.write_text(new_version, encoding='utf-8')
                    
                    self.after(0, lambda: self.update_status(None, 100))
                    self.after(1000, self._launch_main_app)
                else:
                    self.after(0, lambda: self.update_status(tr('splash_update_error'), 100))
                    self.after(2000, self._launch_main_app)
                    
            except Exception as e:
                self._log("_update_zapret_core_only", e)
                self.after(0, lambda: self.update_status(tr('splash_update_error'), 100))
                self.after(2000, self._launch_main_app)
        
        threading.Thread(target=update_zapret_thread, daemon=True).start()
        
    def _download_zapret_core(self):
        temp_zip = None
        saved_custom_files = {}
        
        try:
            zapret_dir = self.appdata_path / "zapret_core"
            temp_zip = self.appdata_path / "zapret_core_temp.zip"
            
            self.update_status(tr('splash_downloading_zapret'), 80)
            success = self._download_file_with_fallback('zapret', temp_zip, 80, 88)
            
            if not success:
                raise Exception("Failed to download zapret_core.zip")
            
            self.update_status(tr('splash_extracting_zapret'), 88)
            
            self._stop_zapret_processes()
            time.sleep(1.5)
            
            auto_update_lists = self._get_auto_update_lists_enabled()
            PROTECTED_LISTS = {'list-custom.txt', 'ipset-white-user.txt'}

            lists_dir = zapret_dir / "lists"
            if lists_dir.exists():
                for file_path in lists_dir.iterdir():
                    if not file_path.is_file():
                        continue

                    if file_path.name in PROTECTED_LISTS:
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                saved_custom_files[file_path.name] = f.read()
                        except Exception as e:
                            self._log(f"save list {file_path.name}", e)

                    elif file_path.suffix == '.txt' and not auto_update_lists:
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                saved_custom_files[file_path.name] = f.read()
                        except Exception as e:
                            self._log(f"save list {file_path.name}", e)
            
            if zapret_dir.exists():
                version_file = zapret_dir / "version.txt"
                if version_file.exists():
                    version_file.unlink()
                
                bat_files_to_delete = [
                    "service.bat",
                    "general.bat",
                    "general (ALT).bat",
                    "general (ALT2).bat",
                    "general (ALT3).bat",
                    "general (ALT4).bat",
                    "general (ALT5).bat",
                    "general (ALT6).bat",
                    "general (ALT7).bat",
                    "general (ALT8).bat",
                    "general (ALT9).bat",
                    "general (ALT10).bat",
                    "general (ALT11).bat",
                    "general (ALT12).bat",
                    "general (ALT13).bat",
                    "general (EXP).bat",
                    "general (FAKE TLS AUTO).bat",
                    "general (FAKE TLS AUTO ALT2).bat",
                    "general (FAKE TLS AUTO ALT3).bat",
                    "general (SIMPLE FAKE).bat",
                    "general (SIMPLE FAKE ALT).bat",
                    "general (SIMPLE FAKE ALT2).bat"
                ]
                
                for bat_file in bat_files_to_delete:
                    bat_path = zapret_dir / bat_file
                    if bat_path.exists():
                        bat_path.unlink()
                
                if lists_dir.exists():
                    for file in lists_dir.iterdir():
                        if file.is_file():
                            if file.name not in PROTECTED_LISTS:
                                file.unlink()
                
                utils_dir = zapret_dir / "utils"
                if utils_dir.exists():
                    shutil.rmtree(utils_dir)
                
                bin_dir = zapret_dir / "bin"
                if bin_dir.exists():
                    shutil.rmtree(bin_dir)
            
            with zipfile.ZipFile(temp_zip, 'r') as zf:
                temp_extract = tempfile.mkdtemp()
                zf.extractall(temp_extract)
                
                extracted_core = Path(temp_extract) / "zapret_core"
                if not extracted_core.exists():
                    extracted_core = Path(temp_extract)
                
                for item in extracted_core.iterdir():
                    dest = zapret_dir / item.name
                    
                    if item.is_dir() and item.name == "lists":
                        lists_dest = dest
                        lists_dest.mkdir(parents=True, exist_ok=True)
                            
                        for file_in_archive in item.iterdir():
                            if file_in_archive.is_file():
                                if file_in_archive.name not in PROTECTED_LISTS:
                                    dest_file = lists_dest / file_in_archive.name
                                    shutil.copy2(file_in_archive, dest_file)
                    
                    elif item.is_dir():
                        if dest.exists():
                            shutil.rmtree(dest)
                        shutil.copytree(item, dest)
                    else:
                        shutil.copy2(item, dest)
                
                shutil.rmtree(temp_extract)
            
            if saved_custom_files:
                lists_dest = zapret_dir / "lists"
                lists_dest.mkdir(parents=True, exist_ok=True)
                    
                for filename, content in saved_custom_files.items():
                    dest_file = lists_dest / filename
                    with open(dest_file, 'w', encoding='utf-8') as f:
                        f.write(content)
            
            if temp_zip.exists():
                temp_zip.unlink()
            
            self.update_status(None, 98)
            return True
            
        except Exception as e:
            self._log("_download_zapret_core", e)
            return False
        finally:
            if temp_zip and temp_zip.exists():
                try:
                    temp_zip.unlink()
                except:
                    pass

    def _download_and_update(self):
        def update_worker():
            temp_exe = None
            temp_zip = None
            update_script = None
            need_internal = True
            
            try:
                source_name = self._get_source_name(self.current_source_index)
                self.after(0, lambda: self.update_status(
                    tr('splash_using_source').format(source=source_name), 50))
                
                current_exe = Path(sys.executable)
                temp_exe = current_exe.parent / f"{current_exe.stem}_new.exe"
                temp_zip = current_exe.parent / "_internal_temp.zip"
                update_script = current_exe.parent / "update_temp.bat"
                
                self.after(0, lambda: self.update_status(tr('splash_downloading_exe'), 0))
                exe_success = self._download_file_with_fallback('exe', temp_exe, 0, 30)

                if not exe_success:
                    raise Exception("Failed to download exe file")

                safe, message = is_safe_to_install(str(temp_exe))

                if not safe:
                    self.after(0, lambda: self.update_status(tr('splash_update_blocked'), 100))
                    self.after(0, lambda: messagebox.showerror(
                        tr('update_title'),
                        f"{tr('update_blocked')}\n{message}"
                    ))
                    try:
                        temp_exe.unlink()
                    except Exception as e:
                        self._log("unlink temp_exe (unsafe)", e)
                    self.after(3000, self._launch_main_app)
                    return

                need_internal = self._fetch_update_control(self.current_source_index)
                self._log("_download_and_update", f"need_internal={need_internal}")
                self._reset_dev_mode_flag()

                if need_internal:
                    self.after(0, lambda: self.update_status(tr('splash_downloading_zip'), 30))
                    if not self._download_file_with_fallback('zip', temp_zip, 30, 60):
                        raise Exception("Failed to download zip file")
                else:
                    self.after(0, lambda: self.update_status(tr('splash_downloading_zip'), 60))
                
                self.after(0, lambda: self.update_status(tr('splash_install_update'), 90))
                self._stop_zapret_processes()
                time.sleep(2)
                
                if need_internal:
                    bat_content = f'''@echo off
                    setlocal enableextensions
                    set "source_exe={temp_exe}"
                    set "target_exe={current_exe}"
                    set "temp_zip={temp_zip}"
                    set "target_dir={current_exe.parent}"
                    set "internal_dir={current_exe.parent}\\_internal"
                    set "old_internal={current_exe.parent}\\_internal_old_%RANDOM%"

                    :wait_exe
                    2>nul (>>"%target_exe%" call ) && (
                        timeout /t 1 /nobreak > nul
                        goto wait_exe
                    )

                    :retry_copy
                    copy /y /b "%source_exe%" "%target_exe%" > nul 2>&1
                    if errorlevel 1 (
                        timeout /t 1 /nobreak > nul
                        goto retry_copy
                    )

                    :retry_move
                    if exist "%internal_dir%" (
                        move "%internal_dir%" "%old_internal%" > nul 2>&1
                        if errorlevel 1 (
                            timeout /t 1 /nobreak > nul
                            goto retry_move
                        )
                    )

                    if exist "%temp_zip%" (
                        tar -xf "%temp_zip%" -C "%target_dir%" 2>nul
                    )

                    if not exist "%internal_dir%" (
                        mkdir "%internal_dir%" >nul 2>&1
                        for /d %%D in ("%target_dir%\\*") do (
                            if /I not "%%~nxD"=="_internal" if /I not "%%~nxD"=="_internal_old_*" (
                                robocopy "%%D" "%internal_dir%\\%%~nxD" /E /MOVE /NFL /NDL /NJH /NJS /NC /NS > nul
                            )
                        )
                    )

                    start "" /b cmd /c "timeout /t 2 /nobreak > nul & rmdir /s /q "%old_internal%" 2>nul & del /f /q "%source_exe%" 2>nul & del /f /q "%temp_zip%" 2>nul & del /f /q "%~f0" 2>nul"
                    start "" "%target_exe%"
                    exit
                    '''
                else:
                    bat_content = f'''@echo off
                    setlocal enableextensions
                    set "source_exe={temp_exe}"
                    set "target_exe={current_exe}"

                    :wait_exe
                    2>nul (>>"%target_exe%" call ) && (
                        timeout /t 1 /nobreak > nul
                        goto wait_exe
                    )

                    :retry_copy
                    copy /y /b "%source_exe%" "%target_exe%" > nul 2>&1
                    if errorlevel 1 (
                        timeout /t 1 /nobreak > nul
                        goto retry_copy
                    )

                    start "" /b cmd /c "timeout /t 2 /nobreak > nul & del /f /q "%source_exe%" 2>nul & del /f /q "%~f0" 2>nul"
                    start "" "%target_exe%"
                    exit
                    '''
                
                with open(update_script, 'w', encoding='utf-8') as f:
                    f.write(bat_content)
                
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags = subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = subprocess.SW_HIDE
                
                subprocess.Popen(
                    ['cmd.exe', '/c', str(update_script)],
                    startupinfo=startupinfo,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                
                self.after(100, self.close)
                sys.exit(0)
                
            except Exception as e:
                self._log("_download_and_update", e)
                self.after(0, lambda: self.update_status(tr('splash_update_error'), 100))
                self.after(2000, self._launch_main_app)
                
                for f in (temp_exe, temp_zip, update_script):
                    if f and f.exists():
                        try:
                            f.unlink()
                        except Exception:
                            pass
        
        threading.Thread(target=update_worker, daemon=True).start()
    
    def _stop_zapret_processes(self):
        try:
            subprocess.run(['taskkill', '/F', '/IM', 'winws.exe'], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            subprocess.run(['sc', 'stop', 'WinDivert'], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            time.sleep(1)
        except Exception as e:
            self._log("_stop_zapret_processes", e)

    def cleanup_old_internal_folders(self):
        try:
            appdata_path = APPDATA_DIR
            if not appdata_path.exists():
                return
            
            for item in appdata_path.iterdir():
                if item.is_dir() and item.name.startswith('_internal_old_'):
                    for root, files in os.walk(item):
                        for file in files:
                            try:
                                file_path = Path(root) / file
                                os.chmod(file_path, 0o666)
                            except:
                                pass
                    
                    try:
                        shutil.rmtree(item)
                    except PermissionError:
                        try:
                            new_name = item.parent / f"_internal_old_del_{int(time.time())}"
                            item.rename(new_name)
                            shutil.rmtree(new_name, ignore_errors=True)
                        except:
                            pass
                    except Exception:
                        pass
        except Exception as e:
            self._log("cleanup_old_internal_folders", e)

    def _launch_main_app(self):
        if self._is_closing or self._launched:
            return
        self._launched = True
        
        zapret_dir = self.appdata_path / "zapret_core"
        if not zapret_dir.exists() or not (zapret_dir / "bin" / "winws.exe").exists():
            self.update_status(tr('splash_downloading_zapret'), 50)
            self._download_zapret_core()
        
        self.update_status(tr('splash_starting_exe'), 100)
        time.sleep(0.5)
        self.close()
        
        try:
            if getattr(sys, 'frozen', False):
                exe_path = sys.executable
            else:
                exe_path = sys.argv[0]
            
            subprocess.Popen([exe_path, '--no-splash', '--from-splash'], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
        except Exception as e:
            self._log("_launch_main_app", e)
    
    def close(self):
        self._update_cancel.set()
        self._status_anim_running = False
        if getattr(self, '_status_anim_id', None):
            try:
                self.window.after_cancel(self._status_anim_id)
            except Exception:
                pass
            self._status_anim_id = None

        if self._animation_id:
            try:
                self.window.after_cancel(self._animation_id)
            except Exception as e:
                self._log("close after_cancel", e)
            self._animation_id = None

        if self._update_check_timer_id:
            try:
                self.window.after_cancel(self._update_check_timer_id)
            except Exception:
                pass
            self._update_check_timer_id = None
        
        self._is_closing = True
        try:
            self.window.destroy()
        except Exception as e:
            self._log("close destroy", e)
