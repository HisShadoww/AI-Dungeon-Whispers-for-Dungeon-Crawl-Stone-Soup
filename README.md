# AI Dungeon Whispers for Dungeon Crawl Stone Soup (DCSS 0.35+)

**AI Dungeon Whispers** is a zero-dependency Python + `clua` narrative companion mod for **Dungeon Crawl Stone Soup (Tiles & Console)**. It brings your dungeon runs to life with real-time, lore-accurate voices from your **God**, **Unique bosses**, **ordinary monsters & allies**, your **character's inner monologue**, a **Tactical Advisor**, and an interactive **AI Spectator**—all rendered in a draggable, collapsible HUD overlay with built-in chat.

---

## Key Features

- **5 Living Voices in Real Time:**
  - **Your God** *(Yellow / Light Magenta for Xom)*: Speaks with canonical dogma, powers, and wrath pulled directly from DCSS's `dat/descript/gods.txt`. Xom reacts dynamically to every chaotic whim, mutation, bane, and Eisegesis gift.
  - **Unique Bosses & Monsters** *(Light Red / Light Cyan for Allies)*: Named Uniques taunt you based on their official descriptions in `dat/descript/monsters.txt`. Ordinary enemies and allies follow strict biological realism—sapient humanoids/demons shout taunts or banter, while beasts, insects, slimes, and constructs react through vivid third-person physical behavior.
  - **Inner Voice** *(Cyan)*: Generates a persistent personality profile for your species + background (`dcss_personas.json`) and reflects on wounds, statuses, and dungeon depths.
  - **Tactical Advisor** *(Light Green)*: Analyzes visible enemies, threat levels, HP/MP, consumables, memorised spells, unlearned library spells, and passive skills. Configurable modes: `emergency` (low HP / lethal threat, default), `critical` (all tough packs), `on_demand` (chat only), or `off`.
  - **AI Spectator** *(Light Magenta)*: Watches your run like a live broadcast. Includes built-in personality presets (**Default Veteran**, **Sarcastic / Tsundere**, **Supportive / Caring**, or **Custom**).
- **Interactive HUD Overlay (Built-in `tkinter`):**
  - Draggable anywhere on screen, resizable via the bottom-right corner (`◢`), collapsible (`[−]` / `[+]`), with optional auto-collapse (`[Auto:On/Off]`) and automatic hiding when DCSS is not the active window.
  - Built-in chat bar to speak directly to **God**, **Enemy**, **Advisor**, **Spectator**, or **Self** with short-term conversation memory and automatic keyboard focus return to the game.
- **Hybrid Smart Pool Architecture:**
  - Routine floor descents and common monster encounters use a background-refilled local cache (`dcss_pool.json`) for instant replies and minimal token usage, while bosses, Xom acts, advisor queries, and player chats run live in real time.
- **Zero External Python Dependencies:**
  - Uses only the Python 3 standard library (`urllib`, `tkinter`, `ctypes`, `json`, `threading`). Works with **LM Studio**, **Ollama**, **Player2**, **OpenRouter**, or any OpenAI-compatible API.

---

## Screenshots

| Full Tiles HUD & Multi-Voice Feed | Unique Boss Encounter (Sigmund) |
| :---: | :---: |
| ![Tiles Full View](screenshots/01_tiles_full_hud.png) | ![Sigmund Encounter](screenshots/02_sigmund_encounter.png) |

| Interactive Boss Chat (`monsters.txt` Lore) | Tactical Advisor Q&A |
| :---: | :---: |
| ![Grinder Chat](screenshots/03_grinder_chat.png) | ![Advisor Advice](screenshots/04_advisor_qa.png) |

| Console Edition (`crawl-console`) | Terminal Configuration Menu |
| :---: | :---: |
| ![Console Mode](screenshots/05_console_mode.png) | ![Config Menu](screenshots/06_config_menu.png) |

---

## Installation & Quick Start

### 1. Place the Files in Your DCSS Directory
Copy the mod files into your Dungeon Crawl Stone Soup folder (next to `crawl-tiles.exe` or `crawl-console.exe`):
```text
Crawl/
├── dcss_bridge.py
└── settings/
    └── ai_whispers.lua
```

### 2. Run the Bridge
- **Windows (Standalone Executable):** Download `dcss_bridge.exe` from the **Releases** page, place it directly in your DCSS folder (next to `crawl-tiles.exe` and `settings/ai_whispers.lua`), and double-click it to launch.
- **Python (Windows / Linux / macOS):** Open a terminal in your DCSS folder and run:
  ```bash
  python dcss_bridge.py
  ```
  *(Or `py dcss_bridge.py` on Windows.)*

> **Tip:** Both `dcss_bridge.exe` and `dcss_bridge.py` must stay inside your DCSS root folder so they can locate the game executable and `dat/descript/` lore files—feel free to create a **desktop shortcut** pointing to them for convenient one-click launching!


### 3. Automatic `init.txt` Setup (Safe & Non-Destructive)
On first launch, `dcss_bridge.py` automatically locates your DCSS configuration (`settings/init.txt`, `%APPDATA%\crawl\settings\init.txt` on Windows, or `~/.crawl/settings/init.txt` / `~/.crawlrc` on Linux/macOS):
- Creates a backup (`init.txt.bak`) before making any changes.
- Appends **only one line** (`lua_file = ai_whispers.lua`) at the very end without touching your existing keybinds or macros.
- Copies `ai_whispers.lua` to the active settings directory if needed.

---

## Configuration Menu

Before launching the game, `dcss_bridge.py` presents an interactive terminal menu (`dcss_bridge_config.json`):
- **`[1]` Language & Style:** Set any output language (English, Russian, etc.) and optional tone modifiers (e.g., *dark gothic*, *sardonic*).
- **`[2]` Whispers & Monsters:** Adjust trigger probabilities for God whispers, Inner Voice, and Monster reactions.
- **`[3]` Advisor & Spectator:** Switch Advisor mode (`on_demand` / `emergency` / `critical` / `off`) and choose a Spectator personality preset.
- **`[4]` LLM & Game Edition:** Switch between **Tiles** and **Console**, toggle **Hybrid** vs **Realtime** generation, and configure your LLM endpoint URL, model name, API key, and token ceiling.

---

## Compatible LLM Backends

- **LM Studio (Local):** Default `http://localhost:1234/v1/chat/completions` (no API key needed).
- **Ollama (Local):** `http://localhost:11434/v1/chat/completions`.
- **Player2 App (Local Gateway):** `http://localhost:4315/v1/chat/completions` (automatically sends the `player2-game-key` header).
- **Cloud OpenAI-Compatible APIs:** OpenRouter, OpenAI, Groq, etc. via API URL + API Key.

---

## Repository Structure

```text
├── dcss_bridge.py        # External Python bridge, LLM client, lore parser & tkinter HUD
├── settings/
│   └── ai_whispers.lua   # DCSS clua event scanner & state exporter
├── screenshots/          # Showcase screenshots
├── LICENSE               # MIT License
└── README.md
```
