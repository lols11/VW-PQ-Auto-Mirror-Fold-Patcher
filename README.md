# VW CC Mirror Fold V4 v1.0

**FREE FOR ALL.** BY LOLS11 · v1.0. [If you want to support me or check out my work](https://linktr.ee/lols11).

> [!WARNING]
> This software is provided as is, without warranty. Use it at your own risk. The author accepts no liability for any damage or loss resulting from its use.

V4 folds the mirrors on a brief exterior lock while terminal 30 is powered and the ignition (terminal 15) is off. Hold the rear-window lock button to change the saved setting. The factory logic still handles unfolding, the mirror selector and a short press of the rear-window lock button.

The ODX targets driver-door module **42**, SW part number **3C8959701**, HW **3C0959793C 002**. The patcher checks the PFlash layout, hook bytes, related factory routines and the bootloader. The reference `0501` and `0555` dumps have identical PFlash bytes. Their stored software versions differ in DFlash.

## Back up before flashing

- Archive the original **CFlash/PFlash firmware dump**. Keep both files if your reader exports CFlash and PFlash separately.
- With the [UDS dump macro](README_DUMP_UDS.md), keep the full dump folder, including the original `pflash.bin`, `dflash.bin`, `manifest.json` and `diagnostic.jsonl`.
- Export the module's **coding and adaptation values** in ODIS. Save its identification and DTC report with the backup.

## Build the patch

The [standalone EXE](https://github.com/lols11/VW-PQ46-Auto-Mirror-Fold-Patcher/releases/tag/v1.0) includes Python and the ODX template.

The EXE takes an existing PFlash BIN. Run the [dump macro](README_DUMP_UDS.md) separately in ODIS Engineering.

1. Double-click `doors_patch.exe` to open the window. Use **Browse** to select the original `pflash.bin`.
2. Keep `manifest.json` or `dflash.bin` from the same module beside the PFlash BIN. The patcher uses the manifest or reads the active DFlash identification record and checks its CRC16. Use **DFlash BIN** to select a differently named DFlash file. If you only have PFlash, enter the four-character F189 value from ODIS in **Software version (F189)**. Letters and digits are accepted, for example `0501` or `05XX`.
3. Click **Build patch**. The window displays the file paths and checksums or an error. Leave **Output folder** blank to create `doors-v4` next to the BIN. To rerun with another folder, enter a new path with an existing parent.

For command-line use, run [doors_patch.py](doors_patch.py) with Python 3.8 or later. Supply your local copy of `FL_3C8959701_0555_ORIGINAL_DRIVER_FIXED_OFFLINE.odx` beside the script. The generator verifies its SHA-256. The release EXE includes the verified template.

```powershell
python .\doors_patch.py "C:\Doors_dumps\pflash.bin"
python .\doors_patch.py "C:\Doors_dumps\pflash.bin" --dflash "C:\Doors_dumps\backup-dflash.bin"
python .\doors_patch.py "C:\Doors_dumps\pflash.bin" --sw-version 05XX
```

If you supply a DFlash file explicitly alongside a manifest, both sources must report the same F189. If you supply F189 manually, the patcher checks it against a manifest or an explicitly supplied DFlash file. It uses a neighboring `dflash.bin` automatically when both the manifest and the manual version are absent.

On Linux, run `python3 ./doors_patch.py /path/to/pflash.bin`. By default, the generator creates `doors-v4` beside the input BIN. Use `-o` to specify a new output directory whose parent already exists.

The input is a full 98,304-byte PFlash dump. The generator checks the application checksum and recomputes it at BIN offset `0xFE50` after patching. It also recalculates the ODX application block CRC32.

| Output | Contents |
| --- | --- |
| `pflash_v4.bin` | Full patched PFlash, including the original bootloader |
| `FL_3C8959701_<SW>_auto_mirror_fold_patch.odx` | Patched 80 KiB application at `0x28000–0x3BFFF` and the corrected RAM driver |
| `FL_3C8959701_<SW>_ORIGINAL_DRIVER_FIXED_OFFLINE.odx` | Input application and corrected RAM driver for rollback |

## Flash with ODIS Engineering

1. Complete the backup above and connect stable power for programming.
2. Open project **VW46X** and select driver-door module **42**. Confirm the part numbers, HW revision `002` and F189. In **Flash**, select the generated V4 ODX as the local flash file.
3. Check that ODIS matched the session to the correct ECU. Run the flash job and wait for the result. If ODIS rejects the session or interrupts the transfer, save the ODIS log and check the ECU state before retrying.
4. After a successful flash, compare the module identification, coding, adaptations and DTCs with the backup. Read back PFlash and compare it with `pflash_v4.bin`. Test both mirrors and confirm the setting survives module sleep and wake-up.

To roll back, select the generated `ORIGINAL_DRIVER_FIXED_OFFLINE.odx` from your dump for the same software version. ODIS acceptance of rollback remains unverified. An earlier rollback attempt returned `ODS05102`.

## Use automatic folding

1. **Enable** by turning the mirror selector to the fold position and holding the rear-window lock button for about three seconds. **Five fast flashes** confirm the change.
2. **Disable** by turning the selector to any other valid position and holding the same button for about three seconds. **Three slow flashes** confirm the change.
3. Release the button before repeating the gesture. The module reads the selector at the end of the hold. The LED flashes when the setting changes, then resumes showing the state of the rear-window lock.
4. To fold the mirrors with the feature enabled, switch off the ignition, close the doors and lock the car with a short press on the remote or with KESSY. The setting persists across power cycles. The factory state defaults to enabled.

## Verification

The reference V4 for `0555` passed 30 firmware tests and eight bootloader-parser cases offline. The generator reproduces the reference BIN byte for byte. Both generated ODX files carry a credit comment before the root element. The `0555` application data and CRC32 match the reference ODX. The generator also produces an offline-verified ODX for `0501`. The Windows EXE passed both inputs under Wine in Windows 7 mode. V4 flashing, rollback and mirror operation still require testing on the ECU.

## Rebuild the Windows EXE

Use CPython 3.8.10 x64 with Tcl/Tk installed. Place your local `clippy.ico` and the verified ODX template beside the Python files. Run these commands in PowerShell from the source folder.

```powershell
python -m pip install pyinstaller==4.10 pyinstaller-hooks-contrib==2022.3 pefile==2023.2.7 pywin32-ctypes==0.2.3 setuptools==65.7.0 altgraph==0.17.4
python -m PyInstaller --clean --onefile --windowed --noupx --name doors_patch --icon clippy.ico --add-data "clippy.ico;." --add-data "FL_3C8959701_0555_ORIGINAL_DRIVER_FIXED_OFFLINE.odx;." doors_patch_gui.py
```

The executable is written to `dist\doors_patch.exe`.

## Licenses

Both MIT and Beerware Revision 42 apply to the project tools. Click **Licenses** in the GUI or run `python doors_patch.py --license` to read both texts. [MIT](LICENSE) · [Beerware](LICENSE-BEERWARE)

The EXE includes CPython 3.8.10, Tcl/Tk 8.6.9 and the PyInstaller 4.10 bootloader. [Python notices](licenses/Python.txt) · [Tcl notices](licenses/Tcl.txt) · [Tk notices](licenses/Tk.txt) · [PyInstaller notices](licenses/PyInstaller.txt)
