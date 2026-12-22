# Style-twin custom package flow

**Status: skeleton, on the SkilLab-hub-V1 branch.** Nothing is merged to main.

Step 4 of the [style-twin pipeline](https://github.com/spiderth0n/SkilLab/blob/SkilLabV1/docs/style-twin/README.md).
After the user confirms or edits their profile and skills in the Router dashboard step
([SkilLab-Router-V1](https://github.com/spiderth0n/SkilLab-Router/tree/SkilLab-Router-V1)), the confirmed skills
and Style Profile are fed back into SkilLab through the hub and become a **routable custom skill** draft.

```bash
skillab-hub style-twin-draft                                   # sample data
skillab-hub style-twin-draft --request confirmed.json --out styletwin-drafts --name my-style-twin
```

`confirmed.json` is the Router's package handoff: `{"selected_skills": [...], "style_profile": {...}, "name": "..."}`.

The command writes `<out>/<name>/SKILL.md` and `<out>/<name>/skill.yaml` and ends with next-step suggestions.
Python: `from skillab_hub.styletwin_package import build_draft`.

**Local draft only.** It never publishes, never opens a pull request, never adds the draft to the hub library
and never imports it into SkilLab-SKILLS. Real packaging and release stay paused until the owner says otherwise.
