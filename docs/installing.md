# Installing sci2audio

sci2audio 1.5.0 comes as an installer for each system, with everything it needs inside: Python, sci2audio and an audio-only ffmpeg. Download the file for your system from the [release page](https://github.com/dubidu22/sci2audio/releases/latest).

| Your computer | File | Size |
|---|---|---|
| Mac with an Apple chip (M1 or newer), macOS 14 (Sonoma) or newer | `sci2audio-1.5.0-macos-arm64.dmg` | about 380 MB |
| Windows 10 (version 1809 or newer) or Windows 11, 64-bit | `sci2audio-1.5.0-windows-x64-setup.exe` | about 280 MB |
| Linux, 64-bit (x86_64), glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 and later) | `sci2audio-1.5.0-linux-x86_64.AppImage` | about 430 MB |

Intel Macs are not supported: PyTorch, which runs the voice, no longer publishes builds for them.

The installers are not signed with a paid certificate, so macOS and Windows warn the first time. The steps below get past that warning once. To check that a download is the file the release workflow built, see [Checking a download](#checking-a-download).

## macOS

1. Open the `.dmg` and drag **sci2audio** onto **Applications**.
2. Open sci2audio from Applications. macOS says it "cannot verify" the app; click **Done** (not "Move to Bin").
3. Open **System Settings → Privacy & Security**, scroll down to the line about sci2audio and click **Open Anyway**, then confirm with your password or Touch ID.
4. From then on sci2audio opens normally.

In Terminal instead of steps 2 and 3: `xattr -dr com.apple.quarantine /Applications/sci2audio.app`

sci2audio opens in a window of its own. Closing the window stops it; while an audiobook is being made, it asks first.

The command line is inside the app: `/Applications/sci2audio.app/Contents/MacOS/sci2audio --help`.

To replace an older version, quit it, drag the new sci2audio onto **Applications** and choose **Replace**; your audiobooks, voice files, library and settings stay. (1.4.0 did not open from Finder or the Dock; 1.4.1 and later do, #716.)

## Windows

1. Run `sci2audio-1.5.0-windows-x64-setup.exe`. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
2. The installer needs no administrator rights: it installs sci2audio for you alone, in `%LOCALAPPDATA%\Programs\sci2audio`, and adds it to the Start menu.
3. Start **sci2audio** from the Start menu. It opens in a window of its own (Microsoft Edge WebView2, part of Windows 11 and current Windows 10). Where WebView2 is missing, sci2audio opens in your default browser instead, with a **Quit sci2audio** item in its menu.

The command line: `"%LOCALAPPDATA%\Programs\sci2audio\sci2audio.exe" --help`.

The installer always installs into your user folder. If your Windows user name holds a letter outside ASCII, such as "ö", the voice cannot start, English or German; sci2audio says so (#755).

To remove it: **Settings → Apps → Installed apps → sci2audio → Uninstall**.

## Linux

1. Make the file executable: `chmod +x sci2audio-1.5.0-linux-x86_64.AppImage` (or tick "Allow executing file as program" in its properties).
2. Run it: `./sci2audio-1.5.0-linux-x86_64.AppImage`. It needs FUSE, which most desktops have. Without FUSE, run it with `--appimage-extract-and-run` as the first argument.

On Linux sci2audio opens in your default browser. The menu has **Quit sci2audio**; sci2audio also stops by itself after 15 minutes in which nothing asked for anything while no audiobook is being made.

With arguments, the same file is the command line: `./sci2audio-1.5.0-linux-x86_64.AppImage --help`.

### With your package manager (from the release after 1.5.0)

The release page also holds a `.deb` (Ubuntu 22.04 and later, Debian 12 and later) and an `.rpm` (Fedora 39 and later) of the same program:

- Ubuntu, Debian: `sudo apt install ./sci2audio_<version>_amd64.deb`
- Fedora: `sudo dnf install ./sci2audio-<version>-1.x86_64.rpm`

The package puts sci2audio in `/opt/sci2audio`, the command `sci2audio` on your PATH and an entry in your desktop's application menu. It needs no other package, runs no script while it installs, and uses no network. `sci2audio` alone opens the app in your browser; with arguments it is the command line (`sci2audio --help`). To remove it: `sudo apt remove sci2audio` or `sudo dnf remove sci2audio`; your audiobooks, voice files, library and settings stay.

## The AI chooser's key

The AI chooser is off unless you turn it on (see Privacy in the README). The installers after 1.5.0 include Anthropic's client library, which it needs; the key of your own Anthropic account they cannot include. There are two ways to give it.

**1. In Settings (every system).** Turn the AI chooser on in Settings; a field for the key appears under the switch. Paste the key and press "Store the key". sci2audio keeps it in the operating system's keychain: the Keychain on macOS, the Credential Manager on Windows, and a Secret Service such as GNOME Keyring or KWallet on Linux. It is never written to a file of sci2audio's, never shown again, and "Remove the stored key" takes it out. sci2audio looks in the keychain only while the chooser is on, and the command line only for a command given `--ai`. On macOS the system may ask once whether sci2audio may use the keychain, and again after each update of sci2audio, since every build is signed anew; choose "Always Allow". On Linux the field is greyed out when no Secret Service runs; then use the variable below.

**2. The environment variable `ANTHROPIC_API_KEY`.** A key set there comes first: while it is set, a key stored in Settings waits. The variable must be set where sci2audio is started; Settings says which key is used.

- **macOS:** an app opened from Finder, the Dock or Launchpad does not see variables set in a shell profile such as `~/.zshrc`. Either run `launchctl setenv ANTHROPIC_API_KEY your-key` in Terminal and then open sci2audio (quit it first if it is open; the setting lasts until you log out or restart), or set the variable in Terminal and start the command line inside the app from there: `/Applications/sci2audio.app/Contents/MacOS/sci2audio convert paper.pdf --ai`.
- **Windows:** set a user environment variable: search the Start menu for "Edit environment variables for your account" and add `ANTHROPIC_API_KEY`, or run `setx ANTHROPIC_API_KEY "your-key"` in a terminal. Then start sci2audio again; programs that were already open do not see the new variable.
- **Linux:** it depends on how your session starts programs. Started from a terminal, the AppImage sees the variables of that shell (`export ANTHROPIC_API_KEY=your-key`, then `./sci2audio-1.5.0-linux-x86_64.AppImage`). Started from a desktop launcher or file manager, it sees only what the desktop session was given, which a shell profile often is not; on a systemd desktop, a line `ANTHROPIC_API_KEY=your-key` in a file under `~/.config/environment.d/` reaches it after you log in again.

A command typed in a terminal can stay in the shell's history, and a variable set for your whole session can be read by every program you start; the keychain avoids both.

## The voices: the one download

The first time you make an audiobook, sci2audio asks to download the voices: the Kokoro model with its English voices and a spaCy English model (about 355 MB, from huggingface.co and github.com), and the German voice Thorsten (about 330 MB, from huggingface.co). It lists every file with its size and licence and downloads only after you agree. You can fetch one language only. Apart from the update check you can turn on in Settings, this is the only time sci2audio uses the internet, and only when you ask; everything else, the reading and the speaking, happens on your computer.

## Where your files are

| What | macOS | Windows | Linux |
|---|---|---|---|
| Audiobooks (unless you choose another folder) | `~/Documents/sci2audio` | `Documents\sci2audio` | `~/Documents/sci2audio` |
| Voice files, the library, your captures, speech caches | `~/Library/Application Support/sci2audio` | `%LOCALAPPDATA%\sci2audio` | `~/.local/share/sci2audio` |
| Settings | `~/Library/Application Support/sci2audio` | `%APPDATA%\sci2audio` | `~/.config/sci2audio` |
| The app's start-up log | `~/Library/Logs/sci2audio/app.log` | `%LOCALAPPDATA%\sci2audio\Logs\app.log` | `~/.local/state/sci2audio/log/app.log` |
| Temporary job files | `~/Library/Caches/sci2audio` | `%LOCALAPPDATA%\sci2audio\Cache` | `~/.cache/sci2audio` |

The speech cache (the spoken sentences kept for a quick rerun, often hundreds of MB per book) is the `chunks` folder in each document's folder, and sci2audio can always make it again, so each job marks it for backups to skip. On every system it holds a `CACHEDIR.TAG` file, the standard mark that backup tools honour when asked to (Borg and restic with `--exclude-caches`). On macOS it also gets the exclusion `tmutil addexclusion` sets, so Time Machine skips it. Windows has no comparable general mark, so there, exclude the folder in your backup tool if you want to. When a mark can't be set, the job goes on as usual.

Only one sci2audio with the interface runs at a time: starting it again brings the running one's window forward (or opens its page in the browser again) and ends. While it runs it keeps a small file, `app.lock`, in the second folder above, so that a second start can find it; a lock left behind by a crash is replaced at the next start.

On Windows the installer adds sci2audio to the "Open with" list of PDF, EPUB, Markdown and text files, for you only and never as the default program; the uninstaller takes it away again. On Linux the `.deb` and `.rpm` offer the same through their desktop entry, and the AppImage once a tool such as AppImageLauncher has added it to your menu. Opening a file with sci2audio starts it on that file's page, or, while it runs, the running sci2audio opens the file. On macOS the Finder's "Open With" lists sci2audio for the same four types, never as their default, at its start and while it runs; while `sci2audio ui` runs, the app hands the file to it. From a terminal, `sci2audio-app FILE...` does the same.

The privacy page in sci2audio lists the folders on your computer. Uninstalling removes the program only and keeps all of these; delete the folders by hand to remove them too.

The start-up log holds when the app started and stopped, its version, whether it opened a window or the browser, and why it could not start. It holds no file names, no text and no requests. Attach it to a tester report if sci2audio does not start.

## Checking a download

Each release lists `SHA256SUMS.txt`. Compare the file's checksum with the line for it:

- macOS and Linux: `shasum -a 256 <file>` (or `sha256sum <file>`)
- Windows (PowerShell): `Get-FileHash <file>`

With the GitHub command line you can also check that the release workflow built the file from this repository: `gh attestation verify <file> --repo dubidu22/sci2audio`.

## The source

sci2audio is free software under the GNU General Public License, version 3 or later. Each installer has a `licenses` folder with the licence of every part. The release page holds the complete source: `sci2audio-1.5.0.tar.gz`, and `sci2audio-1.5.0-sources.tar` with FFmpeg, LAME and espeak-ng, the script that builds the bundled ffmpeg, and the Linux AppImage's runtime with the libfuse and squashfuse it links.

## With uv instead

For the command line on its own, or to follow development, install sci2audio with [uv](https://docs.astral.sh/uv/) as the README describes. That install and an installer can live side by side; they share the voice files, the library and the settings.

## Feedback

Tell us what worked and what did not: [open a tester report](https://github.com/dubidu22/sci2audio/issues/new?template=tester-report.yml). Say which installer and system you used, and attach the start-up log if sci2audio did not start.
