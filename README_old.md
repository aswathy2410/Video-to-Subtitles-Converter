# TextIT!

Turns videos (and audio files) into `.srt` subtitles and readable text transcripts. Runs fully on the user's own PC, so nothing is uploaded anywhere.

## For users

1. Run **TextIT-Setup.exe** (no admin rights needed). If Windows shows "Windows protected your PC", click **More info -> Run anyway**.
2. Open **TextIT!** from the desktop shortcut or the Start menu.
3. Drag videos or folders onto the window, click **Add videos** / **Add folder**, or right-click videos in Explorer -> **Send to -> TextIT!**.
4. Pick **Quick** or **Accurate** and press **Start**.

To uninstall: Settings -> Apps -> TextIT! -> Uninstall.

Each video gets `name.srt` (subtitles) and `name.transcript.txt` (a readable transcript with a timestamp per paragraph), saved next to the video unless you choose one folder. Switch off **Also save a text transcript** if you only want subtitles.
Videos that are already done are skipped unless **Replace files that already exist** is on, so you can re-run on a folder to pick up new videos.

**Speed:** *Quick* is the fastest and fine for clear audio. *Accurate* (the default) is more accurate but takes noticeably longer.
TextIT! is tuned for English. For other languages, switch on **Recording isn't in English**; that model is downloaded the first time (needs internet once).

## For whoever builds it

Requirements: Windows 10/11 and internet. No Python needed, and system Python is not touched.

Open this folder in VS Code, open the terminal (Ctrl + `) and run:

```
.\setup.bat     # once: private Python 3.12 + libraries into .tools\ and .venv\
.\run.bat       # try the app straight from the code
.\build.bat     # make dist\TextIT-Setup.exe (share this) and dist\TextIT-win64.zip
```

`build.bat` runs `setup.bat` itself, so on a fresh copy you can also go straight to `build.bat`.
`build.bat none` leaves the speech models out (smaller installer; they download on first use).
Delete `.tools\` and `.venv\` to remove the private Python completely.

Or push this folder to GitHub and run the **Build TextIT** workflow (Actions tab); the installer and zip appear as build artifacts.

## Command line (optional)

```
run.bat --cli "C:\Videos" --speed quick
run.bat --cli video1.mp4 video2.mkv --output-dir "C:\Subs" --overwrite
run.bat --cli "C:\Videos" --other-language     # not English: language detected automatically
run.bat --cli "C:\Videos" --no-transcript      # subtitles only
```
