# TextIT!

**Offline video-to-subtitle app for Windows.** TextIT! turns videos and audio files into `.srt` subtitles and readable text transcripts, using [Whisper](https://github.com/openai/whisper) through [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Everything runs on your own PC, so recordings are never uploaded anywhere.

![Python](https://img.shields.io/badge/Python-3.12-blue) ![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-lightgrey) ![Speech](https://img.shields.io/badge/speech--to--text-faster--whisper-green)

## Features

- **Subtitles and transcripts:** each file gets `name.srt` and `name.transcript.txt`, a readable transcript with a timestamp per paragraph.
- **Fully offline:** speech recognition runs locally. Internet is only needed once, to download a model.
- **Drag and drop:** drop videos or whole folders onto the window, or right-click in Explorer and choose **Send to → TextIT!**
- **Two speeds:** *Quick* (`base.en`, fastest, good for clear audio) or *Accurate* (`small.en`, the default).
- **Other languages:** switch on **Recording isn't in English** to use a multilingual model with automatic language detection.
- **Word list:** teach it names and terms to expect, and fix recurring mistakes (for example `extender = Extenda`).
- **Batch friendly:** re-run on a folder and files that are already done are skipped, unless you choose to replace them.
- **Readable subtitles:** at most two lines of 42 characters and 7 seconds per subtitle.
- **Responsive:** each run happens in its own background process, so **Stop** is quick and a crash can't freeze the window.
- **Command line** for scripting, and a **one-click installer** that needs no admin rights.

Supported formats: `mp4, mkv, mov, avi, webm, m4v, wmv, flv, mpg, mpeg, ts, 3gp, mp3, wav, m4a, aac, flac, ogg, opus, wma`

## Install and use

1. Download **TextIT-Setup.exe** from the latest build (see [Build](#build)) and run it. No admin rights needed. If Windows shows "Windows protected your PC", click **More info → Run anyway**.
2. Open **TextIT!** from the desktop shortcut or the Start menu.
3. Add videos: drag them onto the window, click **Add videos** / **Add folder**, or use **Send to → TextIT!** in Explorer.
4. Pick **Quick** or **Accurate** and press **Start**.

Files are saved next to each video unless you choose one output folder. Switch off **Also save a text transcript** if you only want subtitles.

To uninstall: **Settings → Apps → TextIT! → Uninstall**.

## Command line

```bat
run.bat --cli "C:\Videos" --speed quick
run.bat --cli video1.mp4 video2.mkv --output-dir "C:\Subs" --overwrite
run.bat --cli "C:\Videos" --other-language     :: not English, language detected automatically
run.bat --cli "C:\Videos" --no-transcript      :: subtitles only
```

| Option | What it does |
|---|---|
| `--speed quick\|accurate` | Choose the model (default: `accurate`) |
| `--other-language` | Use the multilingual model with language detection |
| `--output-dir DIR` | Save all output in one folder |
| `--no-recursive` | Don't look inside subfolders |
| `--overwrite` | Replace existing subtitles and transcripts |
| `--no-transcript` | Only save `.srt` files |
| `--word-list FILE` | Use a word list from a text file |

## Build

Requirements: Windows 10/11 and internet. You don't need Python installed, and your system Python is not touched.

```bat
.\setup.bat     :: once: private Python 3.12 + libraries in .tools\ and .venv\
.\run.bat       :: run the app from source
.\build.bat     :: build dist\TextIT-Setup.exe and dist\TextIT-win64.zip
```

- `build.bat` runs `setup.bat` itself, so on a fresh copy you can go straight to `build.bat`.
- `build.bat none` leaves the speech models out for a smaller installer; they download on first use.
- Delete `.tools\` and `.venv\` to remove the private Python completely.

**GitHub Actions:** run the **Build TextIT** workflow from the Actions tab. The installer and zip appear as build artifacts.

## How it works

1. **Collect** media files from the selected files and folders.
2. **Transcribe** with faster-whisper, giving the model the terms from your word list as hints.
3. **Segment** the word timings into subtitle cues that respect line length and duration limits.
4. **Fix** recurring mistakes using the word list, then write the `.srt` file and the paragraph transcript.

## Tech stack

Python 3.12 · faster-whisper (CTranslate2) · PyAV · CustomTkinter · tkinterdnd2 · PyInstaller · Inno Setup · uv · GitHub Actions

## Project structure

```
textit.py            the app: window, command line and transcription
requirements.txt     Python dependencies
setup.bat / run.bat  set up the private Python and run from source
build.bat            build the installer and zip
TextIT.spec          PyInstaller build settings
installer.iss        Inno Setup installer script
.github/workflows/   GitHub Actions build
```
