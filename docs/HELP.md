# DEQ2496 Control: Help

This app is a remote control for the **Behringer Ultracurve Pro DEQ2496**. It talks to the unit over MIDI, so you can change settings from your computer, see the unit's screen, back up your presets and change the picture it shows when it starts.

This guide explains what every part of the DEQ2496 does, in plain language. You don't need to be an audio engineer.

---

## The big picture: what is a DEQ2496?

Think of the DEQ2496 as a very smart tone control that sits between your music source and your speakers. Sound goes in, the DEQ2496 shapes it, and sound comes out. It works in stereo, so it has a **left** and a **right** channel, and you can set them the same or differently.

The sound passes through a chain of tools, one after another:

**Input → GEQ → PEQ → DEQ → Width → Dynamics → Output**

Each tool is called a **module**. You can switch any module off (bypass it) to hear the difference.

A few words you'll see a lot:

- **dB (decibel):** how loudness is measured. +6 dB is noticeably louder, -6 dB noticeably quieter. 0 dB means "no change".
- **Hz / kHz (hertz):** pitch. Low numbers (20 to 200 Hz) are bass, 200 Hz to 2 kHz are the middle (voices), 2 kHz to 20 kHz are treble (cymbals, sparkle). 1 kHz = 1000 Hz.
- **Boost / cut:** making a range of pitches louder / quieter.

---

## Getting connected

1. You need a USB-MIDI interface (yours is a Roland UM-ONE). Plug the cable marked **OUT** into the DEQ2496's **MIDI IN**, and the cable marked **IN** into the DEQ2496's **MIDI OUT**. Both are needed: one direction sends commands, the other brings answers back.
2. On the **DEVICE** page, pick the MIDI ports (the app chooses the UM-ONE for you) and press **Connect**.
3. The top bar turns yellow and shows the unit's name and firmware version.

**Device ID** is the unit's MIDI channel minus one. Your unit is on channel 1, which is ID 0. If you change the channel on the unit, change it here too (or press Connect again; the app finds it automatically).

**No answer?** Check both cables, close other MIDI programs, and on the unit press **UTILITY** and make sure MIDI is on and receiving SysEx is allowed.

**Use simulator** lets you try the whole app without the unit plugged in. Nothing reaches real hardware.

---

## SETUP WIZARD: the easy way in

Open **SETUP WIZARD** and pick what you are setting up. For music, home theater, studio monitors or a
live PA, tell it what speakers and speaker-specific EQ you use, where the subwoofer connects and which signal passes through
the DEQ2496. **Not sure** is fine. Follow **Start here** to check placement, speaker levels or the receiver
before touching EQ.

The wizard explains the changes you can try. **Graphic EQ (GEQ)** uses fixed frequency sliders.
**Parametric EQ (PEQ)** lets you choose the center frequency and how wide a range to change.
A **compressor** brings louder sounds closer to quieter sounds. The **limiter** caps digital peaks.
In a surround setup, speaker distances, center-channel level and subwoofer crossover usually belong in
the receiver. If the receiver has front L/R pre-outs, the wizard can help you EQ those speakers before a separate
amp or powered pair. The change can affect dialogue when the front pair creates the center image.

Review **Settings to send** before pressing **Apply to unit**. The wizard keeps existing EQ by default.
Choose a fresh starting point if you want the app to reset the graphic and parametric EQ and install
its suggested filters. You can follow the setup guide without sending settings. If you apply changes,
the app reads the current settings first for **Undo wizard**.

The wizard also guides you through tasks done on the unit, such as trying Auto EQ with a compatible
measurement microphone or assigning a feedback filter during a soundcheck.

---

## Using it from a browser or phone

The DEQ2496 can be controlled from any web browser on your home network, including your phone:

- **From the desktop app:** go to REMOTE and press **Start server**. Open the address it shows in your browser and
  type the pairing code.
- **From an always-on computer** (like a home server with the UM-ONE plugged in): run the headless server
  (`./install-linux.sh` sets it up to start automatically). Open `http://<that computer>:8765/`.

**The pairing code.** The first time a browser opens the page it asks for a code, so strangers on your network
can't change your settings. If you don't know it, press **Show the code on the DEQ2496's screen**: the code
appears on the unit's own display. It stays there until pairing succeeds or 60 seconds pass. Automatic LCD
refresh pauses while the code is showing. It's also shown on the desktop
app's REMOTE page and at the end of the server install. Your browser remembers it afterwards. To choose your own
code on the server computer: `python -m deqctl.headless --set-code 1234`.

The web version has the same controls, the live screen, the setup wizard and this help. For safety, flashing
logos or firmware and writing presets are only possible in the desktop app.

---

## The screen mirror

Click the orange LCD in the web interface to capture the DEQ2496's display once. On a headless server, **Live screen** starts off each time the service starts. Turn it on to refresh automatically.

In the desktop app, you can choose a refresh interval of 1 to 5 seconds. On the DEVICE page you can save the screen as a picture or copy it.

**Show menu on unit** buttons switch the unit's own display to that section, so you can watch what you change.

---

## GEQ: Graphic EQ

Use **Stereo** to send an edit to both sides. **Mixed L/R** means the app has different
values for the two sides. Editing from Stereo makes the selected setting equal on both sides. The device's
channel mode still determines whether its individual Left and Right controls are linked.

Use **EQ starting curves** to preview a preset in Graphic EQ, Parametric EQ or Dynamic EQ.
**Apply to both** replaces that module's current settings on both sides. GEQ and PEQ start with genre
curves that shape the sound continuously. Dynamic EQ presets target peaks such as boomy bass or sharp
consonants. Play your normal material and use the gain-reduction meter to set the threshold, the level
where the cut starts. Use the DEQ2496's MEMORY menu to save a result you want to recall.

The EQ Masters Graphic EQ presets use the site's 32 Hz to 16 kHz gain values. The app fills in the
bands between them on a logarithmic frequency scale, extends the end values to 20 Hz and 20 kHz, and
rounds to the DEQ2496's 0.5 dB steps. The preset preview links to the source table. The strongest preset
has bands boosted by up to 8 dB, so allow enough headroom before applying it.


**What it is:** 31 sliders, one for each slice of the sound, from deep bass (20 Hz) on the left to the highest treble (20 kHz) on the right. Push a slider up to make that slice louder, down to make it quieter, by up to 15 dB.

**When to use it:** broad tone shaping, like "a bit less boom" or "a bit more sparkle", or correcting the way your room colours the sound.

- **Flat** puts every slider back to 0 (no change).
- **Copy L → R** makes the right channel match the left.
- Double-click a slider to reset just that one.
- **GEQ mode:** *Uncorrected* moves each slider on its own. *True response* makes the unit compensate for how neighbouring sliders overlap, so what you see on the sliders is closer to what you actually hear.
- **Gain offset** raises or lowers the whole GEQ at once, handy if your boosts made everything too loud.

---

## PEQ: Parametric EQ

**What it is:** 10 precise "tone knobs" per channel. Unlike the GEQ, you choose exactly which pitch each one works on, how wide or narrow it is, and how much it boosts or cuts.

Each filter has:

- **Mode:** *Off*, or *Param* (normal). *Auto*, *Single* and *Lock* are used by the feedback destroyer, which can take over filters automatically.
- **Frequency:** the pitch it works on, in very fine steps (1/60 of an octave).
- **Gain:** how much to boost (up to +15 dB) or cut (down to -60 dB). Deep cuts are great for removing one annoying ring or hum.
- **Bandwidth:** how wide the affected range is. A small fraction of an octave (like 1/10) is surgical; 1 or 2 octaves is gentle and musical. The **shelf** types instead raise or lower everything below (low shelf) or above (high shelf) the frequency, like a bass or treble knob. **Low cut / high cut** remove everything below / above the frequency.

**When to use it:** fixing one specific problem, like a boomy room note, a harsh frequency, or a hum.

---

## DEQ: Dynamic EQ

**What it is:** 3 smart tone controls per channel that only act **when that part of the sound gets loud**. Below the threshold, they leave the sound alone.

- **Threshold:** how loud that range must get before the band starts working.
- **Ratio:** how strongly it reacts once it does (1:2 is gentle, 1:100 is a hard stop).
- **Attack / release:** how quickly it kicks in and how quickly it lets go.
- **Frequency, bandwidth, filter type:** which range it watches, like in the PEQ.
- **Make-up gain:** adds level back afterwards.

**When to use it:** taming bass that only booms on some songs, or harsh "s" sounds in vocals, without dulling everything all the time.

---

## WIDTH: Stereo width

Changes how wide the music sounds between your speakers.

- **Stereo width:** below 1.0 narrows towards mono, above 1.0 spreads things out.
- **Rotation / asymmetry:** shift the stereo image left or right if your seat or speakers are off-centre.
- **Bass trim:** adjusts the bass that's common to both speakers.
- **Shuffle and shuffle frequency:** a classic trick that widens only the lower frequencies, below the frequency you set.

---

## DYNAMICS: Compressor, expander and limiter

These control the difference between loud and quiet.

- **Compressor:** makes loud parts quieter so the overall level is more even. Good for background music or late-night listening.
- **Expander:** the opposite. Makes quiet parts even quieter, which can push hiss and noise down.
- **Threshold:** the level where it starts acting. **Ratio:** how strongly. **Attack / release:** how fast it reacts and recovers. **Knee:** how gently it eases in.
- **Make-up gain:** turns the level back up after compressing.
- **Limiter:** a safety ceiling. Nothing gets louder than the **limiter threshold**, which protects speakers and amplifiers from sudden peaks. **Hold** and **release** set how long it keeps holding the level down after a peak.

---

## I/O: Inputs and outputs

- **Input:** where the sound comes from, the analog XLR inputs or a digital input.
- **Clock / sample rate:** for digital connections, which clock to follow (44.1 or 48 kHz, or locked to the digital input). If a digital source clicks or drops out, this is usually the setting to check.
- **Digital protocol:** S/PDIF (home gear) or AES3 (pro gear) for the digital output.
- **Dither / noise shaper:** helps the digital output sound clean when going to fewer bits (like 16-bit for a CD recorder). Leave off unless you're recording digitally.
- **Delay:** holds back the sound by up to 300 ms, to line up speakers at different distances, or a subwoofer. **Temperature** fine-tunes this, because sound travels slightly faster in warm air.
- **Aux / digital out source:** what the extra output carries.
- **RTA input:** what the analyser listens to (see RTA).
- **Noise generator:** plays test noise for measuring your room. Careful, it can be loud.

---

## FBD: Feedback destroyer

For live microphones. When a mic "howls" (feedback), the FBD finds the howling pitch in a fraction of a second and puts a very narrow cut on it, using PEQ filters set to *Auto* or *Single*.

- **Active:** on or off per channel.
- **Sensitivity / threshold:** how easily it decides something is feedback.
- **Max depth:** the deepest cut it's allowed to make.

Not needed for normal hi-fi listening.

---

## BYPASS


The **GEQ**, **PEQ**, and **DEQ** pages each have an **On** and **Off** switch for their own module.
The PEQ switch also controls feedback cuts in the shared PEQ slots.
With **Stereo Link**, each row on the BYPASS page has a **Bypass off** button to process audio and a
**Bypass on** button to skip that module. **Whole unit** controls the relay for both channels. Use **Read from
unit** to highlight the current settings. The app takes a single LCD capture for this check, and verifies each
change on the display. In **Dual Mono**, use the **Left** and **Right** tabs.

---

## WIDTH, FBD and DYNAMICS starting presets

Use the **On** and **Off** buttons at the top of each page. WIDTH switches stereo imaging, and
DYNAMICS has separate switches for compression or expansion and the limiter settings. On FBD,
turn **Feedback search** off to stop detecting new feedback. Existing cuts can remain. Turn
**Shared PEQ and feedback filters** off to bypass all of those filters together.

Each page has **Starting presets** with a preview before applying. WIDTH offers natural, narrower, and
slightly wider stereo. FBD offers presets for fixed or moving vocal microphones, with the PEQ/FBD slot it
will replace shown in the preview. DYNAMICS offers gentle music compression, steadier speech, and a
limiter-only option. Use the compressor's gain-reduction meter to judge the threshold for your source.

## DISPLAY

Open **DISPLAY** to show an RTA or meter view on the DEQ2496. Spectrum views include the standard
analyzer, the rate and peak page, and a full-screen spectrum. Meter views include input, output,
or digital/Aux peak and RMS, an SPL meter for the measurement mic, and a VU meter.

Selecting a view captures the LCD once. Use **Refresh snapshot** for another reading. **RTA display level
(MAX)** moves the top of the spectrum from 0 to −60 dB in 5 dB steps. Move right to make quieter signals
more visible. The slider adjusts the scale for the current signal or measurement-mic source when the app knows which is selected.

## RTA: Real-time analyser

A live graph of how much of each pitch is in the sound, like a visual equaliser. With a measurement microphone (plugged into the RTA mic input, with **phantom power** on if the mic needs it) you can measure your room, then use the GEQ to even it out. The unit can even do this automatically (the AUTO EQ feature on the unit).

- **Channel:** left, right or both.
- **Range / upper level:** zoom the graph.
- **Rate / peak:** how quickly the bars move and whether peaks are held.
- **Sensitivity:** match it to your mic or line level.

---

## METER

Level meters: peak and RMS (average) levels, a sound pressure meter (SPL, in dB(A) or dB(C), which weight the measurement the way our ears hear), and classic VU meters.

---

## MEMORY and PRESETS

A **preset** is a saved snapshot of all the settings. The unit holds up to 64. **Initial data** is the factory starting point. The **edit buffer** (slot 0) is whatever is active right now.

On the **PRESETS** page:

- **Read all from unit:** reads every preset slot, which takes about a minute.
- **Save backup (.syx):** saves them all to one file on your PC. Do this before experimenting.
- **Open backup:** loads a backup file.
- **Recall selected on unit:** switches the unit to that preset.
- **Write selected to slot:** copies a preset into a slot on the unit, overwriting what's there (it asks first).

Note: firmware 2.5 shortens preset names to 10 characters when they are read back.

The **MEMORY** page has the unit's own memory settings, like the **GEQ recall mode**, which decides whether loading a preset's GEQ replaces your sliders (*Copy*) or adds to / subtracts from them.

---

## UTILITY

Display contrast, message boxes, and the MIDI settings.

**Careful with MIDI settings marked ⚠.** Turning off *MIDI* or *Receive SysEx* makes the unit stop listening to this app. The app asks before sending them. If it happens, go to UTILITY on the unit itself and turn them back on.

Changing the **MIDI channel** changes the device ID. The app follows the change automatically.

---

## BOOT LOGO

The picture the unit shows for a few seconds when it powers on. It's 320 × 80 dots, each dot either on or off.

1. Pick one of the bundled designs, or **Open image…** to use your own (PNG, JPG, BMP).
2. Adjust: **Scaling** (fit inside, fill and crop, or stretch), **Threshold** (where grey becomes black or clear), **Invert**, and **Dither** (makes photos look better using patterns of dots).
3. The preview shows exactly what the unit will show.
4. **Flash to unit…** opens a guide:
   - Switch the DEQ2496 off.
   - Hold **UTILITY** and switch it on, keep holding until it shows **BOOTLOADER**.
   - The app detects it. Tick the box and press **Start**. It takes a few seconds.
   - Switch the unit off and on again to see your logo.

You can also **Save .syx** to keep or share the logo file.

---

## FIRMWARE

Firmware is the unit's built-in software. Your unit runs version 2.5, the last official release.

- **Open .syx** decodes a firmware file and shows exactly which parts of the memory it would change, before anything is sent.
- **Send to unit…** uses the same bootloader guide as the logo. An application update takes about 5 minutes.
- **LCD message test** shows a line of text on the unit's screen without changing anything.

**Safety:** the unit's memory has a protected starting section called the **bootloader**. It's what lets you recover from a failed update, so the app refuses any file or action that would write to it. As long as the bootloader is intact, an interrupted update can always be redone by starting the unit with UTILITY held.

---

## REMOTE (phone and tablet control)

Lets a future phone or tablet app control the DEQ2496 through this PC, over your home Wi-Fi.

- Press **Start server**. Windows may ask whether to allow it on your network: allow it for private networks.
- The phone app needs the **address** and the 6-digit **pairing code** shown here.
- Remote devices can change settings, recall presets and see the screen. They can **never** flash the logo or firmware.
- Press **New code** to lock out anything that was paired before.

---

## MIDI LAB

For the curious. The **monitor** shows every message going to and from the unit. You can send raw SysEx (it still can't touch the bootloader). **Preset diff** reads the edit buffer twice so you can see which bytes change when you change one setting, which helps map the unit's preset format.

---

## Good habits

- **Back up your presets** before trying new things (PRESETS → Read all → Save backup).
- Change one thing at a time and listen.
- Use **BYPASS** to compare before and after.
- Big boosts can overload your amplifier or speakers. Cutting is usually safer than boosting.
- Settings changed here are sent to the unit instantly. Store them in a preset on the unit if you want to keep them after a power cycle.

## About the values shown

The app shows values using Behringer's official MIDI documentation. A few lists (bandwidth steps, ratios, some I/O names) are only given in outline there, so labels marked with **~** are close estimates. The value sent to the unit is always exact; when in doubt, check the unit's own screen in the mirror.
