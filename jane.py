import sys
import os
import re
import random
import webbrowser
from datetime import datetime
from typing import Optional
import asyncio
import threading
from queue import Queue
from collections import deque
from concurrent.futures import ThreadPoolExecutor

# Wrap edge_tts import in try-except
try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError as e:
    print(f"Warning: edge-tts not available: {e}")
    print("Falling back to pyttsx3 only")
    EDGE_TTS_AVAILABLE = False

# Wrap pygame import in try-except
try:
    import pygame
    # Initialize pygame mixer for audio playback
    pygame.mixer.init()
    PYGAME_AVAILABLE = True
except Exception as e:
    print(f"Warning: pygame not available: {e}")
    print("Audio playback will be limited")
    PYGAME_AVAILABLE = False

import pyttsx3
import speech_recognition as sr
import logging

# Wrap ollama import in try-except
try:
    import ollama
    OLLAMA_AVAILABLE = True
    print("✓ Ollama loaded successfully")
except ImportError as e:
    print(f"Warning: ollama not available: {e}")
    print("AI features will be limited")
    OLLAMA_AVAILABLE = False

# Wrap pystray import in try-except for system tray functionality
try:
    import pystray
    from PIL import Image, ImageDraw
    SYSTRAY_AVAILABLE = True
except ImportError as e:
    print(f"Warning: pystray not available: {e}")
    print("System tray icon will not be available")
    SYSTRAY_AVAILABLE = False

# ==========================
#   CONFIGURATION
# ==========================

ASSISTANT_NAME = "Jane"
WAKE_WORD = "jane"

# Microphone device (None = default, or set to specific index)
MIC_DEVICE_INDEX = None

# Performance settings
QUICK_RESPONSES = True  # Use shorter, faster responses
VERBOSE_LOGGING = False  # Reduce console output
STREAMING_RESPONSES = False  # Disabled - speak full response for better flow

# Conversational mode - no wake word needed
CONVERSATIONAL_MODE = True  # Respond to everything without wake word

# AI Mode - tracks current operational mode
# Modes: 'conversational', 'normal', 'offline'
AI_MODE = 'conversational' if CONVERSATIONAL_MODE else 'normal'

# Ollama configuration
OLLAMA_MODEL = 'gemma3:4b'  # Model to use for AI responses
conversation_history = []  # Track conversation context
MAX_HISTORY_SIZE = 4  # Keep only last 4 messages (2 exchanges) for speed

# Logging configuration
LOG_FILE = os.path.join(os.path.dirname(__file__), 'jane.log')
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# ==========================
#   TEXT-TO-SPEECH SETUP
# ==========================

# Edge-TTS configuration for natural voices
USE_EDGE_TTS = EDGE_TTS_AVAILABLE  # Only use if successfully imported
EDGE_VOICE = "en-GB-SoniaNeural"  # Microsoft Sonia - British English female voice

# Pyttsx3 fallback configuration
engine = pyttsx3.init("sapi5")
engine.setProperty("rate", 240)  # Increased from 210 to 240 for faster speech
engine.setProperty("volume", 1.0)

# Set voice to Sonia (natural voice)
voices = engine.getProperty("voices")
selected_voice = None

# Look for Sonia voice first, then fallback to David
for voice in voices:
    voice_name = voice.name.lower()
    if "sonia" in voice_name:
        selected_voice = voice.id
        print(f"Selected voice: {voice.name}")
        break

# Fallback to David if Sonia not found
if not selected_voice:
    for voice in voices:
        voice_name = voice.name.lower()
        if "david" in voice_name:
            selected_voice = voice.id
            print(f"Selected pyttsx3 voice: {voice.name} (Edge-TTS enabled: {USE_EDGE_TTS})")
            break

if selected_voice:
    engine.setProperty("voice", selected_voice)
else:
    print("Preferred voice not found, using default voice")
    print("Available voices:")
    for i, voice in enumerate(voices[:10]):  # Show first 10
        print(f"  {i}: {voice.name}")


def speak(text: str, wait: bool = True):
    """Speak text out loud using edge-tts or pyttsx3 with minimal latency."""
    print(f"{ASSISTANT_NAME}: {text}")
    
    if USE_EDGE_TTS:
        try:
            # Use edge-tts for natural voice
            if wait:
                asyncio.run(_speak_edge_tts(text))
            else:
                # Non-blocking: run in background thread
                threading.Thread(target=lambda: asyncio.run(_speak_edge_tts(text)), daemon=True).start()
            return
        except Exception as e:
            print(f"[Edge-TTS ERROR] {e}, falling back to pyttsx3")
    
    # Fallback to pyttsx3 with immediate response
    try:
        if wait:
            engine.say(text)
            engine.runAndWait()
        else:
            # Non-blocking: queue speech and start immediately in background
            def speak_async():
                engine.say(text)
                engine.runAndWait()
            threading.Thread(target=speak_async, daemon=True).start()
    except Exception as e:
        print(f"[TTS ERROR] {e}")


async def _speak_edge_tts(text: str):
    """Internal function to speak using edge-tts with optimized speed."""
    if not EDGE_TTS_AVAILABLE:
        raise Exception("edge-tts not available")
    
    if not PYGAME_AVAILABLE:
        raise Exception("pygame not available for audio playback")
    
    # Create a unique temporary audio file
    import time
    output_file = f"temp_speech_{int(time.time() * 1000)}.mp3"
    
    # Generate audio with increased rate for faster speech
    rate = "+15%"  # Speak 15% faster for more responsive feel
    communicate = edge_tts.Communicate(text, EDGE_VOICE, rate=rate)
    
    # Save with minimal latency
    await communicate.save(output_file)
    
    # Play immediately
    pygame.mixer.music.load(output_file)
    pygame.mixer.music.play()
    
    # Non-blocking playback check - don't wait unnecessarily
    while pygame.mixer.music.get_busy():
        await asyncio.sleep(0.03)  # Minimal polling interval
    
    # Quick cleanup
    pygame.mixer.music.unload()
    
    try:
        if os.path.exists(output_file):
            os.remove(output_file)
    except:
        pass  # Ignore cleanup errors for speed


# ==========================
#   SPEECH RECOGNITION SETUP
# ==========================

recognizer = sr.Recognizer()
recognizer.dynamic_energy_threshold = False  # Disable dynamic adjustment - use fixed threshold
recognizer.energy_threshold = 800  # Balanced threshold for normal speech
recognizer.dynamic_energy_adjustment_damping = 0.35  # Increased from 0.25 - very slow adjustment
recognizer.dynamic_energy_ratio = 2.5  # Increased from 2.0 - even higher threshold
recognizer.pause_threshold = 0.3  # Ultra-fast: 0.3 seconds of silence triggers recognition
recognizer.phrase_threshold = 0.15  # Minimum phrase duration
recognizer.non_speaking_duration = 0.3  # Allow 0.3 second pauses during speech

def get_microphone() -> sr.Microphone:
    """Return configured Microphone instance."""
    try:
        if MIC_DEVICE_INDEX is not None:
            print(f"Using microphone device index: {MIC_DEVICE_INDEX}")
            mic = sr.Microphone(device_index=MIC_DEVICE_INDEX, sample_rate=48000, chunk_size=1024)  # Reduced chunk_size for lower latency
        else:
            print("Using default microphone device.")
            mic = sr.Microphone(sample_rate=48000, chunk_size=1024)  # Reduced chunk_size for lower latency
        return mic
    except Exception as e:
        print(f"[MIC ERROR] {e}")
        print("Falling back to default microphone...")
        return sr.Microphone()
    
def normalize_text(text: str) -> str:
    """Normalize text for matching."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_after_wake_word(text: str) -> Optional[str]:
    """Extract command from text."""
    global AI_MODE
    
    # In offline mode, only respond to 'go online' commands
    if AI_MODE == 'offline':
        norm = normalize_text(text)
        # Check if user is asking to go back online
        if any(keyword in norm for keyword in ["go online", "online mode", "come back", "wake up"]):
            return norm
        return None  # Ignore everything else in offline mode
    
    # In conversational mode, process all input
    if AI_MODE == 'conversational':
        return normalize_text(text)
    
    # In normal mode, require wake word
    norm = normalize_text(text)
    parts = norm.split(WAKE_WORD, 1)
    if len(parts) == 2:
        return parts[1].strip()
    return None


# ==========================
#   COMMAND INTENTS
# ==========================

INTENTS = {
    "open_browser": ["open browser", "open the browser", "open google"],
    "search": ["search for", "google", "look up"],
    "open_notepad": ["open notepad", "start notepad", "launch notepad"],
    "open_calculator": ["open calculator", "calculator", "open calc"],
    "open_explorer": ["open explorer", "file explorer", "open files"],
    
    # Microsoft Office Suite
    "open_word": ["open word", "start word", "microsoft word", "launch word"],
    "open_excel": ["open excel", "start excel", "microsoft excel", "launch excel"],
    "open_powerpoint": ["open powerpoint", "start powerpoint", "open ppt", "launch powerpoint"],
    "open_outlook": ["open outlook", "start outlook", "launch outlook", "open mail"],
    "open_onenote": ["open onenote", "start onenote", "launch onenote", "open notes"],
    "open_teams": ["open teams", "start teams", "microsoft teams", "launch teams"],
    "open_access": ["open access", "start access", "microsoft access"],
    "open_publisher": ["open publisher", "start publisher", "microsoft publisher"],
    
    # Social Media
    "open_youtube": ["open youtube", "youtube"],
    "open_facebook": ["open facebook", "facebook", "open fb"],
    "open_instagram": ["open instagram", "instagram", "open insta"],
    "open_twitter": ["open twitter", "open x", "twitter"],
    "open_linkedin": ["open linkedin", "linkedin"],
    "open_tiktok": ["open tiktok", "tiktok", "open tik tok"],
    "open_pinterest": ["open pinterest", "pinterest"],
    "open_snapchat": ["open snapchat", "snapchat"],
    "open_reddit": ["open reddit", "reddit"],
    
    # Messaging & Communication
    "open_discord": ["open discord", "start discord", "launch discord"],
    "open_whatsapp": ["open whatsapp", "whatsapp", "open whats app"],
    "open_telegram": ["open telegram", "telegram"],
    "open_slack": ["open slack", "slack"],
    "open_zoom": ["open zoom", "start zoom", "launch zoom"],
    "open_skype": ["open skype", "start skype", "launch skype"],
    
    # Development & Coding
    "open_vscode": ["open vscode", "open visual studio code", "open vs code", "start vscode"],
    "open_github": ["open github", "github"],
    "open_gitlab": ["open gitlab", "gitlab"],
    "open_stackoverflow": ["open stack overflow", "stack overflow", "stackoverflow"],
    "open_visual_studio": ["open visual studio", "visual studio", "start vs"],
    "open_pycharm": ["open pycharm", "start pycharm", "launch pycharm"],
    "open_sublime": ["open sublime", "sublime text", "start sublime"],
    "open_atom": ["open atom", "atom editor", "start atom"],
    
    # Streaming & Entertainment
    "open_netflix": ["open netflix", "netflix"],
    "open_twitch": ["open twitch", "twitch"],
    "open_hulu": ["open hulu", "hulu"],
    "open_prime_video": ["open prime video", "amazon prime", "prime video"],
    "open_disney_plus": ["open disney plus", "disney plus", "disney+"],
    "open_hbo": ["open hbo", "hbo max", "hbo"],
    "open_spotify": ["open spotify", "start spotify", "launch spotify"],
    "open_spotify_web": ["open spotify web", "spotify web player"],
    "open_youtube_music": ["open youtube music", "youtube music"],
    
    # Spotify Controls
    "spotify_play_pause": ["play music", "pause music", "play pause", "play spotify", "pause spotify"],
    "spotify_next": ["next song", "skip song", "next track", "skip"],
    "spotify_previous": ["previous song", "last song", "previous track", "go back"],
    "spotify_volume_up": ["volume up", "louder", "turn it up", "increase volume"],
    "spotify_volume_down": ["volume down", "quieter", "turn it down", "decrease volume"],
    "spotify_mute": ["mute", "mute music", "mute spotify"],
    "spotify_play_song": ["play song", "play track", "search and play", "spotify play"],
    
    # Gaming
    "open_steam": ["open steam", "start steam", "launch steam"],
    "open_epic_games": ["open epic games", "epic games", "epic games launcher"],
    "open_origin": ["open origin", "ea origin", "start origin"],
    "open_battlenet": ["open battle net", "battlenet", "blizzard", "battle.net"],
    "open_gog": ["open gog", "gog galaxy", "good old games"],
    "open_xbox": ["open xbox", "xbox app", "xbox game pass"],
    "open_dndbeyond": ["open dnd beyond", "open d&d beyond", "open dndbeyond"],
    
    # Productivity & Organization
    "open_notion": ["open notion", "notion"],
    "open_trello": ["open trello", "trello"],
    "open_asana": ["open asana", "asana"],
    "open_todoist": ["open todoist", "todoist"],
    "open_evernote": ["open evernote", "evernote"],
    "open_google_drive": ["open google drive", "google drive", "gdrive"],
    "open_dropbox": ["open dropbox", "dropbox"],
    "open_onedrive": ["open onedrive", "onedrive", "one drive"],
    
    # Design & Creative
    "open_photoshop": ["open photoshop", "photoshop", "adobe photoshop"],
    "open_illustrator": ["open illustrator", "illustrator", "adobe illustrator"],
    "open_figma": ["open figma", "figma"],
    "open_canva": ["open canva", "canva"],
    "open_blender": ["open blender", "blender"],
    
    # Shopping & E-commerce
    "open_amazon": ["open amazon", "amazon"],
    "open_ebay": ["open ebay", "ebay"],
    "open_etsy": ["open etsy", "etsy"],
    
    # News & Information
    "open_news": ["open news", "google news", "news"],
    "open_wikipedia": ["open wikipedia", "wikipedia"],
    
    # System Commands
    "open_settings": ["open settings", "windows settings", "system settings"],
    "open_taskmanager": ["open task manager", "task manager", "start task manager"],
    "open_controlpanel": ["open control panel", "control panel"],
    "open_cmd": ["open command prompt", "open cmd", "command prompt"],
    "open_powershell": ["open powershell", "start powershell"],
    "open_paint": ["open paint", "start paint", "mspaint"],
    "open_snipping_tool": ["open snipping tool", "snipping tool", "screenshot tool"],
    
    # Special Modes
    "wake_up": ["wake up daddy", "wake up", "daddys home", "daddy's home", "start workspace"],
    "go_offline": ["go offline", "offline mode", "stealth mode", "go silent", "be quiet"],
    "go_online": ["go online", "online mode", "come back", "wake up"],
    "conversational_mode": ["conversational mode", "switch to conversational", "enable conversational", "always listen", "continuous mode"],
    "normal_mode": ["normal mode", "switch to normal", "enable wake word", "wake word mode", "require wake word"],
    "shutdown": ["shut down", "shutdown", "turn off", "exit", "stop listening"],
    "dnd_time": ["start D&D", "open D&D", "Dungeons and Dragons", "D&D mode", "play D&D"],
    
    # Close Commands - Applications
    "close_notepad": ["close notepad", "exit notepad", "quit notepad"],
    "close_calculator": ["close calculator", "exit calculator", "close calc"],
    "close_explorer": ["close explorer", "close file explorer"],
    "close_browser": ["close browser", "close chrome", "close edge", "close firefox"],
    
    # Close Microsoft Office
    "close_word": ["close word", "exit word", "quit word"],
    "close_excel": ["close excel", "exit excel", "quit excel"],
    "close_powerpoint": ["close powerpoint", "exit powerpoint", "close ppt"],
    "close_outlook": ["close outlook", "exit outlook", "quit outlook"],
    "close_onenote": ["close onenote", "exit onenote", "quit onenote"],
    "close_teams": ["close teams", "exit teams", "quit teams"],
    "close_access": ["close access", "exit access", "quit access"],
    "close_publisher": ["close publisher", "exit publisher", "quit publisher"],
    
    # Close Messaging & Communication
    "close_discord": ["close discord", "exit discord", "quit discord"],
    "close_slack": ["close slack", "exit slack", "quit slack"],
    "close_zoom": ["close zoom", "exit zoom", "quit zoom"],
    "close_skype": ["close skype", "exit skype", "quit skype"],
    
    # Close Development Tools
    "close_vscode": ["close vscode", "close vs code", "exit vscode", "quit vscode"],
    "close_visual_studio": ["close visual studio", "exit visual studio", "quit visual studio"],
    "close_pycharm": ["close pycharm", "exit pycharm", "quit pycharm"],
    "close_sublime": ["close sublime", "exit sublime", "quit sublime text"],
    "close_atom": ["close atom", "exit atom", "quit atom"],
    
    # Close Streaming & Entertainment
    "close_spotify": ["close spotify", "exit spotify", "quit spotify"],
    
    # Close Gaming Platforms
    "close_steam": ["close steam", "exit steam", "quit steam"],
    "close_epic_games": ["close epic games", "exit epic games", "quit epic"],
    "close_origin": ["close origin", "exit origin", "quit origin"],
    "close_battlenet": ["close battle net", "exit battlenet", "quit battle net"],
    "close_gog": ["close gog", "exit gog galaxy", "quit gog"],
    "close_xbox": ["close xbox", "exit xbox", "quit xbox"],
    
    # Close Design Tools
    "close_photoshop": ["close photoshop", "exit photoshop", "quit photoshop"],
    "close_illustrator": ["close illustrator", "exit illustrator", "quit illustrator"],
    "close_blender": ["close blender", "exit blender", "quit blender"],
    
    # Close System Tools
    "close_paint": ["close paint", "exit paint", "quit paint"],
    "close_taskmanager": ["close task manager", "exit task manager"],
    "close_cmd": ["close command prompt", "close cmd", "exit cmd"],
    "close_powershell": ["close powershell", "exit powershell"],
    
    # Close All
    "close_all_apps": ["close all apps", "close everything", "quit all", "exit all apps"],
}


# ==========================
#   COMMAND HANDLERS
# ==========================


def handle_open_browser():
    """Open the default web browser."""
    if QUICK_RESPONSES:
        speak("Opening browser sir.", wait=False)
    else:
        speak("Opening your default browser sir.")
    webbrowser.open("https://www.google.com")


def handle_search(query: str):
    """Search Google for a query."""
    if not query:
        speak("What would you like me to search for sir?")
        return
    if QUICK_RESPONSES:
        speak(f"Searching {query} sir.", wait=False)
    else:
        speak(f"Searching Google for {query} sir.")
    url = "https://www.google.com/search?q=" + query.replace(" ", "+")
    webbrowser.open(url)


def handle_open_notepad():
    """Open Notepad (Windows)."""
    if QUICK_RESPONSES:
        speak("Notepad, sir.", wait=False)
    else:
        speak("Launching Notepad sir.")
    os.system("start notepad")


def handle_open_calculator():
    """Open Windows Calculator."""
    if QUICK_RESPONSES:
        speak("Calculator, sir.", wait=False)
    else:
        speak("Opening calculator sir.")
    os.system("start calc")


def handle_open_explorer():
    """Open File Explorer."""
    if QUICK_RESPONSES:
        speak("Explorer, sir.", wait=False)
    else:
        speak("Opening file explorer sir.")
    os.system("start explorer")


def handle_open_youtube():
    """Open YouTube."""
    if QUICK_RESPONSES:
        speak("YouTube, sir.", wait=False)
    else:
        speak("Opening YouTube sir.")
    webbrowser.open("https://www.youtube.com")


def handle_open_discord():
    """Open Discord."""
    if QUICK_RESPONSES:
        speak("Discord, sir.", wait=False)
    else:
        speak("Opening Discord sir.")
    os.system("start discord:")


def handle_open_dndbeyond():
    """Open D&D Beyond."""
    if QUICK_RESPONSES:
        speak("D&D Beyond, sir.", wait=False)
    else:
        speak("Opening D&D Beyond sir.")
    webbrowser.open("https://www.dndbeyond.com")


def handle_open_spotify():
    """Open Spotify."""
    if QUICK_RESPONSES:
        speak("Spotify, sir.", wait=False)
    else:
        speak("Opening Spotify sir.")
    os.system("start spotify:")


def handle_open_steam():
    """Open Steam."""
    if QUICK_RESPONSES:
        speak("Steam, sir.", wait=False)
    else:
        speak("Opening Steam sir.")
    os.system("start steam://")


def handle_open_vscode():
    """Open Visual Studio Code."""
    if QUICK_RESPONSES:
        speak("VS Code, sir.", wait=False)
    else:
        speak("Opening Visual Studio Code sir.")
    os.system("start code")


def handle_open_settings():
    """Open Windows Settings."""
    if QUICK_RESPONSES:
        speak("Settings, sir.", wait=False)
    else:
        speak("Opening Windows Settings sir.")
    os.system("start ms-settings:")


def handle_open_taskmanager():
    """Open Task Manager."""
    if QUICK_RESPONSES:
        speak("Task Manager, sir.", wait=False)
    else:
        speak("Opening Task Manager sir.")
    os.system("taskmgr")


def handle_open_controlpanel():
    """Open Control Panel."""
    if QUICK_RESPONSES:
        speak("Control Panel, sir.", wait=False)
    else:
        speak("Opening Control Panel sir.")
    os.system("control")


def handle_open_cmd():
    """Open Command Prompt."""
    if QUICK_RESPONSES:
        speak("Command Prompt, sir.", wait=False)
    else:
        speak("Opening Command Prompt sir.")
    os.system("start cmd")


def handle_open_powershell():
    """Open PowerShell."""
    if QUICK_RESPONSES:
        speak("PowerShell, sir.", wait=False)
    else:
        speak("Opening PowerShell sir.")
    os.system("start powershell")


def handle_open_github():
    """Open GitHub."""
    if QUICK_RESPONSES:
        speak("GitHub, sir.", wait=False)
    else:
        speak("Opening GitHub sir.")
    webbrowser.open("https://www.github.com")


def handle_open_reddit():
    """Open Reddit."""
    if QUICK_RESPONSES:
        speak("Reddit, sir.", wait=False)
    else:
        speak("Opening Reddit sir.")
    webbrowser.open("https://www.reddit.com")


def handle_open_twitter():
    """Open Twitter/X."""
    if QUICK_RESPONSES:
        speak("Twitter, sir.", wait=False)
    else:
        speak("Opening Twitter sir.")
    webbrowser.open("https://www.twitter.com")


def handle_open_twitch():
    """Open Twitch."""
    if QUICK_RESPONSES:
        speak("Twitch, sir.", wait=False)
    else:
        speak("Opening Twitch sir.")
    webbrowser.open("https://www.twitch.tv")


def handle_open_netflix():
    """Open Netflix."""
    if QUICK_RESPONSES:
        speak("Netflix, sir.", wait=False)
    else:
        speak("Opening Netflix sir.")
    webbrowser.open("https://www.netflix.com")


def handle_open_email():
    """Open default email client."""
    if QUICK_RESPONSES:
        speak("Email, sir.", wait=False)
    else:
        speak("Opening email sir.")
    os.system("start mailto:")


def handle_open_spotify_web():
    """Open Spotify web player."""
    if QUICK_RESPONSES:
        speak("Spotify web player, sir.", wait=False)
    else:
        speak("Opening Spotify web player sir.")
    webbrowser.open("https://open.spotify.com")


# ==========================
#   MICROSOFT OFFICE HANDLERS
# ==========================

def handle_open_word():
    """Open Microsoft Word."""
    if QUICK_RESPONSES:
        speak("Word, sir.", wait=False)
    else:
        speak("Opening Microsoft Word sir.")
    os.system("start winword")


def handle_open_excel():
    """Open Microsoft Excel."""
    if QUICK_RESPONSES:
        speak("Excel, sir.", wait=False)
    else:
        speak("Opening Microsoft Excel sir.")
    os.system("start excel")


def handle_open_powerpoint():
    """Open Microsoft PowerPoint."""
    if QUICK_RESPONSES:
        speak("PowerPoint, sir.", wait=False)
    else:
        speak("Opening Microsoft PowerPoint sir.")
    os.system("start powerpnt")


def handle_open_outlook():
    """Open Microsoft Outlook."""
    if QUICK_RESPONSES:
        speak("Outlook, sir.", wait=False)
    else:
        speak("Opening Microsoft Outlook sir.")
    os.system("start outlook")


def handle_open_onenote():
    """Open Microsoft OneNote."""
    if QUICK_RESPONSES:
        speak("OneNote, sir.", wait=False)
    else:
        speak("Opening Microsoft OneNote sir.")
    os.system("start onenote")


def handle_open_teams():
    """Open Microsoft Teams."""
    if QUICK_RESPONSES:
        speak("Teams, sir.", wait=False)
    else:
        speak("Opening Microsoft Teams sir.")
    os.system("start msteams:")


def handle_open_access():
    """Open Microsoft Access."""
    if QUICK_RESPONSES:
        speak("Access, sir.", wait=False)
    else:
        speak("Opening Microsoft Access sir.")
    os.system("start msaccess")


def handle_open_publisher():
    """Open Microsoft Publisher."""
    if QUICK_RESPONSES:
        speak("Publisher, sir.", wait=False)
    else:
        speak("Opening Microsoft Publisher sir.")
    os.system("start mspub")


# ==========================
#   SOCIAL MEDIA HANDLERS
# ==========================

def handle_open_facebook():
    """Open Facebook."""
    if QUICK_RESPONSES:
        speak("Facebook, sir.", wait=False)
    else:
        speak("Opening Facebook sir.")
    webbrowser.open("https://www.facebook.com")


def handle_open_instagram():
    """Open Instagram."""
    if QUICK_RESPONSES:
        speak("Instagram, sir.", wait=False)
    else:
        speak("Opening Instagram sir.")
    webbrowser.open("https://www.instagram.com")


def handle_open_linkedin():
    """Open LinkedIn."""
    if QUICK_RESPONSES:
        speak("LinkedIn, sir.", wait=False)
    else:
        speak("Opening LinkedIn sir.")
    webbrowser.open("https://www.linkedin.com")


def handle_open_tiktok():
    """Open TikTok."""
    if QUICK_RESPONSES:
        speak("TikTok, sir.", wait=False)
    else:
        speak("Opening TikTok sir.")
    webbrowser.open("https://www.tiktok.com")


def handle_open_pinterest():
    """Open Pinterest."""
    if QUICK_RESPONSES:
        speak("Pinterest, sir.", wait=False)
    else:
        speak("Opening Pinterest sir.")
    webbrowser.open("https://www.pinterest.com")


def handle_open_snapchat():
    """Open Snapchat."""
    if QUICK_RESPONSES:
        speak("Snapchat, sir.", wait=False)
    else:
        speak("Opening Snapchat sir.")
    webbrowser.open("https://web.snapchat.com")


# ==========================
#   MESSAGING HANDLERS
# ==========================

def handle_open_whatsapp():
    """Open WhatsApp."""
    if QUICK_RESPONSES:
        speak("WhatsApp, sir.", wait=False)
    else:
        speak("Opening WhatsApp sir.")
    webbrowser.open("https://web.whatsapp.com")


def handle_open_telegram():
    """Open Telegram."""
    if QUICK_RESPONSES:
        speak("Telegram, sir.", wait=False)
    else:
        speak("Opening Telegram sir.")
    webbrowser.open("https://web.telegram.org")


def handle_open_slack():
    """Open Slack."""
    if QUICK_RESPONSES:
        speak("Slack, sir.", wait=False)
    else:
        speak("Opening Slack sir.")
    os.system("start slack:")


def handle_open_zoom():
    """Open Zoom."""
    if QUICK_RESPONSES:
        speak("Zoom, sir.", wait=False)
    else:
        speak("Opening Zoom sir.")
    os.system("start zoommtg:")


def handle_open_skype():
    """Open Skype."""
    if QUICK_RESPONSES:
        speak("Skype, sir.", wait=False)
    else:
        speak("Opening Skype sir.")
    os.system("start skype:")


# ==========================
#   DEVELOPMENT TOOL HANDLERS
# ==========================

def handle_open_gitlab():
    """Open GitLab."""
    if QUICK_RESPONSES:
        speak("GitLab, sir.", wait=False)
    else:
        speak("Opening GitLab sir.")
    webbrowser.open("https://gitlab.com")


def handle_open_stackoverflow():
    """Open Stack Overflow."""
    if QUICK_RESPONSES:
        speak("Stack Overflow, sir.", wait=False)
    else:
        speak("Opening Stack Overflow sir.")
    webbrowser.open("https://stackoverflow.com")


def handle_open_visual_studio():
    """Open Visual Studio."""
    if QUICK_RESPONSES:
        speak("Visual Studio, sir.", wait=False)
    else:
        speak("Opening Visual Studio sir.")
    os.system("start devenv")


def handle_open_pycharm():
    """Open PyCharm."""
    if QUICK_RESPONSES:
        speak("PyCharm, sir.", wait=False)
    else:
        speak("Opening PyCharm sir.")
    os.system('start "" "C:\\Program Files\\JetBrains\\PyCharm Community Edition\\bin\\pycharm64.exe"')


def handle_open_sublime():
    """Open Sublime Text."""
    if QUICK_RESPONSES:
        speak("Sublime Text, sir.", wait=False)
    else:
        speak("Opening Sublime Text sir.")
    os.system('start "" "C:\\Program Files\\Sublime Text\\sublime_text.exe"')


def handle_open_atom():
    """Open Atom."""
    if QUICK_RESPONSES:
        speak("Atom, sir.", wait=False)
    else:
        speak("Opening Atom sir.")
    os.system('start "" "C:\\Users\\%USERNAME%\\AppData\\Local\\atom\\atom.exe"')


# ==========================
#   STREAMING & ENTERTAINMENT HANDLERS
# ==========================

def handle_open_hulu():
    """Open Hulu."""
    if QUICK_RESPONSES:
        speak("Hulu, sir.", wait=False)
    else:
        speak("Opening Hulu sir.")
    webbrowser.open("https://www.hulu.com")


def handle_open_prime_video():
    """Open Amazon Prime Video."""
    if QUICK_RESPONSES:
        speak("Prime Video, sir.", wait=False)
    else:
        speak("Opening Amazon Prime Video sir.")
    webbrowser.open("https://www.amazon.com/primevideo")


def handle_open_disney_plus():
    """Open Disney Plus."""
    if QUICK_RESPONSES:
        speak("Disney Plus, sir.", wait=False)
    else:
        speak("Opening Disney Plus sir.")
    webbrowser.open("https://www.disneyplus.com")


def handle_open_hbo():
    """Open HBO Max."""
    if QUICK_RESPONSES:
        speak("HBO Max, sir.", wait=False)
    else:
        speak("Opening HBO Max sir.")
    webbrowser.open("https://www.max.com")


def handle_open_youtube_music():
    """Open YouTube Music."""
    if QUICK_RESPONSES:
        speak("YouTube Music, sir.", wait=False)
    else:
        speak("Opening YouTube Music sir.")
    webbrowser.open("https://music.youtube.com")


# ==========================
#   GAMING PLATFORM HANDLERS
# ==========================

def handle_open_epic_games():
    """Open Epic Games Launcher."""
    if QUICK_RESPONSES:
        speak("Epic Games, sir.", wait=False)
    else:
        speak("Opening Epic Games Launcher sir.")
    os.system('start "" "com.epicgames.launcher://"')


def handle_open_origin():
    """Open EA Origin."""
    if QUICK_RESPONSES:
        speak("Origin, sir.", wait=False)
    else:
        speak("Opening EA Origin sir.")
    os.system("start origin://")


def handle_open_battlenet():
    """Open Battle.net."""
    if QUICK_RESPONSES:
        speak("Battle.net, sir.", wait=False)
    else:
        speak("Opening Battle.net sir.")
    os.system("start battlenet://")


def handle_open_gog():
    """Open GOG Galaxy."""
    if QUICK_RESPONSES:
        speak("GOG Galaxy, sir.", wait=False)
    else:
        speak("Opening GOG Galaxy sir.")
    os.system('start "" "C:\\Program Files (x86)\\GOG Galaxy\\GalaxyClient.exe"')


def handle_open_xbox():
    """Open Xbox app."""
    if QUICK_RESPONSES:
        speak("Xbox, sir.", wait=False)
    else:
        speak("Opening Xbox app sir.")
    os.system("start xboxapp:")


# ==========================
#   PRODUCTIVITY TOOL HANDLERS
# ==========================

def handle_open_notion():
    """Open Notion."""
    if QUICK_RESPONSES:
        speak("Notion, sir.", wait=False)
    else:
        speak("Opening Notion sir.")
    webbrowser.open("https://www.notion.so")


def handle_open_trello():
    """Open Trello."""
    if QUICK_RESPONSES:
        speak("Trello, sir.", wait=False)
    else:
        speak("Opening Trello sir.")
    webbrowser.open("https://trello.com")


def handle_open_asana():
    """Open Asana."""
    if QUICK_RESPONSES:
        speak("Asana, sir.", wait=False)
    else:
        speak("Opening Asana sir.")
    webbrowser.open("https://app.asana.com")


def handle_open_todoist():
    """Open Todoist."""
    if QUICK_RESPONSES:
        speak("Todoist, sir.", wait=False)
    else:
        speak("Opening Todoist sir.")
    webbrowser.open("https://todoist.com")


def handle_open_evernote():
    """Open Evernote."""
    if QUICK_RESPONSES:
        speak("Evernote, sir.", wait=False)
    else:
        speak("Opening Evernote sir.")
    webbrowser.open("https://www.evernote.com")


def handle_open_google_drive():
    """Open Google Drive."""
    if QUICK_RESPONSES:
        speak("Google Drive, sir.", wait=False)
    else:
        speak("Opening Google Drive sir.")
    webbrowser.open("https://drive.google.com")


def handle_open_dropbox():
    """Open Dropbox."""
    if QUICK_RESPONSES:
        speak("Dropbox, sir.", wait=False)
    else:
        speak("Opening Dropbox sir.")
    webbrowser.open("https://www.dropbox.com")


def handle_open_onedrive():
    """Open OneDrive."""
    if QUICK_RESPONSES:
        speak("OneDrive, sir.", wait=False)
    else:
        speak("Opening OneDrive sir.")
    webbrowser.open("https://onedrive.live.com")


# ==========================
#   DESIGN & CREATIVE TOOL HANDLERS
# ==========================

def handle_open_photoshop():
    """Open Adobe Photoshop."""
    if QUICK_RESPONSES:
        speak("Photoshop, sir.", wait=False)
    else:
        speak("Opening Adobe Photoshop sir.")
    os.system('start "" "C:\\Program Files\\Adobe\\Adobe Photoshop\\Photoshop.exe"')


def handle_open_illustrator():
    """Open Adobe Illustrator."""
    if QUICK_RESPONSES:
        speak("Illustrator, sir.", wait=False)
    else:
        speak("Opening Adobe Illustrator sir.")
    os.system('start "" "C:\\Program Files\\Adobe\\Adobe Illustrator\\Illustrator.exe"')


def handle_open_figma():
    """Open Figma."""
    if QUICK_RESPONSES:
        speak("Figma, sir.", wait=False)
    else:
        speak("Opening Figma sir.")
    webbrowser.open("https://www.figma.com")


def handle_open_canva():
    """Open Canva."""
    if QUICK_RESPONSES:
        speak("Canva, sir.", wait=False)
    else:
        speak("Opening Canva sir.")
    webbrowser.open("https://www.canva.com")


def handle_open_blender():
    """Open Blender."""
    if QUICK_RESPONSES:
        speak("Blender, sir.", wait=False)
    else:
        speak("Opening Blender sir.")
    os.system('start "" "C:\\Program Files\\Blender Foundation\\Blender\\blender.exe"')


# ==========================
#   SHOPPING & E-COMMERCE HANDLERS
# ==========================

def handle_open_amazon():
    """Open Amazon."""
    if QUICK_RESPONSES:
        speak("Amazon, sir.", wait=False)
    else:
        speak("Opening Amazon sir.")
    webbrowser.open("https://www.amazon.com")


def handle_open_ebay():
    """Open eBay."""
    if QUICK_RESPONSES:
        speak("eBay, sir.", wait=False)
    else:
        speak("Opening eBay sir.")
    webbrowser.open("https://www.ebay.com")


def handle_open_etsy():
    """Open Etsy."""
    if QUICK_RESPONSES:
        speak("Etsy, sir.", wait=False)
    else:
        speak("Opening Etsy sir.")
    webbrowser.open("https://www.etsy.com")


# ==========================
#   NEWS & INFORMATION HANDLERS
# ==========================

def handle_open_news():
    """Open Google News."""
    if QUICK_RESPONSES:
        speak("News, sir.", wait=False)
    else:
        speak("Opening Google News sir.")
    webbrowser.open("https://news.google.com")


def handle_open_wikipedia():
    """Open Wikipedia."""
    if QUICK_RESPONSES:
        speak("Wikipedia, sir.", wait=False)
    else:
        speak("Opening Wikipedia sir.")
    webbrowser.open("https://www.wikipedia.org")


# ==========================
#   ADDITIONAL SYSTEM TOOL HANDLERS
# ==========================

def handle_open_paint():
    """Open Microsoft Paint."""
    if QUICK_RESPONSES:
        speak("Paint, sir.", wait=False)
    else:
        speak("Opening Paint sir.")
    os.system("start mspaint")


def handle_open_snipping_tool():
    """Open Snipping Tool."""
    if QUICK_RESPONSES:
        speak("Snipping Tool, sir.", wait=False)
    else:
        speak("Opening Snipping Tool sir.")
    os.system("start snippingtool")


# ==========================
#   CLOSE APPLICATION HANDLERS
# ==========================

def close_process(process_name: str, app_name: str):
    """Generic function to close a process."""
    try:
        os.system(f"taskkill /F /IM {process_name} /T >nul 2>&1")
        if QUICK_RESPONSES:
            speak(f"{app_name} closed, sir.", wait=False)
        else:
            speak(f"Closing {app_name} sir.")
    except Exception as e:
        speak(f"Couldn't close {app_name}, sir.")


def handle_close_notepad():
    """Close Notepad."""
    close_process("notepad.exe", "Notepad")


def handle_close_calculator():
    """Close Calculator."""
    close_process("CalculatorApp.exe", "Calculator")


def handle_close_explorer():
    """Close File Explorer windows."""
    if QUICK_RESPONSES:
        speak("Closing Explorer, sir.", wait=False)
    else:
        speak("Closing File Explorer sir.")
    os.system('taskkill /F /IM explorer.exe >nul 2>&1 & start explorer.exe')


def handle_close_browser():
    """Close all browser windows."""
    if QUICK_RESPONSES:
        speak("Closing browsers, sir.", wait=False)
    else:
        speak("Closing all browsers sir.")
    os.system("taskkill /F /IM chrome.exe /T >nul 2>&1")
    os.system("taskkill /F /IM msedge.exe /T >nul 2>&1")
    os.system("taskkill /F /IM firefox.exe /T >nul 2>&1")


def handle_close_word():
    """Close Microsoft Word."""
    close_process("WINWORD.EXE", "Word")


def handle_close_excel():
    """Close Microsoft Excel."""
    close_process("EXCEL.EXE", "Excel")


def handle_close_powerpoint():
    """Close Microsoft PowerPoint."""
    close_process("POWERPNT.EXE", "PowerPoint")


def handle_close_outlook():
    """Close Microsoft Outlook."""
    close_process("OUTLOOK.EXE", "Outlook")


def handle_close_onenote():
    """Close Microsoft OneNote."""
    close_process("ONENOTE.EXE", "OneNote")


def handle_close_teams():
    """Close Microsoft Teams."""
    close_process("Teams.exe", "Teams")


def handle_close_access():
    """Close Microsoft Access."""
    close_process("MSACCESS.EXE", "Access")


def handle_close_publisher():
    """Close Microsoft Publisher."""
    close_process("MSPUB.EXE", "Publisher")


def handle_close_discord():
    """Close Discord."""
    close_process("Discord.exe", "Discord")


def handle_close_slack():
    """Close Slack."""
    close_process("slack.exe", "Slack")


def handle_close_zoom():
    """Close Zoom."""
    close_process("Zoom.exe", "Zoom")


def handle_close_skype():
    """Close Skype."""
    close_process("Skype.exe", "Skype")


def handle_close_vscode():
    """Close Visual Studio Code."""
    close_process("Code.exe", "VS Code")


def handle_close_visual_studio():
    """Close Visual Studio."""
    close_process("devenv.exe", "Visual Studio")


def handle_close_pycharm():
    """Close PyCharm."""
    close_process("pycharm64.exe", "PyCharm")


def handle_close_sublime():
    """Close Sublime Text."""
    close_process("sublime_text.exe", "Sublime Text")


def handle_close_atom():
    """Close Atom."""
    close_process("atom.exe", "Atom")


def handle_close_spotify():
    """Close Spotify."""
    close_process("Spotify.exe", "Spotify")


def handle_close_steam():
    """Close Steam."""
    close_process("steam.exe", "Steam")


def handle_close_epic_games():
    """Close Epic Games Launcher."""
    close_process("EpicGamesLauncher.exe", "Epic Games")


def handle_close_origin():
    """Close EA Origin."""
    close_process("Origin.exe", "Origin")


def handle_close_battlenet():
    """Close Battle.net."""
    close_process("Battle.net.exe", "Battle.net")


def handle_close_gog():
    """Close GOG Galaxy."""
    close_process("GalaxyClient.exe", "GOG Galaxy")


def handle_close_xbox():
    """Close Xbox app."""
    close_process("XboxApp.exe", "Xbox")


def handle_close_photoshop():
    """Close Adobe Photoshop."""
    close_process("Photoshop.exe", "Photoshop")


def handle_close_illustrator():
    """Close Adobe Illustrator."""
    close_process("Illustrator.exe", "Illustrator")


def handle_close_blender():
    """Close Blender."""
    close_process("blender.exe", "Blender")


def handle_close_paint():
    """Close Paint."""
    close_process("mspaint.exe", "Paint")


def handle_close_taskmanager():
    """Close Task Manager."""
    close_process("Taskmgr.exe", "Task Manager")


def handle_close_cmd():
    """Close Command Prompt."""
    close_process("cmd.exe", "Command Prompt")


def handle_close_powershell():
    """Close PowerShell."""
    close_process("powershell.exe", "PowerShell")


def handle_close_all_apps():
    """Close multiple common applications."""
    if QUICK_RESPONSES:
        speak("Closing all apps, sir.", wait=False)
    else:
        speak("Closing all applications sir.")
    
    # Close browsers
    os.system("taskkill /F /IM chrome.exe /T >nul 2>&1")
    os.system("taskkill /F /IM msedge.exe /T >nul 2>&1")
    os.system("taskkill /F /IM firefox.exe /T >nul 2>&1")
    
    # Close Office apps
    os.system("taskkill /F /IM WINWORD.EXE /T >nul 2>&1")
    os.system("taskkill /F /IM EXCEL.EXE /T >nul 2>&1")
    os.system("taskkill /F /IM POWERPNT.EXE /T >nul 2>&1")
    os.system("taskkill /F /IM OUTLOOK.EXE /T >nul 2>&1")
    
    # Close communication apps
    os.system("taskkill /F /IM Discord.exe /T >nul 2>&1")
    os.system("taskkill /F /IM Teams.exe /T >nul 2>&1")
    os.system("taskkill /F /IM slack.exe /T >nul 2>&1")
    os.system("taskkill /F /IM Zoom.exe /T >nul 2>&1")
    
    # Close dev tools
    os.system("taskkill /F /IM Code.exe /T >nul 2>&1")
    os.system("taskkill /F /IM devenv.exe /T >nul 2>&1")
    
    # Close entertainment
    os.system("taskkill /F /IM Spotify.exe /T >nul 2>&1")
    os.system("taskkill /F /IM steam.exe /T >nul 2>&1")


# ==========================
#   SPOTIFY CONTROL HANDLERS
# ==========================

def send_media_key(key_code: int):
    """Send Windows media key command."""
    import ctypes
    # Virtual key codes for media keys
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    
    ctypes.windll.user32.keybd_event(key_code, 0, KEYEVENTF_EXTENDEDKEY, 0)
    ctypes.windll.user32.keybd_event(key_code, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)


def handle_spotify_play_pause():
    """Play or pause Spotify."""
    if QUICK_RESPONSES:
        speak("Done, sir.", wait=False)
    else:
        speak("Play pause, sir.")
    # VK_MEDIA_PLAY_PAUSE = 0xB3
    send_media_key(0xB3)


def handle_spotify_next():
    """Skip to next track."""
    if QUICK_RESPONSES:
        speak("Next, sir.", wait=False)
    else:
        speak("Next track, sir.")
    # VK_MEDIA_NEXT_TRACK = 0xB0
    send_media_key(0xB0)


def handle_spotify_previous():
    """Go to previous track."""
    if QUICK_RESPONSES:
        speak("Previous, sir.", wait=False)
    else:
        speak("Previous track, sir.")
    # VK_MEDIA_PREV_TRACK = 0xB1
    send_media_key(0xB1)


def handle_spotify_volume_up():
    """Increase volume."""
    if QUICK_RESPONSES:
        speak("Louder, sir.", wait=False)
    else:
        speak("Increasing volume, sir.")
    # Send volume up key multiple times for noticeable change
    # VK_VOLUME_UP = 0xAF
    for _ in range(5):
        send_media_key(0xAF)


def handle_spotify_volume_down():
    """Decrease volume."""
    if QUICK_RESPONSES:
        speak("Quieter, sir.", wait=False)
    else:
        speak("Decreasing volume, sir.")
    # Send volume down key multiple times for noticeable change
    # VK_VOLUME_DOWN = 0xAE
    for _ in range(5):
        send_media_key(0xAE)


def handle_spotify_mute():
    """Mute/unmute volume."""
    if QUICK_RESPONSES:
        speak("Muted, sir.", wait=False)
    else:
        speak("Muting, sir.")
    # VK_VOLUME_MUTE = 0xAD
    send_media_key(0xAD)


def handle_spotify_play_song(song_query: str = ""):
    """Search and play a specific song on Spotify."""
    if not song_query:
        speak("What song would you like me to play, sir?")
        return
    
    if QUICK_RESPONSES:
        speak(f"Playing {song_query}, sir.", wait=False)
    else:
        speak(f"Searching for {song_query} on Spotify, sir.")
    
    # Open Spotify search URL
    search_query = song_query.replace(" ", "%20")
    spotify_url = f"spotify:search:{search_query}"
    
    try:
        # Try to open in Spotify app
        os.system(f'start "" "{spotify_url}"')
    except:
        # Fallback to web search
        web_url = f"https://open.spotify.com/search/{search_query}"
        webbrowser.open(web_url)


def handle_go_offline():
    """Switch to offline mode."""
    global AI_MODE
    AI_MODE = 'offline'
    speak("Going offline, sir. I'll be listening but won't respond until you bring me back online.")


def handle_go_online():
    """Switch back to online mode."""
    global AI_MODE
    # Return to previous mode (conversational if CONVERSATIONAL_MODE is True, else normal)
    AI_MODE = 'conversational' if CONVERSATIONAL_MODE else 'normal'
    speak("Back online, sir. How can I help?")


def handle_conversational_mode():
    """Switch to conversational mode."""
    global AI_MODE, CONVERSATIONAL_MODE
    AI_MODE = 'conversational'
    CONVERSATIONAL_MODE = True
    speak("Conversational mode activated, sir. You no longer need to use the wake word.")

def handle_normal_mode():
    """Switch to normal mode with wake word."""
    global AI_MODE, CONVERSATIONAL_MODE
    AI_MODE = 'normal'
    CONVERSATIONAL_MODE = False
    speak(f"Normal mode activated, sir. Please use the wake word '{WAKE_WORD}' before commands.")

def handle_wake_up():
    """Open VSCode, Spotify, and browser with multiple tabs."""
    if QUICK_RESPONSES:
        speak("Welcome home sir. Starting your workspace.", wait=False)
    else:
        speak("Welcome home sir! Let me get everything ready for you.")
    
    # Open Spotify and start playing
    os.system("start spotify:")
    # Give Spotify a moment to load, then send play command
    import time
    time.sleep(2)
    # Send media play key
    os.system('powershell -command "(New-Object -ComObject WScript.Shell).SendKeys([char]179)"')
    
    # Open VSCode
    os.system("start code")
    

    
    # Open browser with multiple tabs
    webbrowser.open("https://www.google.com")
    webbrowser.open("https://news.google.com")
    webbrowser.open("https://www.youtube.com")
    webbrowser.open("https://github.com")

    


def handle_dnd_time():
    """Open Discord and D&D Beyond for game time."""
    if QUICK_RESPONSES:
        speak("Starting D&D session sir.", wait=False)
    else:
        speak("Time for adventure sir! Opening Discord and D&D Beyond.")
    
    # Open Discord
    os.system("start discord:")
    
    # Open D&D Beyond in browser
    webbrowser.open("https://www.dndbeyond.com")


def query_ollama(user_message: str) -> Optional[str]:
    """Query Ollama for intelligent responses with maximum speed."""
    if not OLLAMA_AVAILABLE:
        logging.warning("Ollama not available")
        return None
    
    try:
        global conversation_history
        # Build system prompt with current date/time
        current_datetime = datetime.now()
        system_prompt = f"""You are {ASSISTANT_NAME}, a helpful AI assistant. Keep responses VERY brief (1-2 sentences max). Always address the user as 'sir'.
Current date: {current_datetime.strftime('%A, %B %d, %Y')}
Current time: {current_datetime.strftime('%I:%M %p')}"""
        
        # Build messages for Ollama
        messages = [{'role': 'system', 'content': system_prompt}]
        
        # Add recent conversation history (reduced from 6 to MAX_HISTORY_SIZE)
        messages.extend(conversation_history[-MAX_HISTORY_SIZE:])
        
        # Add current message
        messages.append({'role': 'user', 'content': user_message})

        # Ollama options for maximum speed
        ollama_options = {
            'num_ctx': 2048,        # Reduced context window
            'temperature': 0.7,      # Lower temperature = faster, more focused
            'top_p': 0.9,           # Nucleus sampling for speed
            'num_predict': 128,     # Limit response length for speed
        }
        
        # Get response from Ollama
        response = ollama.chat(model=OLLAMA_MODEL, messages=messages, options=ollama_options)
        ai_response = response['message']['content']
        
        # Update conversation history - keep it small
        conversation_history.append({'role': 'user', 'content': user_message})
        conversation_history.append({'role': 'assistant', 'content': ai_response})
        
        # Trim history if too large
        if len(conversation_history) > MAX_HISTORY_SIZE:
            conversation_history = conversation_history[-MAX_HISTORY_SIZE:]
        
        return ai_response
        
    except Exception as e:
        logging.error(f"Ollama error: {e}")
        return None

def handle_unknown(user_input: str = ""):
    """Handle unrecognized commands using Ollama or fallback responses."""
    # Try Ollama first for intelligent responses
    if OLLAMA_AVAILABLE and AI_MODE != 'offline' and user_input:
        # Get full response from Ollama
        ai_response = query_ollama(user_input)
        if ai_response:
            speak(ai_response)
            return
        
        logging.warning("Ollama returned no response")
    
    # Fallback to default responses
    logging.info("Using fallback response")
    if QUICK_RESPONSES:
        speak("I don't know how to do that yet sir.")
    else:
        responses = [
            "I'm not sure how to do that yet sir. Try asking about the time, calculations, or web searches.",
            "I don't know how to do that sir. You can ask me to open programs, search the web, or tell you the time.",
            "That's beyond my current capabilities sir. Try asking me to search something, open an app, or tell a joke.",
        ]
        speak(random.choice(responses))


# ==========================
#   COMMAND PROCESSOR
# ==========================

def process_command(raw_text: str) -> bool:
    """Process a recognized phrase. Returns True to continue, False to shutdown."""
    if not raw_text:
        return True

    cmd = extract_after_wake_word(raw_text)
    if cmd is None:
        return True

    if not cmd:
        if AI_MODE == 'conversational':
            return True  # Ignore empty input
        elif AI_MODE == 'normal':
            speak("Yes, sir?")
        return True

    if VERBOSE_LOGGING:
        print(f"[COMMAND] {cmd}")

    # Predictive partial matching - match even incomplete commands
    cmd_words = cmd.split()
    
    # Handle search queries with prefixes
    if cmd.startswith("search for ") or (len(cmd_words) >= 2 and cmd_words[0] == "search"):
        query = cmd.replace("search for ", "", 1).replace("search ", "", 1).strip()
        if query:
            handle_search(query)
            return True
    
    if cmd.startswith("google ") or (len(cmd_words) >= 2 and cmd_words[0] == "google"):
        query = cmd.replace("google ", "", 1).strip()
        if query:
            handle_search(query)
            return True
    
    if cmd.startswith("look up "):
        query = cmd.replace("look up ", "", 1).strip()
        if query:
            handle_search(query)
            return True
    
    # Handle Spotify play song commands
    if any(prefix in cmd for prefix in ["play song", "play track", "spotify play"]):
        # Extract song name after the command
        song_query = cmd
        for prefix in ["play song", "play track", "spotify play"]:
            if prefix in song_query:
                song_query = song_query.split(prefix, 1)[1].strip()
                break
        if song_query:
            handle_spotify_play_song(song_query)
            return True

    # Intent matching with partial phrase support
    intent_handlers = {
        "open_browser": handle_open_browser,
        "open_notepad": handle_open_notepad,
        "open_calculator": handle_open_calculator,
        "open_explorer": handle_open_explorer,
        # Microsoft Office
        "open_word": handle_open_word,
        "open_excel": handle_open_excel,
        "open_powerpoint": handle_open_powerpoint,
        "open_outlook": handle_open_outlook,
        "open_onenote": handle_open_onenote,
        "open_teams": handle_open_teams,
        "open_access": handle_open_access,
        "open_publisher": handle_open_publisher,
        # Social Media
        "open_youtube": handle_open_youtube,
        "open_facebook": handle_open_facebook,
        "open_instagram": handle_open_instagram,
        "open_twitter": handle_open_twitter,
        "open_linkedin": handle_open_linkedin,
        "open_tiktok": handle_open_tiktok,
        "open_pinterest": handle_open_pinterest,
        "open_snapchat": handle_open_snapchat,
        "open_reddit": handle_open_reddit,
        # Messaging
        "open_discord": handle_open_discord,
        "open_whatsapp": handle_open_whatsapp,
        "open_telegram": handle_open_telegram,
        "open_slack": handle_open_slack,
        "open_zoom": handle_open_zoom,
        "open_skype": handle_open_skype,
        # Development
        "open_vscode": handle_open_vscode,
        "open_github": handle_open_github,
        "open_gitlab": handle_open_gitlab,
        "open_stackoverflow": handle_open_stackoverflow,
        "open_visual_studio": handle_open_visual_studio,
        "open_pycharm": handle_open_pycharm,
        "open_sublime": handle_open_sublime,
        "open_atom": handle_open_atom,
        # Streaming
        "open_netflix": handle_open_netflix,
        "open_twitch": handle_open_twitch,
        "open_hulu": handle_open_hulu,
        "open_prime_video": handle_open_prime_video,
        "open_disney_plus": handle_open_disney_plus,
        "open_hbo": handle_open_hbo,
        "open_spotify": handle_open_spotify,
        "open_spotify_web": handle_open_spotify_web,
        "open_youtube_music": handle_open_youtube_music,
        # Gaming
        "open_steam": handle_open_steam,
        "open_epic_games": handle_open_epic_games,
        "open_origin": handle_open_origin,
        "open_battlenet": handle_open_battlenet,
        "open_gog": handle_open_gog,
        "open_xbox": handle_open_xbox,
        "open_dndbeyond": handle_open_dndbeyond,
        # Productivity
        "open_notion": handle_open_notion,
        "open_trello": handle_open_trello,
        "open_asana": handle_open_asana,
        "open_todoist": handle_open_todoist,
        "open_evernote": handle_open_evernote,
        "open_google_drive": handle_open_google_drive,
        "open_dropbox": handle_open_dropbox,
        "open_onedrive": handle_open_onedrive,
        # Design
        "open_photoshop": handle_open_photoshop,
        "open_illustrator": handle_open_illustrator,
        "open_figma": handle_open_figma,
        "open_canva": handle_open_canva,
        "open_blender": handle_open_blender,
        # Shopping
        "open_amazon": handle_open_amazon,
        "open_ebay": handle_open_ebay,
        "open_etsy": handle_open_etsy,
        # News
        "open_news": handle_open_news,
        "open_wikipedia": handle_open_wikipedia,
        # System
        "open_settings": handle_open_settings,
        "open_taskmanager": handle_open_taskmanager,
        "open_controlpanel": handle_open_controlpanel,
        "open_cmd": handle_open_cmd,
        "open_powershell": handle_open_powershell,
        "open_paint": handle_open_paint,
        "open_snipping_tool": handle_open_snipping_tool,
        # Special
        "wake_up": handle_wake_up,
        "dnd_time": handle_dnd_time,
        "go_offline": handle_go_offline,
        "go_online": handle_go_online,
        "conversational_mode": handle_conversational_mode,
        "normal_mode": handle_normal_mode,
        # Close Commands
        "close_notepad": handle_close_notepad,
        "close_calculator": handle_close_calculator,
        "close_explorer": handle_close_explorer,
        "close_browser": handle_close_browser,
        "close_word": handle_close_word,
        "close_excel": handle_close_excel,
        "close_powerpoint": handle_close_powerpoint,
        "close_outlook": handle_close_outlook,
        "close_onenote": handle_close_onenote,
        "close_teams": handle_close_teams,
        "close_access": handle_close_access,
        "close_publisher": handle_close_publisher,
        "close_discord": handle_close_discord,
        "close_slack": handle_close_slack,
        "close_zoom": handle_close_zoom,
        "close_skype": handle_close_skype,
        "close_vscode": handle_close_vscode,
        "close_visual_studio": handle_close_visual_studio,
        "close_pycharm": handle_close_pycharm,
        "close_sublime": handle_close_sublime,
        "close_atom": handle_close_atom,
        "close_spotify": handle_close_spotify,
        "close_steam": handle_close_steam,
        "close_epic_games": handle_close_epic_games,
        "close_origin": handle_close_origin,
        "close_battlenet": handle_close_battlenet,
        "close_gog": handle_close_gog,
        "close_xbox": handle_close_xbox,
        "close_photoshop": handle_close_photoshop,
        "close_illustrator": handle_close_illustrator,
        "close_blender": handle_close_blender,
        "close_paint": handle_close_paint,
        "close_taskmanager": handle_close_taskmanager,
        "close_cmd": handle_close_cmd,
        "close_powershell": handle_close_powershell,
        "close_all_apps": handle_close_all_apps,
        # Spotify Controls
        "spotify_play_pause": handle_spotify_play_pause,
        "spotify_next": handle_spotify_next,
        "spotify_previous": handle_spotify_previous,
        "spotify_volume_up": handle_spotify_volume_up,
        "spotify_volume_down": handle_spotify_volume_down,
        "spotify_mute": handle_spotify_mute,
    }
    
    for intent, patterns in INTENTS.items():
        for phrase in patterns:
            # Match if phrase is in command OR command starts with first 2+ words of phrase
            phrase_words = phrase.split()
            matches_partial = len(cmd_words) >= 2 and len(phrase_words) >= 2 and \
                             ' '.join(cmd_words[:2]) == ' '.join(phrase_words[:2])
            
            if phrase in cmd or matches_partial:
                # Special handling for shutdown
                if intent == "shutdown":
                    if QUICK_RESPONSES:
                        speak("Goodbye sir.")
                    else:
                        responses = ["Shutting down sir. Goodbye.", "Going offline sir. See you later.", "Powering down sir. Until next time."]
                        speak(random.choice(responses))
                    return False
                
                # Execute handler if exists
                if intent in intent_handlers:
                    intent_handlers[intent]()
                    return True

    handle_unknown(cmd)
    return True


# ==========================
#   MAIN LOOP
# ==========================

# Global command queue for continuous listening
command_queue = Queue()
is_running = True

# Thread pool for parallel audio processing
max_parallel_processes = 3  # Process up to 3 audio chunks simultaneously
audio_processor_pool = ThreadPoolExecutor(max_workers=max_parallel_processes)

def listening_thread(mic, source):
    """Continuously listen for audio and add to queue."""
    global is_running
    
    logging.info("Listening thread started")
    
    while is_running:
        try:
            audio = recognizer.listen(
                source,
                timeout=None,
                phrase_time_limit=10  # Reduced from 20 to 10 seconds for faster processing
            )
            logging.info("Audio captured, adding to queue")
            # Add to queue for processing
            command_queue.put(audio)
            
        except sr.WaitTimeoutError:
            continue
        except Exception as e:
            logging.error(f"Listening error: {e}")
            print(f"\r[Listening Error] {e}")
            continue


def process_single_audio(audio):
    """Process a single audio chunk (runs in thread pool)."""
    global is_running
    
    try:
        # Use faster Google API with timeout to prevent hanging
        text = recognizer.recognize_google(
            audio, 
            language="en-US",
            show_all=False  # Get single best result for speed
        ).strip()
        logging.info(f"Recognized text: '{text}'")
        print()
        if text:
            timestamp = datetime.now().strftime("%H:%M:%S")
            print(f"[{timestamp}] You: {text}")
            
            # Process the command
            should_continue = process_command(text)
            if not should_continue:
                is_running = False
                return False
        else:
            print("")
    except sr.UnknownValueError:
        logging.warning("Could not understand audio")
        print("")
    except sr.RequestError as e:
        logging.error(f"Speech recognition API error: {e}")
        print(f"\r[API Error] {e}")
        speak("I'm having trouble with the speech service, sir.")
    
    return True


def processing_thread():
    """Process commands from the queue using parallel thread pool."""
    global is_running
    
    logging.info("Processing thread started with parallel execution")
    
    active_futures = []
    
    while is_running:
        try:
            # Get audio from queue (blocks until available)
            audio = command_queue.get(timeout=1)
            
            logging.info("Submitting audio to thread pool for parallel processing")
            
            # Submit to thread pool for parallel processing
            future = audio_processor_pool.submit(process_single_audio, audio)
            active_futures.append(future)
            
            # Clean up completed futures
            active_futures = [f for f in active_futures if not f.done()]
            
            command_queue.task_done()
            
        except:
            # Timeout or empty queue, continue
            continue
    
    # Wait for remaining tasks to complete
    for future in active_futures:
        try:
            future.result(timeout=2)
        except:
            pass


def live_jarvis():
    """Main conversational loop with continuous listening."""
    global is_running
    
    logging.info("Starting Jane...")
    
    try:
        mic = get_microphone()
    except Exception as e:
        logging.error(f"Failed to get microphone: {e}")
        speak("I couldn't access the microphone, sir. Please check your audio settings.")
        return

    with mic as source:
        logging.info("Calibrating for ambient noise...")
        recognizer.adjust_for_ambient_noise(source, duration=2)
        logging.info(f"Calibration complete. Energy threshold: {recognizer.energy_threshold}")
        
        mode_name = AI_MODE.upper().replace('_', ' ')
        if AI_MODE == 'conversational':
            speak(f"I am online and ready. I'm in conversational mode - just talk to me naturally!")
            logging.info("Started in conversational mode")
        else:
            speak(f"I am online and ready. Say '{WAKE_WORD}' followed by a command.")
            logging.info("Started in normal mode")
        

        # Start the processing thread
        processor = threading.Thread(target=processing_thread, daemon=True)
        processor.start()
        logging.info("Processing thread started")
        
        # Start listening in main thread
        try:
            listening_thread(mic, source)
        except KeyboardInterrupt:
            print("\n\nKeyboard interrupt received.")
            is_running = False
            speak("Manual shutdown detected. Goodbye, sir.")
        
        # Wait for processing thread to finish
        processor.join(timeout=2)
        
        # Shutdown thread pool
        audio_processor_pool.shutdown(wait=False)


# ==========================
#   SYSTEM TRAY FUNCTIONS
# ==========================

def create_tray_icon():
    """Create a system tray icon image."""
    # Create a simple icon using PIL
    width = 64
    height = 64
    color1 = (50, 150, 200)  # Blue
    color2 = (100, 200, 250)  # Light blue
    
    image = Image.new('RGB', (width, height), color1)
    dc = ImageDraw.Draw(image)
    
    # Draw a circle
    dc.ellipse([8, 8, width-8, height-8], fill=color2, outline='white', width=3)
    
    # Draw a "J" in the center
    dc.text((20, 15), "J", fill='white')
    
    return image


def on_tray_quit(icon, item):
    """Handle quit from system tray."""
    global is_running
    is_running = False
    speak("Shutting down from system tray. Goodbye, sir.", wait=False)
    icon.stop()


def on_tray_show_status(icon, item):
    """Show current status."""
    mode_name = AI_MODE.replace('_', ' ').title()
    status_msg = f"Jane is running in {mode_name} mode"
    print(f"\n{'='*60}")
    print(f"  STATUS: {status_msg}")
    print(f"{'='*60}\n")


def on_tray_toggle_mode(icon, item):
    """Toggle between conversational and normal mode."""
    global AI_MODE, CONVERSATIONAL_MODE
    if AI_MODE == 'conversational':
        AI_MODE = 'normal'
        CONVERSATIONAL_MODE = False
        speak(f"Switching to normal mode, sir. Use wake word '{WAKE_WORD}'.")
    else:
        AI_MODE = 'conversational'
        CONVERSATIONAL_MODE = True
        speak("Switching to conversational mode, sir. No wake word needed.")


def create_tray_menu():
    """Create system tray menu."""
    return pystray.Menu(
        pystray.MenuItem("Show Status", on_tray_show_status),
        pystray.MenuItem("Toggle Mode", on_tray_toggle_mode),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", on_tray_quit)
    )


def run_with_system_tray():
    """Run Jane with system tray icon."""
    if not SYSTRAY_AVAILABLE:
        print("System tray not available. Running in console mode.")
        live_jarvis()
        return
    
    # Create system tray icon
    icon = pystray.Icon(
        "Jane AI Assistant",
        create_tray_icon(),
        "Jane AI Assistant",
        create_tray_menu()
    )
    
    # Start Jane in a separate thread
    jane_thread = threading.Thread(target=live_jarvis, daemon=True)
    jane_thread.start()
    
    # Run system tray icon (blocks until quit)
    print("\nJane is now running in the system tray!")
    print("Right-click the icon in the taskbar to access options.")
    icon.run()
    
    # Wait for Jane thread to finish
    global is_running
    is_running = False
    jane_thread.join(timeout=2)


# ==========================
#   MAIN ENTRY POINT
# ==========================

def main():
    """Main entry point."""
    try:        
        # Test internet connection for Google Speech Recognition
        try:
            import urllib.request
            urllib.request.urlopen('https://www.google.com', timeout=3)
            logging.info("Internet connection verified")
        except Exception as e:
            logging.warning(f"Internet connection test failed: {e}")

        # Check if user wants system tray mode
        if SYSTRAY_AVAILABLE:
            print("\nRunning with system tray icon...")
            run_with_system_tray()
        else:
            print("\nRunning in console mode...")
            live_jarvis()
    except Exception as e:
        import traceback
        print(f"\n[FATAL ERROR] {e}")
        print("\nFull traceback:")
        traceback.print_exc()
        try:
            speak("A critical error occurred. Shutting down.")
        except:
            pass
        print("\nPress Enter to exit...")
        input()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        print("\n" + "="*60)
        print("FATAL ERROR - Program crashed!")
        print("="*60)
        print(f"\nError: {e}")
        print("\nFull traceback:")
        traceback.print_exc()
        print("\n" + "="*60)
        print("Press Enter to exit...")
        input()
