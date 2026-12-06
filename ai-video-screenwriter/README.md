# AI Video Screenwriter

Open `side-projects` as the workspace in Codex or Google Antigravity. Both discover the [video-scripting skill](../.agents/skills/video-scripting/SKILL.md) from the workspace's `.agents/skills/` directory. The skill reads the [upstream storyboard director](../ai-film-skills/skills/ai-storyboard-director/SKILL.md) directly from the existing checkout.

- [Projects](projects/) holds one folder per named film project (`projects/<slug>/`). Keep the approved `storyboard.md`, `visual-style.md`, approved reference `sheets/`, and `minimax-h3/` handoff (`prompts.md` + `jobs.json` for `gpu-cloud-runner`) inside `projects/<slug>/`. The upstream director stores its `.director_design` state inside that project when needed.
- [Examples](examples/) holds completed sample scripts. [The Other Window](examples/the-other-window.md) shows a 15-second sequence with a held reaction and a transition motivated by the image and sound.
- [Outputs](outputs/) holds finished storyboards saved outside a project. Use `<slug>-storyboard.md` for a saved one-off, or organize named exports under `outputs/<slug>/`. Follow an explicit destination when one is given.

For example, ask for a 15-second anime storyboard from a brief and ask to save the revised script under `outputs/`.
