import os
import sys
import glob
import time
import socket
import platform
import winreg
import subprocess
import ctypes
from ctypes import wintypes
import customtkinter as ctk
import psutil
from tkinter import messagebox, filedialog

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def enable_debug_privilege():
    try:
        advapi32 = ctypes.windll.advapi32
        kernel32 = ctypes.windll.kernel32
        TOKEN_ADJUST_PRIVILEGES = 32
        TOKEN_QUERY = 8
        SE_PRIVILEGE_ENABLED = 2

        class LUID(ctypes.Structure):
            _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

        class LUID_AND_ATTRIBUTES(ctypes.Structure):
            _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]

        class TOKEN_PRIVILEGES(ctypes.Structure):
            _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]

        hToken = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(),
            TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
            ctypes.byref(hToken),
        ):
            return False

        luid = LUID()
        if not advapi32.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(luid)):
            kernel32.CloseHandle(hToken)
            return False

        tp = TOKEN_PRIVILEGES()
        tp.PrivilegeCount = 1
        tp.Privileges[0].Luid = luid
        tp.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED

        result = advapi32.AdjustTokenPrivileges(
            hToken, False, ctypes.byref(tp), ctypes.sizeof(tp), None, None
        )
        kernel32.CloseHandle(hToken)
        return bool(result)
    except Exception:
        return False

def force_kill_pid(pid):
    PROCESS_TERMINATE = 1
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return (False, f"OpenProcess failed (Error {ctypes.GetLastError()})")
    success = kernel32.TerminateProcess(handle, 1)
    err = ctypes.GetLastError()
    kernel32.CloseHandle(handle)
    if not success:
        return (False, f"TerminateProcess failed (Error {err})")
    return (True, "Terminated")

def get_hardware_details():
    cpu_name = platform.processor() or "Unknown CPU"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as k:
            cpu_name, _ = winreg.QueryValueEx(k, "ProcessorNameString")
            cpu_name = cpu_name.strip()
    except Exception:
        pass

    gpu_name = "Integrated / Standard Display Adapter"
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"],
            stderr=subprocess.DEVNULL,
            creationflags=134217728,
            timeout=2,
        ).decode(errors="ignore").strip()
        gpus = [line.strip() for line in out.splitlines() if line.strip()]
        if gpus:
            gpu_name = " / ".join(gpus)
    except Exception:
        pass

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = "127.0.0.1"

    battery = psutil.sensors_battery()
    if battery:
        plug = "Charging / Plugged In" if battery.power_plugged else "On Battery"
        bat_str = f"{battery.percent:.0f}% ({plug})"
    else:
        bat_str = "Desktop / No Battery"

    os_str = f"{platform.system()} {platform.release()} (Build {platform.version()})"
    return {
        "computer_name": platform.node(),
        "os": os_str,
        "cpu": cpu_name,
        "gpu": gpu_name,
        "ip": local_ip,
        "battery": bat_str,
    }

def get_user_ms_email_and_pic(username):
    email = "N/A"
    pic_path = None
    user_sid = None

    try:
        profile_list_key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, profile_list_key) as key:
            num_subkeys = winreg.QueryInfoKey(key)[0]
            for i in range(num_subkeys):
                sid = winreg.EnumKey(key, i)
                with winreg.OpenKey(key, sid) as subkey:
                    try:
                        prof_path, _ = winreg.QueryValueEx(subkey, "ProfileImagePath")
                        if (
                            os.path.basename(prof_path).lower() == username.lower()
                            or username.lower() in prof_path.lower()
                        ):
                            user_sid = sid
                            acct_pics_dir = os.path.join(
                                prof_path, "AppData", "Roaming", "Microsoft", "Windows", "AccountPictures"
                            )
                            if os.path.isdir(acct_pics_dir):
                                pics = glob.glob(os.path.join(acct_pics_dir, "*.*"))
                                if pics:
                                    pics.sort(key=os.path.getmtime, reverse=True)
                                    pic_path = pics[0]
                            break
                    except FileNotFoundError:
                        continue
    except Exception:
        pass

    if user_sid and not pic_path:
        try:
            pic_reg = f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\AccountPicture\\Users\\{user_sid}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pic_reg) as pkey:
                for val_name in (
                    "Image1080", "Image448", "Image240", "Image192",
                    "Image96", "Image64", "Image48", "Image32",
                ):
                    try:
                        candidate, _ = winreg.QueryValueEx(pkey, val_name)
                        if os.path.isfile(candidate):
                            pic_path = candidate
                            break
                    except FileNotFoundError:
                        continue
        except Exception:
            pass

    if not pic_path:
        default_pic = r"C:\ProgramData\Microsoft\User Account Pictures\user-192.png"
        if os.path.isfile(default_pic):
            pic_path = default_pic

    if user_sid:
        try:
            id_key = f"{user_sid}\\Software\\Microsoft\\IdentityCRL\\UserExtendedProperties"
            with winreg.OpenKey(winreg.HKEY_USERS, id_key) as ikey:
                if winreg.QueryInfoKey(ikey)[0] > 0:
                    candidate_email = winreg.EnumKey(ikey, 0)
                    if "@" in candidate_email:
                        email = candidate_email
        except Exception:
            pass

    return (email, pic_path)

def create_circular_avatar(pic_path, size=(48, 48)):
    if not HAS_PIL:
        return None
    try:
        if pic_path and os.path.isfile(pic_path):
            img = Image.open(pic_path).convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        else:
            img = Image.new("RGBA", size, (0, 120, 212, 255))

        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        draw.ellipse((0, 0, size[0], size[1]), fill=255)

        result = Image.new("RGBA", size, (0, 0, 0, 0))
        result.paste(img, (0, 0), mask=mask)
        return ctk.CTkImage(light_image=result, dark_image=result, size=size)
    except Exception:
        return None

def get_user_resource_stats():
    stats = {}
    for p in psutil.process_iter(["username", "memory_info"]):
        try:
            raw_user = p.info["username"]
            if not raw_user:
                continue
            short_name = raw_user.split("\\")[-1].lower()
            if short_name.endswith("$"):
                continue
            mem_mb = (p.info["memory_info"].rss / 1048576) if p.info["memory_info"] else 0.0
            if short_name not in stats:
                stats[short_name] = {"procs": 0, "ram_mb": 0.0}
            stats[short_name]["procs"] += 1
            stats[short_name]["ram_mb"] += mem_mb
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return stats

def get_active_sessions():
    sessions = {}
    try:
        out = subprocess.check_output(
            ["query", "user"], stderr=subprocess.DEVNULL, creationflags=134217728
        ).decode(errors="ignore")
        for line in out.splitlines()[1:]:
            clean = line.lstrip(">").strip()
            parts = clean.split()
            if len(parts) >= 3:
                uname = parts[0]
                if uname.endswith("$"):
                    continue
                sess_id = None
                state = "Active"
                for token in parts[1:4]:
                    if token.isdigit():
                        sess_id = token
                    elif token.lower() in ("active", "disc", "disconnected"):
                        state = "Active" if token.lower() == "active" else "Disconnected"
                sessions[uname.lower()] = {
                    "username": uname,
                    "session_id": sess_id,
                    "state": state,
                }
    except Exception:
        pass

    for u in psutil.users():
        if u.name.endswith("$"):
            continue
        key = u.name.lower()
        if key not in sessions:
            sessions[key] = {"username": u.name, "session_id": None, "state": "Active"}

    curr = os.environ.get("USERNAME", "")
    if curr and not curr.endswith("$") and curr.lower() not in sessions:
        sessions[curr.lower()] = {"username": curr, "session_id": None, "state": "Active"}

    return list(sessions.values())

def get_temperatures():
    temps = []
    try:
        out = (
            subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"],
                stderr=subprocess.DEVNULL,
                creationflags=134217728,
                timeout=1,
            )
            .decode()
            .strip()
        )
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and parts[1].isdigit():
                temps.append((f"GPU ({parts[0]})", float(parts[1])))
    except Exception:
        pass

    try:
        cmd = "Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature | Select-Object -ExpandProperty CurrentTemperature"
        out = (
            subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", cmd],
                stderr=subprocess.DEVNULL,
                creationflags=134217728,
                timeout=2,
            )
            .decode()
            .strip()
        )
        for idx, line in enumerate(out.splitlines(), 1):
            if line.strip().isdigit():
                celsius = int(line.strip()) / 10.0 - 273.15
                if 0 < celsius < 130:
                    temps.append((f"ACPI Thermal Zone #{idx}", celsius))
    except Exception:
        pass

    return temps

def get_startup_apps():
    items = []
    locations = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "Current User"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "All Users"),
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunDisabled_SI11", "Disabled (User)"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunDisabled_SI11", "Disabled (System)"),
    ]
    for hive, path, scope in locations:
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as key:
                i = 0
                while True:
                    try:
                        name, cmd, _ = winreg.EnumValue(key, i)
                        status = "Disabled" if "Disabled" in scope else "Enabled"
                        items.append((name, status, scope, cmd, hive))
                        i += 1
                    except OSError:
                        break
        except FileNotFoundError:
            pass
    return sorted(items, key=lambda x: x[0].lower())

def get_installed_apps():
    apps = []
    seen = set()
    uninstall_paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, path in uninstall_paths:
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        sub_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, sub_name) as sub_key:
                            name, _ = winreg.QueryValueEx(sub_key, "DisplayName")
                            if not name or name in seen:
                                continue
                            seen.add(name)
                            try:
                                publisher, _ = winreg.QueryValueEx(sub_key, "Publisher")
                            except FileNotFoundError:
                                publisher = "Unknown"
                            try:
                                version, _ = winreg.QueryValueEx(sub_key, "DisplayVersion")
                            except FileNotFoundError:
                                version = "—"
                            try:
                                uninstall_cmd, _ = winreg.QueryValueEx(sub_key, "UninstallString")
                            except FileNotFoundError:
                                uninstall_cmd = ""
                            try:
                                install_loc, _ = winreg.QueryValueEx(sub_key, "InstallLocation")
                            except FileNotFoundError:
                                install_loc = ""
                            apps.append((name, publisher, version, uninstall_cmd, install_loc))
                    except OSError:
                        continue
        except FileNotFoundError:
            pass
    return sorted(apps, key=lambda x: x[0].lower())

WIN11_BG = "#1C1C1C"
WIN11_SIDEBAR = "#202020"
WIN11_CARD = "#2B2B2B"
WIN11_CARD_BORDER = "#383838"
WIN11_ACCENT = "#0078D4"
WIN11_ACCENT_HOVER = "#1984D8"
WIN11_TEXT = "#F3F3F3"
WIN11_SUBTEXT = "#A0A0A0"

ctk.set_appearance_mode("Dark")

class Win11TaskManager(ctk.CTk):
    def __init__(self, debug_enabled):
        super().__init__()
        self.debug_enabled = debug_enabled
        self.current_user = os.environ.get("USERNAME", "").lower()
        self.avatar_refs = []
        self.hw_info = get_hardware_details()

        self.title("System Informer 11")
        self.geometry("940x650")
        self.minsize(880, 600)
        self.configure(fg_color=WIN11_BG)

        self.last_net = psutil.net_io_counters()
        self.last_net_time = time.time()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.build_sidebar()
        self.build_pages()
        self.select_tab("processes")

        self.update_live_metrics()
        self.update_processes()
        self.update_users()
        self.update_startup_apps()
        self.update_installed_apps()

    def build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=215, corner_radius=0, fg_color=WIN11_SIDEBAR)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(9, weight=1)

        ctk.CTkLabel(
            self.sidebar,
            text="System Informer",
            font=("Segoe UI Variable Display", 18, "bold"),
            text_color=WIN11_TEXT,
        ).grid(row=0, column=0, padx=20, pady=(22, 4), sticky="w")

        badge_text = "● SeDebugPrivilege" if self.debug_enabled else "● Standard Mode"
        badge_col = "#4CC2FF" if self.debug_enabled else "#FCE100"
        ctk.CTkLabel(
            self.sidebar, text=badge_text, font=("Segoe UI", 11, "bold"), text_color=badge_col
        ).grid(row=1, column=0, padx=20, pady=(0, 20), sticky="w")

        self.nav_buttons = {}
        nav_items = [
            ("processes", "⊞   Processes"),
            ("performance", "∿   Performance & Temps"),
            ("startup", "🚀   Startup Apps"),
            ("apps", "📦   Apps"),
            ("users", "☺   Users"),
            ("system", "ⓘ   System Info"),
        ]

        for idx, (key, label) in enumerate(nav_items, start=2):
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                anchor="w",
                height=38,
                corner_radius=8,
                font=("Segoe UI", 13),
                fg_color="transparent",
                text_color=WIN11_TEXT,
                hover_color="#2D2D2D",
                command=lambda k=key: self.select_tab(k),
            )
            btn.grid(row=idx, column=0, padx=12, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        ctk.CTkButton(
            self.sidebar,
            text="▶   Run New Task",
            anchor="w",
            height=38,
            corner_radius=8,
            font=("Segoe UI", 13, "bold"),
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self.open_run_dialog,
        ).grid(row=10, column=0, padx=12, pady=(10, 18), sticky="ew")

    def build_pages(self):
        self.pages = {}

        proc_page = ctk.CTkFrame(self, fg_color="transparent")
        proc_page.grid_columnconfigure(0, weight=1)
        proc_page.grid_rowconfigure(2, weight=1)
        self.pages["processes"] = proc_page

        proc_top = ctk.CTkFrame(proc_page, fg_color="transparent")
        proc_top.grid(row=0, column=0, padx=24, pady=(20, 10), sticky="ew")
        ctk.CTkLabel(
            proc_top, text="Processes", font=("Segoe UI Variable Display", 24, "bold"), text_color=WIN11_TEXT
        ).pack(side="left")
        ctk.CTkButton(
            proc_top,
            text="+ Run New Task",
            width=125,
            height=32,
            corner_radius=8,
            fg_color="#2D2D2D",
            hover_color="#3A3A3A",
            border_width=1,
            border_color=WIN11_CARD_BORDER,
            command=self.open_run_dialog,
        ).pack(side="right")

        toolbar = ctk.CTkFrame(proc_page, fg_color="transparent")
        toolbar.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
        toolbar.grid_columnconfigure(0, weight=1)

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.update_processes())
        ctk.CTkEntry(
            toolbar,
            textvariable=self.search_var,
            placeholder_text="Type a name or PID to search...",
            height=34,
            corner_radius=8,
            fg_color=WIN11_CARD,
            border_color=WIN11_CARD_BORDER,
        ).grid(row=0, column=0, padx=(0, 10), sticky="ew")

        ctk.CTkButton(
            toolbar,
            text="Refresh",
            width=100,
            height=34,
            corner_radius=8,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=self.update_processes,
        ).grid(row=0, column=1)

        self.proc_list = ctk.CTkScrollableFrame(
            proc_page,
            corner_radius=12,
            fg_color=WIN11_CARD,
            border_width=1,
            border_color=WIN11_CARD_BORDER,
        )
        self.proc_list.grid(row=2, column=0, padx=24, pady=(0, 20), sticky="nsew")

        perf_page = ctk.CTkFrame(self, fg_color="transparent")
        perf_page.grid_columnconfigure((0, 1), weight=1)
        self.pages["performance"] = perf_page

        perf_top = ctk.CTkFrame(perf_page, fg_color="transparent")
        perf_top.grid(row=0, column=0, columnspan=2, padx=24, pady=(20, 10), sticky="ew")
        ctk.CTkLabel(
            perf_top,
            text="Performance & Temperatures",
            font=("Segoe UI Variable Display", 24, "bold"),
            text_color=WIN11_TEXT,
        ).pack(side="left")

        self.uptime_lbl = ctk.CTkLabel(
            perf_top,
            text="Uptime: 0d 00:00:00",
            font=("Consolas", 13, "bold"),
            text_color="#4CC2FF",
        )
        self.uptime_lbl.pack(side="right")

        self.cpu_card, self.cpu_val_lbl, self.cpu_bar = self.create_metric_card(perf_page, "CPU Utilization", 1, 0)
        self.ram_card, self.ram_val_lbl, self.ram_bar = self.create_metric_card(perf_page, "Memory (RAM)", 1, 1)
        self.disk_card, self.disk_val_lbl, self.disk_bar = self.create_metric_card(perf_page, "Primary Disk (C:)", 2, 0)
        self.net_card, self.net_val_lbl, self.net_bar = self.create_metric_card(perf_page, "Network Throughput", 2, 1)

        stats_strip = ctk.CTkFrame(
            perf_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        stats_strip.grid(row=3, column=0, columnspan=2, padx=24, pady=(6, 8), sticky="ew")
        self.clock_proc_lbl = ctk.CTkLabel(
            stats_strip,
            text="CPU Clock: — GHz   |   Active Processes: —   |   Logical Cores: —",
            font=("Segoe UI", 13, "bold"),
            text_color=WIN11_TEXT,
        )
        self.clock_proc_lbl.pack(pady=10)

        temp_card = ctk.CTkFrame(
            perf_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        temp_card.grid(row=4, column=0, columnspan=2, padx=24, pady=6, sticky="ew")

        temp_top = ctk.CTkFrame(temp_card, fg_color="transparent")
        temp_top.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            temp_top, text="Hardware Thermal Sensors", font=("Segoe UI", 15, "bold"), text_color=WIN11_TEXT
        ).pack(side="left")
        ctk.CTkButton(
            temp_top,
            text="Scan Sensors",
            width=110,
            height=28,
            corner_radius=6,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=self.refresh_temperatures,
        ).pack(side="right")

        self.temp_container = ctk.CTkFrame(temp_card, fg_color="transparent")
        self.temp_container.pack(fill="x", padx=16, pady=(0, 14))
        self.refresh_temperatures()

        startup_page = ctk.CTkFrame(self, fg_color="transparent")
        startup_page.grid_columnconfigure(0, weight=1)
        startup_page.grid_rowconfigure(1, weight=1)
        self.pages["startup"] = startup_page

        startup_top = ctk.CTkFrame(startup_page, fg_color="transparent")
        startup_top.grid(row=0, column=0, padx=24, pady=(20, 12), sticky="ew")
        ctk.CTkLabel(
            startup_top, text="Startup Apps", font=("Segoe UI Variable Display", 24, "bold"), text_color=WIN11_TEXT
        ).pack(side="left")
        ctk.CTkButton(
            startup_top,
            text="Refresh",
            width=100,
            height=32,
            corner_radius=8,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=self.update_startup_apps,
        ).pack(side="right")

        self.startup_list = ctk.CTkScrollableFrame(
            startup_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        self.startup_list.grid(row=1, column=0, padx=24, pady=(0, 20), sticky="nsew")

        apps_page = ctk.CTkFrame(self, fg_color="transparent")
        apps_page.grid_columnconfigure(0, weight=1)
        apps_page.grid_rowconfigure(2, weight=1)
        self.pages["apps"] = apps_page

        apps_top = ctk.CTkFrame(apps_page, fg_color="transparent")
        apps_top.grid(row=0, column=0, padx=24, pady=(20, 10), sticky="ew")
        self.apps_header_lbl = ctk.CTkLabel(
            apps_top, text="Installed Apps", font=("Segoe UI Variable Display", 24, "bold"), text_color=WIN11_TEXT
        )
        self.apps_header_lbl.pack(side="left")

        apps_toolbar = ctk.CTkFrame(apps_page, fg_color="transparent")
        apps_toolbar.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
        apps_toolbar.grid_columnconfigure(0, weight=1)

        self.apps_search_var = ctk.StringVar()
        self.apps_search_var.trace_add("write", lambda *_: self.update_installed_apps())
        ctk.CTkEntry(
            apps_toolbar,
            textvariable=self.apps_search_var,
            placeholder_text="Search installed apps or publishers...",
            height=34,
            corner_radius=8,
            fg_color=WIN11_CARD,
            border_color=WIN11_CARD_BORDER,
        ).grid(row=0, column=0, padx=(0, 10), sticky="ew")

        ctk.CTkButton(
            apps_toolbar,
            text="Refresh",
            width=100,
            height=34,
            corner_radius=8,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=self.update_installed_apps,
        ).grid(row=0, column=1)

        self.apps_list = ctk.CTkScrollableFrame(
            apps_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        self.apps_list.grid(row=2, column=0, padx=24, pady=(0, 20), sticky="nsew")

        users_page = ctk.CTkFrame(self, fg_color="transparent")
        users_page.grid_columnconfigure(0, weight=1)
        users_page.grid_rowconfigure(1, weight=1)
        self.pages["users"] = users_page

        users_top = ctk.CTkFrame(users_page, fg_color="transparent")
        users_top.grid(row=0, column=0, padx=24, pady=(20, 12), sticky="ew")
        ctk.CTkLabel(
            users_top, text="Users", font=("Segoe UI Variable Display", 24, "bold"), text_color=WIN11_TEXT
        ).pack(side="left")

        ctk.CTkButton(
            users_top,
            text="Refresh Users",
            width=120,
            height=32,
            corner_radius=8,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=self.update_users,
        ).pack(side="right")

        ctk.CTkButton(
            users_top,
            text="Lock PC",
            width=95,
            height=32,
            corner_radius=8,
            fg_color="#2D2D2D",
            hover_color="#3A3A3A",
            border_width=1,
            border_color=WIN11_CARD_BORDER,
            command=lambda: ctypes.windll.user32.LockWorkStation(),
        ).pack(side="right", padx=(0, 8))

        self.users_list = ctk.CTkScrollableFrame(
            users_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        self.users_list.grid(row=1, column=0, padx=24, pady=(0, 20), sticky="nsew")

        sys_page = ctk.CTkFrame(self, fg_color="transparent")
        sys_page.grid_columnconfigure(0, weight=1)
        sys_page.grid_rowconfigure(1, weight=1)
        self.pages["system"] = sys_page

        ctk.CTkLabel(
            sys_page,
            text="System & Hardware Specifications",
            font=("Segoe UI Variable Display", 24, "bold"),
            text_color=WIN11_TEXT,
        ).grid(row=0, column=0, padx=24, pady=(20, 14), sticky="w")

        sys_scroll = ctk.CTkScrollableFrame(
            sys_page, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        sys_scroll.grid(row=1, column=0, padx=24, pady=(0, 20), sticky="nsew")

        boot_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(psutil.boot_time()))
        info_lines = [
            ("Device Name", self.hw_info["computer_name"]),
            ("Operating System", self.hw_info["os"]),
            ("Processor (CPU)", self.hw_info["cpu"]),
            ("Graphics (GPU)", self.hw_info["gpu"]),
            (
                "Logical Processors",
                f"{psutil.cpu_count(logical=True)} Threads ({psutil.cpu_count(logical=False)} Physical Cores)",
            ),
            ("Total Physical RAM", f"{psutil.virtual_memory().total / 1073741824:.2f} GB"),
            ("Battery Status", self.hw_info["battery"]),
            ("Local IPv4 Address", self.hw_info["ip"]),
            ("Elevation Level", "Administrator (UAC Elevated)" if is_admin() else "Standard User"),
            ("Debug Token", "SeDebugPrivilege Enabled" if self.debug_enabled else "Not Available"),
            ("System Boot Time", boot_time),
        ]

        for k, v in info_lines:
            row = ctk.CTkFrame(sys_scroll, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=7)
            ctk.CTkLabel(row, text=k, font=("Segoe UI", 13), text_color=WIN11_SUBTEXT).pack(side="left")
            ctk.CTkLabel(row, text=v, font=("Segoe UI", 13, "bold"), text_color=WIN11_TEXT).pack(side="right")

    def open_run_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Create new task")
        dlg.geometry("450x220")
        dlg.resizable(False, False)
        dlg.configure(fg_color=WIN11_BG)
        dlg.grab_set()

        ctk.CTkLabel(
            dlg,
            text="Type the name of a program, folder, document, or Internet resource:",
            font=("Segoe UI", 12),
            text_color=WIN11_TEXT,
            wraplength=410,
            justify="left",
        ).pack(anchor="w", padx=20, pady=(18, 10))

        input_row = ctk.CTkFrame(dlg, fg_color="transparent")
        input_row.pack(fill="x", padx=20)
        input_row.grid_columnconfigure(0, weight=1)

        cmd_var = ctk.StringVar()
        entry = ctk.CTkEntry(
            input_row,
            textvariable=cmd_var,
            height=34,
            corner_radius=8,
            fg_color=WIN11_CARD,
            border_color=WIN11_CARD_BORDER,
        )
        entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        entry.focus_set()

        def browse_target():
            path = filedialog.askopenfilename(
                parent=dlg,
                filetypes=[("Programs", "*.exe;*.bat;*.cmd;*.msc"), ("All Files", "*.*")],
            )
            if path:
                cmd_var.set(path)

        ctk.CTkButton(
            input_row,
            text="Browse...",
            width=85,
            height=34,
            corner_radius=8,
            fg_color="#2D2D2D",
            hover_color="#3A3A3A",
            command=browse_target,
        ).grid(row=0, column=1)

        admin_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            dlg,
            text="Create this task with administrative privileges.",
            variable=admin_var,
            font=("Segoe UI", 12),
            text_color=WIN11_TEXT,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
        ).pack(anchor="w", padx=20, pady=(14, 16))

        btn_row = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 16))

        def execute_task(event=None):
            target = cmd_var.get().strip()
            if not target:
                return
            try:
                if admin_var.get():
                    ctypes.windll.shell32.ShellExecuteW(None, "runas", target, None, None, 1)
                else:
                    subprocess.Popen(target, shell=True)
                dlg.destroy()
            except Exception as e:
                messagebox.showerror("Error", f"Windows cannot find '{target}'.\n{e}", parent=dlg)

        dlg.bind("<Return>", execute_task)
        ctk.CTkButton(
            btn_row,
            text="Cancel",
            width=85,
            height=32,
            corner_radius=8,
            fg_color="#2D2D2D",
            hover_color="#3A3A3A",
            command=dlg.destroy,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            btn_row,
            text="OK",
            width=85,
            height=32,
            corner_radius=8,
            fg_color=WIN11_ACCENT,
            hover_color=WIN11_ACCENT_HOVER,
            command=execute_task,
        ).pack(side="right")

    def create_metric_card(self, parent, title, r, c):
        card = ctk.CTkFrame(
            parent, corner_radius=12, fg_color=WIN11_CARD, border_width=1, border_color=WIN11_CARD_BORDER
        )
        pad_l = 24 if c == 0 else 8
        pad_r = 8 if c == 0 else 24
        card.grid(row=r, column=c, padx=(pad_l, pad_r), pady=6, sticky="ew")

        ctk.CTkLabel(card, text=title, font=("Segoe UI", 13), text_color=WIN11_SUBTEXT).pack(
            anchor="w", padx=16, pady=(10, 2)
        )
        val_lbl = ctk.CTkLabel(
            card, text="0%", font=("Segoe UI Variable Display", 20, "bold"), text_color=WIN11_TEXT
        )
        val_lbl.pack(anchor="w", padx=16, pady=(0, 6))

        bar = ctk.CTkProgressBar(card, height=8, corner_radius=4, progress_color=WIN11_ACCENT)
        bar.pack(fill="x", padx=16, pady=(0, 12))
        bar.set(0)
        return (card, val_lbl, bar)

    def select_tab(self, key):
        for k, page in self.pages.items():
            if k == key:
                page.grid(row=0, column=1, sticky="nsew")
                self.nav_buttons[k].configure(fg_color="#323232")
            else:
                page.grid_forget()
                self.nav_buttons[k].configure(fg_color="transparent")
        if key == "users":
            self.update_users()
        elif key == "startup":
            self.update_startup_apps()
        elif key == "apps":
            self.update_installed_apps()

    def update_startup_apps(self):
        for w in self.startup_list.winfo_children():
            w.destroy()

        items = get_startup_apps()
        if not items:
            ctk.CTkLabel(
                self.startup_list, text="No startup registry entries found.", text_color=WIN11_SUBTEXT
            ).pack(pady=20)
            return

        for name, status, scope, cmd, hive in items:
            row = ctk.CTkFrame(self.startup_list, fg_color="#232323", corner_radius=8)
            row.pack(fill="x", pady=4, padx=6)

            left_col = ctk.CTkFrame(row, fg_color="transparent")
            left_col.pack(side="left", fill="both", expand=True, padx=12, pady=8)

            status_color = "#4CC2FF" if status == "Enabled" else "#A0A0A0"
            ctk.CTkLabel(
                left_col,
                text=f"{name}   •   {status} ({scope})",
                font=("Segoe UI", 13, "bold"),
                text_color=status_color,
                anchor="w",
            ).pack(anchor="w")
            ctk.CTkLabel(
                left_col, text=cmd[:85], font=("Consolas", 11), text_color=WIN11_SUBTEXT, anchor="w"
            ).pack(anchor="w")

            btn_text = "Disable" if status == "Enabled" else "Enable"
            btn_col = "#3A3A3A" if status == "Enabled" else WIN11_ACCENT
            ctk.CTkButton(
                row,
                text=btn_text,
                width=84,
                height=28,
                corner_radius=6,
                fg_color=btn_col,
                hover_color="#4A4A4A" if status == "Enabled" else WIN11_ACCENT_HOVER,
                font=("Segoe UI", 12, "bold"),
                command=lambda n=name, st=status, c=cmd, h=hive: self.toggle_startup_item(n, st, c, h),
            ).pack(side="right", padx=12)

    def toggle_startup_item(self, name, status, cmd, hive):
        active_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        disabled_path = r"Software\Microsoft\Windows\CurrentVersion\RunDisabled_SI11"
        src = active_path if status == "Enabled" else disabled_path
        dst = disabled_path if status == "Enabled" else active_path
        try:
            with winreg.CreateKey(hive, dst) as dst_key:
                winreg.SetValueEx(dst_key, name, 0, winreg.REG_SZ, cmd)
            with winreg.OpenKey(hive, src, 0, winreg.KEY_SET_VALUE) as src_key:
                winreg.DeleteValue(src_key, name)
            self.update_startup_apps()
        except PermissionError:
            messagebox.showerror(
                "Access Denied", "Administrator privileges are required to modify system startup apps."
            )

    def update_installed_apps(self):
        for w in self.apps_list.winfo_children():
            w.destroy()

        query = self.apps_search_var.get().lower().strip()
        apps = get_installed_apps()
        filtered = [a for a in apps if not query or query in a[0].lower() or query in a[1].lower()]
        self.apps_header_lbl.configure(text=f"Installed Apps ({len(filtered)})")

        for name, publisher, version, uninstall_cmd, install_loc in filtered[:90]:
            row = ctk.CTkFrame(self.apps_list, fg_color="#232323", corner_radius=8)
            row.pack(fill="x", pady=4, padx=6)

            left_col = ctk.CTkFrame(row, fg_color="transparent")
            left_col.pack(side="left", fill="both", expand=True, padx=12, pady=8)

            ctk.CTkLabel(
                left_col, text=name, font=("Segoe UI", 13, "bold"), text_color=WIN11_TEXT, anchor="w"
            ).pack(anchor="w")
            ctk.CTkLabel(
                left_col,
                text=f"{publisher}   |   Version: {version}",
                font=("Segoe UI", 11),
                text_color=WIN11_SUBTEXT,
                anchor="w",
            ).pack(anchor="w")

            if uninstall_cmd:
                ctk.CTkButton(
                    row,
                    text="Uninstall",
                    width=84,
                    height=28,
                    corner_radius=6,
                    fg_color="#C42B1C",
                    hover_color="#E03E2D",
                    font=("Segoe UI", 12, "bold"),
                    command=lambda n=name, u=uninstall_cmd: self.uninstall_app(n, u),
                ).pack(side="right", padx=(4, 12))

            if install_loc and os.path.isdir(install_loc):
                ctk.CTkButton(
                    row,
                    text="Open Folder",
                    width=92,
                    height=28,
                    corner_radius=6,
                    fg_color="#3A3A3A",
                    hover_color="#4A4A4A",
                    font=("Segoe UI", 12),
                    command=lambda loc=install_loc: os.startfile(loc),
                ).pack(side="right", padx=4)

    def uninstall_app(self, name, uninstall_cmd):
        if messagebox.askyesno("Uninstall App", f"Launch uninstaller for '{name}'?"):
            try:
                subprocess.Popen(uninstall_cmd, shell=True)
            except Exception as e:
                messagebox.showerror("Error", f"Could not launch uninstaller:\n{e}")

    def update_users(self):
        for w in self.users_list.winfo_children():
            w.destroy()
        self.avatar_refs.clear()

        sessions = get_active_sessions()
        user_stats = get_user_resource_stats()

        if not sessions:
            ctk.CTkLabel(
                self.users_list, text="No active user sessions detected.", text_color=WIN11_SUBTEXT
            ).pack(pady=20)
            return

        for sess in sessions:
            uname = sess["username"]
            sess_id = sess["session_id"]
            state = sess["state"]
            is_self = uname.lower() == self.current_user
            email, pic_path = get_user_ms_email_and_pic(uname)
            ustats = user_stats.get(uname.lower(), {"procs": 0, "ram_mb": 0.0})

            card = ctk.CTkFrame(
                self.users_list,
                fg_color="#232323",
                corner_radius=10,
                border_width=1,
                border_color="#333333",
            )
            card.pack(fill="x", pady=6, padx=6)

            avatar_img = create_circular_avatar(pic_path, size=(48, 48))
            if avatar_img:
                self.avatar_refs.append(avatar_img)
                ctk.CTkLabel(card, image=avatar_img, text="").pack(side="left", padx=(14, 12), pady=12)
            else:
                initials = uname[:2].upper() if uname else "U"
                ctk.CTkLabel(
                    card,
                    text=initials,
                    width=48,
                    height=48,
                    corner_radius=24,
                    fg_color=WIN11_ACCENT,
                    text_color="#FFFFFF",
                    font=("Segoe UI", 16, "bold"),
                ).pack(side="left", padx=(14, 12), pady=12)

            info_col = ctk.CTkFrame(card, fg_color="transparent")
            info_col.pack(side="left", fill="both", expand=True, pady=10)

            name_title = f"{uname}  (Current User)" if is_self else uname
            ctk.CTkLabel(
                info_col, text=name_title, font=("Segoe UI", 15, "bold"), text_color=WIN11_TEXT, anchor="w"
            ).pack(anchor="w")

            email_color = "#4CC2FF" if email != "N/A" else WIN11_SUBTEXT
            ctk.CTkLabel(
                info_col,
                text=f"Microsoft Email: {email}",
                font=("Segoe UI", 12),
                text_color=email_color,
                anchor="w",
            ).pack(anchor="w", pady=(2, 0))

            sess_desc = (
                f"Status: {state}  |  Processes: {ustats['procs']}  |  RAM: {ustats['ram_mb']:.0f} MB"
                + (f"  |  Session ID: {sess_id}" if sess_id else "")
            )
            ctk.CTkLabel(
                info_col, text=sess_desc, font=("Segoe UI", 11), text_color=WIN11_SUBTEXT, anchor="w"
            ).pack(anchor="w", pady=(1, 0))

            if is_self:
                end_btn = ctk.CTkButton(
                    card,
                    text="End User",
                    width=96,
                    height=32,
                    corner_radius=6,
                    fg_color="#3A3A3A",
                    text_color="#777777",
                    hover_color="#3A3A3A",
                    state="disabled",
                    font=("Segoe UI", 12, "bold"),
                )
            else:
                end_btn = ctk.CTkButton(
                    card,
                    text="End User",
                    width=96,
                    height=32,
                    corner_radius=6,
                    fg_color="#C42B1C",
                    hover_color="#E03E2D",
                    text_color="#FFFFFF",
                    font=("Segoe UI", 12, "bold"),
                    command=lambda u=uname, sid=sess_id: self.end_user_session(u, sid),
                )
            end_btn.pack(side="right", padx=16)

    def end_user_session(self, username, session_id):
        if username.lower() == self.current_user:
            messagebox.showwarning("Action Blocked", "You cannot end your own active user session.")
            return
        if not session_id:
            messagebox.showerror("Error", f"Could not determine Windows Session ID for '{username}'.")
            return
        if messagebox.askyesno(
            "End User Session",
            f"Sign out user '{username}' (Session {session_id})?\nAny unsaved work in their session will be closed.",
        ):
            try:
                subprocess.run(["logoff", str(session_id)], check=True, creationflags=134217728)
                self.after(600, self.update_users)
            except Exception as e:
                messagebox.showerror("Access Denied", f"Could not sign out '{username}':\n{e}")

    def refresh_temperatures(self):
        for w in self.temp_container.winfo_children():
            w.destroy()

        temps = get_temperatures()
        if not temps:
            row = ctk.CTkFrame(self.temp_container, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text="Hardware Sensors", font=("Segoe UI", 13), text_color=WIN11_SUBTEXT).pack(side="left")
            ctk.CTkLabel(
                row,
                text="Blocked by motherboard firmware (requires kernel driver)",
                font=("Segoe UI", 13, "bold"),
                text_color="#4CC2FF",
            ).pack(side="right")
            return

        for sensor, celsius in temps:
            if celsius < 65:
                t_col = "#6CCB5F"
            elif celsius < 80:
                t_col = "#FCE100"
            else:
                t_col = "#FF6B6B"

            row = ctk.CTkFrame(self.temp_container, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=sensor, font=("Segoe UI", 13), text_color=WIN11_SUBTEXT).pack(side="left")
            ctk.CTkLabel(
                row, text=f"{celsius:.1f} °C", font=("Segoe UI", 13, "bold"), text_color=t_col
            ).pack(side="right")

    def update_live_metrics(self):
        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage("C:/")

        now = time.time()
        net = psutil.net_io_counters()
        dt = max(now - self.last_net_time, 0.1)
        down_kbps = (net.bytes_recv - self.last_net.bytes_recv) / 1024 / dt
        up_kbps = (net.bytes_sent - self.last_net.bytes_sent) / 1024 / dt
        self.last_net, self.last_net_time = net, now

        uptime_sec = int(now - psutil.boot_time())
        days, rem = divmod(uptime_sec, 86400)
        hrs, rem = divmod(rem, 3600)
        mins, secs = divmod(rem, 60)
        self.uptime_lbl.configure(text=f"Uptime: {days}d {hrs:02d}:{mins:02d}:{secs:02d}")

        freq = psutil.cpu_freq()
        ghz = (freq.current / 1000.0) if freq else 0.0
        pids = psutil.pids()
        self.clock_proc_lbl.configure(
            text=f"CPU Clock: {ghz:.2f} GHz   |   Active Processes: {len(pids)}   |   Logical Cores: {psutil.cpu_count()}"
        )

        self.cpu_val_lbl.configure(text=f"{cpu:.1f}%")
        self.cpu_bar.set(cpu / 100)

        used_gb = ram.used / 1073741824
        tot_gb = ram.total / 1073741824
        self.ram_val_lbl.configure(text=f"{ram.percent:.0f}% ({used_gb:.1f}/{tot_gb:.1f} GB)")
        self.ram_bar.set(ram.percent / 100)

        self.disk_val_lbl.configure(text=f"{disk.percent:.0f}% Used")
        self.disk_bar.set(disk.percent / 100)

        self.net_val_lbl.configure(text=f"↓ {down_kbps:.0f} KB/s  ↑ {up_kbps:.0f} KB/s")
        self.net_bar.set(min((down_kbps + up_kbps) / 5000, 1.0))

        self.after(1000, self.update_live_metrics)

    def update_processes(self):
        for widget in self.proc_list.winfo_children():
            widget.destroy()

        query = self.search_var.get().lower().strip()
        processes = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                pid = proc.info["pid"]
                name = proc.info["name"] or "Unknown"
                mem_mb = proc.info["memory_info"].rss / 1048576 if proc.info["memory_info"] else 0.0
                if not query or query in name.lower() or query in str(pid):
                    processes.append((pid, name, mem_mb))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        processes.sort(key=lambda x: x[2], reverse=True)

        for pid, name, mem in processes[:45]:
            row = ctk.CTkFrame(self.proc_list, fg_color="#232323", corner_radius=8)
            row.pack(fill="x", pady=3, padx=4)

            info_text = f"{name[:30]:<32} | PID: {pid:<7} | RAM: {mem:>7.1f} MB"
            ctk.CTkLabel(row, text=info_text, font=("Consolas", 12), text_color=WIN11_TEXT).pack(
                side="left", padx=12, pady=6
            )

            ctk.CTkButton(
                row,
                text="End Task",
                width=80,
                height=26,
                corner_radius=6,
                fg_color="#C42B1C",
                hover_color="#E03E2D",
                font=("Segoe UI", 12, "bold"),
                command=lambda p=pid, n=name: self.kill_process(p, n),
            ).pack(side="right", padx=8, pady=5)

    def kill_process(self, pid, name):
        if messagebox.askyesno("End Task", f"Terminate '{name}' (PID: {pid})?"):
            try:
                psutil.Process(pid).kill()
                self.after(250, self.update_processes)
            except Exception:
                ok, msg = force_kill_pid(pid)
                if ok:
                    self.after(250, self.update_processes)
                else:
                    messagebox.showerror("Access Denied", f"Could not end '{name}'.\n{msg}")

if __name__ == "__main__":
    if not is_admin():
        if getattr(sys, "frozen", False):
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, "", None, 1)
        else:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1
            )
        sys.exit(0)
    debug_ok = enable_debug_privilege()
    app = Win11TaskManager(debug_ok)
    app.mainloop()
