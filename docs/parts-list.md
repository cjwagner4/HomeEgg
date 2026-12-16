# Parts list

Prices are rough December 2026 estimates in USD. Links are to the listings used for this build; equivalent parts work.

| # | Part | Qty | Approx. | Link | Notes |
|---|---|---|---|---|---|
| 1 | Waveshare ESP32-S3-Touch-LCD-2.1 (flat glass) | 1 | $36 | [Amazon](https://www.amazon.com/dp/B0DK1RPNKR) | Round 480 x 480 touch screen, Wi-Fi, charger and battery sense built in. Includes 12-pin and 4-pin cables. |
| 2 | MakerFocus 3.7 V 2000 mAh LiPo, JST 1.25 | 1 | $10 | [Amazon](https://www.amazon.com/MakerFocus-Rechargeable-Protection-Insulated-Development/dp/B0DYXRZNPX) | 50 x 33 x 10 mm. Check polarity before plugging in. |
| 3 | JST 1.25 mm 2-pin pigtails | 1 pack | $7 | [Amazon search](https://www.amazon.com/s?k=Letool+30+pairs+JST+1.25mm+2+pin) | Only if the battery polarity is reversed. |
| 4 | AM312 mini PIR sensor | 1 | $3 | [Amazon](https://www.amazon.com/HiLetgo-Pyroelectric-Sensor-Infrared-Detector/dp/B07RT7MK7C) | Usually sold in packs. |
| 5 | 2N7000 N-channel MOSFET, TO-92 | 1 | $1 | [Amazon search](https://www.amazon.com/s?k=2N7000+mosfet+TO-92) | Inverts the sensor signal for GPIO0. |
| 6 | Neodymium magnets, 10 x 3 mm | 4 | $8 | [Amazon](https://www.amazon.com/Neodymium-Round-Disc-Magnets-10x3mm/dp/B07KQ9JPBJ) | 2 in the lid, 2 in the wall plate. |
| 7 | M2 heat-set inserts and M2 screws | 4 each | $8 | [Amazon](https://www.amazon.com/Screws-Threaded-Inserts-Heat-Insert/dp/B0FC1J7W9V) | Kit; 6 to 8 mm screws. |
| 8 | PETG filament | ~40 g | $2 | | Shell, lid, wall plate. |
| 9 | Optional 100 kΩ resistor | 1 | | | Gate pull-down for the MOSFET. |
| | **Puck total** | | **~$75** | | |

**Also needed (most people have these):** a USB-C cable; an always-on Linux machine for the relay and Mosquitto (the Homebridge box or a Raspberry Pi); a soldering iron for the sensor wires and inserts; heat-shrink tubing.
