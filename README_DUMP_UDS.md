# Dump door firmware over UDS

**Free for all by lols11.** [If you want to support me or check out my work](https://linktr.ee/lols11).

Run [doors_dump.py](doors_dump.py) as a **Jython 2.7** macro in ODIS Engineering. The macro reads memory through the running door application.

1. Connect the diagnostic interface, switch on the ignition and select project **VW46X** in ODIS Engineering. Stop other macros and cyclic diagnostics for the door ECU.
2. Select driver-door module **42**. ODIS handles routing and ISO-TP using logical address `0x42`. The macro records the ECU part numbers and software version. The module must support the UDS session and memory layout below.
3. Open and run `doors_dump.py` in the ODIS macro editor. By default, the macro writes to `<java user.home>\Doors_dumps\Doors_<timestamp>_<index>`. Set `OUTPUT_ROOT` to change the location, for example `r"C:\Doors_dumps"`.
4. Wait for `COMPLETE` in the console and `manifest.json`. Archive the full dump folder. Pass `pflash.bin` to the [patch generator](README.md#build-the-patch) with `manifest.json` beside it.

| File | Physical MCU range | UDS address range | Size |
| --- | --- | --- | ---: |
| `pflash.bin` | `0x28000–0x3FFFF` | `0x828000–0x83FFFF` | 98,304 bytes |
| `dflash.bin` | `0x04400–0x053FF` | `0x000400–0x0013FF` | 4,096 bytes |

The macro reads DIDs `F187`, `F189` and `F191`, enters application session `10 60` and performs SecurityAccess `27 03/04`. It reads DFlash, then PFlash, using `23` (ReadMemoryByAddress) in 256-byte chunks within 16 KiB bank boundaries. When the reads finish, the macro returns to default session `10 01`, reads the identifiers again and closes the protocol.

`manifest.json` records ECU identification, file sizes and SHA-256 digests. `diagnostic.jsonl` records the UDS requests, responses and timing. If the status is `INCOMPLETE`, check the last request and response. The BIN files may be partial. The progress can reach 100% before the session and protocol close.

Keep the original **CFlash/PFlash dump** and both files from the macro as described in [Back up before flashing](README.md#back-up-before-flashing). Export the module's **coding and adaptations** in ODIS and store them alongside the dump.

Both [MIT](LICENSE) and [Beerware Revision 42](LICENSE-BEERWARE) apply to the macro.
