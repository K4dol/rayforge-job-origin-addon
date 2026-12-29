# Job Origin for Rayforge

An addon for [Rayforge](https://github.com/barebaric/rayforge) that starts
framing and jobs **at the laser head's current position**, like LightBurn's
"Start From: Current Position" with a job origin.

Move the laser dot onto your material, choose which point of the design that
is, and frame or send the job. The design does not move on the canvas.

- Nine origins: the four corners, the middle of each side, and the centre.
- The chosen point is marked with a **red ring** on the canvas and follows the
  design when you move it.
- The head returns to the origin at the end, so you can frame and then send
  without repositioning.
- If the job has parts that are only traced (all steps at 0 % power, e.g. an
  outline imported with the
  [LightBurn & G-code Import](https://github.com/K4dol/rayforge-lightburn-addon)
  addon), they define the piece; images that overhang them are ignored.
  Otherwise all parts the job processes count.

![The job origin entries in Rayforge's Machine menu](docs/menu.png)

Choose the origin in the **Machine** menu. It is **off** after installation
("Job origin off: use canvas position"), which is Rayforge's normal behaviour.
The choice is remembered.

## How it works

Before the first move the job declares the head's position to be the chosen
point (`G92`). At the end the head returns there and the offset is cleared
(`G92.1`). Cancelling a job soft-resets GRBL, which clears the offset too.

## Safety

- With the job origin on, Rayforge cannot check whether the job fits inside
  the machine's travel, because the position of the head decides where the
  job runs. **Always frame first.**
- After cancelling a job the head stays where it stopped. Move it back to the
  origin before the next run.
- Tested with a GRBL laser (Atomstack S20 Pro, GRBL 1.1h, ESP32) over WiFi.
  Other GRBL controllers that support `G92` should work; please report others.
- The addon changes how Rayforge sends jobs from inside (it wraps internal
  methods), so a Rayforge update can break it. If it cannot find what it
  needs it does nothing and logs an error.

## Installation

1. In Rayforge open **Settings → Addons**.
2. Choose **Install from URL...** and enter
   `https://github.com/K4dol/rayforge-job-origin-addon`
3. Restart Rayforge.

Requires Rayforge with addon API 27 (tested with Rayforge 1.15.0).

## Deutsch

Ein Addon für Rayforge: Umrandung und Auftrag starten **dort, wo der
Laserkopf steht**, wie in LightBurn mit „Aktuelle Position“. Im Menü
**Maschine** wählst du einen von neun Startpunkten (Ecken, Seitenmitten,
Mitte des Stücks); er wird rot auf der Fläche angezeigt. Nach der Installation
ist der Laserstart **aus**. Vor dem Lasern immer zuerst die Umrandung fahren:
In diesem Modus kann Rayforge nicht prüfen, ob der Auftrag in den
Arbeitsbereich passt. Installation: **Einstellungen → Erweiterungen → Von URL
installieren...** mit `https://github.com/K4dol/rayforge-job-origin-addon`,
danach Rayforge neu starten.

## Tests

```sh
python3 -m unittest discover -s tests -t .
```

## License

MIT
