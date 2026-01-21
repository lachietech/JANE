# JANE - Voice Assistant

JANE is an AI-powered voice assistant that uses speech recognition and natural language processing to interact with users through voice commands. It features conversational AI capabilities powered by Ollama and natural-sounding text-to-speech.

## Features

- 🎤 **Voice Recognition** - Listens and responds to voice commands
- 🤖 **AI-Powered** - Uses Ollama with Gemma 3 4B model for intelligent responses
- 🗣️ **Natural Speech** - Edge TTS with British English voice (fallback to pyttsx3)
- 💬 **Conversational Mode** - Continuous conversation without wake word
- 🎮 **System Tray Integration** - Runs in background with tray icon
- 📝 **Context Awareness** - Maintains conversation history for natural dialogue
- ⚡ **Performance Optimized** - Fast response times with minimal latency

## Prerequisites

Before setting up JANE, ensure you have the following installed:

### Required Software

1. **Python 3.8 or higher**
   - Download from [python.org](https://www.python.org/downloads/)
   - Make sure to check "Add Python to PATH" during installation

2. **Ollama**
   - Download and install from [ollama.com](https://ollama.com)
   - Required for AI functionality

3. **Git** (optional, for version control)
   - Download from [git-scm.com](https://git-scm.com)

### System Requirements

- **Operating System**: Windows 10/11 (primary), Linux, macOS
- **RAM**: Minimum 8GB (16GB recommended for optimal AI performance)
- **Microphone**: Required for voice input
- **Speakers/Headphones**: Required for audio output

## Installation

### Step 1: Clone or Download the Project

```bash
# Using Git
git clone <repository-url>
cd JANE

# Or download and extract the ZIP file
```

### Step 2: Install Python Dependencies

Open PowerShell or Command Prompt in the project directory and run:

```powershell
# Install required packages
pip install -r requirements.txt
```

If `requirements.txt` doesn't exist, install packages manually:

```powershell
pip install pyttsx3 SpeechRecognition pygame edge-tts ollama pystray Pillow pyaudio
```

**Note for Windows users:** If `pyaudio` installation fails, download the appropriate wheel file from [here](https://www.lfd.uci.edu/~gohlke/pythonlibs/#pyaudio) and install it:

```powershell
pip install PyAudio-0.2.11-cp311-cp311-win_amd64.whl
```

### Step 3: Install Ollama Model

After installing Ollama, download the required AI model:

```powershell
ollama pull gemma3:4b
```

This will download the Gemma 3 4B model (approximately 2.5GB).

### Step 4: Test the Installation

Run the test script to verify Ollama connectivity:

```powershell
python test.py
```

You should see a response from the AI model.

## Configuration

Edit the configuration section in `jane.py` (lines 56-80) to customize:

```python
# Assistant Settings
ASSISTANT_NAME = "Jane"          # Change assistant name
WAKE_WORD = "jane"               # Wake word for activation

# Performance Settings
QUICK_RESPONSES = True           # Use shorter responses
CONVERSATIONAL_MODE = True       # Continuous conversation mode

# Voice Settings
EDGE_VOICE = "en-GB-SoniaNeural" # Voice for Edge TTS
OLLAMA_MODEL = 'gemma3:4b'       # AI model to use

# Conversation History
MAX_HISTORY_SIZE = 4             # Number of messages to remember
```

### Available Voice Options

To change the voice, update `EDGE_VOICE` to one of these:

- `en-GB-SoniaNeural` - British English Female (default)
- `en-US-JennyNeural` - American English Female
- `en-US-GuyNeural` - American English Male
- `en-AU-NatashaNeural` - Australian English Female

See [Microsoft Edge TTS voices](https://speech.microsoft.com/portal/voicegallery) for more options.

## Usage

### Running the Application

#### Basic Mode

```powershell
python jane.py
```

#### System Tray Mode

The assistant will automatically start with a system tray icon. Right-click the tray icon to:
- Exit the application
- View status
- Access quick controls (if configured)

### Voice Commands

In **Conversational Mode** (default), simply speak naturally without using the wake word:

- "What's the weather like today?"
- "Tell me a joke"
- "Set a reminder for 3 PM"
- "What time is it?"

In **Normal Mode**, start commands with the wake word:

- "Jane, what's the time?"
- "Jane, tell me about Python"

### Special Commands

- **"exit"** / **"quit"** / **"goodbye"** - Stop the assistant
- **"stop listening"** - Pause voice recognition
- **"start listening"** - Resume voice recognition

### Keyboard Controls

- **Ctrl+C** - Gracefully shut down the assistant

## Building Executable

To create a standalone executable:

### Install PyInstaller

```powershell
pip install pyinstaller
```

### Build the Executable

```powershell
pyinstaller jane.spec
```

The executable will be created in the `dist/` folder.

### Running the Executable

```powershell
cd dist\jane
jane.exe
```

## Troubleshooting

### Microphone Not Working

1. Check microphone permissions in Windows Settings
2. Test microphone with Windows Voice Recorder
3. Try setting a specific microphone device:
   ```python
   MIC_DEVICE_INDEX = 0  # Change to your microphone index
   ```

### Ollama Connection Issues

1. Verify Ollama is running:
   ```powershell
   ollama list
   ```

2. Test model availability:
   ```powershell
   ollama run gemma3:4b
   ```

3. Check if Ollama service is running in Task Manager

### Audio Playback Issues

1. Ensure speakers/headphones are connected
2. Check Windows audio settings
3. Verify pygame is properly installed:
   ```powershell
   python -c "import pygame; pygame.mixer.init(); print('OK')"
   ```

### Edge TTS Not Working

If Edge TTS fails, the assistant will automatically fallback to pyttsx3. To force pyttsx3:

```python
USE_EDGE_TTS = False
```

### Import Errors

If you see import errors, reinstall dependencies:

```powershell
pip install --force-reinstall pyttsx3 SpeechRecognition pygame edge-tts ollama pystray Pillow
```

## Logs

Application logs are saved to `jane.log` in the project directory. Check this file for detailed error information.

## System Requirements for Different AI Models

If you want to use a different Ollama model, adjust based on your system:

| Model | RAM Required | Performance |
|-------|-------------|-------------|
| gemma3:4b | 8GB | Fast (default) |
| llama2:7b | 12GB | Balanced |
| mistral:7b | 12GB | Balanced |
| llama2:13b | 16GB+ | High quality |

Change the model in configuration:
```python
OLLAMA_MODEL = 'mistral:7b'
```

Then pull the new model:
```powershell
ollama pull mistral:7b
```

## Performance Tips

1. **For faster responses:**
   - Set `QUICK_RESPONSES = True`
   - Reduce `MAX_HISTORY_SIZE` to 2
   - Use smaller AI models (gemma3:4b)

2. **For better quality:**
   - Set `QUICK_RESPONSES = False`
   - Increase `MAX_HISTORY_SIZE` to 6-8
   - Use larger models (mistral:7b or llama2:13b)

3. **For lower resource usage:**
   - Use pyttsx3 instead of Edge TTS
   - Disable conversational mode
   - Use minimal logging

## Project Structure

```
JANE/
├── jane.py          # Main application file
├── jane.spec        # PyInstaller build specification
├── test.py          # Ollama connectivity test
├── jane.log         # Application log file (generated)
├── README.md        # This file
├── requirements.txt # Python dependencies (create if needed)
└── build/           # Build artifacts (generated)
```

## Contributing

To contribute to JANE:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

[Specify your license here]

## Support

For issues, questions, or feature requests:
- Check the logs in `jane.log`
- Review troubleshooting section above
- Open an issue on the repository

## Credits

- **Speech Recognition**: Google Speech Recognition API
- **Text-to-Speech**: Microsoft Edge TTS, pyttsx3
- **AI Model**: Ollama with Gemma 3
- **UI**: pystray for system tray integration

---

**Version**: 1.0  
**Last Updated**: January 2026  
**Author**: [Your Name]
