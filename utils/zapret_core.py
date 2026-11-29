# Zapret Launcher - Bypass restrictions
# Copyright (C) 2026 avaxngard corp
#
# This is free software: you can redistribute it and/or modify it
# under the terms of the GNU GPL v3 or any later version.
#
# Distributed WITHOUT ANY WARRANTY.

import hashlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import ctypes
import psutil
from utils.messagebox import messagebox
from config import ZAPRET_CORE_DIR
from utils.languages import tr

try:
    from gui.page.lists_page import check_zapret_folder as _gui_check_zapret_folder
except Exception:
    _gui_check_zapret_folder = None

# ---------------------------------------------------------------------------
# Second-echelon blacklist (applied AFTER variable resolution and splitting).
# ---------------------------------------------------------------------------
DANGEROUS_PATTERNS = [re.compile(p, re.IGNORECASE) for p in [
    r"\bdel\b", r"\berase\b", r"\brmdir\b", r"\brd\s+/s\b", r"\bformat\b", r"\bdiskpart\b",
    r"\bcipher\b", r"\bwbadmin\b", r"\bvssadmin\b", r"\bfsutil\b",
    r"\breg\s+add\b", r"\breg\s+delete\b", r"\breg\s+import\b", r"\bregedit\b",
    r"\breg\s+save\b", r"\breg\s+export\b", r"\breg\s+load\b", r"\breg\s+unload\b",
    r"\bregini\b",
    r"\bschtasks\b", r"\bsc\s+create\b", r"\bsc\s+delete\b", r"\bsc\s+stop\b",
    r"\bsc\s+start\b", r"\bsc\s+config\b", r"\bsecedit\b", r"\bauditpol\b", r"\bbcdedit\b",
    r"\bcertutil\b", r"\bbitsadmin\b", r"\bcurl\b", r"\bwget\b",
    r"\bmshta\b", r"\brundll32\b", r"\bregsvr32\b", r"\besentutl\b",
    r"\bexpand\b", r"\bextrac32\b", r"\bmakecab\b", r"\bforfiles\b",
    r"\bpcalua\b", r"\bwscript\b", r"\bcscript\b", r"\brpcping\b", r"\breplace\b",
    r"\bdesktopimgdownldr\b", r"\bfinger\b",
    r"\binstallutil\b", r"\bmsbuild\b", r"\bregasm\b", r"\bregsvcs\b",
    r"\bcmstp\b", r"\bpresentationhost\b", r"\bmsxsl\b", r"\bsyncappvpublishingserver\b",
    r"\bcsc\b", r"\bjsc\b", r"\bvbc\b",
    r"\bnet\s+user\b", r"\bnet\s+localgroup\b", r"\bnet\s+start\b", r"\bnet\s+stop\b",
    r"\bnet\s+share\b", r"\bnetsh\b", r"\btasklist\b", r"\btaskkill\b",
    r"\bwhoami\b", r"\bsysteminfo\b", r"\bcmdkey\b", r"\bqwinsta\b",
    r"\bshutdown\b", r"\blogoff\b", r"\brestart\b", r"\bpowercfg\b",
    r"\btakeown\b", r"\bicacls\b", r"\bcacls\b", r"\bwmic\b", r"\battrib\b", r"\bfltmc\b",
    r"\bwinrs\b", r"\bpsexec\b", r"\bwmic\s+process\s+call\b",
    r"%0",
    r"\bstart\s+cmd\b",
    r"\bcmd\s+/c\s+start\b",
    r"\binvoke-webrequest\b", r"\bdownloadstring\b", r"\bdownloadfile\b",
    r"\biex\b", r"\bencodedcommand\b", r"\bfrombase64string\b",
    r"\bremove-item\b", r"\bri\b", r"\bdel\b",
    r"\bnew-itemproperty\b", r"\bset-itemproperty\b", r"\bni\b", r"\bsp\b",
    r"\bnew-item\b", r"\bset-item\b",
    r"\bout-file\b", r"\badd-content\b", r"\bset-content\b",
    r"\bget-credential\b", r"\bconvertto-securestring\b",
    r"\bwsl\b", r"\bbash\b"
]]

VAR_TOKEN = re.compile(r"%([^%]+)%|!([^!]+)!")
LINE_CONT = re.compile(r"\^\r?\n")
SEPARATORS = re.compile(r"&&|\|\||[&|]")

MAX_CALL_DEPTH = 8
MAX_FILE_BYTES = 64 * 1024

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

class StrategyValidationError(Exception):
    pass

class ZapretCore:
    def __init__(self, parent):
        self.parent = parent
        self.zapret_dir = Path(ZAPRET_CORE_DIR)
        self.bin_dir = self.zapret_dir / "bin"
        self.lists_dir = self.zapret_dir / "lists"
        self.utils_dir = self.zapret_dir / "utils"
        self.current_process: Optional[subprocess.Popen] = None
        self.game_filter_enabled = False
        self.ipset_filter_mode = "none"
        self.available_strategies: List[str] = []
        self._validated_hash: Dict[Path, str] = {}
        self.ensure_resources()
        self.load_strategies()

    def log_event(self, event_type: str, message: str, mode_name: str = None):
        if hasattr(self, "parent") and hasattr(self.parent, "log_event"):
            try:
                self.parent.log_event(event_type, message, mode_name)
            except Exception:
                pass

    def get_resource_path(self, relative_path):
        exe_dir = Path(sys.executable).parent
        local_path = exe_dir / relative_path

        if getattr(sys, "frozen", False):
            if hasattr(sys, "_MEIPASS"):
                bundled = Path(sys._MEIPASS) / relative_path
                if bundled.exists():
                    return bundled
            if local_path.exists():
                return local_path
            return Path(sys._MEIPASS) / relative_path

        if local_path.exists():
            return local_path
        return Path(__file__).parent / relative_path

    def ensure_resources(self):
        required_version = self.get_resource_core_version()

        if required_version == "0.0":
            messagebox.showerror(
                tr("error"),
                f"{tr('error_version_missing')}\n{tr('reinstall_launcher')}",
            )
            sys.exit(1)

        version_file = self.zapret_dir / "version.txt"

        if version_file.exists():
            current_version = version_file.read_text(encoding="utf-8").strip()
            if current_version == required_version and self.bin_dir.exists():
                return

        self._copy_zapret_core_from_resources()

    def _copy_zapret_core_from_resources(self):
        try:
            source_dir = self.get_resource_path("zapret_core")

            if self.zapret_dir.exists():
                shutil.rmtree(self.zapret_dir)

            self.zapret_dir.mkdir(parents=True, exist_ok=True)

            for item in source_dir.iterdir():
                dest_item = self.zapret_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest_item)
                else:
                    shutil.copy2(item, dest_item)

            version_file = self.zapret_dir / "version.txt"
            if not version_file.exists():
                required_version = self.get_resource_core_version()
                version_file.write_text(required_version, encoding="utf-8")

        except Exception as e:
            messagebox.showerror("Error", f"Failed to install zapret_core:\n{e}")
            sys.exit(1)

    def get_resource_core_version(self):
        resource_version_file = self.get_resource_path("zapret_core/version.txt")
        if resource_version_file.exists():
            try:
                return resource_version_file.read_text(encoding="utf-8").strip()
            except Exception as e:
                self.log_event("info", f"get_resource_core_version: {e}")
        return "0.0"

    def load_strategies(self):
        if not self.zapret_dir.exists():
            return
        self.available_strategies = sorted(
            p.name for p in self.zapret_dir.glob("general*.bat")
        )

    def get_strategy_display_name(self, filename: str) -> str:
        name = filename.replace(".bat", "").replace("general", "").strip()
        if not name:
            return "general"
        if name.startswith("(") and name.endswith(")"):
            name = name[1:-1].strip()
        name = re.sub(r"([A-Za-z]+)(\d+)", r"\1 \2", name)
        return name

    def _ensure_windivert(self):
        flags = subprocess.CREATE_NO_WINDOW

        query = subprocess.run(
            ["sc", "query", "WinDivert"],
            capture_output=True, text=True, creationflags=flags,
        )
        if "RUNNING" in query.stdout:
            return

        subprocess.run(["sc", "stop", "WinDivert"],
                       capture_output=True, creationflags=flags)

        deadline = time.time() + 2.0
        while time.time() < deadline:
            q = subprocess.run(
                ["sc", "query", "WinDivert"],
                capture_output=True, text=True, creationflags=flags,
            )
            if "STOPPED" in q.stdout or "FAILED" in q.stdout:
                break
            time.sleep(0.1)

        subprocess.run(["sc", "start", "WinDivert"],
                       capture_output=True, creationflags=flags)

    def is_winws_running(self) -> bool:
        if self.current_process is not None and self.current_process.poll() is None:
            try:
                if self.current_process.name().lower() == "cmd.exe":
                    pass
            except Exception:
                pass
        return any(
            p.info.get("name") and p.info["name"].lower() == "winws.exe"
            for p in psutil.process_iter(["name"])
        )

    def _read_script_strict(self, path: Path) -> str:
        if not path.is_file():
            raise StrategyValidationError(f"not a file: {path.name}")
        size = path.stat().st_size
        if size == 0:
            raise StrategyValidationError(f"empty file: {path.name}")
        if size > MAX_FILE_BYTES:
            raise StrategyValidationError(f"file too large: {path.name}")
        raw = path.read_bytes()
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise StrategyValidationError(
                f"non-UTF-8 bytes in {path.name}: {e}"
            )

    @staticmethod
    def _normalize(text: str) -> str:
        return LINE_CONT.sub("", text)

    @staticmethod
    def _split_commands(line: str) -> List[str]:
        parts = SEPARATORS.split(line)
        return [p.strip() for p in parts if p.strip()]

    def _collect_set_vars(self, text: str, table: Dict[str, str]):
        for raw_line in self._normalize(text).splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low = line.lower()
            if not low.startswith("set"):
                continue
            rest = line[3:].lstrip()
            if rest.startswith('"') and rest.endswith('"') and len(rest) >= 2:
                rest = rest[1:-1]
            if "=" not in rest:
                continue
            name, value = rest.split("=", 1)
            name = name.strip()
            if not name:
                continue
            table[name.upper()] = value

    def _resolve_known(self, text: str, table: Dict[str, str]) -> str:
        def _sub(m: re.Match) -> str:
            name = (m.group(1) or m.group(2) or "").strip()
            val = table.get(name.upper())
            return val if val is not None else m.group(0)
        
        prev = None
        out = text
        while prev != out:
            prev = out
            out = VAR_TOKEN.sub(_sub, out)
        return out

    def _allowed_patterns(self) -> List[re.Pattern]:
        bin_dir = re.escape(str(self.bin_dir).rstrip("\\/"))
        lists_dir = re.escape(str(self.lists_dir).rstrip("\\/"))
        zapret_dir = re.escape(str(self.zapret_dir).rstrip("\\/"))

        pats = [
            r"^@echo off\s*$",
            r"^chcp 65001 > nul\s*$",
            r"^::.*$",
            r'^cd /d "%~dp0"\s*$',
            r'^cd /d %~dp0\s*$',
            rf'^cd /d "{zapret_dir}"\s*$',
            rf'^cd /d {zapret_dir}\s*$',
            rf'^cd /d "{bin_dir}"\s*$',
            rf'^cd /d {bin_dir}\s*$',
            rf'^cd /d "{lists_dir}"\s*$',
            rf'^cd /d {lists_dir}\s*$',
            r'^cd /d %BIN%\s*$',
            r'^cd /d "%BIN%"\s*$',
            r'^cd /d %~dp0bin\\?\s*$',
            r'^cd /d "%~dp0bin\\?"\s*$',
            r'^set "BIN=%~dp0bin\\"\s*$',
            r'^set "LISTS=%~dp0lists\\"\s*$',
            r"^call service\.bat "
            r"(status_zapret|load_game_filter|load_user_lists)\s*$",
            r'^call load_[A-Za-z0-9_\-]+\.bat\s*$',
            r"^echo:\s*$",
            r"^echo\s+.*$",
            r"^exit\s*$",
            r"^rem\s+.*$",
            r'^powershell -Command "Start-Process -WindowStyle Hidden '
            r'-FilePath \'%~dp0bin\\winws\.exe\' '
            r'-ArgumentList \'.*\'"\s*$',
            r'^start "" "%~dp0bin\\winws\.exe" .*$',
            rf'^powershell -Command "Start-Process -WindowStyle Hidden '
            rf'-FilePath \'{bin_dir}[\\/]winws\.exe\' '
            rf'-ArgumentList \'.*\'"\s*$',
            rf'^start "" "{bin_dir}[\\/]winws\.exe" .*$'
        ]
        return [re.compile(p, re.IGNORECASE) for p in pats]

    def _validate_file(self, path: Path, visited: Set[Path], depth: int):
        if depth > MAX_CALL_DEPTH:
            raise StrategyValidationError("call chain too deep")

        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            raise StrategyValidationError(f"missing file: {path}")

        try:
            resolved.relative_to(self.zapret_dir.resolve())
        except ValueError:
            raise StrategyValidationError(
                f"file outside zapret_dir: {resolved}"
            )

        if resolved in visited:
            return
        visited.add(resolved)

        text = self._read_script_strict(resolved)
        norm = self._normalize(text)

        if "winws.exe" not in text.lower() and depth == 0:
            raise StrategyValidationError("strategy does not reference winws.exe")

        table: Dict[str, str] = {}
        self._collect_set_vars(norm, table)

        calls: List[str] = []
        allow = self._allowed_patterns()

        for raw_line in norm.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low = line.lower()

            if low.startswith("rem ") or low == "rem":
                segments = self._split_commands(line)
                for seg in segments[1:]:
                    if not any(p.match(seg) for p in allow):
                        raise StrategyValidationError(
                            f"invalid command after rem: {seg[:40]}"
                        )
                continue
            if low.startswith("::") and not low.startswith(":::"):
                if SEPARATORS.search(line):
                    raise StrategyValidationError(
                        "comment line contains a command separator"
                    )
                continue

            segments = self._split_commands(line)
            for seg in segments:
                seg_low = seg.lower()

                if seg_low.startswith("call "):
                    target = seg[5:].strip()
                    if target.startswith(":"):
                        raise StrategyValidationError(
                            "call :label is not allowed"
                        )
                    if target.lower() in (
                        "service.bat",
                        "load_game_filter.bat",
                        "load_user_lists.bat",
                    ) or target.lower().startswith("load_"):
                        calls.append(target)

                def _partial_resolve(txt: str) -> str:
                    for name in ("BIN", "LISTS"):
                        if name in table:
                            txt = re.sub(
                                rf"%{name}%", 
                                lambda m, v=table[name]: v,
                                txt, 
                                flags=re.IGNORECASE
                            )
                    return txt

                resolved_seg = _partial_resolve(seg)

                if not any(p.match(resolved_seg) for p in allow):
                    raise StrategyValidationError(f"command not in allowlist")

        for target in calls:
            target_path = (self.zapret_dir / target).resolve()
            if target_path.is_file():
                try:
                    sub_text = self._read_script_strict(target_path)
                    self._collect_set_vars(self._normalize(sub_text), table)
                except StrategyValidationError:
                    pass

        for target in calls:
            target_path = (self.zapret_dir / target).resolve()
            self._validate_file(target_path, visited, depth + 1)

        resolved_text = self._resolve_known(norm, table)

        for pattern in DANGEROUS_PATTERNS:
            if pattern.search(resolved_text):
                raise StrategyValidationError(
                    f"prohibited token: {pattern.pattern}"
                )

        self._validated_hash[resolved] = _sha256(resolved)

    def run_strategy(self, strategy_name: str) -> Tuple[bool, str]:
        if not is_admin():
            return False, tr("error_admin_required")

        if _gui_check_zapret_folder is not None:
            try:
                if not _gui_check_zapret_folder():
                    return False, tr("error_zapret_folder")
            except Exception:
                pass

        strategy_path = self.zapret_dir / strategy_name
        if not strategy_path.exists():
            return False, f"{tr('error_strategy_not_found')} {strategy_name}"

        winws_path = self.bin_dir / "winws.exe"
        if not winws_path.exists():
            return False, tr("error_winws_missing")

        self._validated_hash.clear()
        try:
            self._validate_file(strategy_path, set(), 0)
        except StrategyValidationError:
            return False, tr('error_strategy_dangerous_command')

        try:
            for src, expected in self._validated_hash.items():
                if not src.exists():
                    return False, f"File disappeared: {src.name}"
                if _sha256(src) != expected:
                    return False, f"File changed after validation: {src.name}"
        except Exception as e:
            return False, f"Hash verification failed: {e}"

        try:
            self.current_process = subprocess.Popen(
                ["cmd.exe", "/d", "/c", str(strategy_path)],
                cwd=str(self.zapret_dir),
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore"
            )

            winws_started = False
            deadline = time.time() + 5.0
            while time.time() < deadline:
                if self.is_winws_running():
                    winws_started = True
                    break
                time.sleep(0.1)

            if not winws_started:
                return False, self._diagnose_winws_failure()

            time.sleep(0.5)
            if not self.is_winws_running():
                return False, self._diagnose_winws_failure()

            return True, (
                f"{tr('status_strategy_started')} "
                f"{self.get_strategy_display_name(strategy_name)}"
            )
        except Exception as e:
            self.log_event("info", f"Error starting strategy {strategy_name}: {e}")
            return False, f"{tr('error_startup')} {e}"

    def stop_current_strategy(self):
        if self.current_process:
            self.current_process.terminate()
            try:
                self.current_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.current_process.kill()
            self.current_process = None

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if proc.info["name"] and proc.info["name"].lower() == "winws.exe":
                    proc.terminate()
                    proc.wait(timeout=2)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.TimeoutExpired):
                pass

    def _diagnose_winws_failure(self) -> str:
        reasons: List[str] = []

        if self.current_process is not None:
            rc = self.current_process.poll()
            if rc is not None:
                reasons.append(f"cmd.exe exits with code {rc}")
                try:
                    out, _ = self.current_process.communicate(timeout=1)
                    out = (out or "").strip()
                    if out:
                        tail = "\n".join(out.splitlines()[-5:])
                except Exception:
                    pass
            else:
                reasons.append("cmd.exe is still running, but winws.exe has not appeared")

        winws_path = self.bin_dir / "winws.exe"
        if not winws_path.exists():
            reasons.append(f"winws.exe is missing: {winws_path}")

        try:
            q = subprocess.run(
                ["sc", "query", "WinDivert"],
                capture_output=True, text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=3,
            )
            if "RUNNING" not in q.stdout:
                state_line = next(
                    (l.strip() for l in q.stdout.splitlines() if "STATE" in l.upper()),
                    "unknown"
                )
                reasons.append(f"WinDivert service is not RUNNING ({state_line})")
        except Exception as e:
            reasons.append(f"Failed to verify WinDivert: {e}")

        if not is_admin():
            reasons.append("No administrator rights")

        for log_name in ("winws.log", "windivert.log"):
            log_path = self.bin_dir / log_name
            if log_path.exists():
                try:
                    tail = "\n".join(
                        log_path.read_text(encoding="utf-8", errors="ignore")
                        .splitlines()[-5:]
                    )
                    if tail.strip():
                        reasons.append(f"{log_name}: {tail}")
                except Exception:
                    pass
                break

        if not reasons:
            return tr("error_winws_not_found")
        return "\n".join(reasons)

    def run_service_command(self, command: str) -> Tuple[bool, str]:
        if command == "game_filter":
            return self._toggle_game_filter()
        if command == "ipset_filter":
            return self._toggle_ipset_filter()
        return False, f"{tr('error_unknown_command')} {command}"

    def _read_game_filter_mode(self) -> str:
        filter_file = self.utils_dir / "game_filter.enabled"
        if not filter_file.exists():
            return "disabled"
        try:
            for line in filter_file.read_text(encoding="utf-8").splitlines():
                if line.lower().startswith("mode="):
                    mode = line.split("=", 1)[1].strip().lower()
                    if mode in ("disabled", "all", "tcp", "udp"):
                        return mode
        except Exception as e:
            self.log_event("info", f"_read_game_filter_mode: {e}")
        return "disabled"

    def _write_game_filter_mode(self, mode: str):
        filter_file = self.utils_dir / "game_filter.enabled"
        filter_file.parent.mkdir(parents=True, exist_ok=True)

        tcp_range = "1024-65535"
        udp_range = "1024-65535"

        if filter_file.exists():
            try:
                for line in filter_file.read_text(encoding="utf-8").splitlines():
                    low = line.lower().strip()
                    if low.startswith("tcp="):
                        val = line.split("=", 1)[1].strip()
                        if val:
                            tcp_range = val
                    elif low.startswith("udp="):
                        val = line.split("=", 1)[1].strip()
                        if val:
                            udp_range = val
            except Exception as e:
                self.log_event("info", f"_write_game_filter_mode: {e}")

        content = f"mode={mode}\ntcp={tcp_range}\nudp={udp_range}\n"
        filter_file.write_text(content, encoding="utf-8")

    def _toggle_game_filter(self) -> Tuple[bool, str]:
        try:
            current = self._read_game_filter_mode()
            cycle = ["disabled", "all", "tcp", "udp"]
            next_mode = cycle[(cycle.index(current) + 1) % 4]
            self._write_game_filter_mode(next_mode)
            self.game_filter_enabled = (next_mode != "disabled")
            return True, f"Game Filter: {next_mode}\n{tr('restart_zapret')}"
        except Exception as e:
            return False, f"Game Filter error: {e}"

    def _read_ipset_state(self) -> str:
        list_file = self.lists_dir / "ipset-all.txt"
        if not list_file.exists():
            return "any"
        try:
            content = list_file.read_text(encoding="utf-8", errors="ignore").strip()
            if not content:
                return "any"
            if "203.0.113.113/32" in content:
                return "none"
            return "loaded"
        except Exception as e:
            self.log_event("info", f"_read_ipset_state: {e}")
            return "any"

    def _apply_ipset_mode(self, mode: str):
        list_file = self.lists_dir / "ipset-all.txt"
        backup_file = self.lists_dir / "ipset-all.txt.backup"

        if mode == "none":
            if list_file.exists():
                if backup_file.exists():
                    backup_file.unlink()
                list_file.rename(backup_file)
            list_file.write_text("203.0.113.113/32\n", encoding="utf-8")
        elif mode == "any":
            list_file.write_text("", encoding="utf-8")
        elif mode == "loaded":
            if not backup_file.exists():
                raise FileNotFoundError("No .backup to restore")
            if list_file.exists():
                list_file.unlink()
            backup_file.rename(list_file)

    def _toggle_ipset_filter(self) -> Tuple[bool, str]:
        try:
            current = self._read_ipset_state()
            cycle = ["loaded", "none", "any"]
            next_mode = cycle[(cycle.index(current) + 1) % 3]
            self._apply_ipset_mode(next_mode)
            self.ipset_filter_mode = next_mode
            return True, f"IPSet Filter: {next_mode}\n{tr('restart_zapret')}"
        except FileNotFoundError:
            return False, "No backup to restore. Update list first"
        except Exception as e:
            return False, f"IPSet error: {e}"
