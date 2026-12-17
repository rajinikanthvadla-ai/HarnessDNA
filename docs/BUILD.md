# Build and packaging

Source CLI and desktop use Python 3.11+. Tk must be available for the desktop.

From the repository, test and build on the target operating system:

```sh
python -m pip install pyinstaller==6.19.0
python -m unittest discover -s tests -v
python -m PyInstaller --clean --noconfirm --onefile --name hdna desktop_entry.py
python -m PyInstaller --clean --noconfirm --windowed --name HarnessDNA desktop_entry.py
```

On macOS keep the `hdna` companion binary alongside `HarnessDNA.app`.
On Windows keep `hdna.exe` beside the `HarnessDNA` application directory,
or copy it into that directory for the GUI to locate. On Windows this
packaged CLI must keep its console subsystem for stdio MCP.

CI creates experimental build artifacts for macOS and Windows. They are not
signed/notarized; production installers and verified client integration
are forthcoming. Do not bypass OS security warnings for an untrusted build.
