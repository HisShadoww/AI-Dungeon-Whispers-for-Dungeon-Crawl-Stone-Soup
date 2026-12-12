import os
import re
import sys
import json
import time
import random
import subprocess
import threading
import urllib.request
import urllib.error
from collections import deque

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def detect_dcss_settings_dir() -> str:
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        roaming_settings = os.path.join(appdata, "crawl", "settings")
        if os.path.isdir(os.path.join(appdata, "crawl")):
            os.makedirs(roaming_settings, exist_ok=True)
            return roaming_settings
    if sys.platform != "win32":
        home_crawl = os.path.expanduser("~/.crawl")
        if os.path.isdir(home_crawl):
            return home_crawl
    return os.path.join(BASE_DIR, "settings")

def ensure_lua_hook():
    candidates = [os.path.join(BASE_DIR, "settings", "init.txt")]
    appdata = os.environ.get("APPDATA", "")
    if appdata and os.path.isdir(os.path.join(appdata, "crawl")):
        candidates.append(os.path.join(appdata, "crawl", "settings", "init.txt"))
    if sys.platform != "win32":
        home_crawl = os.path.expanduser("~/.crawl")
        if os.path.isdir(home_crawl):
            os.makedirs(os.path.join(home_crawl, "settings"), exist_ok=True)
            candidates.append(os.path.join(home_crawl, "settings", "init.txt"))
            if os.path.exists(os.path.join(home_crawl, "init.txt")):
                candidates.append(os.path.join(home_crawl, "init.txt"))
            if os.path.exists(os.path.expanduser("~/.crawlrc")):
                candidates.append(os.path.expanduser("~/.crawlrc"))

    src_lua = os.path.join(BASE_DIR, "settings", "ai_whispers.lua")
    for init_path in dict.fromkeys(candidates):
        parent = os.path.dirname(init_path)
        if not os.path.isdir(parent):
            continue
        for target_dir in ({parent, os.path.join(parent, "settings")} if os.path.isdir(os.path.join(parent, "settings")) else {parent}):
            dst_lua = os.path.join(target_dir, "ai_whispers.lua")
            if os.path.exists(src_lua) and os.path.abspath(src_lua) != os.path.abspath(dst_lua):
                try:
                    import shutil
                    shutil.copy2(src_lua, dst_lua)
                except Exception:
                    pass
        if not os.path.exists(init_path):
            try:
                with open(init_path, "w", encoding="utf-8") as f:
                    f.write("# AI Dungeon Whispers Mod\nlua_file = ai_whispers.lua\n")
                print(f"[Bridge Setup] Created {init_path} with lua_file = ai_whispers.lua")
            except Exception as e:
                print(f"[Bridge Warn] Could not create {init_path}: {e}")
            continue

        try:
            with open(init_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            if "ai_whispers.lua" not in content:
                bak_path = init_path + ".bak"
                if not os.path.exists(bak_path):
                    with open(bak_path, "w", encoding="utf-8") as bf:
                        bf.write(content)
                prefix = "\n" if content.endswith("\n") else "\n\n"
                with open(init_path, "a", encoding="utf-8") as f:
                    f.write(f"{prefix}# AI Dungeon Whispers Mod\nlua_file = ai_whispers.lua\n")
                print(f"[Bridge Setup] Appended 'lua_file = ai_whispers.lua' to {init_path} (backup: {os.path.basename(bak_path)})")
        except Exception as e:
            print(f"[Bridge Warn] Could not update {init_path}: {e}")


CLUA_DIR = os.path.join(BASE_DIR, "dat", "clua")
REPLY_FILE = os.path.join(CLUA_DIR, "dcss_reply.lua")
TMP_FILE = os.path.join(CLUA_DIR, "dcss_reply.tmp")
print(f"[Bridge] Reply file path: {REPLY_FILE}")
CONFIG_FILE = os.path.join(BASE_DIR, "dcss_bridge_config.json")
PERSONAS_FILE = os.path.join(BASE_DIR, "dcss_personas.json")
POOL_FILE = os.path.join(BASE_DIR, "dcss_pool.json")

SPECTATOR_PRESETS = {
    "default": (
        "Default Veteran",
        "an experienced, witty dungeon crawler watching the run like a live broadcast—observant, dryly humorous, never annoying",
    ),
    "sarcastic": (
        "Sarcastic / Sharp-tongued",
        "a sharp-tongued, sarcastic tsundere commentator (inspired by Asuka/Nikki)—constantly teasing the player's clumsy moves, acting unimpressed, yet secretly invested in them not dying",
    ),
    "supportive": (
        "Supportive / Caring",
        "a warm, encouraging, observant companion watching over the run (inspired by Nicole)—genuinely cheering on good plays, worrying when HP drops low, and keeping morale high without being overly cheesy",
    ),
}

DEFAULT_CONFIG = {
    "game_edition": "tiles",
    "custom_exe": "",
    "llm_url": "http://localhost:1234/v1/chat/completions",
    "model": "",
    "api_key": "",
    "max_tokens": 1500,
    "language": "English",
    "generation_mode": "hybrid",
    "custom_style_prompt": "",
    "god_chance": 75,
    "inner_voice_chance": 50,
    "monster_taunts": True,
    "monster_chance": 45,
    "advisor_mode": "emergency",
    "spectator_enabled": True,
    "spectator_persona": "an experienced, witty dungeon crawler watching the run like a live broadcast—observant, dryly humorous, never annoying",
    "debug_mode": False,
    "overlay_enabled": True,
    "overlay_timeout": 22,
    "overlay_x": None,
    "overlay_y": None,
}

recent_lines = deque(maxlen=12)
chat_memories = {}  # role -> deque(maxlen=4)
active_proc = None
pty_master_fd = None
file_lock = threading.Lock()
pool_lock = threading.Lock()
live_busy = threading.Event()


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def save_json(path: str, data):
    with file_lock:
        try:
            tmp = f"{path}.{threading.get_ident()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            print(f"Error saving {path}:", e)


def resolve_game_exe(cfg: dict) -> str:
    ed = cfg.get("game_edition", "tiles")
    if ed == "custom" and cfg.get("custom_exe"):
        return cfg["custom_exe"]
    if sys.platform != "win32":
        candidates = ("crawl", "crawl-console") if ed == "console" else ("crawl-tiles", "crawl")
        for name in candidates:
            p = os.path.join(BASE_DIR, name)
            if os.path.exists(p):
                return p
        import shutil
        for name in candidates:
            found = shutil.which(name)
            if found:
                return found
        return "crawl"
    if ed == "console":
        for name in ("crawl-console.exe", "crawl.exe"):
            p = os.path.join(BASE_DIR, name)
            if os.path.exists(p):
                return p
        return os.path.join(BASE_DIR, "crawl-console.exe")
    for name in ("crawl-tiles.exe", "crawl.exe"):
        p = os.path.join(BASE_DIR, name)
        if os.path.exists(p):
            return p
    return os.path.join(BASE_DIR, "crawl-tiles.exe")


def mask_key(key: str) -> str:
    if not key:
        return "(none / local)"
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def ask_int(prompt: str, default_val: int, min_val: int = 0, max_val: int = 100) -> int:
    while True:
        raw = input(f"{prompt} [Enter = {default_val}]: ").strip()
        if raw == "":
            return default_val
        if raw.isdigit() and min_val <= int(raw) <= max_val:
            return int(raw)
        print(f"Enter a whole number between {min_val} and {max_val}.")


def ask_bool(prompt: str, current_val: bool) -> bool:
    cur_hint = "Y" if current_val else "N"
    raw = input(f"{prompt} [Y/N, Enter = {cur_hint}]: ").strip().lower()
    if raw == "":
        return current_val
    return raw in ("y", "yes", "1", "true")


def ask_str(prompt: str, current_val: str, display_override: str = None) -> str:
    shown = display_override if display_override is not None else (current_val if current_val else "(empty)")
    raw = input(f"{prompt} [Enter = {shown}, '-' to clear]: ").strip()
    if raw == "":
        return current_val
    if raw == "-":
        return ""
    return raw


def setup_config() -> dict:
    saved = load_json(CONFIG_FILE, None)
    cfg = {**DEFAULT_CONFIG, **(saved if isinstance(saved, dict) else {})}
    if not saved:
        save_json(CONFIG_FILE, cfg)

    while True:
        p_cnt = len(load_json(PERSONAS_FILE, {}))
        pool_data = load_json(POOL_FILE, {})
        pool_cnt = sum(len(v) for v in pool_data.values()) if isinstance(pool_data, dict) else 0

        style_txt = cfg["custom_style_prompt"] if cfg["custom_style_prompt"] else "default"
        model_txt = cfg["model"] if cfg["model"] else "auto"
        exe_label = os.path.basename(resolve_game_exe(cfg))

        print("\n=== AI Dungeon Whispers v0.3.0 (DCSS Bridge) ===")
        print(f"  [1] Language & Style       ({cfg['language']} | Style: {style_txt})")
        print(f"  [2] Whispers & Monsters    (God: {cfg['god_chance']}% | Inner: {cfg['inner_voice_chance']}% | Monsters: {'On' if cfg['monster_taunts'] else 'Off'} {cfg['monster_chance']}%)")
        print(f"  [3] Advisor & Spectator    (Advisor: {cfg['advisor_mode']} | Spectator: {'On' if cfg['spectator_enabled'] else 'Off'})")
        print(f"  [4] LLM & Game Edition     (Edition: {cfg['game_edition']} [{exe_label}] | Mode: {cfg['generation_mode']} | Model: {model_txt} | MaxTok: {cfg['max_tokens']} | Key: {mask_key(cfg['api_key'])})")
        print("-" * 76)
        print(f"  [D] Reset defaults | [C] Clear personas ({p_cnt}) | [S] Clear pool ({pool_cnt} lines)")
        choice = input("Select [1-4], [D/C/S], or press [Enter] to Save & Launch DCSS: ").strip().lower()

        if choice == "":
            save_json(CONFIG_FILE, cfg)
            return cfg
        elif choice == "1":
            cfg["language"] = ask_str("Dialogue language (e.g. English, Russian)", cfg["language"])
            cfg["custom_style_prompt"] = ask_str("Custom style / tone (e.g. 'dark gothic', 'sardonic')", cfg["custom_style_prompt"])
            save_json(CONFIG_FILE, cfg)
        elif choice == "2":
            cfg["god_chance"] = ask_int("God whisper chance (0-100%)", cfg["god_chance"])
            cfg["inner_voice_chance"] = ask_int("Hero inner voice chance (0-100%)", cfg["inner_voice_chance"])
            cfg["monster_taunts"] = ask_bool("Enable ordinary monster reactions (biologically grounded)?", cfg["monster_taunts"])
            if cfg["monster_taunts"]:
                cfg["monster_chance"] = ask_int("Ordinary monster taunt chance (0-100%)", cfg["monster_chance"])
            save_json(CONFIG_FILE, cfg)
        elif choice == "3":
            print("Advisor modes: [1] on_demand (chat only)  [2] emergency (low HP / lethal threat, default)  [3] critical (all tough packs)  [4] off")
            m_in = input(f"Choice [1-4, Enter = {cfg['advisor_mode']}]: ").strip()
            if m_in in ("1", "2", "3", "4"):
                cfg["advisor_mode"] = {"1": "on_demand", "2": "emergency", "3": "critical", "4": "off"}[m_in]
            cfg["spectator_enabled"] = ask_bool("Enable proactive AI Spectator?", cfg["spectator_enabled"])
            if cfg["spectator_enabled"]:
                print("Spectator personality presets:")
                print("  [1] Default Veteran (witty, dryly humorous)")
                print("  [2] Sarcastic / Sharp-tongued (tsundere, teasing)")
                print("  [3] Supportive / Caring (warm, encouraging)")
                print("  [4] Custom description")
                sp_in = input("Select preset [1-4, Enter = keep current]: ").strip()
                if sp_in == "1":
                    cfg["spectator_persona"] = SPECTATOR_PRESETS["default"][1]
                elif sp_in == "2":
                    cfg["spectator_persona"] = SPECTATOR_PRESETS["sarcastic"][1]
                elif sp_in == "3":
                    cfg["spectator_persona"] = SPECTATOR_PRESETS["supportive"][1]
                elif sp_in == "4":
                    cfg["spectator_persona"] = ask_str("Custom Spectator persona", cfg["spectator_persona"])
            save_json(CONFIG_FILE, cfg)
        elif choice == "4":
            print("DCSS Edition: [1] Tiles (crawl-tiles.exe)  [2] Console (crawl-console.exe)  [3] Custom path")
            ed_in = input(f"Choice [1/2/3, Enter = {cfg['game_edition']}]: ").strip()
            if ed_in in ("1", "2", "3"):
                cfg["game_edition"] = {"1": "tiles", "2": "console", "3": "custom"}[ed_in]
            if cfg["game_edition"] == "custom":
                cfg["custom_exe"] = ask_str("Full path to DCSS executable", cfg.get("custom_exe", ""))
            print("Generation mode: [1] hybrid (Smart Pool for routine + Live Real-time for bosses/chat/advisor)  [2] realtime (all live)")
            gm = input(f"Choice [1/2, Enter = {cfg['generation_mode']}]: ").strip()
            if gm in ("1", "2"):
                cfg["generation_mode"] = {"1": "hybrid", "2": "realtime"}[gm]
            cfg["llm_url"] = ask_str("LLM API URL", cfg["llm_url"])
            cfg["model"] = ask_str("Model name (optional for LM Studio)", cfg["model"])
            cfg["api_key"] = ask_str("API Key (empty for local)", cfg["api_key"], display_override=mask_key(cfg["api_key"]))
            cfg["max_tokens"] = ask_int("Max tokens ceiling (150-4000)", cfg["max_tokens"], min_val=150, max_val=4000)
            cfg["debug_mode"] = ask_bool("Enable verbose debug logs?", cfg["debug_mode"])
            save_json(CONFIG_FILE, cfg)
        elif choice == "d":
            cfg = DEFAULT_CONFIG.copy()
            save_json(CONFIG_FILE, cfg)
            print("-> Defaults restored.")
        elif choice == "c":
            if os.path.exists(PERSONAS_FILE):
                os.remove(PERSONAS_FILE)
            print("-> Personas cleared.")
        elif choice == "s":
            if os.path.exists(POOL_FILE):
                os.remove(POOL_FILE)
            print("-> Smart Pool cache cleared.")


config = setup_config()
personas = load_json(PERSONAS_FILE, {})
pool_db = load_json(POOL_FILE, {})


def clean_line(text: str) -> str:
    text = re.sub(r"\[(?:Note|OOC):.*?\]", "", text, flags=re.IGNORECASE | re.DOTALL)
    return text.replace('"', "'").replace("\\", "/").replace("|", "/").replace("*", "").replace("\n", " ").strip()


REPLY_TARGETS = [
    os.path.join(BASE_DIR, "dat", "clua", "dcss_reply.lua"),
    os.path.join(BASE_DIR, "settings", "dcss_reply.lua"),
    os.path.join(os.environ.get("APPDATA", ""), "crawl", "settings", "dcss_reply.lua"),
]

REPLY_DIRS = [
    os.path.join(BASE_DIR, "settings"),
    os.path.join(os.environ.get("APPDATA", ""), "crawl", "settings"),
    os.path.join(os.environ.get("APPDATA", ""), "crawl"),
]

send_lock = threading.Lock()
overlay_queue = deque()
latest_context = {
    "NAME": "Adventurer", "RACE": "Human", "CLASS": "Wanderer", "XL": "1",
    "GOD": "No God", "PIETY": "0", "HP": "?/?", "MP": "?/?", "LOC": "D:1",
    "STATUS": "", "ENEMIES": "", "INV": "unknown", "SPELLS": "none", "SKILLS": "novice"
}


COLOR_HEX = {
    "yellow": "#FFD54F",
    "lightred": "#FF6E6E",
    "lightgreen": "#81C784",
    "lightmagenta": "#EA80FC",
    "cyan": "#4DD0E1",
    "lightcyan": "#80DEEA",
}


def enqueue_lua_reply(req_id: int, color: str, speaker: str, text: str):
    if req_id <= 0 or not text:
        return
    with send_lock:
        overlay_queue.append((color, clean_line(speaker), clean_line(text)))


def is_dcss_active_window() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        u32 = ctypes.windll.user32
        fg = u32.GetForegroundWindow()
        if not fg:
            return False
        length = u32.GetWindowTextLengthW(fg)
        if length <= 0:
            return False
        buf = ctypes.create_unicode_buffer(length + 1)
        u32.GetWindowTextW(fg, buf, length + 1)
        title = buf.value.lower()
        return ("dungeon crawl" in title) or ("crawl-console" in title) or ("ai whispers hud" in title)
    except Exception:
        return True


def start_overlay_ui():
    try:
        import tkinter as tk
    except Exception as e:
        print(f"[Overlay Info] tkinter unavailable ({e}); messages will appear in console.")
        return

    root = tk.Tk()
    root.title("AI Whispers HUD")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    try:
        root.attributes("-alpha", 0.88)
    except Exception:
        pass
    root.configure(bg="#0c0c0e")

    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    saved_w = [config.get("overlay_w", 460)]
    saved_h = [config.get("overlay_h", 165)]
    x = config.get("overlay_x")
    y = config.get("overlay_y")
    if not isinstance(x, int) or not isinstance(y, int):
        x = max(20, int(sw * 0.44))
        y = max(20, sh - saved_h[0] - 48)
    root.geometry(f"{saved_w[0]}x{saved_h[0]}+{x}+{y}")

    collapsed = [False]
    auto_collapse = [config.get("overlay_auto_hide", False)]
    last_msg_ts = [0.0]

    header = tk.Frame(root, bg="#16161b", height=22)
    header.pack(fill="x", side="top")
    lbl_title = tk.Label(
        header,
        text=" AI Whispers (drag)",
        bg="#16161b",
        fg="#787886",
        font=("Consolas", 8),
        anchor="w",
    )
    lbl_title.pack(side="left", padx=4)

    btn_toggle = tk.Label(header, text=" [−] ", bg="#16161b", fg="#FFD54F", font=("Consolas", 8, "bold"), cursor="hand2")
    btn_toggle.pack(side="right", padx=(0, 2))

    btn_auto = tk.Label(
        header,
        text=f"[Auto:{'On' if auto_collapse[0] else 'Off'}]",
        bg="#16161b",
        fg="#81C784" if auto_collapse[0] else "#787886",
        font=("Consolas", 8),
        cursor="hand2",
    )
    btn_auto.pack(side="right", padx=2)

    btn_clear = tk.Label(header, text="[Clear]", bg="#16161b", fg="#787886", font=("Consolas", 8), cursor="hand2")
    btn_clear.pack(side="right", padx=2)

    body_frame = tk.Frame(root, bg="#0c0c0e")
    body_frame.pack(fill="both", expand=True)

    # Нижняя панель чата + уголок изменения размера
    input_bar = tk.Frame(body_frame, bg="#141419", height=26)
    input_bar.pack(fill="x", side="bottom", padx=3, pady=3)

    roles_map = {
        "God": "GOD",
        "Enemy": "ENEMY",
        "Advisor": "ADVISOR",
        "Spectator": "SPECTATOR",
        "Self": "SELF",
    }
    role_var = tk.StringVar(value="Advisor")
    role_menu = tk.OptionMenu(input_bar, role_var, *roles_map.keys())
    role_menu.config(
        bg="#22222b", fg="#FFD54F", activebackground="#2e2e3a", activeforeground="#FFD54F",
        font=("Consolas", 8, "bold"), bd=0, highlightthickness=0, relief="flat", width=8
    )
    role_menu["menu"].config(bg="#1c1c24", fg="#e6e6eb", font=("Consolas", 9))
    role_menu.pack(side="left", padx=(0, 4))

    entry = tk.Entry(
        input_bar,
        bg="#1c1c24",
        fg="#f0f0f5",
        insertbackground="#f0f0f5",
        font=("Consolas", 9),
        bd=0,
        highlightthickness=1,
        highlightbackground="#2e2e3a",
    )
    entry.pack(side="left", fill="x", expand=True, padx=(0, 4), ipady=2)
    entry.bind("<Button-1>", lambda _e: (root.focus_force(), entry.focus_set()))


    def focus_dcss_window():
        if sys.platform != "win32":
            return
        try:
            import ctypes
            u32 = ctypes.windll.user32
            EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def cb(hwnd, _):
                if u32.IsWindowVisible(hwnd) and u32.GetWindowTextLengthW(hwnd) > 0:
                    buf = ctypes.create_unicode_buffer(256)
                    u32.GetWindowTextW(hwnd, buf, 256)
                    t_low = buf.value.lower()
                    if "dungeon crawl" in t_low or "crawl-console" in t_low:
                        u32.SetForegroundWindow(hwnd)
                        return False
                return True
            u32.EnumWindows(EnumWindowsProc(cb), 0)
        except Exception:
            pass

    def send_from_hud(_event=None):
        msg_txt = entry.get().strip()
        if not msg_txt:
            return
        entry.delete(0, "end")
        r_label = role_var.get()
        r_code = roles_map.get(r_label, "ADVISOR")

        if r_code == "GOD":
            t_name = latest_context.get("GOD", "No God")
            if t_name == "No God":
                enqueue_lua_reply(999999, "lightcyan", "System", "You follow no god right now.")
                focus_dcss_window()
                return
        elif r_code == "ENEMY":
            raw_en = latest_context.get("ENEMIES", "")
            if not raw_en:
                enqueue_lua_reply(999999, "lightcyan", "System", "No enemy in sight.")
                focus_dcss_window()
                return
            t_name = raw_en.split("(")[0].strip()
        elif r_code == "ADVISOR":
            t_name = "Tactical Advisor"
        elif r_code == "SPECTATOR":
            t_name = "Spectator"
        else:
            t_name = latest_context.get("NAME", "Inner Voice")

        fake_info = {
            **latest_context,
            "ID": str(int(time.time() * 100) % 100000000),
            "EVENT": "PLAYER_CHAT",
            "CHAT_ROLE": r_code,
            "CHAT_TARGET": t_name,
            "PLAYER_MSG": msg_txt,
        }
        enqueue_lua_reply(int(fake_info["ID"]), "cyan", f"You -> {t_name}", msg_txt)
        threading.Thread(target=process_event, args=(fake_info,), daemon=True).start()
        focus_dcss_window()

    grip = tk.Label(input_bar, text="◢", bg="#141419", fg="#686878", font=("Consolas", 8), cursor="size_nw_se")
    grip.pack(side="right", padx=(2, 0))

    btn_send = tk.Button(
        input_bar,
        text="Send",
        command=send_from_hud,
        bg="#262632",
        fg="#80DEEA",
        activebackground="#343445",
        activeforeground="#ffffff",
        font=("Consolas", 8, "bold"),
        bd=0,
        padx=7,
        cursor="hand2",
    )
    btn_send.pack(side="right")
    entry.bind("<Return>", send_from_hud)

    txt = tk.Text(
        body_frame,
        bg="#0c0c0e",
        fg="#e0e0e0",
        font=("Consolas", 9),
        wrap="word",
        bd=0,
        padx=7,
        pady=4,
        highlightthickness=1,
        highlightbackground="#262630",
        state="disabled",
        cursor="arrow",
    )
    txt.pack(fill="both", expand=True)

    for cname, hexval in COLOR_HEX.items():
        txt.tag_configure(cname, foreground=hexval, font=("Consolas", 9, "bold"))
    txt.tag_configure("body", foreground="#e6e6eb", font=("Consolas", 9))
    txt.tag_configure("new_body", foreground="#FFE082", font=("Consolas", 9))


    def set_collapsed(state: bool):
        if collapsed[0] == state:
            return
        collapsed[0] = state
        cur_x, cur_y = root.winfo_x(), root.winfo_y()
        if state:
            body_frame.pack_forget()
            btn_toggle.config(text=" [+] ")
            root.geometry(f"{saved_w[0]}x22+{cur_x}+{cur_y}")
        else:
            body_frame.pack(fill="both", expand=True)
            btn_toggle.config(text=" [−] ")
            root.geometry(f"{saved_w[0]}x{saved_h[0]}+{cur_x}+{cur_y}")

    def toggle_collapse(_event=None):
        if not collapsed[0]:
            last_msg_ts[0] = 0.0
        else:
            last_msg_ts[0] = time.time()
        set_collapsed(not collapsed[0])

    def toggle_auto(_event=None):
        auto_collapse[0] = not auto_collapse[0]
        config["overlay_auto_hide"] = auto_collapse[0]
        save_json(CONFIG_FILE, config)
        btn_auto.config(
            text=f"[Auto:{'On' if auto_collapse[0] else 'Off'}]",
            fg="#81C784" if auto_collapse[0] else "#787886",
        )
        if not auto_collapse[0] and collapsed[0]:
            set_collapsed(False)

    btn_toggle.bind("<Button-1>", toggle_collapse)
    btn_auto.bind("<Button-1>", toggle_auto)

    # Перетаскивание окна
    drag_state = {"dx": 0, "dy": 0}
    def on_drag_start(event):
        drag_state["dx"] = event.x_root - root.winfo_x()
        drag_state["dy"] = event.y_root - root.winfo_y()

    def on_drag_motion(event):
        root.geometry(f"+{event.x_root - drag_state['dx']}+{event.y_root - drag_state['dy']}")

    def on_drag_end(_event):
        nx = max(0, min(sw - 120, root.winfo_x()))
        ny = max(0, min(sh - 40, root.winfo_y()))
        root.geometry(f"+{nx}+{ny}")
        config["overlay_x"] = nx
        config["overlay_y"] = ny
        save_json(CONFIG_FILE, config)


    for widget in (header, lbl_title, txt):
        widget.bind("<ButtonPress-1>", on_drag_start)
        widget.bind("<B1-Motion>", on_drag_motion)
        widget.bind("<ButtonRelease-1>", on_drag_end)

    # Изменение размера окна за правый нижний угол (◢)
    resize_state = {"sx": 0, "sy": 0, "sw": 0, "sh": 0}
    def on_resize_start(event):
        resize_state["sx"] = event.x_root
        resize_state["sy"] = event.y_root
        resize_state["sw"] = root.winfo_width()
        resize_state["sh"] = root.winfo_height()

    def on_resize_motion(event):
        nw = max(280, resize_state["sw"] + (event.x_root - resize_state["sx"]))
        nh = max(100, resize_state["sh"] + (event.y_root - resize_state["sy"]))
        saved_w[0], saved_h[0] = nw, nh
        root.geometry(f"{nw}x{nh}+{root.winfo_x()}+{root.winfo_y()}")

    def on_resize_end(_event):
        config["overlay_w"] = saved_w[0]
        config["overlay_h"] = saved_h[0]
        save_json(CONFIG_FILE, config)

    grip.bind("<ButtonPress-1>", on_resize_start)
    grip.bind("<B1-Motion>", on_resize_motion)
    grip.bind("<ButtonRelease-1>", on_resize_end)

    def clear_log(_event=None):
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.configure(state="disabled")

    btn_clear.bind("<Button-1>", clear_log)

    def poll_overlay():
        new_items = []
        with send_lock:
            while overlay_queue:
                new_items.append(overlay_queue.popleft())

        if new_items:
            last_msg_ts[0] = time.time()
            if collapsed[0]:
                set_collapsed(False)
            txt.configure(state="normal")
            for color, speaker, message in new_items:
                tag = color if color in COLOR_HEX else "lightcyan"
                if txt.index("end-1c") != "1.0":
                    txt.insert("end", "\n")
                txt.insert("end", f"[{speaker}] ", tag)
                txt.insert("end", message, "new_body")
            def _fade_new_text():
                txt.configure(state="normal")
                ranges = txt.tag_ranges("new_body")
                for i in range(0, len(ranges), 2):
                    txt.tag_add("body", ranges[i], ranges[i + 1])
                txt.tag_remove("new_body", "1.0", "end")
                txt.configure(state="disabled")
            root.after(1800, _fade_new_text)
            line_count = int(txt.index("end-1c").split(".")[0])
            if line_count > 16:
                txt.delete("1.0", f"{line_count - 16}.0")
            txt.see("end")
            txt.configure(state="disabled")

        if auto_collapse[0] and not collapsed[0] and last_msg_ts[0] > 0:
            if (time.time() - last_msg_ts[0]) > config.get("overlay_timeout", 18):
                set_collapsed(True)

        if is_dcss_active_window():
            if root.state() == "withdrawn":
                root.deiconify()
        else:
            if root.state() != "withdrawn":
                root.withdraw()

        root.after(120, poll_overlay)

    root.after(150, poll_overlay)
    root.mainloop()


def call_llm(system_prompt: str, user_prompt: str, max_tokens: int = 250, temp: float = 0.88) -> str:
    payload = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temp,
        "max_tokens": max(max_tokens, config.get("max_tokens", 1500)),
    }
    if config.get("model"):
        payload["model"] = config["model"]

    url_lower = config["llm_url"].lower()
    if "localhost" in url_lower or "127.0.0.1" in url_lower:
        payload["reasoning_effort"] = "none"

    headers = {"Content-Type": "application/json"}
    if "4315" in url_lower or "player2" in url_lower:
        headers["player2-game-key"] = "01a26904-736c-7404-878a-f7054476beb6"
    if config.get("api_key"):
        headers["Authorization"] = f"Bearer {config['api_key']}"

    req = urllib.request.Request(
        config["llm_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return clean_line(data.get("choices", [{}])[0].get("message", {}).get("content", ""))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        print(f"[LLM HTTP {e.code}] {e.reason} | {err_body}")
        return ""
    except Exception as e:
        print(f"[LLM Error] {e}")
        return ""


def find_descript_file(filename: str) -> str:
    search_dirs = [
        os.path.join(BASE_DIR, "dat", "descript"),
        "/usr/share/crawl/dat/descript",
        "/usr/share/dungeon-crawl-stone-soup/dat/descript",
        "/usr/local/share/crawl/dat/descript",
        "/opt/homebrew/share/crawl/dat/descript",
    ]
    for d in search_dirs:
        p = os.path.join(d, filename)
        if os.path.exists(p):
            return p
    return os.path.join(BASE_DIR, "dat", "descript", filename)

GODS_TXT_PATH = find_descript_file("gods.txt")
_gods_lore_cache = None

def load_god_lore(god_name: str) -> str:
    global _gods_lore_cache
    if _gods_lore_cache is None:
        _gods_lore_cache = {}
        if os.path.exists(GODS_TXT_PATH):
            try:
                with open(GODS_TXT_PATH, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
                for block in raw.split("%%%%"):
                    lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip() and not ln.strip().startswith("#")]
                    if len(lines) >= 2:
                        header = lines[0].lower()
                        body = " ".join(lines[1:])
                        _gods_lore_cache[header] = body
            except Exception as e:
                print(f"[Bridge Warn] Could not parse gods.txt: {e}")

    g_low = god_name.strip().lower()
    parts = []
    if g_low in _gods_lore_cache:
        parts.append(_gods_lore_cache[g_low][:450])
    if f"{g_low} powers" in _gods_lore_cache:
        parts.append("Powers: " + _gods_lore_cache[f"{g_low} powers"][:300])
    if f"{g_low} wrath" in _gods_lore_cache:
        parts.append("Wrath: " + _gods_lore_cache[f"{g_low} wrath"][:220])
    return " ".join(parts)

MONSTERS_TXT_PATH = find_descript_file("monsters.txt")
_monsters_lore_cache = None

def load_monster_lore(mob_name: str) -> str:
    global _monsters_lore_cache
    if _monsters_lore_cache is None:
        _monsters_lore_cache = {}
        if os.path.exists(MONSTERS_TXT_PATH):
            try:
                with open(MONSTERS_TXT_PATH, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
                for block in raw.split("%%%%"):
                    lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip() and not ln.strip().startswith("#")]
                    if len(lines) >= 2:
                        header = lines[0].lower()
                        body = re.sub(r"\{\{.*?\}\}", "", " ".join(lines[1:]), flags=re.DOTALL).strip()
                        if body:
                            _monsters_lore_cache[header] = body
            except Exception as e:
                print(f"[Bridge Warn] Could not parse monsters.txt: {e}")

    m_low = mob_name.strip().lower()
    for prefix in ("invisible ", "spectral ", "corrupted ", "panicked ", "fleeing ", "glowing "):
        if m_low.startswith(prefix):
            m_low = m_low[len(prefix):]

    desc = _monsters_lore_cache.get(m_low, "")
    if desc.startswith("<") and desc.endswith(">"):
        alias = desc[1:-1].strip().lower()
        desc = _monsters_lore_cache.get(alias, "")
    return desc[:420]

def get_persona(kind: str, key_name: str, extra_context: str = "") -> str:
    db_key = f"{kind}::{key_name}"
    if db_key in personas and personas[db_key]:
        return personas[db_key]

    lang = config.get("language", "English")
    if kind == "GOD":
        return load_god_lore(key_name)

    sys_p = (
        f"Output ONLY 1 concise sentence in {lang} (no markdown, no reasoning) describing the inner voice, temperament, "
        "and worldview of a Dungeon Crawl Stone Soup adventurer based on their species and background."
    )
    usr_p = f"DCSS Adventurer: {key_name}. {extra_context} 1-sentence inner voice profile:"

    desc = call_llm(sys_p, usr_p, max_tokens=150, temp=0.85)
    if desc:
        personas[db_key] = desc
        save_json(PERSONAS_FILE, personas)
        print(f"   [Persona cached: {key_name}] {desc}")
    return desc



def pop_or_fill_pool(pool_key: str, sys_p: str, usr_p: str) -> str:
    with pool_lock:
        bucket = pool_db.get(pool_key, [])
        if bucket:
            line = bucket.pop(0)
            pool_db[pool_key] = bucket
            save_json(POOL_FILE, pool_db)
            if len(bucket) <= 1:
                threading.Thread(target=refill_pool_bg, args=(pool_key, sys_p, usr_p), daemon=True).start()
            return line

    line = call_llm(sys_p, usr_p, max_tokens=180, temp=0.92)
    threading.Thread(target=refill_pool_bg, args=(pool_key, sys_p, usr_p), daemon=True).start()
    return line


def refill_pool_bg(pool_key: str, sys_p: str, usr_p: str):
    while live_busy.is_set():
        time.sleep(0.3)
    lang = config.get("language", "English")
    batch_sys = (
        f"Output ONLY a valid JSON array of 3 distinct, vivid 1-2 sentence lines in {lang} (no markdown fences, no commentary). "
        + sys_p
    )
    raw = call_llm(batch_sys, usr_p + " (Provide 3 varied lines as JSON array):", max_tokens=450, temp=0.95)
    raw_clean = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        arr = json.loads(raw_clean)
        if isinstance(arr, list):
            cleaned = [clean_line(str(x)) for x in arr if str(x).strip()]
            if cleaned:
                with pool_lock:
                    cur = pool_db.setdefault(pool_key, [])
                    cur.extend(cleaned[:3])
                    save_json(POOL_FILE, pool_db)
    except Exception:
        pass


def parse_req(line: str) -> dict:
    data = {}
    for part in line.split("|"):
        if ":" in part:
            k, v = part.split(":", 1)
            data[k.strip()] = v.strip()
    return data


def process_event(info: dict):
    for k in ("NAME", "RACE", "CLASS", "XL", "GOD", "PIETY", "HP", "MP", "LOC", "STATUS", "ENEMIES", "INV", "SPELLS", "SKILLS"):
        if info.get(k):
            latest_context[k] = info[k]
    req_id = int(info.get("ID", "0"))
    event = info.get("EVENT", "")
    name = info.get("NAME", "Adventurer")
    race = info.get("RACE", "Human")
    cls = info.get("CLASS", "Wanderer")
    xl = info.get("XL", "1")
    god = info.get("GOD", "No God")
    piety = info.get("PIETY", "0")
    hp = info.get("HP", "?/?")
    mp = info.get("MP", "?/?")
    loc = info.get("LOC", "D:1")
    status = info.get("STATUS", "")

    lang = config.get("language", "English")
    style = f" Style requirement: {config['custom_style_prompt']}." if config.get("custom_style_prompt") else ""
    avoid = f" Avoid repeating recent phrases: {' | '.join(list(recent_lines)[-4:])}." if recent_lines else ""

    is_priority = event in ("UNIQUE_SIGHTED", "ADVISOR_ALERT", "PLAYER_CHAT", "XOM_ACT", "MUTATION", "NEW_GOD")
    if is_priority:
        live_busy.set()

    try:
        speaker = ""
        color = "lightcyan"
        reply = ""

        if event == "PLAYER_CHAT":
            role = info.get("CHAT_ROLE", "GOD")
            mem_bucket = chat_memories.setdefault(role, deque(maxlen=4))
            mem_ctx = (" Recent dialogue: " + " | ".join(mem_bucket) + ".") if mem_bucket else ""
            target = info.get("CHAT_TARGET", "Unknown")
            t_desc = info.get("TARGET_DESC", "")
            p_msg = info.get("PLAYER_MSG", "")
            if "╨" in p_msg or "╤" in p_msg:
                fixed = p_msg.replace("╨ ", "╨\xa0")
                try:
                    p_msg = fixed.encode("cp866").decode("utf-8", errors="replace")
                except Exception:
                    pass
            enemies = info.get("ENEMIES", "")
            inv = info.get("INV", "")
            spells = info.get("SPELLS", "none")
            skills = info.get("SKILLS", "novice")

            if role == "GOD":
                g_lore = load_god_lore(target)
                lore_hint = f" Official lore & dogma: {g_lore}" if g_lore else ""
                xom_note = (
                    f" (Note: for Xom, piety {piety}/6 is his fleeting amusement/boredom meter—0-1 means bored and restless, 5-6 means wildly entertained)"
                    if target == "Xom" else ""
                )
                speaker = target
                color = "yellow"
                sys_p = (
                    f"You are {target}, a god in Dungeon Crawl Stone Soup.{lore_hint} "
                    f"Your worshipper {name} ({race} {cls}, XL {xl}, piety {piety}/6{xom_note}, HP {hp}, in {loc}) speaks to you directly. "
                    f"Reply strictly in your true divine character in {lang} (1-2 sentences, 15-30 words, no quotes/asterisks/reasoning).{style}"
                )

                usr_p = f"Follower says: '{p_msg}'. Nearby enemies: {enemies or 'none'}. Divine reply:"

            elif role == "ENEMY":
                speaker = target
                color = "lightred"
                full_desc = load_monster_lore(target) or t_desc
                desc_hint = f" Official lore/description: {full_desc}." if full_desc else ""
                sys_p = (
                    f"You are {target} in Dungeon Crawl Stone Soup.{desc_hint} "
                    f"You are currently fighting {name}, a {race} {cls} (HP {hp}), in {loc}, and they speak directly to you. "
                    f"Reply directly to {name} in second person ('you') in {lang} (1-2 sentences, 12-26 words; if non-sapient beast/undead, describe its physical reaction toward {name} in third person).{style}"
                )
                usr_p = f"{name} ({race} {cls}) says to you: '{p_msg}'. Your direct reply to {name}:"
            elif role == "ADVISOR":
                speaker = "Advisor"
                color = "lightgreen"
                sys_p = (
                    f"You are a sharp tactical Dungeon Crawl Stone Soup veteran advising {name} ({race} {cls}, XL {xl}, God: {god}, HP {hp} (current/max), MP {mp} (current/max, full if equal), Status: {status or 'normal'}) at {loc}. "
                    f"Answer the player's question directly and thoroughly in {lang} (up to 4-6 concise sentences, max 110 words) referencing their actual consumables, memorised spells, unlearned library spells, and skills. Note: skills (Fighting, Dodging, Spellcasting, etc.) are passive—never tell the player to 'activate' or 'use' a skill.{style}"
                )
                usr_p = f"Question: '{p_msg}' | Enemies: {enemies or 'none'} | Consumables: {inv} | Spells: {spells} | Top skills: {skills}. Tactical advice:"
            elif role == "SPECTATOR":
                speaker = "Spectator"
                color = "lightmagenta"
                sys_p = (
                    f"You are {config['spectator_persona']}. "
                    f"You are watching {name} ({race} {cls}, XL {xl}, worshipping {god}, HP {hp}) in {loc}. "
                    f"Answer the player's remark in {lang} (1-2 sentences, witty and natural).{style}"
                )
                usr_p = f"Player says: '{p_msg}' | Current enemies: {enemies or 'none'}. Spectator reply:"
            else:
                hero_p = get_persona("HERO", f"{race} {cls}")
                speaker = name
                color = "cyan"
                sys_p = (
                    f"You are the inner voice of {name}, a {race} {cls} ({hero_p}) exploring {loc} in Dungeon Crawl Stone Soup (HP {hp}, God: {god}). "
                    f"React in first person in {lang} (1-2 sentences, 14-28 words).{style}"
                )
                usr_p = f"Thought/prompt: '{p_msg}'. Inner monologue:"

            usr_p = usr_p + mem_ctx
            reply = call_llm(sys_p, usr_p, max_tokens=260, temp=0.88)
            if reply:
                mem_bucket.append(f"Player: {p_msg} -> {speaker}: {reply}")

        elif event == "ADVISOR_ALERT":
            adv_mode = config.get("advisor_mode", "emergency")
            if adv_mode not in ("critical", "emergency"):
                return
            if adv_mode == "emergency" and info.get("EMERGENCY") != "true":
                return
            escalated = info.get("ESCALATED") == "true"
            enemies = info.get("ENEMIES", "unknown foes")
            inv = info.get("INV", "no consumables")
            spells = info.get("SPELLS", "none")
            skills = info.get("SKILLS", "novice")
            speaker = "Advisor"
            color = "lightgreen"
            esc_note = (
                "SITUATION WORSENED — HP dropped or more foes arrived; reassess whether to pivot tactics, use a consumable/spell from inventory, or disengage."
                if escalated else
                "ELEVATED THREAT — assess honestly whether to fight (e.g. pull into a corridor, use a spell/ability), use a consumable, or retreat."
            )
            sys_p = (
                f"You are an expert tactical advisor for Dungeon Crawl Stone Soup. {esc_note} "
                f"Analyze the hero's HP ({hp}, current/max — full if equal), MP ({mp}, current/max), status ({status or 'normal'}), enemies in sight (threat 0-3, distance), consumables, and spells. Recommend the smartest active move in {lang} (2 calm, crisp sentences, max 42 words; ONLY reference consumables actually present in INV—if 'no consumables', do NOT mention potions/scrolls; skills are passive).{style}"
            )
            usr_p = f"Hero: {name} ({race} {cls}, XL {xl}, God {god}) at {loc}. Enemies: {enemies}. Consumables: {inv} | Spells: {spells} | Top skills: {skills}. Best action:"
            reply = call_llm(sys_p, usr_p, max_tokens=240, temp=0.65)

        elif event == "UNIQUE_SIGHTED":
            target = info.get("TARGET", "Unique Foe")
            t_desc = load_monster_lore(target) or info.get("TARGET_DESC", "")
            speaker = target
            color = "lightred"
            sys_p = (
                f"You are {target}, a named Unique boss in Dungeon Crawl Stone Soup. "
                f"In-game description: {t_desc or 'a notorious denizen of the dungeon'}. "
                f"You just spotted {name} ({race} {cls}, XL {xl}, worshipper of {god}) entering your sight in {loc}. "
                f"Deliver a memorable, in-character taunt or threat in {lang} (1-2 sentences, 15-30 words; if non-sapient monster, write a vivid third-person menacing action).{style}{avoid}"
            )
            usr_p = f"{target} spots {name} in {loc}. Opening line:"
            reply = call_llm(sys_p, usr_p, max_tokens=220, temp=0.92)

        elif event in ("XOM_ACT", "MUTATION", "NEW_GOD", "PIETY_CHANGE"):
            detail = info.get("LOG") or info.get("DETAIL") or ""
            if event == "XOM_ACT" or god == "Xom":
                speaker = "Xom"
                color = "lightmagenta"
                sys_p = (
                    f"You are Xom, the chaotic, capricious god of amusement in Dungeon Crawl Stone Soup (current amusement/boredom meter: {piety}/6, where 0-1 is bored and 5-6 is delighted). "
                    f"React gleefully, unpredictably, or mockingly in {lang} (1-2 sentences, 12-25 words) to what just happened to your toy {name} ({race} {cls}, HP {hp}).{style}{avoid}"
                )
                usr_p = f"Event: {detail}. Xom laughs/speaks:"
                reply = call_llm(sys_p, usr_p, max_tokens=200, temp=0.98)
            elif god != "No God" and random.randint(1, 100) <= config.get("god_chance", 75):
                g_lore = load_god_lore(god)
                lore_hint = f" Official lore: {g_lore}" if g_lore else ""
                speaker = god
                color = "yellow"
                sys_p = (
                    f"You are {god} in Dungeon Crawl Stone Soup.{lore_hint} "
                    f"Speak to your follower {name} ({race} {cls}, piety {piety}/6) in {lang} (1-2 sentences, 12-26 words) reacting to: {detail}.{style}{avoid}"
                )
                usr_p = f"Location: {loc}, HP: {hp}, Event: {detail}. Divine whisper:"
                reply = call_llm(sys_p, usr_p, max_tokens=200, temp=0.88)
            else:
                hero_p = get_persona("HERO", f"{race} {cls}")
                speaker = name
                color = "cyan"
                sys_p = (
                    f"You are the inner voice of {name}, a {race} {cls} ({hero_p}) in Dungeon Crawl Stone Soup. "
                    f"React in first person in {lang} (1-2 sentences, 12-24 words) to: {detail}.{style}{avoid}"
                )
                usr_p = f"Location: {loc}, HP: {hp}, Event: {detail}. Inner thought:"
                reply = call_llm(sys_p, usr_p, max_tokens=200, temp=0.88)

        elif event == "ENTER_FLOOR":
            use_god = (god != "No God") and (random.randint(1, 100) <= config.get("god_chance", 75))
            if use_god:
                g_lore = load_god_lore(god)
                lore_hint = f" Official lore: {g_lore}" if g_lore else ""
                speaker = god
                color = "yellow"
                sys_p = f"You are {god} in Dungeon Crawl Stone Soup.{lore_hint} Whisper a short, atmospheric comment in {lang} (1-2 sentences, 12-24 words) as your follower descends.{style}"
                usr_p = f"Follower {name} ({race} {cls}, piety {piety}/6) arrived at {loc}."
                pk = f"GOD_FLOOR::{god}::{loc.split(':')[0]}"
            elif random.randint(1, 100) <= config.get("inner_voice_chance", 50):
                hero_p = get_persona("HERO", f"{race} {cls}")
                speaker = name
                color = "cyan"
                sys_p = f"You are the inner voice of {name}, a {race} {cls} ({hero_p}) in Dungeon Crawl Stone Soup. Utter a short 1-sentence atmospheric reflection in {lang} upon entering a dungeon level.{style}"
                usr_p = f"Entered {loc}, HP {hp}, worshipping {god}."
                pk = f"HERO_FLOOR::{race}_{cls}::{loc.split(':')[0]}"
            else:
                return

            if config.get("generation_mode") == "hybrid":
                reply = pop_or_fill_pool(pk, sys_p, usr_p)
            else:
                reply = call_llm(sys_p, usr_p, max_tokens=180, temp=0.90)

        elif event == "MONSTER_TAUNT":
            if not config.get("monster_taunts", True):
                return
            if random.randint(1, 100) > config.get("monster_chance", 45):
                return
            target = info.get("TARGET", "Monster")
            is_ally = info.get("ALLY") == "true"
            threat_val = int(info.get("THREAT", "1"))
            t_desc = load_monster_lore(target) or info.get("TARGET_DESC", "")
            speaker = target
            color = "lightcyan" if is_ally else "lightred"
            desc_hint = f" In-game lore: {t_desc}." if t_desc else ""
            if is_ally:
                sys_p = (
                    f"You are {target}, an allied companion or summon fighting alongside {name} ({race} {cls}) in Dungeon Crawl Stone Soup.{desc_hint} "
                    f"React in {lang} (1 vivid sentence, 8-16 words, no quotes/asterisks). "
                    f"STRICT REALISM: if sapient ally (ancestor, orc apostle, demon, intelligent undead), speak a loyal/witty remark to {name}; "
                    f"if non-sapient beast, construct, prism, or mindless undead, describe its physical behavior/crackling energy in third person (never make constructs/animals speak words).{style}"
                )
                usr_p = f"Allied {target} alongside {name} in {loc.split(':')[0]}."
                pk = f"ALLY::{target}"
            else:
                t_low = target.lower()
                is_hazard = any(w in t_low for w in ("prism", "ball lightning", "vortex", "battlesphere", "pillar", "statue", "plant", "fungus", "bush", "spore"))
                hazard_note = (
                    " Note: this is a stationary plant or unstable magical hazard/construct—describe its ambient state or ticking instability objectively without claiming it is hunting the player."
                    if is_hazard else ""
                )
                sys_p = (
                    f"You are a {target} in Dungeon Crawl Stone Soup.{desc_hint} "
                    f"React in {lang} (1 vivid sentence, 8-16 words, no quotes/asterisks) to the presence of {race} {cls}. "
                    f"STRICT BIOLOGICAL REALISM: if {target} is sapient (humanoid, orc, gnoll, demon, sentient undead), shout a punchy combat taunt; "
                    f"if non-sapient beast, insect, slime, plant, construct, or mindless undead, describe a vivid physical reaction/sound in third person (never make animals or objects speak words).{hazard_note}{style}"
                )
                usr_p = f"Presence: {target} (threat {threat_val}) near {race} {cls} in {loc.split(':')[0]}."
                pk = f"MOB::{target}"


            if config.get("generation_mode") == "hybrid":
                reply = pop_or_fill_pool(pk, sys_p, usr_p)
            else:
                reply = call_llm(sys_p, usr_p, max_tokens=120, temp=0.92)

        elif event == "INNER_THOUGHT":
            if random.randint(1, 100) > config.get("inner_voice_chance", 50):
                return
            enemies = info.get("ENEMIES", "none")
            hero_p = get_persona("HERO", f"{race} {cls}")
            speaker = name
            color = "cyan"
            sys_p = (
                f"You are the inner voice of {name}, a {race} {cls} ({hero_p}) exploring Dungeon Crawl Stone Soup. "
                f"Utter a brief, atmospheric first-person thought in {lang} (1-2 sentences, 12-25 words) reflecting on your current wounds, status, god ({god}), or surroundings.{style}{avoid}"
            )
            usr_p = f"Location: {loc}, HP: {hp}, MP: {mp}, Status: {status or 'normal'}, Enemies: {enemies or 'none'}. Inner thought:"
            reply = call_llm(sys_p, usr_p, max_tokens=180, temp=0.90)

        elif event == "SPECTATOR_TICK":
            if not config.get("spectator_enabled", True):
                return
            enemies = info.get("ENEMIES", "none")
            speaker = "Spectator"
            color = "lightmagenta"
            sys_p = (
                f"You are {config['spectator_persona']}. "
                f"Comment briefly in {lang} (1-2 sentences, max 26 words) on the current state of this Dungeon Crawl Stone Soup run.{style}{avoid}"
            )
            usr_p = f"Hero: {name} ({race} {cls}, XL {xl}, God: {god} piety {piety}/6, HP {hp} (current/max), MP {mp} (current/max, full if equal)) at {loc}. Enemies visible: {enemies or 'none'}. Spectator comment:"
            reply = call_llm(sys_p, usr_p, max_tokens=200, temp=0.92)

        if reply:
            recent_lines.append(reply)
            print(f"[{event} #{req_id}] {speaker}: {reply}")
            enqueue_lua_reply(req_id, color, speaker, reply)
    finally:
        if is_priority:
            live_busy.clear()


def read_win_console_lines() -> list[str]:
    import ctypes
    from ctypes import wintypes

    STD_OUTPUT_HANDLE = -11
    kernel32 = ctypes.windll.kernel32
    h_out = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
    if not h_out or h_out == -1:
        return []

    class COORD(ctypes.Structure):
        _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

    class SMALL_RECT(ctypes.Structure):
        _fields_ = [("Left", wintypes.SHORT), ("Top", wintypes.SHORT), ("Right", wintypes.SHORT), ("Bottom", wintypes.SHORT)]

    class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", COORD),
            ("dwCursorPosition", COORD),
            ("wAttributes", wintypes.WORD),
            ("srWindow", SMALL_RECT),
            ("dwMaximumWindowSize", COORD),
        ]

    csbi = CONSOLE_SCREEN_BUFFER_INFO()
    if not kernel32.GetConsoleScreenBufferInfo(h_out, ctypes.byref(csbi)):
        return []

    width = csbi.dwSize.X
    cursor_y = csbi.dwCursorPosition.Y
    start_y = max(0, cursor_y - 30)
    lines = []
    buf = ctypes.create_unicode_buffer(width + 1)
    read_chars = wintypes.DWORD(0)

    for y in range(start_y, cursor_y + 1):
        coord = COORD(0, y)
        if kernel32.ReadConsoleOutputCharacterW(h_out, buf, width, coord, ctypes.byref(read_chars)):
            raw_row = buf.value[:read_chars.value].rstrip()
            if raw_row:
                lines.append(raw_row)
    return ["".join(lines)]


def handle_stream_blob(blob: str, seen_ids: set):
    


    for match in re.finditer(r"AI_REQ\|(.*?)\|END", blob):
        req_part = "AI_REQ|" + match.group(1)
        info = parse_req(req_part)
        req_id = info.get("ID", "")
        if req_id and req_id not in seen_ids:
            seen_ids.add(req_id)
            print(f"[Bridge RX] Captured ID:{req_id} ({info.get('EVENT')} | Role:{info.get('CHAT_ROLE', '-')})")
            threading.Thread(target=process_event, args=(info,), daemon=True).start()


def main():
    global active_proc, pty_master_fd
    ensure_lua_hook()
    exe = resolve_game_exe(config)
    if sys.platform == "win32" and not os.path.exists(exe):
        print(f"ERROR: DCSS executable not found at {exe}")
        return

    print(f"\nLaunching DCSS ({config.get('game_edition', 'tiles')}): {exe}")
    print("Use the AI Whispers HUD overlay anytime to chat with your God, Enemies, Advisor, Spectator, or Inner Voice!\n")

    if config.get("overlay_enabled", True):
        threading.Thread(target=start_overlay_ui, daemon=True).start()

    seen_ids = set()

    ed = config.get("game_edition", "tiles")

    # Unix / Linux / macOS PTY mode for Console edition
    if sys.platform != "win32" and ed == "console":
        import pty
        master_fd, slave_fd = pty.openpty()
        pty_master_fd = master_fd
        proc = subprocess.Popen([exe], cwd=BASE_DIR if os.path.exists(exe) else None, stdin=slave_fd, stdout=slave_fd, stderr=slave_fd)
        os.close(slave_fd)
        active_proc = proc
        buf = ""
        try:
            while proc.poll() is None:
                chunk = os.read(master_fd, 4096).decode("utf-8", errors="replace")
                if chunk:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
                    buf = (buf + chunk)[-8000:]
                    handle_stream_blob(buf, seen_ids)
        except KeyboardInterrupt:
            pass
        finally:
            if proc.poll() is None:
                proc.terminate()
        return

    # Windows (both Tiles and Console editions via native Win32 console buffer)
    if sys.platform == "win32":
        if ed == "console":
            proc = subprocess.Popen([exe], cwd=BASE_DIR)
            try:
                while proc.poll() is None:
                    blob = "".join(read_win_console_lines())
                    handle_stream_blob(blob, seen_ids)
                    time.sleep(0.05)
            except KeyboardInterrupt:
                if proc.poll() is None:
                    proc.terminate()
            return

        os.startfile(exe)
        try:
            while True:
                blob = "".join(read_win_console_lines())
                handle_stream_blob(blob, seen_ids)
                time.sleep(0.03)
        except KeyboardInterrupt:
            print("\nBridge stopped by user.")

    else:
        proc = subprocess.Popen([exe], cwd=BASE_DIR if os.path.exists(exe) else None, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        active_proc = proc
        buf = ""
        try:
            for line in proc.stdout:
                buf = (buf + line)[-8000:]
                handle_stream_blob(buf, seen_ids)
        except KeyboardInterrupt:
            print("\nBridge stopped by user.")


if __name__ == "__main__":
    main()

