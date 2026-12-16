# Printing and assembly

<p align="center"><img src="images/exploded.png" alt="Exploded view" width="460"></p>

## Files

All in [`hardware/enclosure`](../hardware/enclosure):

| File | What |
|---|---|
| `stl/homeegg_shell.stl` | Front shell: egg outline, screen opening, sensor hole, USB-C cutout, battery cavity behind the board, 4 screw bosses |
| `stl/homeegg_lid.stl` | Back lid: 2 magnet pockets, 4 screw holes |
| `stl/homeegg_wall_plate.stl` | Wall plate: 2 magnet pockets, 2 screw holes for the wall |
| `homeegg_case.scad` | Parametric source (OpenSCAD). Set `part` to `shell`, `lid` or `wall_plate` |
| `homeegg_assembly.scad` | All parts with stand-in models of the board, battery and sensor; `explode` and `show_back` options |

Outside size: **80.3 x 94.3 x 28.4 mm**.

## Measure before you print

A few numbers in `homeegg_case.scad` are estimates. Measure your board and sensor when they arrive and adjust:

| Parameter | Estimate | Measure |
|---|---|---|
| `board_stack_h` | 11 mm | Glass front to tallest part on the back |
| `usb_z` | 8.0 mm | Glass front to the centre of the **UART** USB-C port |
| `usb_angle` | 317° | Angle of the UART port, seen from the back |
| `pir_d` | 10.5 mm | AM312 lens diameter |

Re-export the STLs from OpenSCAD after changing them (`openscad -o stl/homeegg_shell.stl -D 'part="shell"' homeegg_case.scad`).

## Print settings

| | Shell | Lid | Wall plate |
|---|---|---|---|
| Material | PETG (PLA works indoors away from sun) | same | same |
| Orientation | Face down (the front is flat) | Flat side down | Flat side down |
| Layer | 0.2 mm | 0.2 mm | 0.2 mm |
| Walls | 3 | 3 | 3 |
| Infill | 20% | 20% | 20% |
| Supports | Only under the USB-C cutout, if your printer needs it | none | none |

A dark matte filament for the shell makes the screen look edge-to-edge.

## Assembly

1. **Test first.** Flash the firmware and test everything on the bench with the board loose ([firmware.md](firmware.md)).
2. **Inserts.** Press the 4 M2 heat-set inserts into the shell's bosses with a soldering iron at about 220 °C.
3. **Magnets.** Press 2 magnets into the lid and 2 into the wall plate. **Check polarity:** stack them so they attract, mark the facing sides, and press them in so the lid and plate pull together. A dab of CA glue holds them.
4. **Sensor and transistor.** Solder the AM312 and the 2N7000 to the 12-pin cable as in [hardware.md](hardware.md). Cover joints with heat-shrink. Push the AM312 lens into the hole in the narrow top of the shell from inside; it should sit flush.
5. **Board.** Plug in the 12-pin cable. Lower the board glass-first into the shell so the UART port lines up with the side cutout.
6. **Battery.** Plug the battery in (polarity checked), lay it in the cavity behind the board, and route the wire so it does not cross the screw holes.
7. **Close.** Fit the lid and drive the 4 M2 screws into the inserts. Snug, not tight.
8. **Mount.** Screw or tape the wall plate next to the door at eye level, sensor tip up. The puck snaps on and lifts off for charging.

## Placement tips

- The AM312 sees roughly 1 to 3 m. Point the tip toward where people approach, not toward a window or heater.
- Keep it within good Wi-Fi range; a weak signal costs battery on every wake.
- Out of direct sun, which washes out the screen and can confuse the PIR.
