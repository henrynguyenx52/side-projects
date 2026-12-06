from pathlib import Path

import torch
import torchaudio
from chatterbox.tts import ChatterboxTTS


ROOT = Path(__file__).resolve().parent
TEXT = ROOT.joinpath("narration.txt").read_text(encoding="utf-8")
OUTPUT = ROOT / "narration-chatterbox.wav"


def main() -> None:
    torch.manual_seed(42)
    model = ChatterboxTTS.from_pretrained(device="cpu")
    clips = []
    paragraphs = [paragraph.strip() for paragraph in TEXT.split("\n\n") if paragraph.strip()]
    pause = torch.zeros(1, round(model.sr * 0.32))

    for index, paragraph in enumerate(paragraphs):
        print(f"Generating section {index + 1}/{len(paragraphs)}", flush=True)
        clip = model.generate(
            paragraph,
            exaggeration=0.42,
            cfg_weight=0.5,
            temperature=0.72,
        ).cpu()
        clips.append(clip)
        if index + 1 < len(paragraphs):
            clips.append(pause)

    audio = torch.cat(clips, dim=-1)
    torchaudio.save(str(OUTPUT), audio, model.sr)
    print(f"Saved {OUTPUT} ({audio.shape[-1] / model.sr:.2f}s)")


if __name__ == "__main__":
    main()
