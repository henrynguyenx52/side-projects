import json
import shutil
import sys
import time
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent
BASE_URL = "http://localhost:18638"

SCENES = [
    {
        "id": "scene-01-aftermath",
        "title": "Scene 1: WWI Aftermath & Ruins",
        "prompt": "Whiteboard vector illustration, black ink outlines, clean flat colors, isolated on pure white background: World War I aftermath, battlefield ruins, barbed wire, trenches, dramatic historical documentary style",
    },
    {
        "id": "scene-02-versailles",
        "title": "Scene 2: Treaty of Versailles",
        "prompt": "Whiteboard vector illustration, black ink outlines, clean flat colors, pure white background: The Treaty of Versailles 1919, heavy quill pen signing a giant punitive document, German map being carved with border loss, scales tipping under gold coins",
    },
    {
        "id": "scene-03-depression",
        "title": "Scene 3: Great Depression & Economic Collapse",
        "prompt": "Whiteboard vector illustration, black ink outlines, clean colors, white background: Great Depression in Weimar Germany 1929, wheelbarrow full of worthless paper banknotes, closed factories, long breadline queue of desperate unemployed citizens",
    },
    {
        "id": "scene-04-hitler-rise",
        "title": "Scene 4: Rise of Hitler & Nazi Power",
        "prompt": "Whiteboard vector illustration, black ink line art, white background: Adolf Hitler giving an aggressive speech at a podium, microphone, red and black banners, cheering crowd silhouette in 1933 Berlin, destruction of democratic parliament",
    },
    {
        "id": "scene-05-rearmament",
        "title": "Scene 5: German Rearmament",
        "prompt": "Whiteboard vector illustration, crisp ink lines, white background: Nazi Germany secret rearmament program in the 1930s, industrial factory assembly line manufacturing tanks, artillery cannons, and Luftwaffe fighter planes",
    },
    {
        "id": "scene-06-rhineland-austria",
        "title": "Scene 6: Remilitarization & Anschluss",
        "prompt": "Whiteboard vector illustration, clean lines, white background: German military marching across the Rhine river bridge into Rhineland 1936, map overlay showing annexation of Austria Anschluss 1938, military boots marching",
    },
    {
        "id": "scene-07-appeasement",
        "title": "Scene 7: Munich Agreement & Appeasement",
        "prompt": "Whiteboard vector illustration, clean ink style, white background: Neville Chamberlain holding piece of paper Peace for our time next to Edouard Daladier and Adolf Hitler at Munich Agreement 1938, Sudetenland map handed over, appeasement diplomacy",
    },
    {
        "id": "scene-08-secret-pact",
        "title": "Scene 8: Molotov-Ribbentrop Secret Pact",
        "prompt": "Whiteboard vector illustration, white background: Molotov and Ribbentrop shaking hands in Moscow 1939, a map of Poland split in half between Germany and the Soviet Union, secret protocol documents",
    },
    {
        "id": "scene-09-poland-invasion",
        "title": "Scene 9: Blitzkrieg Invasion of Poland",
        "prompt": "Whiteboard vector illustration, dynamic ink lines, clean colors, white background: September 1 1939 Blitzkrieg invasion of Poland, German Panzer tanks smashing boundary barrier post, Stuka dive bombers diving from clouds, smoke and explosions",
    },
    {
        "id": "scene-10-war-declared",
        "title": "Scene 10: Britain & France Declare War",
        "prompt": "Whiteboard vector illustration, bold ink outlines, white background: Outbreak of World War II, London and Paris newspaper headlines declaring WAR, vintage radio broadcast microphone, globe engulfed in military conflict arrows",
    },
]


def post_json(endpoint: str, data: dict) -> dict:
    req = urllib.request.Request(
        f"{BASE_URL}{endpoint}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json(endpoint: str) -> dict:
    req = urllib.request.Request(f"{BASE_URL}{endpoint}")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def generate_single_scene(scene: dict) -> Path:
    target_path = ROOT / f"{scene['id']}.png"
    if target_path.exists():
        print(f"Skipping {scene['id']}, already exists at {target_path}", flush=True)
        return target_path

    print(f"\n==========================================", flush=True)
    print(f"Starting {scene['title']}...", flush=True)
    print(f"Prompt: {scene['prompt']}", flush=True)

    payload = {
        "prompt": scene["prompt"],
        "expect": "image",
        "aspectRatio": "16:9",
        "quality": "4K",
    }

    res = post_json("/api/generate", payload)
    task_id = res["task"]["id"]
    print(f"Task created: {task_id}", flush=True)

    last_text = ""
    while True:
        time.sleep(3)
        status_res = get_json(f"/api/tasks/{task_id}")
        task = status_res.get("task", {})
        prog = task.get("progress", 0)
        text = task.get("progressText", "")

        if text != last_text:
            print(f"[{prog}%] {text}", flush=True)
            last_text = text

        if task.get("status") == "completed":
            src_path = Path(task["localPath"])
            shutil.copy2(src_path, target_path)
            print(f"SUCCESS! Saved to: {target_path}", flush=True)
            return target_path
        elif task.get("status") == "failed":
            raise RuntimeError(f"Task {task_id} failed: {task.get('error')}")


def main():
    only_first = "--first-only" in sys.argv
    scenes_to_run = [SCENES[0]] if only_first else SCENES

    for idx, sc in enumerate(scenes_to_run, start=1):
        print(f"\n[{idx}/{len(scenes_to_run)}] Processing {sc['id']}...")
        generate_single_scene(sc)


if __name__ == "__main__":
    main()
