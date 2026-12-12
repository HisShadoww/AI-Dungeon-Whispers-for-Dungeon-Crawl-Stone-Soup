# AI Dungeon Whispers for Dungeon Crawl Stone Soup (v0.4.0)

[![DCSS 0.35+](https://img.shields.io/badge/DCSS-0.35%2B-blue.svg)](#installation)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-yellow.svg)](#installation)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-brightgreen.svg)](#key-features)
[![License: MIT](https://img.shields.io/badge/License-MIT-purple.svg)](#license)

Bring **Dungeon Crawl Stone Soup** to life with a zero-dependency AI companion bridge and transparent HUD overlay. Converse with your God, taunt Unique bosses and enemies, receive live Tactical Advice grounded in your actual inventory, spells, skills, and unrandart artefacts, listen to Voice TTS for key characters, and watch your run with a reactive AI Spectator.

---

## Key Features

- **Multi-Role AI Cast:**
  - **Gods & Xom:** Every deity whispers in their true canonical character (parsed directly from DCSS `dat/descript/gods.txt`), reacting to conversions, piety shifts, floor descents/ascents, your undead/allied retinue, and Xom's fleeting amusement.
  - **Pre-emptive Tactical Advisor:** Monitors threat scores, incoming debuffs, poison survival, and HP drops to recommend concrete actions using only your actual potions, scrolls, wands, memorised/library spells, and top skills.
  - **Named Unrandart Evaluation:** Automatically detects named unrandart artefacts spotted on the floor or wielded by foes, reads their canonical lore from `dat/descript/unrand.txt`, and triggers an instant build & cross-training verdict from the Advisor alongside a live reaction from the Spectator.
  - **Biologically Grounded Monsters & Allies:** Unique bosses and sapient foes taunt you in character (using `dat/descript/monsters.txt`), while beasts, constructs, and mindless undead react through vivid third-person physical behavior.
  - **Proactive AI Spectator:** Live stream-style commentator with selectable personality presets (**Default Veteran**, **Sarcastic / Sharp-tongued**, **Supportive / Caring**, or **Custom**).
  - **Hero Inner Monologue:** Species- and background-aware first-person thoughts cached per character archetype (`dcss_personas.json`).
- **Voice TTS Support (Player2 & Custom OpenAI-Compatible APIs):**
  - Optional voice synthesis out of the box via Player2 local gateway (`http://localhost:4315/v1/tts/speak`) with automatic voice assignment across roles and deity gender, or any local OpenAI-compatible `/v1/audio/speech` server (**Kokoro**, **F5-TTS**, **Silero**, **Piper**).
  - Per-role toggles in settings (**Spectator**, **God**, **Advisor**, **Enemies**, **Inner Voice**) with automatic graceful fallback if no TTS endpoint is running.
- **Per-Speaker Event Buffers & 3 Context Levels (`lite` / `balanced` / `full`):**
  - Independent event history queues for Spectator, God, and Inner Voice so important loot, kills, or divine events are never lost between turns.
  - Switchable context depth in settings to balance token usage and immersion.
- **Transparent Always-on-Top HUD Overlay & Interactive Chat:**
  - Draggable, resizable, auto-hiding HUD overlay (`tkinter`) that automatically hides when switching to a browser and lets you chat directly with your **God**, the most dangerous **Enemy** in sight, **Advisor**, **Spectator**, or **Inner Voice**.
- **Hybrid Smart Pool & Cross-Platform Support:**
  - Caches routine monster reactions and floor entries in `dcss_pool.json` to save tokens while keeping bosses, artefacts, tactical alerts, and direct chat 100% live.
  - Works on **Windows** (`crawl-tiles.exe` & `crawl-console.exe`) and **Linux / macOS** (`crawl-tiles` & `crawl`).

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

## What's New in v0.4.0

- **Voice TTS System:** Added multi-role text-to-speech with customizable role checkboxes (`[3] Advisor & Spectator`), Player2 voice pool resolution by role and deity gender, and OpenAI-compatible `/v1/audio/speech` fallback.
- **Per-Speaker Log Queues & Context Depth (`lite` / `balanced` / `full`):** Replaced the single shared rolling log with independent per-speaker event queues and a 3-tier context selector in `[4] LLM & Game Edition`.
- **Named Unrandart Detection (`unrand.txt`):** Spotting an unrandart on the dungeon floor or in enemy hands now triggers an instant tactical build verdict from the Advisor and a reaction from the Spectator, enriched with canonical lore from `dat/descript/unrand.txt`.
- **Periodic God Whispers & Directional Movement:** Added periodic `GOD_WHISPER` events for all worshipped deities, distinct `Ascended to` vs `Descended to` floor tracking, and improved log noise filtering.
- **HUD & Combat QoL:** Auto-selects the highest-threat enemy in sight when messaging **Enemy** in HUD chat, hides the HUD window when switching focus to web browsers, and strips equipment/status suffixes when matching monster lore.

---

## Installation

1. Download the latest release archive (or clone this repository) and extract it directly into your **Dungeon Crawl Stone Soup** root folder (the same folder containing `crawl-tiles.exe` / `crawl.exe` and the `settings/` directory):
   ```text
   Crawl/
   ├── dcss_bridge.exe       # or dcss_bridge.py
   └── settings/
       └── ai_whispers.lua
   ```
2. **(Automatic)** On first launch, the bridge automatically appends `lua_file = ai_whispers.lua` to your `settings/init.txt` (creating a `init.txt.bak` backup first).
3. **LLM Backend:**
   - **Player2 App (Recommended):** Simply have the Player2 desktop app running — the bridge connects automatically to `http://localhost:4315/v1/chat/completions` (and `http://localhost:4315/v1/tts/speak` for voice).
   - **Local LLM (LM Studio / Ollama / KoboldCpp):** Set your LLM API URL in `[4] LLM & Game Edition` (e.g., `http://localhost:1234/v1/chat/completions` or `http://localhost:11434/v1/chat/completions`).
4. Run `dcss_bridge.exe` (or `python dcss_bridge.py`), configure your preferences in the console menu, and press **Enter** to launch DCSS.

---

## Configuration Menu (`dcss_bridge_config.json`)

| Menu Option | Key Settings | Description |
| :--- | :--- | :--- |
| **`[1]` Language & Style** | `language`, `custom_style_prompt` | Set any output language (e.g., English, Russian) and optional tone modifier. |
| **`[2]` Whispers & Monsters** | `god_chance`, `inner_voice_chance`, `monster_taunts`, `monster_chance` | Control trigger probabilities for deities, inner thoughts, and monster/ally reactions. |
| **`[3]` Advisor & Spectator** | `advisor_mode`, `spectator_enabled`, `spectator_persona`, `tts_roles`, `tts_url` | Choose Advisor sensitivity (`on_demand`, `emergency`, `critical`, `off`), Spectator personality preset, and active Voice TTS roles. |
| **`[4]` LLM & Game Edition** | `game_edition`, `generation_mode`, `context_level`, `llm_url`, `model`, `api_key`, `max_tokens`, `debug_mode` | Switch between Tiles/Console, hybrid/realtime, context depth (`lite`/`balanced`/`full`), and API endpoints. |

---

## Repository Structure

```text
├── dcss_bridge.py        # External Python bridge, LLM/TTS client, lore parser & tkinter HUD
├── settings/
│   └── ai_whispers.lua   # DCSS clua event scanner & state exporter
├── screenshots/          # Showcase screenshots
├── LICENSE               # MIT License
└── README.md
```

---

## License

Released under the **MIT License**.
