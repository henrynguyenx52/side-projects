"""Build original stereo sound design and master the local narration with FFmpeg."""

import json
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

ROOT = Path(__file__).resolve().parent
RATE = 48000
DURATION = 30
COUNT = RATE * DURATION
SECONDS = np.arange(COUNT) / RATE
RNG = np.random.default_rng(1933)


def ffmpeg(*arguments, capture=False):
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", *map(str, arguments)],
        capture_output=capture,
        check=True,
    )


def filtered_noise(low, high, seed):
    rng = np.random.default_rng(seed)
    spectrum = np.fft.rfft(rng.normal(size=COUNT))
    frequency = np.fft.rfftfreq(COUNT, 1 / RATE)
    low_cut = 1 - np.exp(-((frequency / low) ** 4))
    high_cut = np.exp(-((frequency / high) ** 4))
    signal = np.fft.irfft(spectrum * low_cut * high_cut)
    return signal / np.std(signal)


def ramp(start, end):
    fraction = np.clip((SECONDS - start) / (end - start), 0, 1)
    return fraction**2 * (3 - 2 * fraction)


def region(start, end, fade=.30):
    return ramp(start, start + fade) * (1 - ramp(end - fade, end))


def write_wav(path, stereo):
    pcm = np.int16(np.clip(stereo, -.999, .999) * 32767)
    with wave.open(str(path), "wb") as target:
        target.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        target.writeframes(pcm.tobytes())


def main():
    timing = json.loads((ROOT / "assets/timing.json").read_text())
    cuts = {cue["id"]: np.floor(cue["start"] * 30) / 30 for cue in timing["cues"]}
    voice_file = ROOT / "output/narration.wav"
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(voice_file), "-ar", str(RATE), "-ac", "1",
        "-f", "f32le", "-",
    ])
    voice = np.frombuffer(pcm, dtype="<f4")
    if len(voice) != COUNT:
        raise ValueError(f"Expected {COUNT} narration samples, got {len(voice)}")
    bed = np.zeros((COUNT, 2))

    def place(signal, gain, pan=0, start=0):
        i = round(start * RATE)
        end = min(COUNT, i + len(signal))
        bed[i:end] += signal[: end - i, None] * (gain * np.sqrt([(1 - pan) / 2, (1 + pan) / 2]))

    wind = filtered_noise(80, 450, 19)
    room = filtered_noise(125, 730, 86)
    machine = filtered_noise(49, 162, 12) + .27 * np.sin(2 * np.pi * 68 * SECONDS)
    paper = filtered_noise(860, 3600, 23)
    place(wind * region(0, cuts["bakery"] + .09, .54), .017, -.13)
    place(room * region(cuts["bakery"] - .04, cuts["factory"] + .08), .0064, .17)
    place(machine * region(cuts["factory"] - .08, cuts["chamber"] - .08) *
          (1 - ramp(cuts["factory"] + .42, cuts["chamber"] - .65)), .027, -.36)
    place(room * region(cuts["chamber"], cuts["appointment"] + .08), .012, -.18)
    place(wind * region(cuts["appointment"] - .05, 29.9, .5), .008, .17)

    for i, time in enumerate([.68, 1.22, 1.77, 2.29, 3.22, 3.82, 4.42]):
        t = np.arange(round(RATE * .13)) / RATE
        foot = RNG.normal(size=len(t)) * .16 + np.sin(2 * np.pi * 106 * t) * .74
        place(foot * np.exp(-t * 34) * np.minimum(t * 240, 1), .032, (i % 3 - 1) * .43, time)

    bakery_length = cuts["factory"] - cuts["bakery"]
    for i in range(1, 8):
        start = cuts["bakery"] + bakery_length * (.14 + i * .09)
        t = np.arange(round(RATE * .24)) / RATE
        envelope = np.minimum(t * 43, 1) * np.exp(-t * (14 + i * .55))
        place(paper[i * 8000:i * 8000 + len(t)] * envelope, .023, .42, start)

    # A soft low-register score with overlapping notes and no samples.
    for start, end, notes in [
        (0, 10.5, [110, 164.81, 220]),
        (8.1, 18.8, [98, 146.83, 196]),
        (16.7, 25.9, [87.31, 130.81, 174.61]),
        (23.1, 30, [82.41, 123.47, 164.81]),
    ]:
        envelope = region(start, end, min(2.1, (end - start) / 2))
        for index, note in enumerate(notes):
            phase = 2 * np.pi * note * SECONDS
            color = np.sin(phase + .09 * np.sin(SECONDS * 2.4 + index))
            color += .12 * np.sin(phase * 2.001) + .047 * np.sin(phase * 3)
            place(color * envelope, .009 / (1 + .35 * index), (index - 1) * .36)

    t = np.arange(round(RATE * .74)) / RATE
    thud = (.80 * np.sin(2 * np.pi * 74 * t) + .28 * np.sin(2 * np.pi * 166 * t)) * np.exp(-t * 12)
    thud += room[:len(t)] * np.exp(-t * 35) * .44
    place(thud * np.minimum(t * 170, 1), .067, .02, cuts["closure"] + (30 - cuts["closure"]) * .47)
    bed *= (1 - ramp(29.52, 30))[:, None]
    bed += voice[:, None] * .81

    with tempfile.TemporaryDirectory(prefix="history-mix-") as temporary:
        raw = Path(temporary) / "raw.wav"
        write_wav(raw, bed)
        settings = "I=-16:TP=-1.5:LRA=7"
        first = ffmpeg("-i", raw, "-af", f"loudnorm={settings}:print_format=json", "-f", "null", "-", capture=True)
        log = first.stderr.decode()
        measure = json.loads(log[log.rfind("{"):log.rfind("}") + 1])
        measured = [f"measured_{key}={measure['input_' + key]}" for key in ["i", "tp", "lra", "thresh"]]
        measured.append(f"offset={measure['target_offset']}")
        ffmpeg("-v", "error", "-i", raw, "-af", f"loudnorm={settings}:" + ":".join(measured) + ":linear=true",
               "-ar", str(RATE), "-c:a", "pcm_s24le", ROOT / "assets/master.wav")


if __name__ == "__main__":
    main()
